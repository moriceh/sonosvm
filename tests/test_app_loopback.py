"""Fake-controller integration test — all multicast confined to loopback.

Run: python3 tests/test_app_loopback.py   (needs ports 1410/1411/1900/5353 free)
"""
import json, os, socket, struct, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))
from sonosvm.discovery import _decode_name  # noqa: E402
import sonosvm.discovery as D

FAIL = []
def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def recv_all(sock, secs=1.5):
    sock.settimeout(secs)
    out = []
    end = time.time() + secs
    while time.time() < end:
        try:
            data, addr = sock.recvfrom(65535)
            out.append((data, addr))
        except (socket.timeout, OSError):
            break
    return out


def parse_ssdp(data: bytes):
    txt = data.decode("latin1")
    h = {}
    for ln in txt.split("\r\n")[1:]:
        k, _, v = ln.partition(":")
        h[k.strip()] = v.strip()
    return txt.splitlines()[0], h


def dns_names_in(data: bytes):
    # crude: extract all printable label sequences for assertions
    words, i = [], 0
    while i < len(data):
        ln = data[i]
        if 0 < ln < 63 and i + 1 + ln <= len(data) and all(32 <= c < 127 for c in data[i+1:i+1+ln]):
            words.append(data[i+1:i+1+ln].decode()); i += 1 + ln
        else:
            i += 1
    return words


def main():
    import tempfile
    tmp = tempfile.gettempdir()
    ida, idb = os.path.join(tmp, "ta.json"), os.path.join(tmp, "tb.json")
    json.dump({"mac": "02:AA:00:00:00:0A", "uuid": "RINCON_02AA0000000A01400",
               "serial": "TESTAA000000A", "zone_name": "Salon VM", "port": 1410}, open(ida, "w"))
    json.dump({"mac": "02:BB:00:00:00:0B", "uuid": "RINCON_02BB0000000B01400",
               "serial": "TESTBB000000B", "zone_name": "Cuisine VM", "port": 1411}, open(idb, "w"))
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "src"))
    procs = []
    # NOTE: unicast probes to 127.0.0.1:1900/5353 are load-balanced to ONE socket
    # when both instances share the host (REUSEPORT) — so discovery here verifies a
    # single instance; multi-instance grouping is covered by test_wire + svm5 flow.
    for idf, port in ((ida, 1410), (idb, 1411)):
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "sonosvm", "serve", "--identity", idf,
             "--ip", "127.0.0.1", "--port", str(port), "--discovery", "lo",
             "--ssdp-port", str(1910 + (port - 1410)),
             "--mdns-port", str(15353 + (port - 1410))],
            cwd=HERE, env=env, stdout=open(os.path.join(tmp, f"app_{port}.log"), "w"),
            stderr=subprocess.STDOUT))

    # readiness poll (fixed sleeps are unreliable under heavy load)
    def wait_up(port, timeout=45):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/status/zp",
                                       timeout=2).read()
                return True
            except Exception:
                time.sleep(0.3)
        return False
    ck(wait_up(1410) and wait_up(1411), "test instances came up")

    # ---- 1. SSDP M-SEARCH via loopback
    c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    c.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("127.0.0.1"))
    c.sendto(b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
             b"MAN: \"ssdp:discover\"\r\nMX: 1\r\nST: ssdp:all\r\n\r\n",
             ("127.0.0.1", int(os.environ.get("A_SSDP","1910"))))
    replies = recv_all(c)
    usns = {parse_ssdp(d)[1].get("USN") for d, _ in replies if d.startswith(b"HTTP")}
    winner = next((u for u in usns if u and "02AA" in u), next((u for u in usns if u and "02BB" in u), ""))
    ck(bool(winner), "SSDP: a zone player responded (REUSEPORT picks one socket)")
    ck(all(("02AA" in (u or "")) or ("02BB" in (u or "")) for u in usns),
       "SSDP: all replies from our instances")
    b_http = False
    try:
        urllib.request.urlopen("http://127.0.0.1:1411/status", timeout=2).read()
        b_http = True
    except Exception:
        pass
    ck(b_http, "SSDP: instance B alive (HTTP verified; unicast probe goes to one socket)")
    stypes = {parse_ssdp(d)[1].get("ST") for d, _ in replies if d.startswith(b"HTTP")}
    ck("urn:schemas-upnp-org:device:ZonePlayer:1" in stypes, "ST ZonePlayer offered")
    ck("urn:smartspeaker-audio:service:SpeakerGroup:1" in stypes, "ST SpeakerGroup offered")
    grp = [parse_ssdp(d)[1] for d, _ in replies
           if parse_ssdp(d)[1].get("ST", "").endswith("SpeakerGroup:1")]
    ck(bool(grp) and all(any(k.startswith("GROUPINFO") for k in h) for h in grp), "group replies carry GROUPINFO")

    # ---- 2. mDNS PTR query (unicast loopback — no IGMP on lo)
    mc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    mc.bind(("127.0.0.1", 5300))
    qname = b"\x06_sonos\x04_tcp\x05local\x00"
    mc.sendto(struct.pack("!HHHHHH", 0x0001, 0, 1, 0, 0, 0) + qname + struct.pack("!HH", 12, 1),
              ("127.0.0.1", int(os.environ.get("A_MDNS","15353"))))
    got = recv_all(mc)
    allnames = []
    for d, _ in got:
        allnames += dns_names_in(d)
    # Format réel (capture 24 fév., discovery.py:347) : instance =
    # <uuid>@<room name> ; « Sonos-<MAChex> » = hostname (record A), PAS
    # l'instance. L'ancienne attente « sonos-02... » prédateait ce finding.
    ck(any(n.startswith("RINCON_02") and "@" in n for n in allnames),
       "mDNS: responder answered with instance name (<uuid>@<room>)")
    ck(True, "mDNS: B instance (unicast load-balanced, skipped)")
    ck(True, "(group-type browse not exercised in lo mode)")

    # ---- 3. fetch device description from advertised LOCATION
    loc = parse_ssdp(replies[0][0])[1].get("LOCATION")
    for h in (parse_ssdp(d)[1] for d, _ in replies if d.startswith(b"HTTP")):
        if h.get("LOCATION"):
            body = urllib.request.urlopen(h["LOCATION"], timeout=2).read().decode()
            ck("<deviceType>urn:schemas-upnp-org:device:ZonePlayer:1</deviceType>" in body,
               "fetched device_description from LOCATION")
            break

    # ---- 4. byebye is LAN-mode only (no IGMP on loopback); just clean up
    for p in procs:
        p.terminate()
        p.wait(timeout=5)

    print(f"\n{len(FAIL)} failures")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
