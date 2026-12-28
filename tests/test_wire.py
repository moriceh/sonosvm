"""Offline wire-format tests (no multicast sent — protects the real LAN).

Run: python3 tests/test_wire.py
"""
import sys, struct, re
from pathlib import Path
sys.path.insert(0, "src")
from sonosvm.identity import Identity
from sonosvm.device import Device
from sonosvm.discovery import SSDP, MDNS
import sonosvm.templates as T
import xml.etree.ElementTree as ET

FAIL = []
def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)

HTD = "fixtures/htdocs8611"


class StubTP:
    def __init__(self):
        self.sent = []
    def sendto(self, b, addr):
        self.sent.append((b, addr))
    def close(self):
        pass


def parse_headers(pkt: bytes) -> dict:
    lines = pkt.decode().split("\r\n")
    assert lines[-2] == "", pkt
    h = {}
    for ln in lines[1:-2]:
        k, _, v = ln.partition(":")
        h[k.strip()] = v.strip()
    return h


def test_ssdp_alive():
    dev = Device(Identity(), HTD)
    s = SSDP(dev, "169.254.2.2"); s.tp = StubTP()
    pk = s.alive_packets()
    # MED-5 GT (capture 22/12 2026) : table réelle = 23 ST (7 device-level +
    # 8 services racine dont QPlay + 2 MS + 6 MR) + SpeakerGroup coordinateur.
    ck(len(pk) == 24, f"24 alive packets = 23 ST GT + SpeakerGroup (got {len(pk)})")
    grp = [p for p in pk if b"SpeakerGroup" in p][0]
    h = parse_headers(grp)
    ck(h["NT"] == "urn:smartspeaker-audio:service:SpeakerGroup:1", "group NT")
    ck(h["LOCATION"].endswith("/xml/group_description.xml"), "group LOCATION")
    ck(h["NTS"] == "ssdp:alive", "group NTS")
    ck(h["USN"] == f"uuid:{dev.idn.uuid}::urn:smartspeaker-audio:service:SpeakerGroup:1",
       "group USN")
    ck(h["CACHE-CONTROL"] == "max-age = 3600", "group max-age 3600 (observed)")
    for k in ("GROUPINFO", "WEBSOCK", "HOUSEHOLD", "LOCATION", "APIVER", "MINAPIVER"):
        ck(f"{k}.SMARTSPEAKER.AUDIO" in h, f"group header {k}.SMARTSPEAKER.AUDIO")
    gi = h["GROUPINFO.SMARTSPEAKER.AUDIO"]
    ck(re.fullmatch(r'gc=[01]; gid=RINCON_\w+:\d+; gname="[^"]+"', gi) is not None,
       f"GROUPINFO format ({gi!r})")
    devp = [p for p in pk if p.decode().splitlines()[0] == "NOTIFY * HTTP/1.1"
            and parse_headers(p)["NT"] == f"uuid:{dev.idn.uuid}"][0]
    hd = parse_headers(devp)
    for k in ("X-RINCON-HOUSEHOLD", "X-RINCON-BOOTSEQ", "BOOTID.UPNP.ORG",
              "X-RINCON-VARIANT", "SECURELOCATION.UPNP.ORG", "X-SONOS-HHSECURELOCATION",
              "HOUSEHOLD.SMARTSPEAKER.AUDIO"):
        ck(k in hd, f"device NOTIFY has {k}")
    ck(hd["SERVER"].startswith("Linux UPnP/1.0 Sonos/"), f"SERVER tag {hd['SERVER']}")
    # --- MED-5 : USN par parent device + table complète ---
    u, U = dev.idn.uuid, "urn:schemas-upnp-org"
    nh: dict[str, list[dict]] = {}
    for p in pk:
        nh.setdefault(parse_headers(p)["NT"], []).append(parse_headers(p))
    ck(nh[f"uuid:{u}_MS"][0]["USN"] == f"uuid:{u}_MS", "_MS bare USN")
    ck(nh[f"{U}:device:MediaServer:1"][0]["USN"] == f"uuid:{u}_MS::{U}:device:MediaServer:1",
       "MediaServer USN sous _MS")
    ck(nh[f"{U}:device:MediaRenderer:1"][0]["USN"] == f"uuid:{u}_MR::{U}:device:MediaRenderer:1",
       "MediaRenderer USN sous _MR")
    ck(nh[f"uuid:{u}_MR"][0]["USN"] == f"uuid:{u}_MR", "_MR bare USN")
    ck(nh["urn:schemas-tencent-com:service:QPlay:1"][0]["USN"]
       == f"uuid:{u}::urn:schemas-tencent-com:service:QPlay:1", "QPlay USN racine")
    cm = nh[f"{U}:service:ConnectionManager:1"]
    ck(len(cm) == 2 and {x["USN"] for x in cm} ==
       {f"uuid:{u}_MS::{U}:service:ConnectionManager:1",
        f"uuid:{u}_MR::{U}:service:ConnectionManager:1"},
       "ConnectionManager x2 (MS+MR, USN distincts)")
    # tous les services racine announces (8) + MR tail (Queue/GroupRenderingControl/
    # VirtualLineIn) + AVTransport/RenderingControl présents
    for st in (f"{U}:service:AlarmClock:1", f"{U}:service:MusicServices:1",
               f"{U}:service:AudioIn:1", f"{U}:service:DeviceProperties:1",
               f"{U}:service:SystemProperties:1", f"{U}:service:ZoneGroupTopology:1",
               f"{U}:service:GroupManagement:1", f"{U}:service:ContentDirectory:1",
               f"{U}:service:RenderingControl:1", f"{U}:service:AVTransport:1",
               "urn:schemas-sonos-com:service:Queue:1",
               f"{U}:service:GroupRenderingControl:1",
               f"{U}:service:VirtualLineIn:1"):
        ck(len(nh.get(st, [])) == 1, f"ST {st.split(':')[-2]} announced once")
    # LOW §1.3 corrigé : en-têtes Sonos COMPLETS sur upnp:rootdevice (GT réels)
    rd = nh["upnp:rootdevice"][0]
    ck(all(k in rd for k in ("X-RINCON-HOUSEHOLD", "HOUSEHOLD.SMARTSPEAKER.AUDIO",
                             "SECURELOCATION.UPNP.ORG", "X-SONOS-HHSECURELOCATION")),
       "rootdevice porte les en-têtes Sonos complets (LOW §1.3)")
    # INFOHASH : identity infohash="" -> absent partout (gate device.py inchangée)
    ck(not any("X-SONOS-INFOHASH" in x for xs in nh.values() for x in xs),
       "pas de X-SONOS-INFOHASH (infohash identité vide)")
    # tous les ST device-level portent les en-têtes Sonos (GT : « every ST »)
    ck(all(all(k in x for k in ("X-RINCON-HOUSEHOLD", "X-RINCON-BOOTSEQ",
                                "BOOTID.UPNP.ORG", "X-RINCON-VARIANT"))
           for nt, xs in nh.items() if "SpeakerGroup" not in nt for x in xs),
       "en-têtes Sonos sur chaque ST (hors SpeakerGroup)")


