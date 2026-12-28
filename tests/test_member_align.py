"""member_align — mirror de piste pour membre joined x-rincon (fix 4 terrain).

Bug attrapé AU TERRAIN le 23/12 14:34 ([ZP120, VM]) : ZP120 STOPPED avec son
URI radio NRJ retenue → le premier tick du follower (member_align) écrasait
le CurrentURI NU ``x-rincon:<coord>`` de la VM avec la TrackURI du coord.
Le firmware réel garde CurrentURI = x-rincon:<coord> NU sur un membre joined
(soco snapshot.py:37) ; la piste du coord est mirrorée dans TrackURI
(GetPositionInfo) séparément.

Couvre SANS serveur ni réseau :
* membre NU : CurrentURI intact, piste mirorée dans track_uri,
  GetMediaInfo/GetPositionInfo/_props_avt conformes ;
* changement de piste en PLAYING : restart (stop+play), CurrentURI intact ;
* standalone / forme queue : comportement hérité inchangé (p.uri = piste) ;
* set_uri : le mirror est cleared ;
* chemin audio (fix nuit 23/12) : la piste mirrorée est JOUÉE par ffplay
  (spawn patché — hermeticité), volume Sonos 0-100 → -volume, flux live
  mp3radio sans -ss, mirror vide → PLAYING simulé sans spawn, standalone
  → propre URI jouée.

Run: python3 tests/test_member_align.py
"""
import asyncio, os, sys
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

from sonosvm.identity import Identity
from sonosvm.device import Device

HTD = os.path.join(HERE, "fixtures", "htdocs8611")

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)

COORD = "RINCON_COORD0000000000"
BARE = f"x-rincon:{COORD}"


def mk():
    i = Identity()
    i.uuid = "RINCON_MEMBER0000000"
    i.zone_name = "Member VM"
    i.host = "127.0.0.1"
    i.port = 1900
    return Device(i, HTD)


