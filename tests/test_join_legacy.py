"""Legacy local join via SetAVTransportURI(x-rincon:<coord>) (loopback).

Music Assistant (.2) a envoyé cette URI de join à la VM le 22/12 23:45→23:48
pendant une tentative de groupement via MA — la VM stockait l'URI sans agir
(join silencieusement ignoré). Ce test vérifie le chemin _join_remote :
état membre, gid du coord, follow de queue, mirroring d'état, cleanup BCOSG.

Run: python3 tests/test_join_legacy.py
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


def ctl(port, svc_path, action, U, inner):
    body = (f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<s:Body><u:{action} xmlns:u="{U}">{inner}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(f'http://127.0.0.1:{port}{svc_path}',
                                 data=body.encode(),
                                 headers={'SOAPACTION': f'"urn:x#{action}"',
                                          'CONTENT-TYPE': 'text/xml'})
    try:
        return urllib.request.urlopen(req, timeout=3).read().decode()
    except urllib.error.HTTPError as e:
        return "FAULT " + str(e.code) + " " + e.read().decode()[:200]


def main():
    A_UUID = "RINCON_02AA0000000A01400"   # coord (standalone au départ)
    B_UUID = "RINCON_02BB0000000B01400"   # rejoindra A via x-rincon:
    import tempfile
    tmp = tempfile.gettempdir()
    ida, idb = os.path.join(tmp, "jta.json"), os.path.join(tmp, "jtb.json")
    json.dump({"mac": "02:AA:00:00:00:0A", "uuid": A_UUID,
               "serial": "JA", "zone_name": "Coord VM", "port": 1430}, open(ida, "w"))
    json.dump({"mac": "02:BB:00:00:00:0B", "uuid": B_UUID,
               "serial": "JB", "zone_name": "Member VM", "port": 1431}, open(idb, "w"))
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "src"))
    # Ports SSDP dans le probe set de locate() en mode lo : (self.port, 1901, 1902)
    pa = subprocess.Popen([sys.executable, "-m", "sonosvm", "serve", "--identity", ida,
                           "--ip", "127.0.0.1", "--port", "1430", "--ssdp-port", "1902",
                           "--mdns-port", "15356", "--discovery", "lo"],
                          env=env, stdout=open(os.path.join(tmp, "jta.log"), "w"), stderr=-2)
    pb = subprocess.Popen([sys.executable, "-m", "sonosvm", "serve", "--identity", idb,
                           "--ip", "127.0.0.1", "--port", "1431", "--ssdp-port", "1901",
                           "--mdns-port", "15357", "--discovery", "lo"],
                          env=env, stdout=open(os.path.join(tmp, "jtb.log"), "w"), stderr=-2)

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

    ck(wait_up(1430) and wait_up(1431), "A (coord) and B (future member) came up")
    try:
        # gid de A (coordinator standalone)
        za = ctl(1430, "/ZoneGroupTopology/Control", "GetZoneGroupState", ZGT, "")
        ga = re.search(r'\bID="([^"]+)"', za)
        ck(ga is not None, f"A exposes a gid ({ga.group(1) if ga else '?'})")

        # B rejoint A via le join legacy : SetAVTransportURI(x-rincon:A)
        out = ctl(1431, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", AVT,
                  "<InstanceID>0</InstanceID>"
                  f"<CurrentURI>x-rincon:{A_UUID}</CurrentURI>"
                  "<CurrentURIMetaData></CurrentURIMetaData>")
        ck(out.startswith("<?xml") and "SetAVTransportURIResponse" in out
           and "FAULT" not in out,
           f"B SetAVTransportURI(x-rincon:A) accepted ({out[:100]})")

        # B est membre du groupe de A : ZGS 2 membres, coord=A, même gid
        zb = ctl(1431, "/ZoneGroupTopology/Control", "GetZoneGroupState", ZGT, "")
        ck("02AA0000000A" in zb and "02BB0000000B" in zb,
           "B's ZGS lists A and B")
        ck(zb.count("ZoneGroupMember") == 2, "B's ZGS has exactly 2 members")
        ck(f'Coordinator="{A_UUID}"' in zb, "B's ZGS: A is Coordinator")
        if ga:
            gb = re.search(r'\bID="([^"]+)"', zb)
            ck(gb is not None and gb.group(1) == ga.group(1),
               f"B adopted A's gid ({gb.group(1) if gb else '?'})")

        # URI de B = x-rincon:A NU (fix 4, 23/12) : forme esclave réelle
        # (soco snapshot.py:37 ; détection précoce HA speaker.py:598-617
        # exige startswith("x-rincon:") ET av==track). La forme conteneur
        # queue x-rincon-queue:<coord>#0 est l'ObjectID Browse de la queue.
        mi = ctl(1431, "/MediaRenderer/AVTransport/Control", "GetMediaInfo", AVT,
                 "<InstanceID>0</InstanceID>")
        cu = re.search(r"<CurrentURI>([^<]*)</CurrentURI>", mi)
        ck(cu is not None and cu.group(1) == f"x-rincon:{A_UUID}",
           f"B's CurrentURI = x-rincon:{A_UUID} (bare — fix 4)")

        # A joue → B mirror via le follower (poll SYNC_PERIOD=2s)
        ctl(1430, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", AVT,
            "<InstanceID>0</InstanceID>"
            "<CurrentURI>http://127.0.0.1:9/test.mp3</CurrentURI>"
            "<CurrentURIMetaData></CurrentURIMetaData>")
        ctl(1430, "/MediaRenderer/AVTransport/Control", "Play", AVT,
            "<InstanceID>0</InstanceID><Speed>1</Speed>")
        ti_a = ctl(1430, "/MediaRenderer/AVTransport/Control", "GetTransportInfo",
                   AVT, "<InstanceID>0</InstanceID>")
        ck("PLAYING" in ti_a, "A is PLAYING")
        ok = False
        for _ in range(24):
            time.sleep(0.5)
            ti_b = ctl(1431, "/MediaRenderer/AVTransport/Control",
                       "GetTransportInfo", AVT, "<InstanceID>0</InstanceID>")
            if "PLAYING" in ti_b:
                ok = True
                break
        ck(ok, "B mirrored A: PLAYING via follower")

        # Cleanup : B redevient standalone (BCOSG stoppe le follower)
        ctl(1431, "/MediaRenderer/AVTransport/Control",
            "BecomeCoordinatorOfStandaloneGroup", AVT, "<InstanceID>0</InstanceID>")
        zb2 = ctl(1431, "/ZoneGroupTopology/Control", "GetZoneGroupState", ZGT, "")
        ck(zb2.count("ZoneGroupMember") == 1 and "02BB0000000B" in zb2,
           "B is standalone again after BCOSG")
        # URI de former member effacée (règle précise _become_standalone)
        mi_b = ctl(1431, "/MediaRenderer/AVTransport/Control",
                   "GetMediaInfo", AVT, "<InstanceID>0</InstanceID>")
        cu = re.search(r"<CurrentURI>([^<]*)</CurrentURI>", mi_b)
        ck(cu is not None and not cu.group(1).startswith("x-rincon:"),
           "B CurrentURI after BCOSG: forme membre effacée (périmée)")
    finally:
        pa.terminate()
        pb.terminate()
        try:
            pa.wait(timeout=5)
            pb.wait(timeout=5)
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