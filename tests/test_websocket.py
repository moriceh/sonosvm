"""Test offline du serveur WebSocket sonosvm (sans port, reader/writer bidons).

RFC 6455 : handshake 101 + Sec-WebSocket-Accept, ping→pong, close echo,
400 sans clé, journalisation des frames texte.
Répondeur de commandes : ACK subscribe/unsubscribe [header, {}], volume
group/player (schemas capturés live 2026-12-22 + aiosonos v0.5.2).
"""
import asyncio
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sonosvm.httpd import Server
from sonosvm.identity import Identity

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MASK = b"\x01\x02\x03\x04"


def frame(op: int, payload: bytes) -> bytes:
    """Frame client (masquée) RFC 6455 — 7/16-bit de longueur."""
    ln = len(payload)
    if ln < 126:
        head = bytes([0x80 | op, 0x80 | ln]) + MASK
    else:
        assert ln < 65536
        head = (bytes([0x80 | op, 0x80 | 126]) + ln.to_bytes(2, "big") + MASK)
    body = bytes(c ^ MASK[i % 4] for i, c in enumerate(payload))
    return head + body


class FakeWriter:
    def __init__(self):
        self.out = bytearray()

    def get_extra_info(self, k, default=None):
        return ("127.0.0.1", 5555) if k == "peername" else default

    def write(self, b):
        self.out.extend(b)

    async def drain(self):
        pass

    def close(self):
        pass


async def main():
    from sonosvm.device import Device
    # Device réel requis : le handshake 101 met maintenant Server (GT réel —
    # live review 20:50) via _server_hdr() qui lit dev.idn.
    srv = Server(Device(Identity(), Path(".")), Path("."))
    w = FakeWriter()
    r = asyncio.StreamReader()
    # ping(3 o) + text "subscribe#ping()" + close
    r.feed_data(frame(0x9, b"abc") + frame(0x1, b"subscribe#ping()") + frame(0x8, b""))
    r.feed_eof()
    headers = {
        "sec-websocket-key": "dGhlIHNhbXBsZSBub25jZQ==",
        "sec-websocket-version": "13",
        "upgrade": "websocket",
    }
    await srv._websocket(r, w, "/websocket/api", headers)

    out = bytes(w.out)
    # 1) handshake 101
    expect_accept = base64.b64encode(
        hashlib.sha1((headers["sec-websocket-key"] + GUID).encode()).digest()).decode()
    assert out.startswith(b"HTTP/1.1 101 Switching Protocols\r\n"), out[:60]
    assert f"Sec-WebSocket-Accept: {expect_accept}\r\n".encode() in out, "accept"
    assert b"Upgrade: websocket\r\n" in out and b"Connection: Upgrade\r\n" in out
    # GT réel (live review 20:50) : Server au handshake 101 (fw + modèle)
    assert (f"Server: Linux UPnP/1.0 Sonos/{srv.dev.idn.software_version} "
            f"({srv.dev.idn.zp_tag})\r\n").encode() in out, "Server handshake"
    hs_end = out.index(b"\r\n\r\n") + 4
    frames = bytes(out[hs_end:])
    # 2) pong echo du ping (opcode 0xA, payload abc)
    assert frames.startswith(b"\x8a\x03abc"), frames[:20].hex()
    # 3) close echo (opcode 0x8)
    assert frames.endswith(b"\x88\x00"), frames[-10:].hex()
    print("ALL OK — 101 + accept + pong + close echo")

    # sans key -> 400
    w2 = FakeWriter()
    r2 = asyncio.StreamReader()
    await srv._websocket(r2, w2, "/websocket/api", {"upgrade": "websocket"})
    assert bytes(w2.out).startswith(b"HTTP/1.1 400"), bytes(w2.out)[:40]
    print("ALL OK — sans key = 400")


def parse_frames(buf: bytes):
    """Décode des frames serveur (non masquées) → [(opcode, payload)]."""
    out, i = [], 0
    while i < len(buf):
        op = buf[i] & 0x0F
        ln = buf[i + 1] & 0x7F
        i += 2
        if ln == 126:
            ln = int.from_bytes(buf[i:i + 2], "big")
            i += 2
        elif ln == 127:
            ln = int.from_bytes(buf[i:i + 8], "big")
            i += 8
        out.append((op, buf[i:i + ln]))
        i += ln
    return out