async def main():
    # --- 1. membre NU : CurrentURI préservé, piste dans track_uri -----------
    dev = mk()
    p = dev.player
    await p.set_uri(BARE, "")
    ck(p.uri == BARE and p.track_uri == "",
       "set_uri(x-rincon:) : CurrentURI posé, track_uri vide")
    await dev.member_align("STOPPED", 0.0, "http://stream/nrj.mp3")
    ck(p.uri == BARE,
       "member_align STOPPED : CurrentURI RESTE le NU x-rincon (fix 4 terrain)")
    ck(p.track_uri == "http://stream/nrj.mp3",
       "member_align : piste du coord mirrorée dans track_uri")
    mi, _ = await dev._ctl_AVTransport("GetMediaInfo", {"InstanceID": "0"})
    pi, _ = await dev._ctl_AVTransport("GetPositionInfo", {"InstanceID": "0"})
    ck(mi.get("CurrentURI") == BARE,
       "GetMediaInfo CurrentURI = x-rincon: NU")
    ck(pi.get("TrackURI") == "http://stream/nrj.mp3",
       "GetPositionInfo TrackURI = piste du coord mirrorée")
    avt = dev._props_avt()
    ck(avt.get("CurrentTrackURI") == "http://stream/nrj.mp3"
       and avt.get("AVTransportURI") == BARE,
       "_props_avt : CurrentTrackURI=mirror, AVTransportURI=NU")

    # --- 2. membre NU en PLAYING : changement de piste -> restart ----------
    # ffplay PATCHÉ (spawn factice) : le fix nuit 23/12 fait JOUER la piste
    # mirrorée (track_uri) — hermeticité (pas de vrai ffplay sur URL fausse)
    # + vérification du chemin audio (URL jouée, volume, -ss VOD).
    spawned = []

    async def fake_exec(*a, **kw):
        spawned.append(list(a))
        return mock.Mock()

    def arg_after(args, flag):
        return args[args.index(flag) + 1] if flag in args else None

    with mock.patch("asyncio.create_subprocess_exec", fake_exec):
        await dev.member_align("PLAYING", 5.0, "http://stream/nrj.mp3")
        ck(p.state == "PLAYING" and p.track_uri == "http://stream/nrj.mp3",
           "PLAYING même piste : état PLAYING, mirror inchangé")
        ck(len(spawned) == 1
           and spawned[0][-1] == "http://stream/nrj.mp3",
           "PLAYING : la piste MIRRORED est jouée (pas le NU x-rincon)")
        ck(arg_after(spawned[0], "-volume") == str(p.volume),
           "volume ffplay -volume = échelle Sonos 0-100")
        ck(arg_after(spawned[0], "-ss") == "5.000",
           "VOD http : group-sync -ss = position coord (seekable)")
        await dev.member_align("PLAYING", 12.0, "http://stream/track2.mp3")
        ck(p.uri == BARE and p.track_uri == "http://stream/track2.mp3",
           "changement de piste PLAYING : CurrentURI intact, track_uri à jour")
        ck(p.state == "PLAYING",
           "changement de piste PLAYING : restart (stop+play) -> PLAYING")
        ck(len(spawned) == 2
           and spawned[1][-1] == "http://stream/track2.mp3",
           "changement de piste : restart sur la NOUVELLE piste mirrorée")

    # --- 3. standalone : comportement hérité (p.uri = piste du coord) -------
    dev2 = mk()
    await dev2.member_align("STOPPED", 0.0, "http://stream/x.mp3")
    ck(dev2.player.uri == "http://stream/x.mp3"
       and dev2.player.track_uri == "",
       "standalone : comportement hérité inchangé (p.uri = piste coord)")

    # --- 4. membre forme queue : comportement hérité ------------------------
    dev3 = mk()
    await dev3.player.set_uri(f"x-rincon-queue:{COORD}#0", "")
    await dev3.member_align("STOPPED", 0.0, "http://stream/y.mp3")
    ck(dev3.player.uri == "http://stream/y.mp3",
       "forme queue : comportement hérité inchangé (p.uri = piste coord)")

    # --- 5. set_uri clears le mirror ----------------------------------------
    await dev.player.set_uri("http://direct/x.mp3", "")
    ck(p.track_uri == "",
       "set_uri : mirror de piste vidé (nouvelle URI = nouveau contexte)")
    await dev.player.stop()   # cleanup procs éventuels

    # --- 6. BCOSG : URI former member effacée, contenu standalone conservé ---
    dev4 = mk()
    await dev4.player.set_uri(BARE, "")
    await dev4._become_standalone()
    ck(dev4.player.uri == "" and dev4.player.track_uri == "",
       "BCOSG ex-membre : URI membre (x-rincon:) effacée — périmée")
    dev5 = mk()
    await dev5.player.set_uri("http://own/content.mp3", "")
    await dev5._become_standalone()
    ck(dev5.player.uri == "http://own/content.mp3",
       "BCOSG standalone avec contenu propre : URI CONSERVÉE (règle précise)")

    # --- 7. chemin audio : live radio sans -ss, repli, standalone ----------
    spawned.clear()
    dev6 = mk()
    await dev6.player.set_uri(BARE, "")
    with mock.patch("asyncio.create_subprocess_exec", fake_exec):
        # radio mp3radio mirrorée + position coord ÉLEVÉE : live → pas de -ss
        await dev6.member_align("PLAYING", 3600.0,
                                "x-rincon-mp3radio://http://live.example/x.mp3")
        ck(len(spawned) == 1
           and spawned[0][-1] == "http://live.example/x.mp3",
           "live mp3radio : URL dépliée jouée (mirror du coord)")
        ck("-ss" not in spawned[0],
           "flux live radio : PAS de -ss (non seekable — position coord ignorée)")
        # coord sans track mirroré : repli sur le NU → non résoluble
        dev7 = mk()
        await dev7.player.set_uri(BARE, "")
        spawned.clear()
        await dev7.member_align("PLAYING", 1.0, "")
        ck(dev7.player.state == "PLAYING" and len(spawned) == 0,
           "coord sans track : PLAYING simulé, AUCUN spawn (NU non résoluble)")
        # standalone : joue sa propre URI (track_uri vide → repli uri)
        dev8 = mk()
        await dev8.player.set_uri("http://own/stream.mp3", "")
        spawned.clear()
        await dev8.member_align("PLAYING", 0.0, "http://own/stream.mp3")
        ck(len(spawned) == 1 and spawned[0][-1] == "http://own/stream.mp3",
           "standalone : joue sa PROPRE URI (repli track_uri vide)")

    print()
    if FAIL:
        print(f"{len(FAIL)} FAIL")
        for m in FAIL:
            print(" - " + m)
        sys.exit(1)
    print("ALL PASS")


asyncio.run(main())