def test_msearch():
    dev = Device(Identity(), HTD)
    s = SSDP(dev, "169.254.2.2"); s.tp = StubTP()
    s._search_reply(b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
                    b"MAN: \"ssdp:discover\"\r\nMX: 1\r\n"
                    b"ST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n",
                    ("169.254.2.1", 51234))
    ck(len(s.tp.sent) == 1, "one reply")
    txt = s.tp.sent[0][0].decode()
    ck(txt.startswith("HTTP/1.1 200"), "200 reply")
    ck("ST: urn:schemas-upnp-org:device:ZonePlayer:1" in txt, "echo ST")
    ck(f"USN: uuid:{dev.idn.uuid}::urn:schemas-upnp-org:device:ZonePlayer:1" in txt, "USN")
    ck("BOOTID.UPNP.ORG" in txt and "X-RINCON-HOUSEHOLD" in txt, "sonos headers")
    ck("EXT:" in txt, "EXT header (GT reals)")
    ck("CONFIGID" not in txt, "pas de CONFIGID (GT reals)")
    ck("CACHE-CONTROL: max-age = 1800" in txt, "max-age avec espaces (GT)")
    # all — MED-5 GT : 23 ST + SpeakerGroup (coordinateur par défaut)
    s.tp.sent.clear()
    s._search_reply(b"M-SEARCH * HTTP/1.1\r\nST: ssdp:all\r\n\r\n", ("x", 1))
    ck(len(s.tp.sent) == 24, f"ssdp:all -> 24 replies (got {len(s.tp.sent)})")
    # ConnectionManager:1 -> DEUX réponses (MS + MR, USN distincts) — GT capture
    s.tp.sent.clear()
    s._search_reply(b"M-SEARCH * HTTP/1.1\r\n"
                    b"ST: urn:schemas-upnp-org:service:ConnectionManager:1\r\n\r\n",
                    ("x", 1))
    u, U = dev.idn.uuid, "urn:schemas-upnp-org"
    ck(len(s.tp.sent) == 2, f"ConnectionManager -> 2 replies (got {len(s.tp.sent)})")
    ck({parse_headers(b)["USN"] for b, _ in s.tp.sent} ==
       {f"uuid:{u}_MS::{U}:service:ConnectionManager:1",
        f"uuid:{u}_MR::{U}:service:ConnectionManager:1"}, "CM reply USNs MS+MR")
    # ST uuid:_MS -> une réponse USN nu
    s.tp.sent.clear()
    s._search_reply(b"M-SEARCH * HTTP/1.1\r\nST: uuid:" + u.encode() + b"_MS\r\n\r\n",
                    ("x", 1))
    ck(len(s.tp.sent) == 1 and parse_headers(s.tp.sent[0][0])["USN"] == f"uuid:{u}_MS",
       "uuid:_MS -> 1 reply USN nu")
    # ST inconnu -> aucune réponse
    s.tp.sent.clear()
    s._search_reply(b"M-SEARCH * HTTP/1.1\r\nST: urn:bogus:service:X:1\r\n\r\n",
                    ("x", 1))
    ck(len(s.tp.sent) == 0, "ST inconnu -> 0 reply")


def test_mdns():
    dev = Device(Identity(), HTD)
    m = MDNS(dev, "169.254.2.2"); m.tp = StubTP()
    qname = b"\x13_smartspeaker-audio\x04_tcp\x05local\x00"
    q = struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + qname + struct.pack("!HH", 12, 1)
    m._respond(q, ("169.254.2.1", 5353))
    ck(len(m.tp.sent) == 1, "mdns PTR answered")
    resp = m.tp.sent[0][0]
    flags, qd, an, ns, ar = struct.unpack("!HHHHH", resp[2:12])
    ck(flags == 0x8400, "response flags AA+QR")
    ck(an > 0, "answers present")
    # Format RÉEL (capture fil donateur 24 fév.) : instance = <uuid>@<room name>
    inst = f"{dev.idn.uuid}@{dev.idn.zone_name}"
    ck(inst.encode() in resp, "instance name in answer")
    # Régression 22 déc. : la rdata PTR doit être le FQDN instance FINISSANT
    # par .local (capture donateur « ..._tcp.local. ») — le .local manquait,
    # chaîne PTR→SRV cassée pour les clients stricts.
    ck(b"_smartspeaker-audio\x04_tcp\x05local\x00" in resp,
       "PTR rdata ends ._smartspeaker-audio._tcp.local")
    # ANY query on _sonos._tcp -> SRV + TXT
    m.tp.sent.clear()
    qname2 = b"\x06_sonos\x04_tcp\x05local\x00"
    q2 = struct.pack("!HHHHHH", 0x1235, 0x0100, 1, 0, 0, 0) + qname2 + struct.pack("!HH", 255, 1)
    m._respond(q2, ("169.254.2.1", 5353))
    resp2 = m.tp.sent[0][0]
    ck(b"mhhid" in resp2 and b"locationid" in resp2, "TXT keys (mhhid/locationid) present")
    ck(struct.pack("!H", 33) in resp2, "SRV record present")
    ck(b"_sonos\x04_tcp\x05local\x00" in resp2, "PTR rdata (ANY) ends ._sonos._tcp.local")
    # Réponse en unicast à l'adresse du client (comportement réel observé :
    # l'ampli .214 répond en unicast même aux requêtes multicast)
    ck(m.tp.sent[0][1] == ("169.254.2.1", 5353), "unicast reply to querier")
    # question section preserved (required for receiver validation)
    ck(resp[12:12+len(qname)] == qname, "question name echoed")
    # Régression 22 déc. : requête A directe du hostname Sonos-<MAChex>.local
    # (capture donateur) — comparaison `low == target` était toujours fausse
    # (low=minuscules, target=MAC MAJUSCULES) → aucune réponse, SRV→A cassé.
    m.tp.sent.clear()
    tgt = f"Sonos-{dev.idn.mac.replace(':', '').upper()}"
    qname3 = bytes([len(tgt)]) + tgt.encode() + b"\x05local\x00"
    q3 = struct.pack("!HHHHHH", 0x1236, 0x0100, 1, 0, 0, 0) + qname3 + struct.pack("!HH", 1, 1)
    m._respond(q3, ("169.254.2.1", 5353))
    ck(len(m.tp.sent) == 1, "hostname A query answered")
    ck(bool(m.tp.sent) and b"\xa9\xfe\x02\x02" in m.tp.sent[0][0], "A rdata = iface IP")


