"""Outbound GENA NOTIFY (subscription callbacks)."""
from __future__ import annotations
import asyncio
import ssl
import time
from urllib.parse import urlparse


def _ts():
    return time.strftime("%H:%M:%S")


# X-SONOS-SERVICETYPE — header Sonos-spécifique capturé sur les NOTIFY réels
# (GT 23/12 00:12, listener /tmp/gena_listener.py, ZP120) : « GroupManager »
# (PAS GroupManagement), « DeviceProperties », « ZoneGroupTopology ».
_SONOS_SVC = {"GroupManagement": "GroupManager"}


def _sonos_svc_type(stype: str) -> str:
    short = stype.rsplit(":", 1)[-1]
    return _SONOS_SVC.get(short, short)


# mTLS sortant pour les NOTIFY :1843 (GT 23/12 08:45, docs/NOTIFY_TLS_1843.md) :
# les :1843 fw86 envoient un CertificateRequest (CA « Sonos Device
# Authentication Root CA ») et RSTent le flight 3 si le Certificate client
# est vide (chemin RSA 0x009c). La cert device (celle servie en entrée sur
# :1443/:1843) débloque les deux chemins de chiffrement. Configurée au
# démarrage du serve via configure_client_cert() ; en son absence → NOTIFY
# sans cert client (reste OK vers Era/fw97 et les :1443 tolérants).
_CLIENT_CERT: tuple = (None, None)
_cert_warned = False


def configure_client_cert(certfile, keyfile):
    global _CLIENT_CERT
    _CLIENT_CERT = (certfile, keyfile)


def _client_ssl_ctx():
    global _cert_warned
    ctx = ssl._create_unverified_context()
    certfile, keyfile = _CLIENT_CERT
    if certfile and keyfile:
        try:
            ctx.load_cert_chain(certfile, keyfile)
        except OSError as e:
            if not _cert_warned:
                _cert_warned = True
                print(f"[{_ts()}] gena NOTIFY: cert client inutilisable "
                      f"({type(e).__name__}) — NOTIFY sans mTLS sortant",
                      flush=True)
    return ctx


async def notify(callback: str, sid: str, seq: int, service_type: str, body: bytes):
    u = urlparse(callback)
    tls = u.scheme == "https"
    host, port = u.hostname, u.port or (443 if tls else 80)
    path = u.path or "/"
    # GT 23/12 00:26 (ZP120) : le coordinateur s'abonne GENA avec
    # cb=https://<membre>:1843/notify (port household TLS). Livrer en clair
    # donnait ConnectionResetError (NOTIFY RC seq=0, 00:26:51).
    # RST TLS identifié 23/12 08:45 (strace complet) : le :1843 fw86 répond
    # EN ENTIER au ClientHello (ServerHello+Certificate+CertificateRequest+
    # ServerHelloDone) puis RST le flight 3 client si le Certificate est vide
    # (chemin RSA 0x009c ; le chemin ECDHE-GCM 0xC02C tolérait le cert vide,
    # d'où openssl « qui passait »). L'hypothèse « hello différent » était
    # FAUSSE (hellos identiques, OpenSSL 3.5.5 des deux côtés). Fix : cert
    # device en cert client (mTLS — ce que font les vrais Sonos), voir
    # _client_ssl_ctx + docs/NOTIFY_TLS_1843.md.
    ssl_ctx = _client_ssl_ctx() if tls else None
    # diaggena 23/12 : visibilité livraison NOTIFY (le réel ZP120/Era s'abonne
    # GENA ; sans trace on ignorait si nos delta partaient et comment ils
    # étaientacusés). Corps JAMAIS loggé (contient MuseHouseholdId via ZGT).
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl_ctx), 3.0)
    except (OSError, asyncio.TimeoutError) as e:
        print(f"[{_ts()}] gena NOTIFY FAIL connect {host}:{port}{path} "
              f"svc={service_type} seq={seq} err={type(e).__name__}", flush=True)
        return False
    # Format conforme aux NOTIFY réels (GT capturé 23/12 00:12 sur ZP120) :
    # NTS=upnp:propchange (PAS upnp:event — les réels répondtaient 412 à
    # notre NTS invalide), header X-SONOS-SERVICETYPE requis, SEQ initial=0
    # (events.py), pas de CACHE-CONTROL, text/xml sans charset, ordre des
    # headers identique au réel.
    headers = (
        f"NOTIFY {path} HTTP/1.1\r\n"
        f"HOST: {host}:{port}\r\n"
        "CONNECTION: close\r\n"
        "CONTENT-TYPE: text/xml\r\n"
        f"CONTENT-LENGTH: {len(body)}\r\n"
        "NT: upnp:event\r\n"
        "NTS: upnp:propchange\r\n"
        f"SID: {sid}\r\n"
        f"SEQ: {seq}\r\n"
        f"X-SONOS-SERVICETYPE: {_sonos_svc_type(service_type)}\r\n"
        "\r\n"
    )
    status = "?"
    try:
        writer.write(headers.encode() + body)
        await writer.drain()
        resp = await asyncio.wait_for(reader.read(1024), 3.0)
        # ligne de statut ex: « HTTP/1.1 200 OK »
        head = resp.split(b"\r\n", 1)[0].decode("ascii", "replace")
        parts = head.split(" ", 2)
        status = parts[1] if len(parts) >= 2 else head[:40]
        return True
    except (OSError, asyncio.TimeoutError) as e:
        status = type(e).__name__
        return False
    finally:
        print(f"[{_ts()}] gena NOTIFY -> {host}:{port}{path} "
              f"svc={service_type} seq={seq} status={status} body={len(body)}o",
              flush=True)
        writer.close()