async def main_responder():
    """Répondeur v2 — formes ground-truth Era 100 ( sondes lecture 19:11 )."""
    from sonosvm.device import Device
    idn = Identity()
    dev = Device(idn, ".")
    srv = Server(dev, Path("."))
    w = FakeWriter()
    r = asyncio.StreamReader()
    hh = "Sonos_TEST.test"
    uuid = idn.uuid
    FAKE1 = "RINCON_02000000000F01400"   # membres externes fictifs (tests)
    FAKE2 = "RINCON_02000000000E01400"

    def app_cmd(ns, command, cmd_id, **extra):
        c = {"cmdId": cmd_id, "namespace": ns, "command": command,
             "async": False, "apiVersion": 1, "householdId": hh}
        c.update(extra)
        return c

    msgs = [
        # 1) subscribe alarms (app) → ACK seul
        [app_cmd("alarms", "subscribe", "c1"), {"durationSecs": 3600}],
        # 2) subscribe groups (app) → ACK + événement groups poussé
        [app_cmd("groups", "subscribe", "c2"), {"durationSecs": 3600}],
        # 3) upnpSystemProperties.call GetString R_BrowseByFolderSort → succès
        [app_cmd("upnpSystemProperties", "call", "c3", playerId=uuid),
         {"method": "GetString",
          "input": [{"name": "VariableName", "value": "R_BrowseByFolderSort"}],
          "output": [{"name": "StringValue"}]}],
        # 4) même méthode, variable inconnue → erreur 800 (comme Era)
        [app_cmd("upnpSystemProperties", "call", "c4", playerId=uuid),
         {"method": "GetString",
          "input": [{"name": "VariableName", "value": "R_AutoUpdateWindowStart"}],
          "output": [{"name": "StringValue"}]}],
        # 5) settings.getRestrictedAdminSettings → succès restreint
        [app_cmd("settings", "getRestrictedAdminSettings", "c5", type="none"), {}],
        # 6) getGroups MA (namespace « :1 ») → payload Groups partiel
        [{"namespace": "groups:1", "command": "getGroups", "cmdId": "c6",
          "householdId": hh}, {"includeDeviceInfo": True}],
        # 7) getVolume MA groupVolume:1 (groupId dans la commande) → état
        [{"namespace": "groupVolume:1", "command": "getVolume", "cmdId": "c7",
          "groupId": dev.group_id}, {}],
        # 8) getVolume MA playerVolume:1 (playerId) → même état, autre objectType
        [{"namespace": "playerVolume:1", "command": "getVolume", "cmdId": "c8",
          "playerId": uuid}, {}],
        # 9) setVolume MA → ACK {} + état mis à jour
        [{"namespace": "groupVolume:1", "command": "setVolume", "cmdId": "c9",
          "groupId": dev.group_id}, {"volume": 42}],
        # 10) getVolume après setVolume → 42 (état partagé group/player)
        [{"namespace": "groupVolume:1", "command": "getVolume", "cmdId": "c10",
          "groupId": dev.group_id}, {}],
        # 11) setMute → ACK {} ; 12) getVolume → muted True
        [{"namespace": "groupVolume:1", "command": "setMute", "cmdId": "c11",
          "groupId": dev.group_id}, {"muted": True}],
        [{"namespace": "groupVolume:1", "command": "getVolume", "cmdId": "c12",
          "groupId": dev.group_id}, {}],
        # 13) getPlaybackStatus MA (playback:1, groupId) → IDLE ground-truth Era
        [{"namespace": "playback:1", "command": "getPlaybackStatus",
          "cmdId": "c13", "groupId": dev.group_id}, {}],
        # 14) getPlayerSettings MA (settings:1, playerId) → forme Era adaptée
        [{"namespace": "settings:1", "command": "getPlayerSettings",
          "cmdId": "c14", "playerId": uuid}, {}],
        # 15) getProtectedSettings app (.126, poll 6 s pendant l'ajout) →
        #     GT réel (live review 22/12 20:50, .214 fw86.10 + Era fw97) :
        #     globalError ERROR_NO_PERMISSION + challenge Bearer wwwAuthenticate
        #     (jamais succès+vide sans le scope admin)
        [app_cmd("settings", "getProtectedSettings", "c15", type="none"),
         {"setting": ""}],
        # 16) getProtectedAdminSettings → protectedAdminSettings
        [app_cmd("settings", "getProtectedAdminSettings", "c16", type="none"),
         {"setting": ""}],
        # 17) commande inconnue → silence
        [app_cmd("playback", "setPlayModes", "c17"), {"playModes": ["SHUFFLE"]}],
        # 18) upnpContentDirectory.call GetAlbumArtistDisplayOption (app .126,
        #     énumération de l'ajout 22/12 19:48, playerId=cible) → "WMP"
        #     (ground truth Era 19:52 sonde LECTURE SEULE)
        [app_cmd("upnpContentDirectory", "call", "c18", playerId=uuid),
         {"method": "GetAlbumArtistDisplayOption",
          "output": [{"name": "AlbumArtistDisplayOption"}]}],
        # 19) méthode CD inconnue → upnpError 800 (pattern toléré par l'app)
        #     — Browse n'est plus « inconnu » depuis MED-1 (dispatch unifié
        #     vers le handler SOAP, cas 50) ; on teste ici une méthode
        #     réellement hors catalogue SOAP ContentDirectory
        [app_cmd("upnpContentDirectory", "call", "c19", playerId=uuid),
         {"method": "GetBogusCD", "output": []}],
        # 20) upnpSystemProperties R_AudioInEncodeType → "AUTO" (Era 19:52)
        [app_cmd("upnpSystemProperties", "call", "c20", playerId=uuid),
         {"method": "GetString",
          "input": [{"name": "VariableName", "value": "R_AudioInEncodeType"}],
          "output": [{"name": "StringValue"}]}],
        # 21) localContentLibrary.getShares (household-level, pas de playerId)
        #     → sharesList vide + version stable (ground truth Era 19:52)
        [app_cmd("localContentLibrary", "getShares", "c21"), {}],
        # 22) musicServiceAccounts.getPreferredMusicServiceAccount → SILENCE
        #     (forme « aucun compte lié » inconnue — voir commentaire httpd.py)
        [app_cmd("musicServiceAccounts", "getPreferredMusicServiceAccount",
                 "c22"), {}],
        # 23) subscribe devices (app, household-level) → ACK + événement
        #     localDevices poussé (ground truth Era 20:17, frame 3)
        [app_cmd("devices", "subscribe", "c23"), {"durationSecs": 3600}],
        # 24) subscribe zones → ACK + 2 événements zones:[] (frames 5-6)
        [app_cmd("zones", "subscribe", "c24"), {"durationSecs": 3600}],
        # 25) subscribe upnpAlarmClock (playerId, PAS de householdId — forme
        #     réelle .126) → ACK upnpResponse GENA + event upnpEvent (frames 7-8)
        [{"cmdId": "c25", "namespace": "upnpAlarmClock", "command": "subscribe",
          "async": False, "apiVersion": 1, "playerId": uuid},
         {"durationSecs": 3600}],
        # 26) upnpDeviceProperties.call GetAutoplayRoomUUID (forme exacte
        #     .126 20:26:56, Source LINEIN0) → RoomUUID défaut + écho Source
        #     (ground truth Era 20:33, sonde LECTURE SEULE)
        [app_cmd("upnpDeviceProperties", "call", "c26", playerId=uuid),
         {"method": "GetAutoplayRoomUUID",
          "input": [{"name": "Source", "value": "LINEIN0"}],
          "output": [{"name": "RoomUUID"}]}],
        # 27) GetZoneInfo → 10 sorties (catalogue n75.java, app 92.01.7)
        [app_cmd("upnpDeviceProperties", "call", "c27", playerId=uuid),
         {"method": "GetZoneInfo",
          "output": [{"name": n} for n in
                     ("SerialNumber", "SoftwareVersion", "DisplaySoftwareVersion",
                      "HardwareVersion", "IPAddress", "MACAddress",
                      "CopyrightInfo", "ExtraInfo", "HTAudioIn", "Flags")]}],
        # 28) GetLEDState → défaut VM « On »
        [app_cmd("upnpDeviceProperties", "call", "c28", playerId=uuid),
         {"method": "GetLEDState", "output": [{"name": "CurrentLEDState"}]}],
        # 29) SetLEDState Off → ACK result:0 SANS parameters (i4l.java :
        #     le chemin Set n'en extrait pas)
        [app_cmd("upnpDeviceProperties", "call", "c29", playerId=uuid),
         {"method": "SetLEDState",
          "input": [{"name": "DesiredLEDState", "value": "Off"}]}],
        # 30) GetLEDState → « Off » (persistance mémoire du Set)
        [app_cmd("upnpDeviceProperties", "call", "c30", playerId=uuid),
         {"method": "GetLEDState", "output": [{"name": "CurrentLEDState"}]}],
        # 31) SetAutoplayVolume LINEIN1 Volume 33 → ACK
        [app_cmd("upnpDeviceProperties", "call", "c31", playerId=uuid),
         {"method": "SetAutoplayVolume",
          "input": [{"name": "Source", "value": "LINEIN1"},
                    {"name": "Volume", "value": 33}]}],
        # 32) GetAutoplayVolume LINEIN1 → « 33 » + écho Source (par Source :
        #     LINEIN0 reste au défaut « 0 »)
        [app_cmd("upnpDeviceProperties", "call", "c32", playerId=uuid),
         {"method": "GetAutoplayVolume",
          "input": [{"name": "Source", "value": "LINEIN1"}],
          "output": [{"name": "CurrentVolume"}]}],
        # 33) méthode inconnue → upnpError 800 (pattern WS toléré par l'app)
        [app_cmd("upnpDeviceProperties", "call", "c33", playerId=uuid),
         {"method": "GetBogusXYZ", "output": [{"name": "Whatever"}]}],
        # 34) systemTime.getTimeZoneInfo (app .126 22/12 20:38:22 → notre
        #     silence = « Unable to get timezone null » logcat) → ground
        #     truth ZP120 .214 fw 86.10 (sonde 22/12 20:41, LECTURE SEULE)
        [app_cmd("systemTime", "getTimeZoneInfo", "c34"), {}],
        # 35) systemTime.setTimeZoneInfo (UI réglages ; POST cloud uniquement
        #     côté app) → pas de ground truth device-side → silence
        [app_cmd("systemTime", "setTimeZoneInfo", "c35"), {}],
        # 36) groups.modifyGroupMembers AU coordinateur (VM) — API aiosonos
        #     0.5.2 (docs.sonos.com/reference/groups-modifygroupmembers) :
        #     ajout d'un membre externe (mock discovery+SOAP BGCAS plus bas)
        #     → GroupInfo 2 players, coordinateur VM
        [app_cmd("groups", "modifyGroupMembers", "c36", groupId=dev.group_id),
         {"playerIdsToAdd": [FAKE1], "playerIdsToRemove": []}],
        # 37) même commande sur un groupId inconnu → silence (rien d'inventé)
        [app_cmd("groups", "modifyGroupMembers", "c37",
                 groupId="RINCON_DEADBEEF000001400:1"),
         {"playerIdsToAdd": [], "playerIdsToRemove": []}],
        # 38) setGroupMembers [soi] → liste remplacée (FAKE1 retiré, pas de
        #     join — soi seul), gid inchangé
        [app_cmd("groups", "setGroupMembers", "c38", groupId=dev.group_id),
         {"playerIds": [uuid]}],
        # 39) createGroup (VM coordinatrice) → NOUVEAU gid uuid:numeric +
        #     2 players (FAKE2 joint via mock BGCAS)
        [app_cmd("groups", "createGroup", "c39"),
         {"playerIds": [uuid, FAKE2]}],
        # 40) upnpDeviceProperties.call EnterConfigMode — wizard TrueRoom
        #     (k48.java l.149 : Mode="trueroom", Options="volume=", output
        #     NULL) → result:0 SEUL, pas de parameters (HIGH-2 review)
        [app_cmd("upnpDeviceProperties", "call", "c40", playerId=uuid),
         {"method": "EnterConfigMode",
          "input": [{"name": "Mode", "value": "trueroom"},
                    {"name": "Options", "value": "volume="}],
          "output": None}],
        # 41) ExitConfigMode (k48.java l.201 : Options="success=", output
        #     NULL) → result:0 SEUL
        [app_cmd("upnpDeviceProperties", "call", "c41", playerId=uuid),
         {"method": "ExitConfigMode",
          "input": [{"name": "Options", "value": "success="}],
          "output": None}],
        # --- MED-1 : `call` upnp* unifié (12 namespaces restaient
        #     SILENCIEUX — ENDPOINT_REVIEW_STATIC.md §4.3 gap 1) ----------
        # 42) upnpAVTransport.call GetTransportInfo → dispatch vers le
        #     handler SOAP AVTransport :1400 (play/stop = constantes muse
        #     les plus probables à être appelées par l'app)
        [app_cmd("upnpAVTransport", "call", "c42", playerId=uuid),
         {"method": "GetTransportInfo",
          "output": [{"name": "CurrentTransportState"},
                     {"name": "CurrentTransportStatus"},
                     {"name": "CurrentSpeed"}]}],
        # 43) upnpAVTransport.call Play → result:0 SANS parameters (pattern
        #     Set/sans args out — GT DeviceProperties Set + q4l.java)
        [app_cmd("upnpAVTransport", "call", "c43", playerId=uuid),
         {"method": "Play", "input": [{"name": "Speed", "value": "1"}],
          "output": None}],
        # 44) upnpAVTransport.call méthode inconnue → upnpError 800 (GT WS)
        [app_cmd("upnpAVTransport", "call", "c44", playerId=uuid),
         {"method": "BogusXYZ", "output": [{"name": "X"}]}],
        # 45) upnpRenderingControl.call GetVolume → état partagé player
        #     (volume 42 posé par c9 setVolume groupVolume)
        [app_cmd("upnpRenderingControl", "call", "c45", playerId=uuid),
         {"method": "GetVolume",
          "input": [{"name": "InstanceID", "value": 0}],
          "output": [{"name": "CurrentVolume"}]}],
        # 46) upnpHTControl.call → 800 : service ABSENT du serviceList
        #     ZP120 fw86 (LOW-9) → handle_control 401 → 800 WS (honnête)
        [app_cmd("upnpHTControl", "call", "c46", playerId=uuid),
         {"method": "GetHTSatellites", "output": [{"name": "X"}]}],
        # 47) upnpSystemProperties.call SetString (GetString gardé par sa
        #     branche dédiée) → persistance mémoire + result:0 sans params
        [app_cmd("upnpSystemProperties", "call", "c47", playerId=uuid),
         {"method": "SetString",
          "input": [{"name": "VariableName", "value": "R_TestMED1"},
                    {"name": "StringValue", "value": "42"}],
          "output": None}],
        # 48) upnpConnectionManager.call GetProtocolInfo → args out SOAP
        [app_cmd("upnpConnectionManager", "call", "c48", playerId=uuid),
         {"method": "GetProtocolInfo",
          "output": [{"name": "Source"}, {"name": "Sink"}]}],
        # 49) upnpQueue.call GetQueueLockState → "false"
        [app_cmd("upnpQueue", "call", "c49", playerId=uuid),
         {"method": "GetQueueLockState",
          "output": [{"name": "Locked"}]}],
        # 50) upnpContentDirectory.call Browse (avant MED-1 : 800 par
        #     défaut) → handler SOAP ContentDirectory, file vide
        [app_cmd("upnpContentDirectory", "call", "c50", playerId=uuid),
         {"method": "Browse",
          "input": [{"name": "ObjectID", "value": f"x-rincon-queue:{uuid}"},
                    {"name": "Flag", "value": "123"}],
          "output": [{"name": "Result"}, {"name": "NumberReturned"},
                     {"name": "TotalMatches"}, {"name": "UpdateID"}]}],
        # 51) upnpVirtualLineIn.call GetProperties → TransportState "NULL"
        [app_cmd("upnpVirtualLineIn", "call", "c51", playerId=uuid),
         {"method": "GetProperties",
          "output": [{"name": "TransportState"}]}],
    ]
    # mocks c36-c39 : discovery (toute cible « trouvée ») + SOAP BGCAS → 200.
    # _group_join fait `from . import soap` puis résout soap.post_soap AU
    # call time → patch de l'attribut module suffisant.
    import sonosvm.soap as soap_mod

    class FakeDisc:
        async def locate(self, uid):
            return "http://127.0.0.1:9/device.xml"

    dev._discovery = FakeDisc()
    _real_post_soap = soap_mod.post_soap

    async def _fake_post_soap(*a, **k):
        _fake_post_soap.calls.append(a[2])   # action SOAP
        return {}, 200

    _fake_post_soap.calls = []
    soap_mod.post_soap = _fake_post_soap
    gid0 = dev.group_id      # gid standalone d'origine (c39 le changera)
    r.feed_data(b"".join(frame(0x1, json.dumps(m).encode()) for m in msgs)
                + frame(0x8, b""))
    r.feed_eof()
    headers = {"sec-websocket-key": "dGhlIHNhbXBsZSBub25jZQ==",
               "sec-websocket-version": "13", "upgrade": "websocket"}
    await srv._websocket(r, w, "/websocket/api", headers)
    soap_mod.post_soap = _real_post_soap   # restore le patch c36-c39
    dev.group_id = gid0   # c39 (createGroup) a changé le gid — restauré pour
    #                     les assertions qui référencent le gid standalone
    out = bytes(w.out)
    hs_end = out.index(b"\r\n\r\n") + 4
    frames = [json.loads(p) for op, p in parse_frames(out[hs_end:]) if op == 0x1]
    assert len(frames) == 52, f"attendu 52 réponses, obtenu {len(frames)}"

    # 1) ACK subscribe alarms — forme Era : type "none", payload {}
    h, p = frames[0]
    assert p == {} and h == {"namespace": "alarms", "householdId": hh,
                             "locationId": idn.location_id,
                             "response": "subscribe", "success": True,
                             "type": "none", "cmdId": "c1"}, h

    # 2) ACK groups + événement groups (header name/type, payload complet)
    h2, p2 = frames[1]
    assert h2["cmdId"] == "c2" and h2["type"] == "none" and p2 == {}
    ev_h, ev_p = frames[2]
    assert ev_h == {"namespace": "groups", "householdId": hh,
                    "locationId": idn.location_id, "name": "groups",
                    "type": "groups"}, ev_h
    assert ev_p["_objectType"] == "groups" and "partial" not in ev_p
    g = ev_p["groups"][0]
    # dict EXACT : PAS de playbackState dans l'événement subscribe groups
    # (GT réel — seul le payload getGroups l'a, live review 20:50)
    assert g == {"_objectType": "group", "id": dev.group_id,
                 "name": idn.zone_name, "coordinatorId": uuid,
                 "playerIds": [uuid]}, g
    pl = ev_p["players"][0]
    assert pl["id"] == uuid and pl["isUnregistered"] is False
    assert pl["zoneInfo"]["members"][0]["state"]["disconnected"] is False
    assert pl["devices"][0]["serialNumber"].startswith(idn.mac.replace(":", "-"))
    # deviceInfo fw 86 complet (ground-truth .214 ZP120 fw 86.10, sonde 19:20)
    d2 = pl["devices"][0]
    assert d2["model"] == idn.zp_tag, f"fw 86 : tag COMPLET, obtenu {d2['model']}"
    assert d2["color"] == "White" and d2["hwVersion"] == "1.17.3.1-2.1"
    # deviceFeatures GT — re-sonde .214 (ZP120 fw 86.10, 22/12 21:00) :
    # 18 features matérielles Connect:Amp (l'ancienne « absente en fw 86 »
    # venait d'une capture tronquée — revue live 20:49 la contredit)
    df = d2["deviceFeatures"]
    assert len(df) == 18 and df[0] == {"_objectType": "feature",
                                       "name": "SUB_OUT"}, df[:2]
    assert df[-1] == {"_objectType": "feature",
                      "name": "LACKS_HI_RES_MUSIC"}, df[-1]
    assert d2["versions"]["trueplaySDK"] == ["6"]
    assert d2["versions"]["audioTxProtocol"] == [3]
    assert d2["versions"]["htAudioTxProtocol"] == [7]
    assert len(d2["capabilities"]) == 4 and "AUDIO_CLIP" in d2["capabilities"]
    assert d2["capabilities"] == pl["capabilities"], "player/device cohérents"

    # 3) upnpResponse Tracknum result 0, playerId echoé
    h3, p3 = frames[3]
    assert h3["type"] == "upnpResponse" and h3["success"] is True
    assert h3["playerId"] == uuid and h3["cmdId"] == "c3"
    assert p3 == {"_objectType": "upnpResponse", "result": 0,
                  "parameters": [{"_objectType": "upnpParameter",
                                  "secure": False, "name": "StringValue",
                                  "value": "Tracknum"}]}, p3

    # 4) upnpError 800 (comportement Era pour variable inconnue)
    h4, p4 = frames[4]
    assert h4["success"] is False and h4["type"] == "upnpError" and h4["cmdId"] == "c4"
    assert p4 == {"_objectType": "upnpError", "errorCode": "ERROR_COMMAND_FAILED",
                  "reason": "Upnp command failed with return code 800",
                  "result": 800}, p4

    # 5) restrictedAdminSettings (hhSwgenState auto:<swGen>, museHHName défaut)
    h5, p5 = frames[5]
    assert h5["type"] == "restrictedAdminSettings" and h5["success"] is True
    assert p5["_objectType"] == "restrictedAdminSettings"
    assert p5["hhSwgenState"] == f"auto:{idn.sw_generation}"
    assert p5["museHHName"] == "Sonos" and p5["autoUpdatesEnabled"] is False

    # 6) getGroups → Groups (namespace echoé « groups:1 » ; GT live review
    # 20:50 : header type « groups » + playbackState par groupe)
    h6, p6 = frames[6]
    assert h6["namespace"] == "groups:1" and h6["success"] is True
    assert h6["type"] == "groups", h6
    assert p6["_objectType"] == "groups" and "partial" not in p6
    assert p6["groups"][0]["id"] == dev.group_id
    assert p6["groups"][0]["playbackState"] == "PLAYBACK_STATE_IDLE"

    # 7) getVolume groupVolume:1 — état Player défaut (25/False), groupId echoé.
    # La commande MA ne porte PAS householdId → le header répond avec celui de
    # l'identité (comportement correct : le device répond SON foyer).
    h7, p7 = frames[7]
    assert h7 == {"namespace": "groupVolume:1",
                  "householdId": idn.muse_household_id,
                  "locationId": idn.location_id, "groupId": dev.group_id,
                  "cmdId": "c7", "response": "getVolume", "success": True,
                  "type": "groupVolume"}, h7
    assert p7 == {"_objectType": "groupVolume", "fixed": False,
                  "muted": False, "volume": 25}, p7

    # 8) getVolume playerVolume:1 — playerId echoé, autre objectType
    h8, p8 = frames[8]
    assert h8["playerId"] == uuid and h8["type"] == "playerVolume"
    assert p8 == {"_objectType": "playerVolume", "fixed": False,
                  "muted": False, "volume": 25}, p8

    # 9) setVolume → ACK {} type none (pattern subscribe observé)
    h9, p9 = frames[9]
    assert h9["response"] == "setVolume" and h9["success"] is True
    assert h9["type"] == "none" and p9 == {} and h9["cmdId"] == "c9"

    # 10) getVolume après setVolume(42) → état partagé group/player
    h10, p10 = frames[10]
    assert p10["volume"] == 42 and p10["muted"] is False, p10

    # 11/12) setMute ACK {} puis getVolume muted True
    h11, p11 = frames[11]
    assert h11["response"] == "setMute" and h11["success"] is True and p11 == {}
    h12, p12 = frames[12]
    assert p12["muted"] is True and p12["volume"] == 42, p12

    # 13) playbackStatus IDLE — forme Era complète (playModes._objectType
    # « playMode » SINGULIER = valeur terrain ; previousItemId omis : device
    # jamais joué ; sourceIsLanSwappable=False = GT ZP120 fw86.10, live 20:50)
    h15, p15 = frames[13]
    assert h15["type"] == "playbackStatus" and h15["success"] is True
    assert h15["groupId"] == dev.group_id and h15["cmdId"] == "c13"
    assert p15["_objectType"] == "playbackStatus"
    assert p15["playbackState"] == "PLAYBACK_STATE_IDLE"
    assert p15["isDucking"] is False and p15["positionMillis"] == 0
    assert p15["playModes"] == {"_objectType": "playMode", "repeat": False,
                                "repeatOne": False, "shuffle": False,
                                "crossfade": False}
    apa = p15["availablePlaybackActions"]
    assert apa["_objectType"] == "playbackAction"
    assert apa["canPlay"] is True and apa["canStop"] is True
    assert apa["canPause"] is False and apa["canSkip"] is False
    assert "previousItemId" not in p15
    assert p15["sourceIsLanSwappable"] is False  # GT ZP120 (Era fw97 : true)

    # 14) playerSettings — roomName identité, lineIn/eq/homeTheater présents,
    # voice OMITTED (clé propre à l'ère/fw97 à micro — GT : le vrai ZP120 ne
    # l'émet pas) ; bluetoothPolicy = préfixe GT confirmé (MED-10 : vrai ZP120
    # fw86.10 l'émet, capture tronquée → sous-champs UNKNOWN non inventés)
    h16, p16 = frames[14]
    assert h16["type"] == "playerSettings" and h16["playerId"] == uuid
    assert p16["_objectType"] == "playerSettings"
    assert p16["roomName"] == idn.zone_name
    assert p16["volumeMode"] == "VARIABLE" and p16["volumeScalingFactor"] == 1.0
    assert p16["lineIn"] == {"_objectType": "lineInSettings",
                             "sourceLatency": 75, "instanceId": "0"}
    assert p16["eq"] == {"_objectType": "eqSettings", "treble": 0,
                         "bass": 0, "loudness": False}
    assert "voice" not in p16
    # MED-10 : préfixe GT confirmé (clé @0xbc74e4 + valeur @0xc04c18 binaires
    # fw86.0 ; capture ZP120 fw86.10 tronquée après l'objet → sous-champs sans GT)
    assert p16["bluetoothPolicy"] == {"_objectType": "bluetoothPolicySettings"}

    # 15) getProtectedSettings — l'app (.126) la poll 6 s pendant l'ajout ; le
    # silence faisait piétiner la session puis la couper (device disparait).
    # GT réel (live review 22/12 20:50) : globalError ERROR_NO_PERMISSION +
    # challenge wwwAuthenticate capturé tel quel — jamais succès+vide.
    h17, p17 = frames[15]
    assert h17 == {"namespace": "settings", "householdId": hh,
                   "locationId": idn.location_id,
                   "response": "getProtectedSettings", "success": False,
                   "type": "globalError", "cmdId": "c15"}, h17
    assert p17 == {"errorCode": "ERROR_NO_PERMISSION",
                   "wwwAuthenticate":
                       "Bearer realm=\"service\",error=\"insufficient_scope\","
                       "error_description=\"Permissions are insufficient\""}, p17

    # 16) getProtectedAdminSettings → protectedAdminSettings
    h18, p18 = frames[16]
    assert h18["type"] == "protectedAdminSettings" and h18["success"] is True
    assert h18["cmdId"] == "c16"
    assert p18 == {"_objectType": "protectedAdminSettings"}, p18

    # 18) upnpContentDirectory.call GetAlbumArtistDisplayOption → "WMP"
    h19, p19 = frames[17]
    assert h19 == {"namespace": "upnpContentDirectory", "householdId": hh,
                   "locationId": idn.location_id, "playerId": uuid,
                   "response": "call", "success": True, "type": "upnpResponse",
                   "cmdId": "c18"}, h19
    assert p19 == {"_objectType": "upnpResponse", "result": 0,
                   "parameters": [{"_objectType": "upnpParameter",
                                   "secure": False,
                                   "name": "AlbumArtistDisplayOption",
                                   "value": "WMP"}]}, p19

    # 19) méthode CD inconnue → upnpError 800 (comme les propriétés inconnues)
    h20, p20 = frames[18]
    assert h20["success"] is False and h20["type"] == "upnpError"
    assert h20["cmdId"] == "c19"
    assert p20 == {"_objectType": "upnpError",
                   "errorCode": "ERROR_COMMAND_FAILED",
                   "reason": "Upnp command failed with return code 800",
                   "result": 800}, p20

    # 20) R_AudioInEncodeType → "AUTO" (valeur Era 19:52)
    h21, p21 = frames[19]
    assert h21["type"] == "upnpResponse" and h21["success"] is True
    assert h21["cmdId"] == "c20"
    assert p21["parameters"] == [{"_objectType": "upnpParameter",
                                  "secure": False, "name": "StringValue",
                                  "value": "AUTO"}], p21

    # 21) getShares → sharesList vide + version stable b64(sha256)
    h22, p22 = frames[20]
    assert h22 == {"namespace": "localContentLibrary", "householdId": hh,
                   "locationId": idn.location_id, "response": "getShares",
                   "success": True, "type": "sharesList", "cmdId": "c21"}, h22
    assert p22["_objectType"] == "sharesList" and p22["shares"] == []
    assert p22["version"] == base64.b64encode(
        hashlib.sha256(b"sonosvm-shares-v1").digest()).decode(), p22

    # 23) subscribe devices → ACK {} puis event localDevices (Era frame 3)
    h23, p23 = frames[21]
    assert h23 == {"namespace": "devices", "householdId": hh,
                   "locationId": idn.location_id,
                   "response": "subscribe", "success": True,
                   "type": "none", "cmdId": "c23"}, h23
    assert p23 == {}
    eh, ep = frames[22]
    assert eh == {"namespace": "devices", "householdId": hh,
                  "locationId": idn.location_id,
                  "name": "localDevices", "type": "localDevices"}, eh
    assert ep["_objectType"] == "localDevices"
    assert len(ep["devices"]) == 1 and ep["devices"][0]["id"] == uuid
    d23 = ep["devices"][0]
    assert ":1443/websocket/api" in d23["websocketUrl"], d23["websocketUrl"]
    assert len(d23["deviceFeatures"]) == 18, \
        "GT .214 re-sonde 21:00 : 18 features matérielles"
    assert ep["vanishedDevices"] == [] and ep["quarantinedDevices"] == []

    # 24) subscribe zones → ACK + activeZonesChange + zoneDefinitionsChange
    h24, p24 = frames[23]
    assert h24["type"] == "none" and h24["cmdId"] == "c24" and p24 == {}
    z1h, z1p = frames[24]
    assert z1h == {"namespace": "zones", "householdId": hh,
                   "locationId": idn.location_id,
                   "name": "activeZonesChange",
                   "type": "activeZonesChange"}, z1h
    assert z1p == {"_objectType": "activeZonesChange", "zones": []}
    z2h, z2p = frames[25]
    assert z2h["name"] == "zoneDefinitionsChange"
    assert z2h["type"] == "zoneDefinitionsChange"
    assert z2p == {"_objectType": "zoneDefinitionsChange", "zones": []}

    # 25) subscribe upnpAlarmClock → ACK upnpResponse GENA + upnpEvent
    h25, p25 = frames[26]
    assert h25["type"] == "upnpResponse" and h25["success"] is True
    assert h25["cmdId"] == "c25" and h25["playerId"] == uuid
    # la cmd réelle n'a PAS de householdId → repli sur celui de l'identité
    assert h25["householdId"] == idn.muse_household_id, h25
    assert p25["_objectType"] == "upnpResponse" and p25["parameters"] == []
    assert p25["result"] == 0 and p25["subscriptionDurationSecs"] == 3600
    # GT réel : compteur SÉQUENTIEL « _sub<10 chiffres> » (partagé GENA :1400)
    assert re.fullmatch(rf"uuid:{re.escape(uuid)}_sub\d{{10}}",
                        p25["logicalSID"]), p25["logicalSID"]
    uh, up = frames[27]
    assert uh == {"namespace": "upnpAlarmClock",
                  "householdId": idn.muse_household_id,
                  "locationId": idn.location_id, "playerId": uuid,
                  "name": "alarmClock", "type": "upnpEvent"}, uh
    assert up["_objectType"] == "upnpEvent" and up["eventKey"] == 0
    assert up["logicalSID"] == p25["logicalSID"]
    xml25 = base64.b64decode(up["body"]).decode()
    assert xml25.startswith(
        '<e:propertyset xmlns:e="urn:schemas-upnp-org:event-1-0">'), xml25[:80]
    assert f"<AlarmListVersion>{uuid}:0</AlarmListVersion>" in xml25
    assert "<TimeFormat>INV</TimeFormat>" in xml25
    assert "<DateFormat>INV</DateFormat>" in xml25

    # 26) GetAutoplayRoomUUID → RoomUUID (défaut = notre uuid) + écho Source
    h26, p26 = frames[28]
    assert h26["type"] == "upnpResponse" and h26["success"] is True
    assert h26["cmdId"] == "c26" and h26["playerId"] == uuid
    assert p26 == {"_objectType": "upnpResponse", "result": 0,
                   "parameters": [
                       {"_objectType": "upnpParameter", "secure": False,
                        "name": "RoomUUID", "value": uuid},
                       {"_objectType": "upnpParameter", "secure": False,
                        "name": "Source", "value": "LINEIN0"}]}, p26

    # 27) GetZoneInfo → 10 paramètres, formes Era 20:33-20:34 (sonde LECTURE SEULE)
    h27, p27 = frames[29]
    assert p27["result"] == 0 and len(p27["parameters"]) == 10
    zvals = {x["name"]: x["value"] for x in p27["parameters"]}
    assert zvals["SerialNumber"].startswith(idn.mac.replace(":", "-"))
    assert zvals["SoftwareVersion"] == idn.software_version
    assert zvals["HardwareVersion"] == "1.17.3.1-2.1"
    assert zvals["MACAddress"] == idn.mac and zvals["IPAddress"] == idn.host
    assert zvals["CopyrightInfo"].startswith("©")
    assert zvals["ExtraInfo"] == "" and zvals["HTAudioIn"] == "0"
    assert zvals["Flags"] == "0"

    # 28/29/30) LED : défaut On → Set Off → Get reflète Off (persistance)
    h28, p28 = frames[30]
    assert p28["parameters"][0]["name"] == "CurrentLEDState"
    assert p28["parameters"][0]["value"] == "On"
    h29, p29 = frames[31]
    assert h29["cmdId"] == "c29" and h29["type"] == "upnpResponse"
    assert p29 == {"_objectType": "upnpResponse", "result": 0}, p29
    h30, p30 = frames[32]
    assert p30["parameters"][0]["name"] == "CurrentLEDState"
    assert p30["parameters"][0]["value"] == "Off"

    # 31/32) autoplay PAR Source : LINEIN1=33 posé, écho Source, LINEIN0 intact
    h31, p31 = frames[33]
    assert p31 == {"_objectType": "upnpResponse", "result": 0}, p31
    h32, p32 = frames[34]
    assert p32["parameters"][0]["name"] == "CurrentVolume"
    assert p32["parameters"][0]["value"] == "33"
    assert p32["parameters"][1]["name"] == "Source"
    assert p32["parameters"][1]["value"] == "LINEIN1"

    # 33) méthode inconnue → upnpError 800
    h33, p33 = frames[35]
    assert h33["success"] is False and h33["type"] == "upnpError"
    assert p33["result"] == 800 and h33["cmdId"] == "c33"

    # 34) systemTime.getTimeZoneInfo — ground truth ZP120 .214 fw 86.10
    #     (sonde 22/12 20:41, LECTURE SEULE, authorization user) : header
    #     type « timeZoneInfo » + payload {id:27, autoAdjustDST:true}. Le
    #     cas 35 (setTimeZoneInfo) → silence : pas de frames[37] (l'assert
    #     de compte le vérifie).
    h34, p34 = frames[36]
    assert h34 == {"namespace": "systemTime", "householdId": hh,
                   "locationId": idn.location_id,
                   "response": "getTimeZoneInfo", "success": True,
                   "type": "timeZoneInfo", "cmdId": "c34"}, h34
    assert p34 == {"_objectType": "timeZoneInfo", "id": 27,
                   "autoAdjustDST": True}, p34

    # 36) modifyGroupMembers (mock BGCAS 200) → GroupInfo : coordinateur VM
    #     en tête, FAKE1 ajouté ; header echo groupId + type groupInfo.
    #     Le cas 37 (groupId inconnu) → silence : vérifié par le compte.
    h36, p36 = frames[37]
    assert h36 == {"namespace": "groups", "householdId": hh,
                   "locationId": idn.location_id, "groupId": gid0,
                   "cmdId": "c36", "response": "modifyGroupMembers",
                   "success": True, "type": "groupInfo"}, h36
    assert p36 == {"_objectType": "groupInfo",
                   "group": {"_objectType": "group", "id": gid0,
                             "name": idn.zone_name,
                             "coordinatorId": uuid,
                             "playerIds": [uuid, FAKE1]}}, p36

    # 38) setGroupMembers [soi] → liste remplacée (FAKE1 retiré), gid inchangé
    h38, p38 = frames[38]
    assert h38["cmdId"] == "c38" and h38["type"] == "groupInfo" \
        and h38["success"] is True, h38
    assert p38["group"]["playerIds"] == [uuid], p38
    assert p38["group"]["id"] == gid0, p38

    # 39) createGroup → NOUVEAU gid uuid:numeric, VM coordinatrice, FAKE2 joint
    h39, p39 = frames[39]
    assert h39["cmdId"] == "c39" and h39["type"] == "groupInfo", h39
    g39 = p39["group"]
    assert g39["id"] != gid0 and g39["id"].startswith(uuid + ":"), g39
    assert g39["coordinatorId"] == uuid, g39
    assert g39["playerIds"] == [uuid, FAKE2], g39
    # verbe BGCAS (le seul join utilisé) ×2 (FAKE1 c36 + FAKE2 c39)
    assert _fake_post_soap.calls == ["BecomeGroupCoordinatorAndSource"] * 2, \
        _fake_post_soap.calls

    # 40/41) Enter/ExitConfigMode → ACK result:0 SANS parameters (k48.java :
    #        output null = wizard TrueRoom ; le « output: None » du fil prouve
    #        aussi que le parsing input/output tolère NULL)
    h40, p40 = frames[40]
    assert h40["cmdId"] == "c40" and h40["type"] == "upnpResponse", h40
    assert p40 == {"_objectType": "upnpResponse", "result": 0}, p40
    h41, p41 = frames[41]
    assert h41["cmdId"] == "c41" and h41["type"] == "upnpResponse", h41
    assert p41 == {"_objectType": "upnpResponse", "result": 0}, p41

    # --- MED-1 : `call` upnp* unifié (c42-c51, frames[42]-frames[51]) -----
    # 42) upnpAVTransport GetTransportInfo → args out du handler SOAP
    #     (état STOPPED par défaut — c43 Play vient APRÈS)
    h42, p42 = frames[42]
    assert h42["type"] == "upnpResponse" and h42["success"] is True
    assert h42["cmdId"] == "c42" and p42["result"] == 0
    assert [(x["name"], x["value"]) for x in p42["parameters"]] == [
        ("CurrentTransportState", "STOPPED"),
        ("CurrentTransportStatus", "OK"), ("CurrentSpeed", "1")], p42

    # 43) Play → result:0 SANS clé parameters (handler sans args out)
    h43, p43 = frames[43]
    assert h43["cmdId"] == "c43" and h43["type"] == "upnpResponse"
    assert p43 == {"_objectType": "upnpResponse", "result": 0}, p43

    # 44) méthode inconnue AVTransport → upnpError 800 (GT WS Era ×2)
    h44, p44 = frames[44]
    assert h44["success"] is False and h44["type"] == "upnpError"
    assert p44["result"] == 800 and h44["cmdId"] == "c44"

    # 45) upnpRenderingControl GetVolume → état partagé player (42 = c9)
    h45, p45 = frames[45]
    assert p45["result"] == 0
    assert p45["parameters"] == [{"_objectType": "upnpParameter",
                                  "secure": False, "name": "CurrentVolume",
                                  "value": "42"}], p45

    # 46) upnpHTControl → 800 : service absent du serviceList ZP120 (LOW-9)
    h46, p46 = frames[46]
    assert h46["success"] is False and p46["result"] == 800
    assert h46["cmdId"] == "c46"

    # 47) upnpSystemProperties SetString (GetString gardé par branche
    #     dédiée) → persistance + result:0 sans parameters
    h47, p47 = frames[47]
    assert h47["cmdId"] == "c47" and h47["type"] == "upnpResponse"
    assert p47 == {"_objectType": "upnpResponse", "result": 0}, p47
    assert dev._sysprops.get("R_TestMED1") == "42"

    # 48) upnpConnectionManager GetProtocolInfo → Source + Sink
    h48, p48 = frames[48]
    assert [x["name"] for x in p48["parameters"]] == ["Source", "Sink"]
    assert p48["parameters"][1]["value"].startswith("x-rincon-mp3radio:")

    # 49) upnpQueue GetQueueLockState → "false"
    h49, p49 = frames[49]
    assert p49["parameters"][0]["value"] == "false" and h49["cmdId"] == "c49"

    # 50) upnpContentDirectory Browse (file vide) → 4 args out SOAP CD
    h50, p50 = frames[50]
    assert p50["result"] == 0 and h50["cmdId"] == "c50"
    n50 = {x["name"]: x["value"] for x in p50["parameters"]}
    assert n50["NumberReturned"] == "0" and n50["TotalMatches"] == "0"
    assert n50["Result"].startswith("<DIDL-Lite"), n50["Result"][:60]

    # 51) upnpVirtualLineIn GetProperties → TransportState "NULL"
    h51, p51 = frames[51]
    assert p51["parameters"][0]["name"] == "TransportState"
    assert p51["parameters"][0]["value"] == "NULL" and h51["cmdId"] == "c51"

    print("ALL OK — répondeur v2 : ACK+evento groups, upnp 0/800, settings, "
          "getGroups, volume get/set/mute, playback IDLE, playerSettings, "
          "protectedSettings, deviceInfo fw86, CD call WMP/800, "
          "R_AudioInEncodeType AUTO, sharesList vide, silences (inconnu, "
          "musicServiceAccounts sans compte), localDevices, zones ×2, "
          "upnpAlarmClock GENA+event, partial retiré, upnpDeviceProperties "
          "(autoplay/LED/ZoneInfo Get+Set, écho Source, 800, "
          "Enter/ExitConfigMode result:0), "
          "systemTime.getTimeZoneInfo id27/DST + silence setTimeZoneInfo, "
          "groups modify/set/create → groupInfo (BGCAS ×2) + silence "
          "groupId inconnu, MED-1 call upnp* unifié ×10 (AVTransport "
          "Get/Play/800, RC volume partagé, HTControl absent 800, "
          "SetString, ConnManager, Queue, CD Browse, VirtualLineIn)")