def test_med4_mdns():
    """MED-4 : mDNS _spotify-connect._tcp — GT binaire fw86 (mdns_spotify_service
    .cxx : FUN_100578d0 add @0x100578d0 / FUN_100573f0 del @0x100573f0, instance
    « sonos%02X×6 » = MAC eth0 via SIOCGIFHWADDR 0x8927 (FUN_10254dcc), TXT
    « VERSION=1.0 »@0x10323e60 + « CPath=/spotifyzc »@0x10323e6c, SRV port =
    contexte+0x48 = port SOAP 1400 — même champ que http://…/group_description)
    + corrélation Era fw97 live 22/12 (port 1400, target hostname)."""
    dev = Device(Identity(), HTD)
    m = MDNS(dev, "169.254.2.2"); m.tp = StubTP()
    mac_hex = dev.idn.mac.replace(":", "").upper()
    inst_sp = f"sonos{mac_hex}"
    # PTR _spotify-connect._tcp.local → instance sonos<MAChex> (PAS uuid@zone)
    qn = b"\x10_spotify-connect\x04_tcp\x05local\x00"
    q = struct.pack("!HHHHHH", 0x1240, 0x0100, 1, 0, 0, 0) + qn \
        + struct.pack("!HH", 12, 1)
    m._respond(q, ("169.254.2.1", 5353))
    ck(len(m.tp.sent) == 1, "spotify PTR répondue")
    resp = m.tp.sent[0][0]
    ck(inst_sp.encode() in resp, f"instance = sonos<MAChex maj> ({inst_sp})")
    ck(b"\x10_spotify-connect\x04_tcp\x05local\x00" in resp,
       "PTR rdata se termine par ._spotify-connect._tcp.local")
    ck(m.tp.sent[0][1] == ("169.254.2.1", 5353), "unicast au requêteur")
    # ANY → SRV port 1400 + TXT 2 strings + A hostname
    m.tp.sent.clear()
    q2 = struct.pack("!HHHHHH", 0x1241, 0x0100, 1, 0, 0, 0) + qn \
        + struct.pack("!HH", 255, 1)
    m._respond(q2, ("169.254.2.1", 5353))
    resp2 = m.tp.sent[0][0]
    ck(struct.pack("!HHH", 0, 0, 1400) in resp2,
       "SRV port 1400 (GT binaire contexte+0x48 SOAP + Era live)")
    ck(b"VERSION=1.0" in resp2 and b"CPath=/spotifyzc" in resp2,
       "TXT = VERSION=1.0 + CPath=/spotifyzc (GT binaire fw86, ordre loop)")
    ck(b"Sonos-" + mac_hex.encode() in resp2,
       "target SRV = hostname Sonos-<MAChex>.local (mdnsd, GT Era)")
    # requête SRV sur l'instance (client suit PTR→SRV)
    m.tp.sent.clear()
    qn_inst = bytes([len(inst_sp)]) + inst_sp.encode() \
        + b"\x10_spotify-connect\x04_tcp\x05local\x00"
    q3 = struct.pack("!HHHHHH", 0x1242, 0x0100, 1, 0, 0, 0) + qn_inst \
        + struct.pack("!HH", 33, 1)
    m._respond(q3, ("169.254.2.1", 5353))
    ck(len(m.tp.sent) == 1
       and struct.pack("!HHH", 0, 0, 1400) in m.tp.sent[0][0],
       "SRV instance répondue port 1400")
    # Régression : _sonos._tcp inchangé (instance uuid@zone, port 1443, TXT 15 clés)
    m.tp.sent.clear()
    qn2 = b"\x06_sonos\x04_tcp\x05local\x00"
    q4 = struct.pack("!HHHHHH", 0x1243, 0x0100, 1, 0, 0, 0) + qn2 \
        + struct.pack("!HH", 255, 1)
    m._respond(q4, ("169.254.2.1", 5353))
    resp4 = m.tp.sent[0][0]
    ck(struct.pack("!HHH", 0, 0, 1443) in resp4,
       "_sonos._tcp SRV port 1443 inchangé")
    ck(b"VERSION=1.0" not in resp4, "TXT spotify pas fuité dans _sonos._tcp")
    ck(f"{dev.idn.uuid}@{dev.idn.zone_name}".encode() in resp4,
       "instance _sonos uuid@zone inchangée")


def test_zgs_and_status():
    dev = Device(Identity(), HTD)
    z = dev.zone_group_state()          # default identity swGen=2 -> v2 (Era format)
    root = ET.fromstring(z)
    zg = root.find("./ZoneGroups/ZoneGroup")
    ck(zg.get("Coordinator") == dev.idn.uuid, "Coordinator attr")
    ck(zg.get("ID").startswith(dev.idn.uuid + ":"), "ID format uuid:num")
    m2 = zg.find("ZoneGroupMember")
    ck(m2 is not None and m2.get("UUID") == dev.idn.uuid, "v2 ZoneGroupMember UUID")
    ck(m2.get("SSLPort") == "1443" and m2.get("HHSSLPort") == "1843", "v2 ports attrs")
    ck(root.find("./VanishedDevices") is not None, "v2 VanishedDevices node")
    dev1 = Device(Identity(sw_generation=1), HTD)
    z1 = ET.fromstring(dev1.zone_group_state())
    zp = z1.find("./ZoneGroups/ZoneGroup/ZonePlayer")
    ck(zp.get("uuid") == dev.idn.uuid and zp.get("isCoordinator") == "true",
       "ZonePlayer uuid/isCoordinator")
    for tag in ("ZoneName", "Location", "Icon"):
        ck(zp.find(tag) is not None, f"required child {tag}")
    s = T.status_xml(dev1.idn)
    m = re.search(r"<ZonePlayer ([^>]+)>", s)
    attrs = dict(re.findall(r"(\w+)='([^']*)'", m.group(1)))
    for a in ("group", "location", "model", "serialnumber", "version", "uuid",
              "swgen", "apiversions", "idle"):
        ck(a in attrs, f"/status attr {a}")
    d = T.device_description(HTD, dev.idn)
    ck("#" not in d.split("</root>")[0].replace("#F5F5F5", ""), "device_description fully rendered")
    ck(dev.idn.uuid in d and dev.idn.serial in d, "tokens rendered with identity")
    _era_v2_attr_order()


ERA_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "era100" / "era_ZGS.xml"


def _era_v2_attr_order():
    """If the live Era capture is on disk, assert attribute order equality."""
    import html as _html
    if not ERA_FIXTURE.exists():
        print("  (skip era fixture order test)")
        return
    raw = ERA_FIXTURE.read_text()
    mm = re.search(r"<ZoneGroupState>(.*?)</ZoneGroupState>", raw, re.S)
    era_z = _html.unescape(mm.group(1))
    era_attrs = re.findall(r'(\w+)="', re.search(r"<ZoneGroupMember (.*?)/>", era_z, re.S).group(1))
    dev = Device(Identity(), HTD)
    mine = re.search(r"<ZoneGroupMember (.*?)/>", dev.zone_group_state(), re.S).group(1)
    my_attrs = re.findall(r'(\w+)="', mine)
    ck(era_attrs == my_attrs, "ZGS v2 attribute order matches Era 100 capture")


def test_become_standalone_event():
    import asyncio
    dev = Device(Identity(), HTD)
    got = []
    async def cb(svc, vars_): got.append((svc, vars_))
    dev.subscribe_changes(cb)
    COORD = "RINCON_02000000000201400"
    # --- join group as member (app/coordinator -> us) ---
    out, code = asyncio.run(dev.handle_control(
        "AVTransport", "BecomeGroupCoordinator",
        {"CurrentCoordinator": COORD,
         "CurrentGroupID": COORD + ":857309510",
         "OtherMembers": COORD,
         "CurrentURI": f"x-rincon-queue:{COORD}#0",
         "CurrentURIMetaData": "", "TransportSettings": ""},
        peer=("192.0.2.10", 51000)))
    ck(code == 0, "BecomeGroupCoordinator accepted")
    st = dev.zone_group_state()
    ck(f'Coordinator="{COORD}"' in st, "external coordinator first")
    ck('isCoordinator="false"' in st or 'ZoneGroupMember' in st, "we are member")
    ck(f"192.0.2.10:1400" in st, "coordinator location from peer addr")
    ck(dev.group_id == COORD + ":857309510", "adopted group id")
    gm = [g for g in got if g[0].endswith("GroupManagement")]
    ck(gm and gm[-1][1]["GroupCoordinatorIsLocal"] == "0", "GCIL=0 event (numérique GT réel)")
    ck(gm and gm[-1][1].get("SourceAreaIds") == "", "SourceAreaIds présent (4e prop GT réel)")
    # --- remove us from group: BCOSG on us ---
    got.clear()
    out, code = asyncio.run(dev.handle_control("AVTransport", "BecomeCoordinatorOfStandaloneGroup", {}))
    ck(code == 0, "BCOSG accepted")
    ck(out.get("DelegatedGroupCoordinatorID", "") == COORD, "BCOSG echoes prior coord")
    ck(("urn:upnp-org:serviceId:ZoneGroupTopology" in [g[0] for g in got]),
       "ZGT event on leave-group")
    st = dev.zone_group_state()
    ck(st.index(f'Coordinator="{dev.idn.uuid}"') > 0 and len(dev.members) == 1,
       "back to standalone")


