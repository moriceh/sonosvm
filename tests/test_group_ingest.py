"""Ingestion GENA topologie (fix 1, 23/12) — tests unitaires in-process.

Couvre SANS serveur ni réseau :
* ``parse_zone_group_state`` — les DEUX formats wire (S1 ``ZonePlayer`` /
  S2 ``ZoneGroupMember``) ;
* ``parse_propertyset`` — forme UPnP plate + dé-échappement unique du
  ZoneGroupState échappé ;
* ``GenaClient.dispatch_notify`` — routage par SID (inconnu → False/412) ;
* ``Device._ingest_coord_zgt`` — adoption du roster complet, dépromotion
  après adhésion CONFIRMÉE perdue, joiner x-rincon jamais confirmé (gap
  GROUPING_LOCAL_RE #10 : conserve sa croyance, roster des autres suit le
  coord), garde coordinateur, pas de tempête NOTIFY si vue inchangée ;
* ``Device._ingest_member_gm`` — signal de cohérence uniquement.

Run: python3 tests/test_group_ingest.py
"""
import asyncio, html, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

from sonosvm.identity import Identity
from sonosvm.device import Device
from sonosvm.gena_client import _Sub, parse_propertyset, parse_zone_group_state

HTD = os.path.join(HERE, "fixtures", "htdocs8611")

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)

A = "RINCON_AAAAAAAAAAAAA"
B = "RINCON_BBBBBBBBBBBBB"
C = "RINCON_CCCCCCCCCCCCC"
GID = "RINCON_X:1"

_ZG = ('<ZoneGroupState><ZoneGroup Coordinator="%s" ID="%s">%s'
       '</ZoneGroup></ZoneGroupState>')
_M = ('<ZoneGroupMember UUID="%s" Location="http://h/%s.xml" '
      'ZoneName="%s" Icon=""/>')
ZGS_S2_ABC = _ZG % (A, GID, _M % (A, "a", "Alpha") + _M % (B, "b", "Beta")
                    + _M % (C, "c", "Gamma"))
ZGS_S2_AB = _ZG % (A, GID, _M % (A, "a", "Alpha") + _M % (B, "b", "Beta"))
ZGS_S2_A = _ZG % (A, GID, _M % (A, "a", "Alpha"))
ZGS_S1 = ('<ZoneGroupState><ZoneGroup Coordinator="%s" ID="%s">'
          '<ZonePlayer uuid="%s" isCoordinator="true">'
          '<ZoneName xml:lang="x-default">Alpha</ZoneName>'
          '<Location>http://h/a.xml</Location><Icon>i</Icon></ZonePlayer>'
          '<ZonePlayer uuid="%s" isCoordinator="false">'
          '<ZoneName xml:lang="x-default">Beta</ZoneName></ZonePlayer>'
          '</ZoneGroup></ZoneGroupState>') % (A, GID, A, B)


def mk(uuid, name):
    i = Identity()
    i.uuid = uuid
    i.zone_name = name
    i.host = "127.0.0.1"
    i.port = 1900
    return i


