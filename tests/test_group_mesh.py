"""Maillage GENA + convergence topologique — 3 VMs en loopback (fix 1, 23/12).

Topologie (probe lo : chaque device envoie des M-SEARCH unicastés vers
``(son port ssdp, 1901, 1902)`` — la 3e VM (ssdp 1903) n'est donc trouvée
par personne, mais trouve A et B elle-même, ce qui lui suffit) :

    A (coord,        http 1430, ssdp 1902, mdns 15356) — « Mesh A »
    B (membre,       http 1431, ssdp 1901, mdns 15357) — rejoint A via AddMember
    C (joiner x-rincon, http 1432, ssdp 1903, mdns 15358) — « Mesh C »

Scénarios :
 1. A AddMember(B)            → A et B rapportent le groupe [A,B] coord A.
 2. C SetAVTransportURI(x-rincon:A) → C adopte le roster COMPLET de A
    (GetZoneGroupState one-shot, fix 1) + soi-même = [A,B,C], URI nue
    ``x-rincon:A`` (fix 4). A (coord VM) n'apprend JAMAIS C — gap
    GROUPING_LOCAL_RE #10 — donc l'adhésion de C n'est jamais « confirmée »
    par le ZGT de A : elle survit à l'ingestion (règle _coord_confirmed).
 3. A RemoveMember(GHOST / soi-même) → 716 (gardes SCPD).
 4. A RemoveMember(B)         → 200 ; A rapporte [A]；B redevient standalone
    (push BCOSG best-effort + maillage GENA)；le roster de C suit la vue du
    coord ([A]+C — joiner fantôme : il garde sa croyance, pas standalone).

Run: python3 tests/test_group_mesh.py
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)

AVT = "urn:schemas-upnp-org:service:AVTransport:1"
ZGT = "urn:schemas-upnp-org:service:ZoneGroupTopology:1"
GM = "urn:schemas-upnp-org:service:GroupManagement:1"


def ctl(port, svc_path, action, U, inner):
    body = (f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<s:Body><u:{action} xmlns:u="{U}">{inner}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(f'http://127.0.0.1:{port}{svc_path}',
                                 data=body.encode(),
                                 headers={'SOAPACTION': f'"urn:x#{action}"',
                                          'CONTENT-TYPE': 'text/xml'})
    try:
        return urllib.request.urlopen(req, timeout=5).read().decode()
    except urllib.error.HTTPError as e:
        return "FAULT " + str(e.code) + " " + e.read().decode()[:300]


def gm(port, action, member, bootseq=False):
    inner = f"<MemberID>{member}</MemberID>"
    if bootseq:
        inner += "<BootSeq>0</BootSeq>"
    return ctl(port, "/MediaRenderer/GroupManagement/Control", action, GM, inner)


def zgs(port):
    return ctl(port, "/ZoneGroupTopology/Control", "GetZoneGroupState", ZGT, "")


def nmembers(z):
    return z.count("ZoneGroupMember")


def poll(fn, cond, timeout=8.0, step=0.4):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if cond(v):
            return v
        time.sleep(step)
    return fn()


def main():
    A_UUID = "RINCON_02AA0000000A01400"
    B_UUID = "RINCON_02BB0000000B01400"
    C_UUID = "RINCON_02CC0000000C01400"
    GHOST = "RINCON_02DD0000000D01400"
    specs = [("a", A_UUID, "02:AA:00:00:00:0A", "MA", "Mesh A", 1430, 1902, 15356),
             ("b", B_UUID, "02:BB:00:00:00:0B", "MB", "Mesh B", 1431, 1901, 15357),
             ("c", C_UUID, "02:CC:00:00:00:0C", "MC", "Mesh C", 1432, 1903, 15358)]
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "src"))
    procs = []
    import tempfile
    tmp = tempfile.gettempdir()
    for tag, uuid_, mac, serial, name, port, ssdp, mdns in specs:
        ipath = os.path.join(tmp, f"mesh_j{tag}.json")
        json.dump({"mac": mac, "uuid": uuid_, "serial": serial,
                   "zone_name": name, "port": port}, open(ipath, "w"))
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "sonosvm", "serve", "--identity", ipath,
             "--ip", "127.0.0.1", "--port", str(port), "--ssdp-port", str(ssdp),
             "--mdns-port", str(mdns), "--discovery", "lo"],
            env=env, stdout=open(os.path.join(tmp, f"mesh_j{tag}.log"), "w"), stderr=-2))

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

    try:
        ck(all(wait_up(s[5]) for s in specs), "A, B et C sont up")

        # --- 1. AddMember : A invite B dans SON groupe -----------------------
        za0 = zgs(1430)
        ga = re.search(r'\bID="([^"]+)"', za0)
        out = gm(1430, "AddMember", B_UUID, bootseq=True)
        ck("FAULT" not in out and "AddMemberResponse" in out,
           f"A AddMember(B) accepté ({out[:80]})")
        za = zgs(1430)
        ck(nmembers(za) == 2 and f'Coordinator="{A_UUID}"' in za,
           "ZGS de A : [A,B], coord A")
        zb = zgs(1431)
        ck(nmembers(zb) == 2 and B_UUID in zb and f'Coordinator="{A_UUID}"' in zb,
           "ZGS de B : [A,B], coord A (via BGCAS + maillage)")

        # --- 2. Join x-rincon legacy : C rejoint le groupe de A --------------
        out = ctl(1432, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", AVT,
                  "<InstanceID>0</InstanceID>"
                  f"<CurrentURI>x-rincon:{A_UUID}</CurrentURI>"
                  "<CurrentURIMetaData></CurrentURIMetaData>")
        ck("FAULT" not in out and "SetAVTransportURIResponse" in out,
           f"C SetAVTransportURI(x-rincon:A) accepté ({out[:80]})")
        mi = ctl(1432, "/MediaRenderer/AVTransport/Control", "GetMediaInfo", AVT,
                 "<InstanceID>0</InstanceID>")
        cu = re.search(r"<CurrentURI>([^<]*)</CurrentURI>", mi)
        ck(cu is not None and cu.group(1) == f"x-rincon:{A_UUID}",
           "C CurrentURI = x-rincon:A NU (fix 4)")
        zc = zgs(1432)
        ck(nmembers(zc) == 3 and B_UUID in zc and f'Coordinator="{A_UUID}"' in zc,
           "C a adopté le roster COMPLET [A,B,C], coord A (fix 1 one-shot)")
        if ga:
            gc = re.search(r'\bID="([^"]+)"', zc)
            ck(gc is not None and gc.group(1) == ga.group(1),
               f"C a adopté le gid de A ({gc.group(1) if gc else '?'})")
        # C survit à l'ingestion GENA du ZGT de A : A (coord VM) ne connaît
        # pas C (gap #10) → adhésion jamais confirmée → pas de dépromotion.
        time.sleep(1.5)     # laisse arriver notify_initial + NOTIFY du coord
        zc2 = zgs(1432)
        ck(nmembers(zc2) == 3 and f'Coordinator="{A_UUID}"' in zc2,
           "C survit à l'ingestion ZGT (joiner jamais confirmé, gap #10)")

        # --- 3. Gardes RemoveMember -------------------------------------------
        out = gm(1430, "RemoveMember", GHOST)
        ck("716" in out, f"RemoveMember(GHOST inconnu) refusé 716 ({out[:80]})")
        out = gm(1430, "RemoveMember", A_UUID)
        ck("716" in out, "RemoveMember(soi-même/coord) refusé 716")

        # --- 4. RemoveMember(B) : cascade de convergence ----------------------
        out = gm(1430, "RemoveMember", B_UUID)
        ck("FAULT" not in out and "RemoveMemberResponse" in out,
           f"A RemoveMember(B) accepté ({out[:80]})")
        za = zgs(1430)
        ck(nmembers(za) == 1 and A_UUID in za, "ZGS de A : standalone [A]")
        zb = poll(lambda: zgs(1431), lambda z: nmembers(z) == 1)
        ck(nmembers(zb) == 1 and B_UUID in zb,
           "B standalone après RemoveMember (BCOSG push + GENA)")
        zc = poll(lambda: zgs(1432),
                  lambda z: nmembers(z) == 2 and f'Coordinator="{A_UUID}"' in z)
        ck(nmembers(zc) == 2 and B_UUID not in zc and f'Coordinator="{A_UUID}"' in zc,
           "roster de C suit le coord ([A,C], B parti) — croyance joiner "
           "conservée (gap #10), PAS standalone")
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:
                pass

    print()
    if FAIL:
        print(f"{len(FAIL)} FAILURE(S):")
        for m in FAIL:
            print(" - " + m)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()