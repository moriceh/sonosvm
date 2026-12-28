"""Two-instance grouping via coordinator-initiated AddMember (loopback).

Run: python3 tests/test_group_two_instances.py
"""
import json, os, re, socket, struct, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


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
    import tempfile
    tmp = tempfile.gettempdir()
    ida, idb = os.path.join(tmp, "gta.json"), os.path.join(tmp, "gtb.json")
    json.dump({"mac": "02:AA:00:00:00:0A", "uuid": "RINCON_02AA0000000A01400",
               "serial": "GA", "zone_name": "Salon VM", "port": 1420}, open(ida, "w"))
    json.dump({"mac": "02:BB:00:00:00:0B", "uuid": "RINCON_02BB0000000B01400",
               "serial": "GB", "zone_name": "Cuisine VM", "port": 1421}, open(idb, "w"))
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "src"))
    # A's SSDP port must be inside B's locate() probe set (self.port, 1901, 1902)
    pa = subprocess.Popen([sys.executable, "-m", "sonosvm", "serve", "--identity", ida,
                           "--ip", "127.0.0.1", "--port", "1420", "--ssdp-port", "1902", "--mdns-port", "15354", "--discovery", "lo"],
                          env=env, stdout=open(os.path.join(tmp, "gta.log"), "w"), stderr=-2)
    pb = subprocess.Popen([sys.executable, "-m", "sonosvm", "serve", "--identity", idb,
                           "--ip", "127.0.0.1", "--port", "1421", "--ssdp-port", "1901",
                           "--mdns-port", "15355", "--discovery", "lo"],
                          env=env, stdout=open(os.path.join(tmp, "gtb.log"), "w"), stderr=-2)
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
    ck(wait_up(1420) and wait_up(1421), "A and B came up")
    try:
        UA = "urn:schemas-upnp-org:service:GroupManagement:1"
        out = ctl(1420, "/GroupManagement/Control", "AddMember", UA,
                  "<MemberID>RINCON_02BB0000000B01400</MemberID><BootSeq>1</BootSeq>")
        ck(out.startswith("<?xml") and "AddMemberResponse" in out and "FAULT" not in out,
           f"A AddMember(B) accepted ({out[:120]})")
        ck("GroupUUIDJoined" in out, "AddMember response carries GroupUUIDJoined")
        # A's zone group state now includes B
        st = ctl(1420, "/ZoneGroupTopology/Control", "GetZoneGroupState",
                 "urn:schemas-upnp-org:service:ZoneGroupTopology:1", "")
        ck("02BB0000000B" in st and st.count("ZoneGroupMember") == 2,
           "A reports 2-player group, B as member")
        # B's own state mirrors coordinator=A (as real speakers do)
        stb = ctl(1421, "/ZoneGroupTopology/Control", "GetZoneGroupState",
                  "urn:schemas-upnp-org:service:ZoneGroupTopology:1", "")
        ck('Coordinator="RINCON_02AA0000000A01400"' in stb, "B knows A is coordinator")
        # swgen2 /status is the diagnostics HTML menu (no group info) — the group
        # mirror on a member is GetZoneGroupAttributes (ZoneGroupTopology service,
        # oracle-captured attribute-string format).
        zg = ctl(1421, "/ZoneGroupTopology/Control", "GetZoneGroupAttributes",
                 "urn:schemas-upnp-org:service:ZoneGroupTopology:1", "")
        ck("RINCON_02AA0000000A01400" in zg, "B ZGA lists A as group member")
        # --- group playback sync (virtual wire, follow.py): A enqueues+plays,
        # B (joined with the x-rincon-queue invite) must mirror state+position.
        UA2 = "urn:schemas-upnp-org:service:AVTransport:1"
        TRACK = "http://127.0.0.1:9/sync-test.mp3"
        ctl(1420, "/Queue/Control", "AddURI", "urn:sonos-com:service:Queue:1",
            f"<QueueID>1</QueueID><EnqueuedURI>{TRACK}</EnqueuedURI>"
            "<EnqueuedURIMetaData></EnqueuedURIMetaData>")
        ctl(1420, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", UA2,
            f"<InstanceID>0</InstanceID><CurrentURI>{TRACK}</CurrentURI>"
            "<CurrentURIMetaData></CurrentURIMetaData>")
        ctl(1420, "/MediaRenderer/AVTransport/Control", "Play", UA2,
            "<InstanceID>0</InstanceID><Speed>1</Speed>")
        time.sleep(8)   # follower: locate + queue fetch + >= 2 sync ticks (2s period, load slack)

        def reltime(port):
            r = ctl(port, "/MediaRenderer/AVTransport/Control", "GetPositionInfo",
                    UA2, "<InstanceID>0</InstanceID>")
            m = re.search(r"<RelTime>(\d+):(\d+):(\d+)</RelTime>", r)
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else -1

        pa_, pb_ = reltime(1420), reltime(1421)
        ck(pb_ >= 0 and abs(pa_ - pb_) <= 6,
           f"B position synced with A (A={pa_}s B={pb_}s)")
        st2 = ctl(1421, "/MediaRenderer/AVTransport/Control", "GetTransportInfo",
                  UA2, "<InstanceID>0</InstanceID>")
        ck("PLAYING" in st2, "B mirrors coordinator PLAYING")
        tb = ctl(1421, "/MediaRenderer/AVTransport/Control", "GetPositionInfo",
                 UA2, "<InstanceID>0</InstanceID>")
        ck("sync-test.mp3" in tb, "B resolved coordinator queue track (TrackURI)")
        # --- track advance: coordinator switches track, B must follow <= 1 tick
        TRACK2 = "http://127.0.0.1:9/sync-test2.mp3"
        ctl(1420, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", UA2,
            f"<InstanceID>0</InstanceID><CurrentURI>{TRACK2}</CurrentURI>"
            "<CurrentURIMetaData></CurrentURIMetaData>")
        ctl(1420, "/MediaRenderer/AVTransport/Control", "Play", UA2,
            "<InstanceID>0</InstanceID><Speed>1</Speed>")
        time.sleep(4)   # >= 1 sync tick (2s period + load slack)
        tb2 = ctl(1421, "/MediaRenderer/AVTransport/Control", "GetPositionInfo",
                  UA2, "<InstanceID>0</InstanceID>")
        ck("sync-test2.mp3" in tb2, "B followed coordinator track advance")
        pb2 = reltime(1421)
        pa2 = reltime(1420)
        ck(pb2 >= 0 and abs(pa2 - pb2) <= 6,
           f"B re-synced after track switch (A={pa2}s B={pb2}s)")
        # disband: B BecomeCoordinatorOfStandaloneGroup
        UB = "urn:schemas-upnp-org:service:AVTransport:1"
        out2 = ctl(1421, "/MediaRenderer/AVTransport/Control",
                   "BecomeCoordinatorOfStandaloneGroup", UB, "<InstanceID>0</InstanceID>")
        ck("DelegatedGroupCoordinatorID" in out2, "B left, delegated to A")
        # --- coordinator death: member must self-promote (virtual stand-in
        # for hwptp group renegotiation — see follow.py FAIL_LIMIT)
        # unload A's source first: the BGCAS invite then carries the queue
        # container (x-rincon-queue), so B spawns a follower to promote from
        ctl(1420, "/MediaRenderer/AVTransport/Control", "SetAVTransportURI", UA2,
            "<InstanceID>0</InstanceID><CurrentURI></CurrentURI>"
            "<CurrentURIMetaData></CurrentURIMetaData>")
        out3 = ctl(1420, "/GroupManagement/Control", "AddMember", UA,
                   "<MemberID>RINCON_02BB0000000B01400</MemberID><BootSeq>1</BootSeq>")
        ck("AddMemberResponse" in out3 and "FAULT" not in out3,
           "re-group after disband (no duplicate member)")
        zgA = ctl(1420, "/ZoneGroupTopology/Control", "GetZoneGroupState",
                  "urn:schemas-upnp-org:service:ZoneGroupTopology:1", "")
        mems = re.findall(r'UUID="([^"]+)"', zgA)   # ZoneGroupMember entries
        ck(len(mems) == len(set(mems)) == 2, "A member list clean (dedup)")
        time.sleep(3)   # B's follower: locate + first ticks against live A
        pa.terminate()
        pa.wait(timeout=5)
        deadline = time.time() + 30
        promoted = False
        while time.time() < deadline:
            zgB = ctl(1421, "/ZoneGroupTopology/Control", "GetZoneGroupState",
                      "urn:schemas-upnp-org:service:ZoneGroupTopology:1", "")
            if "RINCON_02AA0000000A01400" not in zgB:
                promoted = True
                break
            time.sleep(1)
        ck(promoted, "B self-promoted after coordinator death (A gone from ZGS)")
    finally:
        for p in (pa, pb):
            p.terminate()
            p.wait(timeout=5)
    print(f"\n{len(FAIL)} failures")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