async def main_rest():
    """Facade REST v1 /api/v1 — ground truth Era fw 97 (sonde 20:33,
    LECTURE SEULE) : POST /players/{pid}/{ns} = UPnP over JSON ; méthode
    inconnue → HTTP 499 + upnpError 401 ; GET devices/registration →
    RegistrationState."""
    from sonosvm.device import Device
    idn = Identity()
    dev = Device(idn, ".")
    srv = Server(dev, Path("."))
    pid = idn.uuid

    # 1) POST upnpZoneGroupTopology CheckForUpdate (wizard gwb.java l.564 ;
    #    observé 22/12 20:28:24 vers notre VM → ancien 404 = wizard bloqué)
    body = json.dumps({"method": "CheckForUpdate",
                       "input": [{"name": "UpdateType", "value": "Software"},
                                 {"name": "CachedOnly", "value": "false"},
                                 {"name": "Version", "value": ""}],
                       "output": [{"name": "UpdateItem"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpZoneGroupTopology", {}, body)
    assert code == 200, code
    pay = json.loads(resp)
    assert pay["_objectType"] == "upnpResponse" and pay["result"] == 0
    ui = pay["parameters"][0]
    assert ui["name"] == "UpdateItem" and ui["secure"] is False
    # Device.java (~l.3224) : ManifestURL vide → « no manifestURL » → null =
    # PAS de mise à jour → le wizard continue (JAMAIS de version annoncée >
    # la nôtre : hors-ligne, le téléchargement échouerait)
    assert 'ManifestURL=""' in ui["value"], ui["value"]
    assert "urn:schemas-rinconnetworks-com:update-1-0" in ui["value"]
    assert f'Version="{idn.software_version}"' in ui["value"]

    # 2) GET devices/registration → RegistrationState (oae.java l.33, Era 20:33)
    code, _hdr, resp = await srv._route(
        "GET", f"/api/v1/players/{pid}/devices/registration", {}, b"")
    assert code == 200
    pay = json.loads(resp)
    assert pay == {"_objectType": "RegistrationState",
                   "deviceId": idn.mac.replace(":", "").upper(),
                   "regStatus": "OK", "regState": "SECURE_REGISTERED"}, pay

    # 3) POST upnpDeviceProperties GetLEDState via REST → 200 upnpResponse
    body = json.dumps({"method": "GetLEDState",
                       "output": [{"name": "CurrentLEDState"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpDeviceProperties", {}, body)
    assert code == 200
    pay = json.loads(resp)
    assert pay["result"] == 0
    assert pay["parameters"][0]["name"] == "CurrentLEDState"

    # 4) méthode inconnue (namespace connu) → HTTP 499 + upnpError 401 (Era)
    body = json.dumps({"method": "NoSuchMethodXYZ",
                       "output": [{"name": "X"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpZoneGroupTopology", {}, body)
    assert code == 499, code
    pay = json.loads(resp)
    assert pay == {"_objectType": "upnpError",
                   "errorCode": "ERROR_COMMAND_FAILED",
                   "reason": "Upnp command failed with return code 401",
                   "result": 401}, pay

    # 5) namespace inconnu → 404 (pas de route)
    code, _hdr, _resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpBogus", {}, b'{"method":"X"}')
    assert code == 404

    # 6) ZGT ReportUnresponsiveDevice (méthode légitime jadx n4l.java ;
    #    l'app .126 l'a POSTée à notre VM le 22/12 20:38:24 → notre ancien
    #    499+401 = logcat « Upnp command failed with return code 401 ») →
    #    200 + ACK upnpResponse result:0 (aucune sortie demandée)
    body = json.dumps({"method": "ReportUnresponsiveDevice",
                       "input": [], "output": []}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpZoneGroupTopology", {}, body)
    assert code == 200, code
    pay = json.loads(resp)
    assert pay == {"_objectType": "upnpResponse", "result": 0,
                   "parameters": []}, pay

    # 7) MED-1 — POST upnpAVTransport GetTransportInfo via REST → 200
    #    upnpResponse (dispatch unifié UPNP_WS_SVC → handler SOAP :1400)
    body = json.dumps({"method": "GetTransportInfo",
                       "output": [{"name": "CurrentTransportState"},
                                  {"name": "CurrentTransportStatus"},
                                  {"name": "CurrentSpeed"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpAVTransport", {}, body)
    assert code == 200, code
    pay = json.loads(resp)
    assert pay["result"] == 0
    assert [x["name"] for x in pay["parameters"]] == [
        "CurrentTransportState", "CurrentTransportStatus", "CurrentSpeed"]

    # 8) MED-1 — méthode inconnue upnpAVTransport via REST → 499 + 401
    #    (forme Era GT REST 20:33, comme la branche ZGT dédiée)
    body = json.dumps({"method": "BogusXYZ",
                       "output": [{"name": "X"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpAVTransport", {}, body)
    assert code == 499, code
    pay = json.loads(resp)
    assert pay == {"_objectType": "upnpError",
                   "errorCode": "ERROR_COMMAND_FAILED",
                   "reason": "Upnp command failed with return code 401",
                   "result": 401}, pay

    # 9) MED-1 — POST upnpContentDirectory Browse via REST → 200 (file vide)
    body = json.dumps({"method": "Browse",
                       "input": [{"name": "ObjectID",
                                  "value": f"x-rincon-queue:{pid}"}],
                       "output": [{"name": "Result"},
                                  {"name": "NumberReturned"}]}).encode()
    code, _hdr, resp = await srv._route(
        "POST", f"/api/v1/players/{pid}/upnpContentDirectory", {}, body)
    assert code == 200, code
    pay = json.loads(resp)
    assert pay["result"] == 0
    assert pay["parameters"][1]["name"] == "NumberReturned"

    print("ALL OK — facade REST v1 : CheckForUpdate (ManifestURL vide = pas "
          "de MAJ), registration SECURE_REGISTERED, upnpDeviceProperties, "
          "499/401 méthode inconnue, 404 namespace inconnu, "
          "ReportUnresponsiveDevice 200/ACK result:0, "
          "MED-1 upnpAVTransport 200/499 + CD Browse 200")


async def main_soap_dp():
    """SOAP :1400 au niveau Device (handle_control direct) — DeviceProperties
    fw 86.11 (HIGH-1) + GroupRenderingControl/SystemProperties SCPD (MED-3),
    avec alias legacy. L'état DP est partagé avec la facade WS/REST
    (Device._dp_* — source de vérité unique)."""
    from sonosvm.device import Device
    idn = Identity()
    dev = Device(idn, ".")

    # --- DeviceProperties : LED round-trip (SCPD SetLEDState/GetLEDState)
    out, code = await dev.handle_control(
        "DeviceProperties", "SetLEDState", {"DesiredLEDState": "Off"})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "GetLEDState", {})
    assert code == 0 and out == {"CurrentLEDState": "Off"}, (out, code)
    # état partagé facade WS : le Set SOAP est visible via _dp_get_values
    assert dev._dp_get_values("GetLEDState", {})["CurrentLEDState"] == "Off"
    # arg manquant → 401 honnête (pas d'invention)
    out, code = await dev.handle_control(
        "DeviceProperties", "SetLEDState", {})
    assert code == 401, (out, code)

    # --- EnterConfigMode/ExitConfigMode (wizard TrueRoom) → ACK {}
    out, code = await dev.handle_control(
        "DeviceProperties", "EnterConfigMode",
        {"Mode": "trueroom", "Options": "volume="})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "ExitConfigMode", {"Options": "success="})
    assert code == 0 and out == {}, (out, code)

    # --- GetZoneInfo → 10 args de sortie SCPD
    out, code = await dev.handle_control("DeviceProperties", "GetZoneInfo", {})
    assert code == 0
    assert set(out) == {"SerialNumber", "SoftwareVersion",
                        "DisplaySoftwareVersion", "HardwareVersion",
                        "IPAddress", "MACAddress", "CopyrightInfo",
                        "ExtraInfo", "HTAudioIn", "Flags"}, sorted(out)
    assert out["MACAddress"] == idn.mac and out["IPAddress"] == idn.host
    assert out["SoftwareVersion"] == idn.software_version
    # GT réel : DisplaySoftwareVersion = forme COURTE == dd <displayVersion>
    # (ZP120 fw86.10 → 17.2.7 ; addendum 23/12 : champ display_version du
    # profil modèle — Identity() nu ici → repli troncature « 86.11 »)
    assert out["DisplaySoftwareVersion"] == idn.display_version_effective == "86.11"

    # --- SetZoneAttributes/GetZoneAttributes round-trip
    out, code = await dev.handle_control(
        "DeviceProperties", "SetZoneAttributes",
        {"DesiredZoneName": "Cuisine", "DesiredIcon": "",
         "DesiredConfiguration": "", "DesiredTargetRoomName": ""})
    assert code == 0 and out == {}, (out, code)
    assert idn.zone_name == "Cuisine"
    out, code = await dev.handle_control(
        "DeviceProperties", "GetZoneAttributes", {})
    assert code == 0
    assert set(out) == {"CurrentZoneName", "CurrentIcon",
                        "CurrentConfiguration", "CurrentTargetRoomName"}, out
    assert out["CurrentZoneName"] == "Cuisine", out

    # --- autoplay PAR Source (même sémantique que la facade WS)
    out, code = await dev.handle_control(
        "DeviceProperties", "SetAutoplayVolume",
        {"Source": "LINEIN0", "Volume": "7"})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "GetAutoplayVolume", {"Source": "LINEIN0"})
    assert code == 0 and out == {"CurrentVolume": "7"}, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "GetAutoplayVolume", {"Source": "LINEIN1"})
    assert code == 0 and out == {"CurrentVolume": "0"}, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "SetAutoplayVolume",
        {"Source": "LINEIN0", "Volume": "abc"})
    assert code == 401, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "SetAutoplayRoomUUID",
        {"Source": "LINEIN0", "RoomUUID": "RINCON_TEST"})
    assert code == 0, (out, code)
    out, code = await dev.handle_control(
        "DeviceProperties", "GetAutoplayRoomUUID", {"Source": "LINEIN0"})
    assert code == 0 and out == {"RoomUUID": "RINCON_TEST"}, (out, code)

    # --- actions structurelles/wizard → ACK générique documenté
    for act in ("AddBondedZones", "RemoveBondedZones", "CreateStereoPair",
                "SeparateStereoPair", "AddHTSatellite", "RemoveHTSatellite",
                "RoomDetectionStartChirping", "RoomDetectionStopChirping"):
        out, code = await dev.handle_control("DeviceProperties", act, {})
        assert code == 0 and out == {}, (act, out, code)
    # GetButtonState : aucun GT → 401 honnête
    out, code = await dev.handle_control(
        "DeviceProperties", "GetButtonState", {})
    assert code == 401, (out, code)

    # --- legacy conservé
    out, code = await dev.handle_control(
        "DeviceProperties", "GetHouseholdID", {})
    assert code == 0 and out == {"CurrentHouseholdID": idn.household_id}, out
    out, code = await dev.handle_control("DeviceProperties", "GetRoomName", {})
    assert code == 0 and out == {"RoomName": "Cuisine"}, out
    out, code = await dev.handle_control(
        "DeviceProperties", "GetDeviceProperties", {})
    assert code == 0 and "DeviceProperties" in out, out
    out, code = await dev.handle_control("DeviceProperties", "GetBogus", {})
    assert code == 401, (out, code)

    # --- GroupRenderingControl : noms SCPD + alias legacy + delta/snapshot
    out, code = await dev.handle_control(
        "GroupRenderingControl", "SetGroupMute", {"DesiredMute": "1"})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "GroupRenderingControl", "GetGroupMute", {"InstanceID": "0"})
    assert code == 0 and out == {"CurrentMute": "1"}, (out, code)
    out, code = await dev.handle_control(
        "GroupRenderingControl", "GetMute", {})   # alias legacy
    assert code == 0 and out == {"CurrentMute": "1"}, (out, code)
    vol0 = dev.player.volume
    out, code = await dev.handle_control(
        "GroupRenderingControl", "SetRelativeGroupVolume",
        {"InstanceID": "0", "Adjustment": "-5"})
    assert code == 0, (out, code)
    assert out.get("NewVolume") == str(vol0 - 5), (out, vol0)
    assert dev.player.volume == vol0 - 5, dev.player.volume
    out, code = await dev.handle_control(
        "GroupRenderingControl", "SnapshotGroupVolume", {"InstanceID": "0"})
    assert code == 0 and out == {}, (out, code)

    # --- SystemProperties : noms SCPD + table partagée WS + alias legacy
    out, code = await dev.handle_control(
        "SystemProperties", "SetString",
        {"VariableName": "R_TestVar", "StringValue": "valeur"})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "SystemProperties", "GetString", {"VariableName": "R_TestVar"})
    assert code == 0 and out == {"StringValue": "valeur"}, (out, code)
    out, code = await dev.handle_control(
        "SystemProperties", "GetString",
        {"VariableName": "R_BrowseByFolderSort"})  # table partagée WS
    assert code == 0 and out == {"StringValue": "Tracknum"}, (out, code)
    out, code = await dev.handle_control(
        "SystemProperties", "Remove", {"VariableName": "R_TestVar"})
    assert code == 0 and out == {}, (out, code)
    out, code = await dev.handle_control(
        "SystemProperties", "GetString", {"VariableName": "R_TestVar"})
    assert code == 0 and out == {"StringValue": ""}, (out, code)
    out, code = await dev.handle_control("SystemProperties", "Get", {})
    assert code == 0 and out == {"StringValue": ""}, (out, code)  # alias
    out, code = await dev.handle_control("SystemProperties", "Bogus", {})
    assert code == 401, (out, code)

    print("ALL OK — SOAP Device fw86 : DeviceProperties (LED round-trip + "
          "arg manquant 401, Enter/ExitConfigMode ACK, GetZoneInfo 10, "
          "ZoneAttributes, autoplay par Source + invalide 401, structurel ACK, "
          "GetButtonState 401, legacy intact) + GroupRenderingControl "
          "(SetGroupMute/GetGroupMute + alias, SetRelativeGroupVolume delta, "
          "SnapshotGroupVolume ACK) + SystemProperties (SetString/GetString/"
          "Remove, table partagée WS, alias legacy)")


async def main_gena():
    """GENA :1400 — GT réel (live review 22/12 20:51, ZP120+Era) : réponse
    SUBSCRIBE à corps VIDE + SID « uuid:<UUID>_sub<10> » (compteur séquentiel
    partagé avec WS alarmClock) + NOTIFY immédiat du propertyset COMPLET ;
    GroupManagement = 4 propriétés (1/0 numérique + SourceAreaIds). Plus :
    Server header sur :1400 GET (revue 20:47)."""
    import http.client
    from sonosvm.device import Device
    from sonosvm.events import EventManager
    idn = Identity()
    dev = Device(idn, ".")
    srv = Server(dev, Path("."), EventManager())

    # listener NOTIFY local (capte le NOTIFY immédiat)
    got = []

    async def handler(reader, writer):
        data = await reader.readuntil(b"\r\n\r\n")
        head = data.decode(errors="replace")
        ln = 0
        for line in head.split("\r\n"):
            k, _, v = line.partition(":")
            if k.lower() == "content-length":
                ln = int(v.strip() or 0)
        body = await reader.readexactly(ln) if ln else b""
        got.append((head, body))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()

    listener = await asyncio.start_server(handler, "127.0.0.1", 0)
    nport = listener.sockets[0].getsockname()[1]
    cb = f"<http://127.0.0.1:{nport}/notify>"

    # --- SUBSCRIBE GroupManagement → 200, corps VIDE, SID forme GT réel
    code, hdrs, body = await srv._gena(
        "SUBSCRIBE", "/GroupManagement/Event",
        {"callback": cb, "timeout": "Second-1800"})
    assert code == 200 and body == b"", (code, body[:80])
    sid = hdrs["SID"]
    assert re.fullmatch(rf"uuid:{re.escape(idn.uuid)}_sub\d{{10}}", sid), sid
    assert hdrs["TIMEOUT"] == "Second-1800", hdrs
    assert hdrs["SERVER"] == srv._server_hdr(), hdrs

    # --- NOTIFY immédiat (tâche fire-and-forget créée par _gena)
    await asyncio.sleep(0.3)
    assert got, "NOTIFY initial non reçu (GT réel : immédiat)"
    head, nbody = got[0]
    assert head.startswith("NOTIFY /notify HTTP/1.1"), head.split("\r\n")[0]
    assert f"SID: {sid}" in head and "NT: upnp:event" in head, head
    gm = nbody.decode()
    assert nbody.count(b"<e:property>") == 4, gm  # GM GT réel : 4 propriétés
    assert "<GroupCoordinatorIsLocal>1</GroupCoordinatorIsLocal>" in gm, gm
    assert "<SourceAreaIds></SourceAreaIds>" in gm, gm
    assert f"<LocalGroupUUID>{dev.group_id}</LocalGroupUUID>" in gm, gm

    # --- compteur séquentiel partagé (GENA :1400 + WS alarmClock)
    assert srv._next_sid().endswith("_sub0000000002")

    # --- UNSUBSCRIBE → 200
    code2, _, _ = await srv._gena(
        "UNSUBSCRIBE", "/GroupManagement/Event", {"sid": f"<{sid}>"})
    assert code2 == 200, code2

    # --- Server header sur :1400 GET (GT réel — revue 20:47), passe HTTP
    # (client SYNCHRONE dans un thread : http.client bloquerait la boucle
    # asyncio qui sert le serveur → deadlock)
    await srv.serve("127.0.0.1", 0)
    try:
        p1400 = srv._srv.sockets[0].getsockname()[1]

        def _get():
            c = http.client.HTTPConnection("127.0.0.1", p1400, timeout=5)
            c.request("GET", "/nope")
            r = c.getresponse()
            st, hdr = r.status, r.getheader("Server")
            r.read()
            c.close()
            return st, hdr

        st, hdr = await asyncio.to_thread(_get)
        assert st == 404, st
        assert hdr == (f"Linux UPnP/1.0 Sonos/{idn.software_version} "
                       f"({idn.zp_tag})"), hdr
    finally:
        srv._srv.close()
        await srv._srv.wait_closed()
    listener.close()
    await listener.wait_closed()

    print("ALL OK — GENA : SUBSCRIBE corps vide + SID uuid:<UUID>_sub<10> + "
          "NOTIFY immédiat propertyset complet (GM 4 props : 1/0 numérique + "
          "SourceAreaIds) + compteur partagé WS-alarmClock + UNSUBSCRIBE 200 "
          "+ Server header :1400")


if __name__ == "__main__":
    asyncio.run(main())
    asyncio.run(main_responder())
    asyncio.run(main_rest())
    asyncio.run(main_soap_dp())
    asyncio.run(main_gena())