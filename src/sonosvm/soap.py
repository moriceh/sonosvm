"""Minimal SOAP/XML handling for UPnP control requests."""
from __future__ import annotations
import re
from xml.sax.saxutils import escape

SOAP_ENVELOPE_NS = "http://schemas.xmlsoap.org/soap/envelope/"


def parse_request(body: str):
    """Return (action, {arg: value}). Tolerant regex-based (no external parser)."""
    am = re.search(r"<u:(\w+)[ >/]", body) or re.search(r"<(\w+)[ >/]", body[body.find("Body"):])
    if not am:
        return None, {}
    action = am.group(1)
    args: dict[str, str] = {}
    seg = body[am.start():]
    for fm in re.finditer(r"<(\w+)>(.*?)</\1>", seg, re.S):
        if fm.group(1) in (action, "Body", "s:Body"):
            continue
        args.setdefault(fm.group(1), fm.group(2).strip())
    return action, args


def response_xml(action: str, args: dict[str, str], service_type: str) -> str:
    body = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args.items())
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<s:Envelope xmlns:s="{SOAP_ENVELOPE_NS}" s:encodingStyle='
        '"http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action}Response xmlns:u="{service_type}">'
        f"{body}</u:{action}Response></s:Body></s:Envelope>"
    )


def fault(code: int, desc: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<s:Envelope xmlns:s="{SOAP_ENVELOPE_NS}"><s:Body><s:Fault>'
        "<faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring>"
        '<detail><UPnPError xmlns="urn:schemas-upnp-org:control-1-0">'
        f"<errorCode>{code}</errorCode><errorDescription>{escape(desc)}</errorDescription>"
        "</UPnPError></detail></s:Fault></s:Body></s:Envelope>"
    )


async def post_soap(url: str, service_type: str, action: str, args: dict,
                    ssl_ctx=None):
    """Minimal SOAP client (asyncio, stdlib). Returns (out_args, status).

    https URLs are supported (server-auth TLS, no client cert — observed that
    S2 speakers answer AVTransport control on 1443 without requiring a client
    certificate; household mTLS on 1843 needs one, see docs/PROTOCOL.md)."""
    import asyncio
    from urllib.parse import urlparse
    inner = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args.items())
    body = (f'<?xml version="1.0" encoding="utf-8"?>'
            f'<s:Envelope xmlns:s="{SOAP_ENVELOPE_NS}"><s:Body>'
            f'<u:{action} xmlns:u="{service_type}">{inner}</u:{action}>'
            f'</s:Body></s:Envelope>').encode()
    u = urlparse(url)
    secure = u.scheme == "https"
    if secure and ssl_ctx is None:
        import ssl as _ssl
        ssl_ctx = _ssl._create_unverified_context()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(u.hostname, u.port or (443 if secure else 80),
                                    ssl=ssl_ctx if secure else None), 5.0)
    except (OSError, asyncio.TimeoutError):
        return {}, 0
    req = (f"POST {u.path} HTTP/1.1\r\nHOST: {u.netloc}\r\n"
           f"SOAPACTION: \"{service_type}#{action}\"\r\n"
           f"CONTENT-TYPE: text/xml; charset=\"utf-8\"\r\n"
           f"CONTENT-LENGTH: {len(body)}\r\nCONNECTION: close\r\n\r\n").encode() + body
    try:
        writer.write(req)
        await writer.drain()
        data = await asyncio.wait_for(reader.read(65536), 3.0)
    except (OSError, asyncio.TimeoutError):
        return {}, 0
    finally:
        writer.close()
    text = data.decode("latin1", "replace")
    status = int(text.split(" ", 2)[1]) if " " in text and text[:5] == "HTTP/" else 0
    out = {}
    seg = text[text.find("Response"):] if "Response" in text else ""
    for fm in re.finditer(r"<(\w+)>(.*?)</\1>", seg, re.S):
        if fm.group(1) != action + "Response":
            out.setdefault(fm.group(1), fm.group(2))
    return out, status