def test_med2_avt_zgt():
    """MED-2 groupe 1 : AVTransport 26 actions + ZGT 3 + CheckForUpdate SOAP.

    GT Era 100 fw97 22/12 21:10 (SOAP :1400, sonde lecture seule).
    """
    import asyncio
    dev = Device(Identity(), HTD)
    hc = lambda svc, a, x=None: asyncio.run(dev.handle_control(svc, a, x or {}))

    # --- Get* GT Era ---
    out, code = hc("AVTransport", "GetTransportSettings")
    ck(code == 0 and out == {"PlayMode": "NORMAL",
                             "RecQualityMode": "NOT_IMPLEMENTED"},
       "GetTransportSettings = GT Era (NORMAL / NOT_IMPLEMENTED)")
    out, code = hc("AVTransport", "GetDeviceCapabilities")
    ck(code == 0 and out["PlayMedia"] == "NONE, NETWORK"
       and out["RecMedia"] == "NOT_IMPLEMENTED",
       "GetDeviceCapabilities = GT Era")
    out, code = hc("AVTransport", "GetCrossfadeMode")
    ck(code == 0 and out == {"CrossfadeMode": "0"}, "GetCrossfadeMode défaut 0 (GT)")
    out, code = hc("AVTransport", "GetCurrentTransportActions")
    ck(code == 0 and out == {"Actions": "Set, Stop, Play"},
       "GetCurrentTransportActions (arrêt) = GT Era « Set, Stop, Play »")
    out, code = hc("AVTransport", "GetRemainingSleepTimerDuration")
    ck(code == 0 and out == {"RemainingSleepTimerDuration": "",
                             "CurrentSleepTimerGeneration": "0"},
       "GetRemainingSleepTimerDuration = GT Era (vide / 0)")
    out, code = hc("AVTransport", "GetRunningAlarmProperties")
    ck(code == 0 and out["AlarmID"] == "" and out["LoggedStartTime"] == ""
       and out["GroupID"] == dev.group_id,
       "GetRunningAlarmProperties champs vides + GroupID courant")

    # --- états mémorisés ---
    hc("AVTransport", "SetCrossfadeMode", {"CrossfadeMode": "1"})
    out, _ = hc("AVTransport", "GetCrossfadeMode")
    ck(out["CrossfadeMode"] == "1", "SetCrossfadeMode mémorise (arg CrossfadeMode SCPD)")
    hc("AVTransport", "ConfigureSleepTimer", {"NewSleepTimerDuration": "01:30:00"})
    out, _ = hc("AVTransport", "GetRemainingSleepTimerDuration")
    ck(out["RemainingSleepTimerDuration"] == "01:30:00",
       "ConfigureSleepTimer mémorise la durée")
    hc("AVTransport", "SetNextAVTransportURI",
       {"NextURI": "x-sonosapi-stream:42", "NextURIMetaData": "<DIDL-Lite/>"})
    out, _ = hc("AVTransport", "GetMediaInfo")
    ck(out["NextURI"] == "x-sonosapi-stream:42", "SetNextAVTransportURI → NextURI")

    # --- ACK structurels / sécurité ---
    vol_before = dev.player.volume
    out, code = hc("AVTransport", "RunAlarm",
                   {"AlarmID": "1", "Volume": "100", "ProgramURI": "x-rincon:1"})
    ck(code == 0 and dev.player.volume == vol_before,
       "RunAlarm ACK SANS toucher au volume (règle ≤30 % absolue)")
    out, code = hc("AVTransport", "StartAutoplay", {"Volume": "100"})
    ck(code == 0 and dev.player.volume == vol_before,
       "StartAutoplay ACK SANS toucher au volume")
    for a in ("Next", "Previous", "NotifyDeletedURI", "SnoozeAlarm",
              "EndDirectControlSession", "DelegateGroupCoordinationTo",
              "ChangeCoordinator", "ChangeTransportSettings", "BackupQueue"):
        _, code = hc("AVTransport", a)
        ck(code == 0, f"{a} ACK structurel (code 0)")

    # --- file via miroir AVTransport ---
    hc("AVTransport", "AddURIToQueue", {"EnqueuedURI": "x-rincon-queue:a",
                                        "EnqueuedURIMetaData": ""})
    hc("AVTransport", "AddURIToQueue", {"EnqueuedURI": "x-rincon-queue:b",
                                        "EnqueuedURIMetaData": ""})
    hc("AVTransport", "ReorderTracksInQueue",
       {"StartingIndex": "1", "NumberOfTracks": "1", "InsertBefore": "3"})
    ck([u for u, _ in dev.queue] == ["x-rincon-queue:b", "x-rincon-queue:a"],
       "ReorderTracksInQueue réordonne la file")
    hc("AVTransport", "RemoveTrackFromQueue", {"ObjectID": "Q:1:1"})
    ck(len(dev.queue) == 1 and dev.queue[0][0] == "x-rincon-queue:a",
       "RemoveTrackFromQueue ObjectID Q:1:n (convention DIDL VM)")
    out, code = hc("AVTransport", "AddURIToQueue", {"EnqueuedURI": "x-rincon-queue:c",
                                                    "EnqueuedURIMetaData": ""})
    out, code = hc("AVTransport", "RemoveTrackRangeFromQueue",
                   {"StartingIndex": "1", "NumberOfTracks": "1"})
    ck(code == 0 and out["NewUpdateID"].isdigit() and len(dev.queue) == 1,
       "RemoveTrackRangeFromQueue → NewUpdateID + file réduite")
    out, code = hc("AVTransport", "CreateSavedQueue",
                   {"Title": "T", "EnqueuedURI": "x-rincon-queue:s",
                    "EnqueuedURIMetaData": ""})
    ck(code == 0 and out["AssignedObjectID"] == "SQ:1"
       and out["NumTracksAdded"] == "1",
       "CreateSavedQueue → SQ:1 (convention VM) + NumTracksAdded")
    out, code = hc("AVTransport", "SaveQueue", {"Title": "T", "ObjectID": "Q:1"})
    ck(code == 0 and out == {"AssignedObjectID": "SQ:1"}, "SaveQueue → SQ:1")
    out, code = hc("AVTransport", "ReorderTracksInSavedQueue",
                   {"ObjectID": "SQ:1", "UpdateID": "1", "TrackList": "",
                    "NewPositionList": ""})
    ck(code == 0 and out["QueueLengthChange"] == "0",
       "ReorderTracksInSavedQueue ACK longueurs cohérentes")
    hc("AVTransport", "RemoveAllTracksFromQueue")
    ck(len(dev.queue) == 0, "RemoveAllTracksFromQueue vide la file")

    # --- ZGT ---
    out, code = hc("ZoneGroupTopology", "CheckForUpdate",
                   {"UpdateType": "Software", "CachedOnly": "1", "Version": ""})
    ui = out.get("UpdateItem", "")
    ck(code == 0 and 'xmlns="urn:schemas-rinconnetworks-com:update-1-0"' in ui
       and 'Type="Software"' in ui and 'ManifestURL=""' in ui
       and dev.idn.software_version in ui,
       "CheckForUpdate SOAP → UpdateItem XML (même forme que REST)")
    for a in ("BeginSoftwareUpdate", "ReportAlarmStartedRunning",
              "ReportUnresponsiveDevice"):
        _, code = hc("ZoneGroupTopology", a)
        ck(code == 0, f"ZGT {a} ACK (miroir SOAP des ACK REST 3973c75)")
    # REST et SOAP partagent le même XML (helper déterministe)
    ck(dev.update_item_xml() == Device(Identity(), HTD).update_item_xml(),
       "update_item_xml déterministe (helper partagé REST+SOAP)")
    _, code = hc("AVTransport", "ActionInconnueMED2")
    ck(code == 401, "action inconnue → toujours 401")