async def main():
    # --- parseurs ------------------------------------------------------------
    g = parse_zone_group_state(ZGS_S2_ABC)
    ck(len(g) == 1 and g[0][0] == A and g[0][1] == GID
       and [(u, n) for u, n in g[0][2]] == [(A, "Alpha"), (B, "Beta"), (C, "Gamma")],
       "parse S2 (attributs ZoneGroupMember)")
    g1 = parse_zone_group_state(ZGS_S1)
    ck(len(g1) == 1 and g1[0][0] == A and g1[0][1] == GID
       and [(u, n) for u, n in g1[0][2]] == [(A, "Alpha"), (B, "Beta")],
       "parse S1 (ZonePlayer + texte ZoneName)")
    body = ('<?xml version="1.0"?><e:propertyset '
            'xmlns:e="urn:schemas-upnp-org:event-1:service-eventing">'
            '<e:property><ZoneGroupState>'
            + html.escape(ZGS_S2_ABC, quote=True) +
            '</ZoneGroupState></e:property>'
            '<e:property><Volume>12</Volume></e:property>'
            '</e:propertyset>')
    props = parse_propertyset(body)
    ck(props.get("ZoneGroupState") == ZGS_S2_ABC and props.get("Volume") == "12",
       "parse_propertyset : forme plate + dé-échappement unique du ZGS")

    # --- dispatch_notify : routage par SID ------------------------------------
    dev_x = Device(mk("RINCON_XXXXXXXXXXXXX", "X"), HTD)
    got = []
    async def handler(service, props_):
        got.append((service, props_))
    dev_x._gena._subs["SID-1"] = _Sub(sid="SID-1", peer_base="http://peer:1",
                                      service="ZoneGroupTopology",
                                      handler=handler, timeout=1800.0,
                                      expires=1e18)
    ok = await dev_x._gena.dispatch_notify({"sid": "SID-1"}, body)
    ck(ok is True and got and got[0][0] == "ZoneGroupTopology"
       and got[0][1].get("ZoneGroupState") == ZGS_S2_ABC,
       "dispatch_notify : SID matché → handler(service, props)")
    ok2 = await dev_x._gena.dispatch_notify({"sid": "NOPE"}, body)
    ck(ok2 is False, "dispatch_notify : SID inconnu → False (httpd renverrait 412)")
    dev_x._gena._subs.clear()

    # --- _ingest_coord_zgt : adoption complète + anti-tempête -----------------
    b = Device(mk(B, "Beta"), HTD)
    b.members = [{"uuid": A, "name": "", "icon": "", "coordinator": True,
                  "external": True},
                 {"uuid": B, "name": "Beta", "icon": "", "coordinator": False,
                  "external": False}]
    b.group_id = GID
    emitted = []
    b.subscribe_changes(lambda svc, vars_: emitted.append(svc))
    await b._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_ABC})
    ck([m["uuid"] for m in b.members] == [A, B, C]
       and b.members[0]["coordinator"] is True and b.group_id == GID,
       "ingestion : adoption roster COMPLET [A,B,C], coord en premier")
    ck(any("ZoneGroupTopology" in s for s in emitted),
       "ingestion : ZGT+GM émis au changement de vue")
    emitted.clear()
    await b._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_ABC})
    ck(not emitted, "ingestion : PAS de tempête NOTIFY si vue inchangée")
    ck(A in b._coord_confirmed, "ingestion : adhésion confirmée par le coord")

    # --- _ingest_coord_zgt : dépromotion après adhésion confirmée perdue ------
    await b._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_A})
    ck([m["uuid"] for m in b.members] == [B],
       "ingestion : adhésion confirmée perdue → standalone (sémantique BCOSG)")
    await asyncio.sleep(0.05)   # laisse finir les emit_sync

    # --- _ingest_coord_zgt : joiner x-rincon jamais confirmé (gap #10) --------
    c = Device(mk(C, "Gamma"), HTD)
    c.members = [{"uuid": A, "name": "Alpha", "icon": "", "coordinator": True,
                  "external": True},
                 {"uuid": B, "name": "Beta", "icon": "", "coordinator": False,
                  "external": True},
                 {"uuid": C, "name": "Gamma", "icon": "", "coordinator": False,
                  "external": False}]
    c.group_id = GID
    await c._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_AB})
    ck([m["uuid"] for m in c.members] == [A, B, C],
       "ingestion : joiner x-rincon jamais confirmé GARDE son adhésion (gap #10)")
    await c._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_A})
    ck([m["uuid"] for m in c.members] == [A, C] and c.members[0]["uuid"] == A,
       "ingestion : roster du joiner fantôme suit le coord (B parti)")
    ck(len(c.members) > 1,
       "ingestion : joiner fantôme PAS démis en standalone")

    # --- garde coordinateur ---------------------------------------------------
    a = Device(mk(A, "Alpha"), HTD)
    a.members = [{"uuid": A, "name": "Alpha", "icon": "", "coordinator": True}]
    await a._ingest_coord_zgt(A, "ZoneGroupTopology",
                              {"ZoneGroupState": ZGS_S2_ABC})
    ck([m["uuid"] for m in a.members] == [A],
       "ingestion : le coord VM ignore l'ingestion ZGT (côté membre uniquement)")

    # --- _ingest_member_gm : signal de cohérence uniquement --------------------
    a2 = Device(mk(A, "Alpha"), HTD)
    a2.members = [{"uuid": A, "name": "Alpha", "icon": "", "coordinator": True},
                  {"uuid": B, "name": "", "icon": "", "coordinator": False,
                   "external": True}]
    a2.group_id = GID
    await a2._ingest_member_gm(B, "GroupManagement",
                               {"LocalGroupUUID": "RINCON_OTHER:2"})  # diverge → log
    await a2._ingest_member_gm(B, "GroupManagement", {"LocalGroupUUID": GID})
    ck(a2.group_id == GID and len(a2.members) == 2,
       "ingestion GM membre : signal de cohérence uniquement (log, pas d'état)")

    print()
    if FAIL:
        print(f"{len(FAIL)} FAILURE(S):")
        for m in FAIL:
            print(" - " + m)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    asyncio.run(main())