def test_med2_rc_vli():
    """MED-2 groupe 2 : RC 17 actions + VLI 5. GT binaire fw86 (REA) + Era 21:10."""
    import asyncio
    dev = Device(Identity(), HTD)
    hc = lambda svc, a, x=None: asyncio.run(dev.handle_control(svc, a, x or {}))

    # --- GT Era fw97 21:10 ---
    out, code = hc("RenderingControl", "GetOutputFixed")
    ck(code == 0 and out == {"CurrentFixed": "0"}, "GetOutputFixed = 0 (GT Era)")
    out, code = hc("RenderingControl", "GetSupportsOutputFixed")
    ck(code == 0 and out == {"CurrentSupportsFixed": "0"},
       "GetSupportsOutputFixed = 0 (GT Era)")
    out, code = hc("RenderingControl", "GetHeadphoneConnected")
    ck(code == 0 and out == {"CurrentHeadphoneConnected": "0"},
       "GetHeadphoneConnected = 0 (Connect:Amp sans jack ; Era=401 modèle)")
    out, code = hc("RenderingControl", "GetRoomCalibrationStatus")
    ck(code == 0 and out == {"RoomCalibrationEnabled": "0",
                             "RoomCalibrationAvailable": "0"},
       "GetRoomCalibrationStatus défaut 0/0 (hypothèse documentée)")
    hc("RenderingControl", "SetRoomCalibrationStatus", {"RoomCalibrationEnabled": "1"})
    out, _ = hc("RenderingControl", "GetRoomCalibrationStatus")
    ck(out["RoomCalibrationEnabled"] == "1", "SetRoomCalibrationStatus mémorisé")

    # --- GetEQ/SetEQ : GT binaire fw86 (REA FUN_10017e78 / FUN_10019974) ---
    for et in ("SpeakerSize", "SubGain", "SubCrossover", "SubPolarity",
               "SubEnable", "BondedState"):
        out, code = hc("RenderingControl", "GetEQ", {"EQType": et})
        ck(code == 0 and out == {"CurrentValue": "0"}, f"GetEQ {et} = 0 (défaut)")
    out, code = hc("RenderingControl", "GetEQ", {"EQType": "Master"})
    ck(code == 402, "GetEQ EQType inconnu (Master) → 402 (GT fw86)")
    out, code = hc("RenderingControl", "GetEQ",
                   {"EQType": "SpeakerSize", "InstanceID": "1"})
    ck(code == 702, "GetEQ InstanceID≠0 → 702 (GT fw86)")
    hc("RenderingControl", "SetEQ", {"EQType": "SubGain", "DesiredValue": "7"})
    out, _ = hc("RenderingControl", "GetEQ", {"EQType": "SubGain"})
    ck(out["CurrentValue"] == "7", "SetEQ SubGain=7 → GetEQ 7")
    hc("RenderingControl", "SetEQ", {"EQType": "SpeakerSize", "DesiredValue": "2"})
    out, _ = hc("RenderingControl", "GetEQ", {"EQType": "SubGain"})
    ck(out["CurrentValue"] == "0",
       "SetEQ SpeakerSize remet SubGain à 0 (quirk GT binaire fw86)")
    _, code = hc("RenderingControl", "SetEQ", {"EQType": "Inconnu", "DesiredValue": "1"})
    ck(code == 402, "SetEQ EQType inconnu → 402 (GT fw86)")
    _, code = hc("RenderingControl", "SetEQ", {"EQType": "FV0", "DesiredValue": "0"})
    ck(code == 0, "SetEQ FV0 interne → ACK")
    _, code = hc("RenderingControl", "SetEQ",
                 {"EQType": "ValidateBondedState", "DesiredValue": "1"})
    ck(code == 0, "SetEQ ValidateBondedState → ACK")

    # --- ResetBasicEQ / ResetExtEQ ---
    hc("RenderingControl", "SetBass", {"DesiredBass": "5"})
    out, code = hc("RenderingControl", "ResetBasicEQ")
    ck(code == 0 and out["Bass"] == "0" and dev.player.bass == 0
       and out["LeftVolume"] == str(dev.player.volume),
       "ResetBasicEQ → 0 + Left/RightVolume=volume (hypothèse SCPD)")
    hc("RenderingControl", "SetEQ", {"EQType": "SubPolarity", "DesiredValue": "1"})
    hc("RenderingControl", "ResetExtEQ", {"EQType": "SubPolarity"})
    out, _ = hc("RenderingControl", "GetEQ", {"EQType": "SubPolarity"})
    ck(out["CurrentValue"] == "0", "ResetExtEQ → remet le réglage nommé à 0")

    # --- VolumeDB : hypothèse documentée (même échelle que GetVolume) ---
    out, code = hc("RenderingControl", "GetVolumeDB", {"Channel": "Master"})
    ck(code == 0 and out == {"CurrentVolume": "25"},
       "GetVolumeDB = échelle GetVolume (hypothèse ; Era fw97 refuse 800)")
    out, code = hc("RenderingControl", "GetVolumeDBRange", {"Channel": "Master"})
    ck(code == 0 and out == {"MinValue": "0", "MaxValue": "100"},
       "GetVolumeDBRange 0-100")
    hc("RenderingControl", "SetVolumeDB", {"DesiredVolume": "40"})
    ck(dev.player.volume == 40, "SetVolumeDB applique le volume")

    # --- SetRelativeVolume / Ramp / Restore / ChannelMap ---
    out, code = hc("RenderingControl", "SetRelativeVolume", {"Adjustment": "-5"})
    ck(code == 0 and out["NewVolume"] == "35" and dev.player.volume == 35,
       "SetRelativeVolume delta -5 → 35")
    out, code = hc("RenderingControl", "RampToVolume", {"DesiredVolume": "30"})
    ck(code == 0 and out == {"RampTime": "0"} and dev.player.volume == 30,
       "RampToVolume immédiat + RampTime 0 (hypothèse)")
    _, code = hc("RenderingControl", "RestoreVolumePriorToRamp")
    ck(code == 0, "RestoreVolumePriorToRamp ACK")
    _, code = hc("RenderingControl", "SetChannelMap", {"ChannelMap": "Master"})
    ck(code == 0, "SetChannelMap ACK")
    hc("RenderingControl", "SetOutputFixed", {"DesiredFixed": "1"})
    out, _ = hc("RenderingControl", "GetOutputFixed")
    ck(out["CurrentFixed"] == "1", "SetOutputFixed round-trip")

    # --- VLI 5 ---
    out, code = hc("VirtualLineIn", "StartTransmission", {"CoordinatorID": "RINCON_X"})
    ck(code == 0 and "CurrentTransportSettings" in out,
       "VLI StartTransmission → CurrentTransportSettings (hypothèse SCPD)")
    _, code = hc("VirtualLineIn", "StopTransmission", {"CoordinatorID": "RINCON_X"})
    ck(code == 0, "VLI StopTransmission ACK")
    for a in ("Next", "Previous"):
        _, code = hc("VirtualLineIn", a)
        ck(code == 0, f"VLI {a} ACK")
    hc("VirtualLineIn", "SetVolume", {"DesiredVolume": "80"})
    ck(dev.vli_volume == "80", "VLI SetVolume → vli_volume (SV distinct du Volume RC)")
    _, code = hc("VirtualLineIn", "InconnueVLI")
    ck(code == 401, "VLI inconnue → 401")


def test_med2_g3():
    """MED-2 groupe 3 : AlarmClock 16 + AudioIn 6 + MusicServices 3 + QPlay 1.
    GT : oracle fw86.11 (alarms.xml) + fragments binaire fw86 (REA) + Era
    fw97 sondes 21:10-21:30 (time/AudioIn/MusicServices)."""
    import asyncio
    dev = Device(Identity(), HTD)
    hc = lambda svc, a, x=None: asyncio.run(dev.handle_control(svc, a, x or {}))
    BLOB = "ffc40a000503000003000502ffc4"   # GT Era règle Index 27

    # --- AlarmClock : ListAlarms GT oracle fw86.11 (vide, clés legacy)
    out, code = hc("AlarmClock", "ListAlarms")
    ck(code == 0 and out == {"Alarms": "", "AlarmIDCounter": "0"},
       "ListAlarms vide = GT oracle (clés legacy Alarms/AlarmIDCounter)")
    # --- format INV/INV (GT Era)
    out, code = hc("AlarmClock", "GetFormat")
    ck(code == 0 and out == {"CurrentTimeFormat": "INV",
                             "CurrentDateFormat": "INV"},
       "GetFormat INV/INV (GT Era + template binaire 0x10326f90)")
    hc("AlarmClock", "SetFormat", {"DesiredTimeFormat": "24h",
                                   "DesiredDateFormat": "DMY"})
    out, _ = hc("AlarmClock", "GetFormat")
    ck(out["CurrentTimeFormat"] == "24h" and out["CurrentDateFormat"] == "DMY",
       "SetFormat round-trip")
    # --- fuseau (GT Era : 27 / 1 / blob)
    out, code = hc("AlarmClock", "GetTimeZone")
    ck(code == 0 and out == {"Index": "27", "AutoAdjustDst": "1"},
       "GetTimeZone GT Era 27/1")
    out, code = hc("AlarmClock", "GetTimeZoneAndRule")
    ck(code == 0 and out["Index"] == "27" and out["CurrentTimeZone"] == BLOB,
       "GetTimeZoneAndRule blob GT Era")
    out, code = hc("AlarmClock", "GetTimeZoneRule", {"Index": "27"})
    ck(code == 0 and out == {"TimeZone": BLOB},
       "GetTimeZoneRule(27) = blob GT Era (sonde 21:20)")
    _, code = hc("AlarmClock", "GetTimeZoneRule", {"Index": "999"})
    ck(code == 402, "GetTimeZoneRule index inconnu → 402 (hypothèse)")
    hc("AlarmClock", "SetTimeZone", {"Index": "30", "AutoAdjustDst": "0"})
    out, _ = hc("AlarmClock", "GetTimeZone")
    ck(out == {"Index": "30", "AutoAdjustDst": "0"}, "SetTimeZone round-trip")
    hc("AlarmClock", "SetTimeZone", {"Index": "27", "AutoAdjustDst": "1"})
    _, code = hc("AlarmClock", "SetTimeZone", {"Index": "abc"})
    ck(code == 402, "SetTimeZone Index illisible → 402")
    # --- NTP (GT Era 0-3.sonostime.pool.ntp.org)
    out, code = hc("AlarmClock", "GetTimeServer")
    ck(code == 0 and out["CurrentTimeServer"].count("sonostime.pool.ntp.org") == 4,
       "GetTimeServer GT Era (4 serveurs)")
    hc("AlarmClock", "SetTimeServer", {"DesiredTimeServer": "pool.ntp.org"})
    out, _ = hc("AlarmClock", "GetTimeServer")
    ck(out["CurrentTimeServer"] == "pool.ntp.org", "SetTimeServer round-trip")
    # --- GetTimeNow : format espace GT binaire 0x1034b494
    out, code = hc("AlarmClock", "GetTimeNow")
    rx = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
    ck(code == 0 and rx.match(out.get("CurrentUTCTime", ""))
       and rx.match(out.get("CurrentLocalTime", "")),
       "GetTimeNow format espace (PAS « T » — GT binaire + Era)")
    ck(out.get("CurrentTimeGeneration") == "20000001",
       "GetTimeNow génération GT Era")
    ck(out.get("CurrentTimeZone") == BLOB, "GetTimeNow CurrentTimeZone GT Era")
    # --- SetTimeNow : ACK, horloge hôte fait foi (hypothèse VM)
    _, code = hc("AlarmClock", "SetTimeNow",
                 {"DesiredTime": "2026-01-01 00:00:00",
                  "TimeZoneForDesiredTime": BLOB})
    ck(code == 0, "SetTimeNow ACK (stocké, non appliqué — hypothèse VM)")
    # --- GetHouseholdTimeAtStamp (Era échoue tous formats → hypothèse)
    out, code = hc("AlarmClock", "GetHouseholdTimeAtStamp",
                   {"TimeStamp": "2026-12-23 07:00:00"})
    ck(code == 0 and out.get("HouseholdUTCTime") == "2026-12-23 06:00:00",
       "GHtAS local foyer déc (CET+1) → UTC-1h (hypothèse ; Era 401/402)")
    _, code = hc("AlarmClock", "GetHouseholdTimeAtStamp",
                 {"TimeStamp": "garbage"})
    ck(code == 402, "GHtAS illisible → 402")
    # --- CRUD alarmes
    _, code = hc("AlarmClock", "CreateAlarm", {"Recurrence": "HOURLY"})
    ck(code == 402, "CreateAlarm Recurrence invalide → 402 (allowedValueList SCPD)")
    out, code = hc("AlarmClock", "CreateAlarm", {
        "StartLocalTime": "2026-12-23 07:00:00", "Duration": "00:30:00",
        "Recurrence": "WEEKDAYS", "Enabled": "1", "RoomUUID": "RINCON_X",
        "ProgramURI": "x-rincon-mp3radio://x", "ProgramMetaData": "",
        "PlayMode": "SHUFFLE", "Volume": "25", "IncludeLinkedZones": "0"})
    ck(code == 0 and out == {"AssignedID": "1"},
       "CreateAlarm → AssignedID « 1 »")
    hc("AlarmClock", "CreateAlarm",
       {"StartLocalTime": "2026-12-23 08:00:00", "Recurrence": "DAILY"})
    out, code = hc("AlarmClock", "ListAlarms")
    ck(code == 0 and out["AlarmIDCounter"] == "2",
       "AlarmIDCounter = dernier ID attribué (hypothèse)")
    ck("<Alarm><ID>1</ID><Time>2026-12-23 07:00:00</Time>"
       "<Recurrence>WEEKDAYS</Recurrence></Alarm>" in out["Alarms"],
       "entrée alarme = champs GT binaire (ID/Time/Recurrence, 0x10326ebc-d8)")
    hc("AlarmClock", "UpdateAlarm", {"ID": "1", "Volume": "30"})
    ck(dev.alarms[0]["volume"] == "30", "UpdateAlarm update partiel")
    _, code = hc("AlarmClock", "UpdateAlarm", {"ID": "99"})
    ck(code == 402, "UpdateAlarm ID inconnu → 402 (hypothèse)")
    _, code = hc("AlarmClock", "DestroyAlarm", {"ID": "1"})
    ck(code == 0 and len(dev.alarms) == 1, "DestroyAlarm ID 1")
    _, code = hc("AlarmClock", "DestroyAlarm", {"ID": "1"})
    ck(code == 402, "DestroyAlarm ID inconnu → 402 (hypothèse)")
    # --- DailyIndexRefreshTime (GT Era « »)
    out, code = hc("AlarmClock", "GetDailyIndexRefreshTime")
    ck(code == 0 and out == {"CurrentDailyIndexRefreshTime": ""},
       "GetDailyIndexRefreshTime GT Era « »")
    hc("AlarmClock", "SetDailyIndexRefreshTime",
       {"DesiredDailyIndexRefreshTime": "03:00"})
    out, _ = hc("AlarmClock", "GetDailyIndexRefreshTime")
    ck(out["CurrentDailyIndexRefreshTime"] == "03:00",
       "SetDailyIndexRefreshTime round-trip")
    _, code = hc("AlarmClock", "InconnueAC")
    ck(code == 401, "AlarmClock inconnue → 401")

    # --- AudioIn 6 (GT Era : Audio Component / AudioComponent / 1-1)
    out, code = hc("AudioIn", "GetAudioInputAttributes")
    ck(code == 0 and out == {"CurrentName": "Audio Component",
                             "CurrentIcon": "AudioComponent"},
       "GetAudioInputAttributes GT Era")
    hc("AudioIn", "SetAudioInputAttributes",
       {"DesiredName": "TV", "DesiredIcon": "TV"})
    out, _ = hc("AudioIn", "GetAudioInputAttributes")
    ck(out["CurrentName"] == "TV", "SetAudioInputAttributes round-trip")
    out, code = hc("AudioIn", "GetLineInLevel")
    ck(code == 0 and out == {"CurrentLeftLineInLevel": "1",
                             "CurrentRightLineInLevel": "1"},
       "GetLineInLevel 1/1 GT Era")
    hc("AudioIn", "SetLineInLevel", {"DesiredLeftLineInLevel": "50",
                                     "DesiredRightLineInLevel": "50"})
    out, _ = hc("AudioIn", "GetLineInLevel")
    ck(out["CurrentLeftLineInLevel"] == "50", "SetLineInLevel round-trip")
    out, code = hc("AudioIn", "StartTransmissionToGroup",
                   {"ObjectID": "x-sonos-ht-1", "CoordinatorID": "RINCON_X"})
    ck(code == 0 and "CurrentTransportSettings" in out,
       "StartTransmissionToGroup → CurrentTransportSettings (hypothèse SCPD)")
    _, code = hc("AudioIn", "StopTransmissionToGroup",
                 {"CoordinatorID": "RINCON_X"})
    ck(code == 0, "StopTransmissionToGroup ACK")
    _, code = hc("AudioIn", "GetProperties")
    ck(code == 0, "AudioIn legacy GetProperties conservé")
    _, code = hc("AudioIn", "InconnueAI")
    ck(code == 401, "AudioIn inconnue → 401")

    # --- MusicServices 3 (offline : liste vide)
    _, code = hc("MusicServices", "GetSessionId",
                 {"ServiceId": "", "Username": ""})
    ck(code == 806, "GetSessionId → FAULT 806 (GT Era sonde 21:20)")
    out, code = hc("MusicServices", "ListAvailableServices")
    ck(code == 0 and out["AvailableServiceDescriptorList"]
       == '<Services SchemaVersion="1"></Services>',
       "ListAvailableServices offline = liste vide (format GT Era SOAP)")
    ck(out["AvailableServiceTypeList"] == ""
       and out["AvailableServiceListVersion"] == "0",
       "TypeList « » / version « 0 » (non capturés Era 20 KiB → hypothèses)")
    _, code = hc("MusicServices", "UpdateAvailableServices")
    ck(code == 0, "UpdateAvailableServices ACK")
    _, code = hc("MusicServices", "GetServiceList")
    ck(code == 0, "MusicServices legacy GetServiceList conservé")

    # --- QPlay 1
    out, code = hc("QPlay", "QPlayAuth", {"Seed": "seed123"})
    ck(code == 0 and out == {"Code": "", "MID": "", "DID": ""},
       "QPlayAuth → Code/MID/DID vides (crypto Tencent hors-ligne)")
    _, code = hc("QPlay", "QPlayAuth", {"Seed": ""})
    ck(code == 402, "QPlayAuth Seed vide → 402 (hypothèse)")
    _, code = hc("QPlay", "InconnueQ")
    ck(code == 401, "QPlay inconnue → 401")


def test_med2_g4():
    """MED-2 groupe 4 : ContentDirectory 12 + SystemProperties 14.
    GT Era fw97 sondes 22/12 (CD) + 21:50 (GetRDM) + structure accounts.xml
    donateur (format UUID, jamais de valeurs recopiées)."""
    import asyncio
    dev = Device(Identity(), HTD)
    hc = lambda svc, a, x=None: asyncio.run(dev.handle_control(svc, a, x or {}))
    UUID_RX = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
                         r"[0-9a-f]{4}-[0-9a-f]{12}$")

    # --- ContentDirectory : GT Era fw97
    out, code = hc("ContentDirectory", "GetAlbumArtistDisplayOption")
    ck(code == 0 and out == {"AlbumArtistDisplayOption": "WMP"},
       "GetAlbumArtistDisplayOption « WMP » (GT Era)")
    out, code = hc("ContentDirectory", "GetBrowseable")
    ck(code == 0 and out == {"IsBrowseable": "1"}, "GetBrowseable « 1 » (GT Era)")
    hc("ContentDirectory", "SetBrowseable", {"Browseable": "0"})
    out, _ = hc("ContentDirectory", "GetBrowseable")
    ck(out["IsBrowseable"] == "0", "SetBrowseable round-trip")
    hc("ContentDirectory", "SetBrowseable", {"Browseable": "1"})
    out, code = hc("ContentDirectory", "GetShareIndexInProgress")
    ck(code == 0 and out == {"IsIndexing": "0"},
       "GetShareIndexInProgress « 0 » (GT Era)")
    out, code = hc("ContentDirectory", "GetLastIndexChange")
    ck(code == 0 and out == {"LastIndexChange": ""},
       "GetLastIndexChange VM « » (donnée Era « S2024… » NON recopiée)")
    _, code = hc("ContentDirectory", "RefreshShareIndex",
                 {"AlbumArtistDisplayOption": "ITUNES"})
    ck(code == 0, "RefreshShareIndex ACK (offline : pas de ré-indexage)")
    out, _ = hc("ContentDirectory", "GetAlbumArtistDisplayOption")
    ck(out["AlbumArtistDisplayOption"] == "ITUNES",
       "RefreshShareIndex stocke l'option")
    hc("ContentDirectory", "RefreshShareIndex", {"AlbumArtistDisplayOption": "WMP"})
    _, code = hc("ContentDirectory", "RequestResort", {"SortOrder": "title"})
    ck(code == 0, "RequestResort ACK (bibliothèque absente hors-ligne)")
    out, code = hc("ContentDirectory", "FindPrefix",
                   {"ObjectID": "F:0/0", "Prefix": "ab"})
    ck(code == 0 and out == {"StartingIndex": "0", "UpdateID": "0"},
       "FindPrefix bibliothèque vide (hypothèse)")
    out, code = hc("ContentDirectory", "GetAllPrefixLocations",
                   {"ObjectID": "F:0/0"})
    ck(code == 0 and out == {"TotalPrefixes": "0", "PrefixAndIndexCSV": "",
                             "UpdateID": "0"},
       "GetAllPrefixLocations vide (hypothèse)")
    out, code = hc("ContentDirectory", "CreateObject",
                   {"ContainerID": "F:0/0", "Elements": "<x/>"})
    ck(code == 0 and out == {"ObjectID": "", "Result": ""},
       "CreateObject ACK structurel (partages absents hors-ligne)")
    _, code = hc("ContentDirectory", "UpdateObject",
                 {"ObjectID": "F:0/1", "CurrentTagValue": "",
                  "NewTagValue": ""})
    ck(code == 0, "UpdateObject ACK")
    _, code = hc("ContentDirectory", "DestroyObject", {"ObjectID": "F:0/1"})
    ck(code == 0, "DestroyObject ACK (no-op hors-ligne)")
    out, code = hc("ContentDirectory", "GetSystemUpdateID")
    ck(code == 0 and out == {"Id": "0"}, "CD legacy GetSystemUpdateID conservé")
    _, code = hc("ContentDirectory", "InconnueCD")
    ck(code == 401, "CD inconnue → 401")

    # --- SystemProperties : RDM + WebCode
    out, code = hc("SystemProperties", "GetRDM")
    ck(code == 0 and out == {"RDMValue": "0"}, "GetRDM « 0 » (GT Era 21:50)")
    hc("SystemProperties", "EnableRDM", {"RDMValue": "1"})
    out, _ = hc("SystemProperties", "GetRDM")
    ck(out["RDMValue"] == "1", "EnableRDM round-trip")
    hc("SystemProperties", "EnableRDM", {"RDMValue": "0"})
    out, code = hc("SystemProperties", "GetWebCode", {"AccountType": "99999"})
    ck(code == 0 and out == {"WebCode": ""},
       "GetWebCode « » hors-ligne (hypothèse, pas de GT)")
    # --- comptes (registre mémoire, format GT accounts.xml donateur)
    out, code = hc("SystemProperties", "AddAccountX",
                   {"AccountType": "99999", "AccountID": "user@test",
                    "AccountPassword": "secret"})
    udn1 = out.get("AccountUDN", "")
    ck(code == 0 and UUID_RX.match(udn1),
       "AddAccountX → AccountUDN UUID-36 (GT format Id accounts.xml)")
    ck(dev._accounts[0]["serial"] == 1 and dev._accounts[0]["type"] == "99999",
       "compte : SerialNum séquentiel + Type stocké")
    out, code = hc("SystemProperties", "AddOAuthAccountX",
                   {"AccountType": "12345", "AccountToken": "tok",
                    "AccountKey": "key", "OAuthDeviceID": "dev",
                    "AuthorizationCode": "auth", "RedirectURI": "https://x",
                    "UserIdHashCode": "h", "AccountTier": "1"})
    ck(code == 0 and UUID_RX.match(out.get("AccountUDN", ""))
       and out["AccountNickname"] == "",
       "AddOAuthAccountX → UDN + Nickname « » (NN optionnel GT)")
    out, code = hc("SystemProperties", "ProvisionCredentialedTrialAccountX",
                   {"AccountType": "777", "AccountID": "trial@x",
                    "AccountPassword": "p"})
    ck(code == 0 and out.get("IsExpired") == "0"
       and UUID_RX.match(out.get("AccountUDN", "")),
       "ProvisionTrial → IsExpired « 0 » + UDN UUID")
    hc("SystemProperties", "SetAccountNicknameX",
       {"AccountUDN": udn1, "AccountNickname": "Mon compte"})
    ck(dev._accounts[0]["nn"] == "Mon compte", "SetAccountNicknameX (par UDN)")
    _, code = hc("SystemProperties", "SetAccountNicknameX",
                 {"AccountUDN": "inexistant", "AccountNickname": "x"})
    ck(code == 0, "SetAccountNicknameX UDN inconnu → ACK silencieux (lenient)")
    hc("SystemProperties", "EditAccountPasswordX",
       {"AccountType": "99999", "AccountID": "user@test",
        "NewAccountPassword": "new"})
    ck(dev._accounts[0]["pwd"] == "new", "EditAccountPasswordX")
    hc("SystemProperties", "EditAccountMd",
       {"AccountType": "99999", "AccountID": "user@test",
        "NewAccountMd": '{"v":1}'})
    ck(dev._accounts[0]["md"] == '{"v":1}', "EditAccountMd")
    hc("SystemProperties", "RefreshAccountCredentialsX",
       {"AccountType": "99999", "AccountUID": udn1,
        "AccountToken": "tok2", "AccountKey": "key2"})
    ck(dev._accounts[0]["token"] == "tok2"
       and dev._accounts[0]["key"] == "key2",
       "RefreshAccountCredentialsX (AccountUID ≈ UDN, hypothèse)")
    out, code = hc("SystemProperties", "ReplaceAccountX",
                   {"AccountUDN": udn1, "NewAccountID": "user2@test",
                    "NewAccountPassword": "p2", "AccountToken": "tok3",
                    "AccountKey": "key3", "OAuthDeviceID": "dev2"})
    udn2 = out.get("NewAccountUDN", "")
    ck(code == 0 and UUID_RX.match(udn2) and udn2 != udn1
       and dev._accounts[0]["serial"] == 1,
       "ReplaceAccountX → NOUVEAU uuid4 (hypothèse sortie « NewAccountUDN »), serial conservé")
    hc("SystemProperties", "ResetThirdPartyCredentials")
    ck(all(a["token"] == "" and a["key"] == "" and a["hash"] == ""
           for a in dev._accounts),
       "ResetThirdPartyCredentials vide token/key/hash")
    _, code = hc("SystemProperties", "RemoveAccount",
                 {"AccountType": "99999", "AccountID": "user2@test"})
    ck(code == 0 and len(dev._accounts) == 2, "RemoveAccount (type+id)")
    _, code = hc("SystemProperties", "RemoveAccount",
                 {"AccountType": "1", "AccountID": "inconnu"})
    ck(code == 0, "RemoveAccount inconnu → ACK silencieux (lenient)")
    _, code = hc("SystemProperties", "DoPostUpdateTasks")
    ck(code == 0, "DoPostUpdateTasks ACK (rien à faire hors-ligne)")
    # --- legacy conservés
    hc("SystemProperties", "SetString",
       {"VariableName": "R_TestVar", "StringValue": "v1"})
    out, code = hc("SystemProperties", "GetString", {"VariableName": "R_TestVar"})
    ck(code == 0 and out == {"StringValue": "v1"},
       "SysProps legacy SetString/GetString conservés")
    hc("SystemProperties", "Remove", {"VariableName": "R_TestVar"})
    out, _ = hc("SystemProperties", "GetString", {"VariableName": "R_TestVar"})
    ck(out["StringValue"] == "", "SysProps legacy Remove conservé")
    _, code = hc("SystemProperties", "InconnueSP")
    ck(code == 401, "SysProps inconnue → 401")


def test_med6_transfer():
    """MED-6 — PUT /api/v1/players/{pid}/devices/transfer (app oae.java:85,
    lc3.d=PUT, réponse EmptySerializable) : ACK 200 corps vide ; strict PUT ;
    régressions registration/info (GT Era 20:33 + app .126 live)."""
    import asyncio
    import json as _json
    from sonosvm.httpd import Server
    srv = Server(Device(Identity(), HTD), HTD)
    pid = srv.dev.idn.uuid

    def route(meth, path, body=b""):
        return asyncio.run(srv._route(meth, path, {}, body))

    code, _, out = route("PUT", f"/api/v1/players/{pid}/devices/transfer",
                         _json.dumps({"setupTarget": "x", "setupName": "y"}).encode())
    ck(code == 200 and out == b"",
       "PUT players/{pid}/devices/transfer → 200 corps vide (EmptySerializable)")
    code, _, out = route("PUT", f"/api/v1/households/hh1/players/{pid}/devices/transfer")
    ck(code == 200 and out == b"",
       "PUT households/{hid}/players/{pid}/devices/transfer → 200 vide (variante table fw86.0)")
    code, _, _ = route("POST", f"/api/v1/players/{pid}/devices/transfer", b"{}")
    ck(code == 404, "POST transfer → 404 (GT méthode = PUT seul, enum lc3)")
    code, _, _ = route("PUT", f"/api/v1/players/{pid}/devices/foo")
    ck(code == 404, "PUT devices/<autre> → 404")
    code, _, out = route("GET", f"/api/v1/players/{pid}/devices/registration")
    ck(code == 200 and _json.loads(out)["regState"] == "SECURE_REGISTERED",
       "GET devices/registration régression (Era GT SECURE_REGISTERED)")
    code, _, out = route("GET", "/api/v1/players/local/info")
    ck(code == 200 and _json.loads(out)["_objectType"] == "discoveryInfo",
       "GET players/local/info régression (discoveryInfo)")


if __name__ == "__main__":
    for fn in (test_ssdp_alive, test_msearch, test_mdns, test_med4_mdns,
               test_zgs_and_status, test_become_standalone_event,
               test_med2_avt_zgt, test_med2_rc_vli, test_med2_g3,
               test_med2_g4, test_med6_transfer):
        print("==", fn.__name__)
        fn()
    print("\n%d failures" % len(FAIL))
    sys.exit(1 if FAIL else 0)
