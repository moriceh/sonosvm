"""HTTP/1.1 server for the virtual zone player (stdlib asyncio).

Routes (observed on real devices / firmware htdocs):
  GET  /xml/<file>                 static SCPDs; rendered device/group description
  GET  /status                     /status builder (templates.status_xml)
  GET  /xml/device_description.xml rendered
  POST /<Service>/Control          SOAP (SERVICE header carries st)
  SUBSCRIBE/UNSUBSCRIBE /<Service>/Event   GENA
  GET  /Support/...                stub
  GET  /websocket/api              RFC 6455 WebSocket (app officielle — champ
                                   websocketUrl observé live sur .214 fw 86 ;
                                   endpoint « /websocket/api » présent dans
                                   anacapad.orig (fw86.0-67170), grep 19:25)
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import http
import json
import time
from pathlib import Path

from . import soap, templates
from .device import _gid, WS_UPNP_VARIABLES
from .events import EventManager
from .profiles import pget, profile_of

SVC_TYPES = {  # short serviceId -> full serviceType (device_description.xml)
    "AlarmClock": "urn:schemas-upnp-org:service:AlarmClock:1",
    "MusicServices": "urn:schemas-upnp-org:service:MusicServices:1",
    "AudioIn": "urn:schemas-upnp-org:service:AudioIn:1",
    "DeviceProperties": "urn:schemas-upnp-org:service:DeviceProperties:1",
    "SystemProperties": "urn:schemas-upnp-org:service:SystemProperties:1",
    "ZoneGroupTopology": "urn:schemas-upnp-org:service:ZoneGroupTopology:1",
    "GroupManagement": "urn:schemas-upnp-org:service:GroupManagement:1",
    "QPlay": "urn:schemas-tencent-com:service:QPlay:1",
    "ContentDirectory": "urn:schemas-upnp-org:service:ContentDirectory:1",
    "ConnectionManager": "urn:schemas-upnp-org:service:ConnectionManager:1",
    "RenderingControl": "urn:schemas-upnp-org:service:RenderingControl:1",
    "AVTransport": "urn:schemas-upnp-org:service:AVTransport:1",
    "Queue": "urn:schemas-sonos-com:service:Queue:1",
    "GroupRenderingControl": "urn:schemas-upnp-org:service:GroupRenderingControl:1",
    "VirtualLineIn": "urn:schemas-upnp-org:service:VirtualLineIn:1",
}
MR_PREFIX = {"AVTransport", "RenderingControl", "ConnectionManager", "Queue",
             "GroupRenderingControl", "VirtualLineIn"}
MS_PREFIX = {"ContentDirectory", "ConnectionManager"}

# MED-1 (ENDPOINT_REVIEW_STATIC.md §4.3) — namespace WS `call` upnp* →
# service UPnP :1400 (même dispatch que SOAP : dev.handle_control). Les 15
# namespaces upnp* confirmés device-side (10 hits sous-chaîne binaire) :
# DeviceProperties / SystemProperties-GetString / ContentDirectory-
# GetAlbumArtistDisplayOption gardent leur branche GT dédiée (catalogues
# observés) ; ZoneGroupTopology : branche GT dédiée côté REST uniquement
# (façade api/v1, plus bas) — upnpZoneGroupTopology n'a PAS de branche WS
# dédiée (absent d'UPNP_WS_SVC ; écart documenté FINAL_REVIEW_ENDPOINTS.md) ;
# les 11 autres + SystemProperties (SetString/
# Remove) + ContentDirectory (Browse etc.) s'unifient ici.
# upnpHTControl : service ABSENT du serviceList ZP120 fw86 (LOW-9) →
# handle_control renvoie 401 → 800 WS (honnête, rien d'inventé).
# upnpGroupManagement → GroupManagement : AddMember/RemoveMember =
# raccourci de simulation VM↔VM — le vrai fw refuse le groupage local avec
# 800 (validation de contexte, JOIN_FLOW_RE.md §(a) ; expérience live
# GROUPING.md §6) ; on garde le raccourci = objectif groupage fonctionnel,
# écart documenté (reco R2/R5 de la RE : documenter ou faire rejeter).
UPNP_WS_SVC = {
    "upnpAVTransport": "AVTransport",
    "upnpRenderingControl": "RenderingControl",
    "upnpGroupRenderingControl": "GroupRenderingControl",
    "upnpGroupManagement": "GroupManagement",
    "upnpQueue": "Queue",
    "upnpAlarmClock": "AlarmClock",
    "upnpMusicServices": "MusicServices",
    "upnpAudioIn": "AudioIn",
    "upnpHTControl": "HTControl",
    "upnpVirtualLineIn": "VirtualLineIn",
    "upnpConnectionManager": "ConnectionManager",
    "upnpContentDirectory": "ContentDirectory",
    "upnpSystemProperties": "SystemProperties",
}


# GT 23/12 00:29 (ZP120:1400 GET / → 403 ; Era:1443 idem) : empreinte racine
# des httpd Sonos — page HTML 97 o + en-têtes sécurité. La VM répondait « 404
# nu » (Content-Length: 0) ; ZP120 (TopologyMonitorProbe, chaînes 0xbc7e70 /
# 0xbc7eb3 « Probed wrong device (IP mismatch?) ») martèle « GET / » sur le
# :1843 du membre (~3,4 Hz, SNI=IP membre) tant que l'empreinte ne ressemble
# pas à du Sonos — 947+ requêtes en 4 min sans déstabiliser le groupe
# (convergence ZGS confirmée quand même, 23/12 00:31-00:32).
_ROOT_403_BODY = (b"<HTML><HEAD><TITLE>Error 403</TITLE></HEAD><BODY>"
                  b"<H1>Error 403</H1><P>Forbidden</P></BODY></HTML>")
_ROOT_403_HDRS = {"Cache-Control": "no-cache",
                  "Content-type": "text/html",
                  "X-Frame-Options": "DENY",
                  "Content-Security-Policy": "frame-ancestors 'none'",
                  "Connection": "close"}


class Server:
    def __init__(self, device, htdocs: Path, events: EventManager | None = None):
        self.dev = device
        self.htdocs = Path(htdocs)
        self.events = events or EventManager()
        self._bg: set = set()      # réf. fortes tâches fire-and-forget (NOTIFY GENA initial)
        self._sid_seq = 0          # compteur séquentiel SID GENA/WS-alarmClock (GT réel)
        # Registre PAR CONNEXION des subscribes WS qui doivent receive des
        # événements poussés : [{writer, peer, subs:{base_ns:{key,hh}}}]
        # (playerVolume/groupVolume — slider volume app « Virtual Room »
        # 23/12 07:35 : subscribe ACKé type none puis 6 min de silence).
        self._ws_subs: list = []

    async def serve(self, host="0.0.0.0", port=1400, ssl_ctx=None):
        self._srv = await asyncio.start_server(
            self._client, host, port, ssl=ssl_ctx)

    def _server_hdr(self) -> str:
        """Server header — GT réel (:1400 GET + handshake WS, live review
        22/12 20:47/20:50) : « Linux UPnP/1.0 Sonos/<fw> (<model>) »
        (ZP120 → (ZP120) ; Era fw97 → (ZPS57) = « Z »+modelNumber dd).
        Tag entre parenthèses : champ ssdp_tag du profil, sinon zp_tag."""
        i = self.dev.idn
        return f"Linux UPnP/1.0 Sonos/{i.software_version} ({i.ssdp_tag or i.zp_tag})"

    def _next_sid(self, uuid: str | None = None) -> str:
        """SID GENA « uuid:<UUID>_sub<10 chiffres> » — compteur séquentiel
        par boot, PARTAGÉ entre GENA :1400 et WS alarmClock (GT réel : ZP
        sub0000000089 WS → sub0000000090/91 GENA ; Era 1573 → 1574/75 —
        live review 20:50/20:51)."""
        self._sid_seq += 1
        return f"uuid:{uuid or self.dev.idn.uuid}_sub{self._sid_seq:010d}"

    # ------------------------------------------------- volume WS (slider app)
    async def _apply_volume(self, new: int):
        """Set volume WS (setVolume/setRelativeVolume) — règle utilisateur :
        ≤30 ABSOLU (borné ici). Local + GENA RC (emit_sync : réponse non
        bloquée sur la livraison — c1825fd) + forwarding coordinateur si
        MEMBRE du groupe : le firmware réel partage le volume de groupe
        (SetVolume d'un membre répercuté au coordinateur) ; sans ça le
        miroir 2 s de QueueFollower reverrait la valeur. Best-effort :
        échec de forward journalisé, le miroir garde la cohérence."""
        d = self.dev
        d.player.volume = max(0, min(30, int(new)))
        v = str(d.player.volume)
        d.emit_sync("urn:upnp-org:serviceId:RenderingControl", {"Volume": v})
        f = getattr(d, "_follower", None)
        if f is not None:
            try:
                _out, code = await soap.post_soap(
                    f.coord_base
                    + "/MediaRenderer/GroupRenderingControl/Control",
                    "urn:schemas-upnp-org:service:GroupRenderingControl:1",
                    "SetGroupVolume", {"InstanceID": "0", "DesiredVolume": v})
                print(f"[{time.strftime('%H:%M:%S')}] ws setVolume vol={v} "
                      f"→ forward coord code={code}", flush=True)
            except Exception as e:
                print(f"[{time.strftime('%H:%M:%S')}] ws setVolume vol={v} "
                      f"→ forward coord FAIL {e!r}", flush=True)

    async def _ws_broadcast_volume(self):
        """Pousse les événements playerVolume/groupVolume aux connexions WS
        abonnées (registre _ws_subs). Déclencheurs : emit GENA RC Volume/
        Mute (listener __main__ — couvre SOAP _set_volume, miroir follow.py
        et _apply_volume) et push immédiat au subscribe. Forme : aiosonos
        v0.5.2 (event_type=namespace, event_key=playerId|groupId) ; valeurs
        {volume, muted, fixed} = GT réel ZP120 (22/12 20:55). Connexion
        morte → retirée du registre."""
        if not self._ws_subs:
            return
        d = self.dev
        p = d.player
        dead = []
        for conn in self._ws_subs:
            subs = conn.get("subs") or {}
            if not subs:
                continue
            sent = []
            try:
                if "playerVolume" in subs:
                    sent.append("playerVolume")
                if "groupVolume" in subs:
                    sent.append("groupVolume")
                for base_ns in sent:
                    is_pv = base_ns == "playerVolume"
                    val = d.idn.uuid if is_pv else d.group_id
                    hh = (subs[base_ns] or {}).get("hh") \
                        or d.idn.muse_household_id
                    ev = {"namespace": base_ns, "householdId": hh,
                          "locationId": d.idn.location_id,
                          "playerId" if is_pv else "groupId": val,
                          "name": base_ns, "type": base_ns}
                    pay = {"_objectType": base_ns, "volume": p.volume,
                           "muted": p.mute, "fixed": False}
                    conn["writer"].write(self._ws_frame(
                        0x1, json.dumps([ev, pay]).encode()))
                await conn["writer"].drain()
                print(f"[{time.strftime('%H:%M:%S')}] ws -> {conn['peer']}: "
                      f"volume event(s) {','.join(sent)} vol={p.volume}",
                      flush=True)
            except Exception:
                dead.append(conn)
        for c in dead:
            try:
                self._ws_subs.remove(c)
            except ValueError:
                pass

    def _disconnect(self, conn: dict):
        try:
            self._ws_subs.remove(conn)
        except ValueError:
            pass

    # ------------------------------------------------------------ parse
    async def _client(self, reader: asyncio.StreamReader, writer):
        p0 = writer.get_extra_info("peername") or ("", 0)
        p1 = writer.get_extra_info("sockname") or ("", 0)
        so = writer.get_extra_info("ssl_object")
        tag = ""
        if so is not None:
            c = so.cipher()
            tag = f" TLS({c[0] if c else '?'})"
        print(f"[{time.strftime('%H:%M:%S')}] httpd connect {p0[0]}:{p0[1]}"
              f" -> :{p1[1]}{tag}", flush=True)
        try:
            while True:
                req = await self._read_req(reader)
                if req is None:
                    break
                meth, path, headers, body = req
                peer = writer.get_extra_info("peername") or ("", 0)
                # WebSocket : l'app officielle ouvre wss://<ip>:1443/websocket/api
                # dès qu'elle parse discoveryInfo (champ websocketUrl) — vu en
                # live 2026-12-22 19:03:32 (GET /websocket/api → 404 avant fix).
                # Endpoint « /websocket/api » présent dans anacapad.orig (fw86.0-67170)
                # (grep 19:25) ; serveur = RFC 6455 standard (chaînes webSocketServer
                # / GUID / Accept dans .orig — agent RE 19:15 ; ⚠️ les anciennes
                # analyses « fw 86.11 » visaient le vieux binaire S1 4,1 Mo —
                # correction 19:15). Format des messages : observé en live
                # (app + MA : JSON [commande, options]).
                if (meth == "GET"
                        and headers.get("upgrade", "").lower() == "websocket"
                        and path.split("?")[0].startswith("/websocket")):
                    await self._websocket(reader, writer, path, headers)
                    break
                code, hdrs, out = await self._route(meth, path, headers, body, peer)
                print(f"[{time.strftime('%H:%M:%S')}] httpd {peer[0]}:{peer[1]} "
                      f"{meth} {path} -> {code}", flush=True)
                # Framing HTTP/1.1 OBLIGATOIRE : sans Content-Length (ni
                # chunked ni Connection: close), le client doit lire le corps
                # « jusqu'à fermeture de la connexion » — or on reste en
                # keep-alive et on ne ferme jamais → okhttp (app officielle),
                # aiohttp (MA) et curl bloquent jusqu'au timeout et la
                # réponse est INVALIDE côté client, même si le log serveur
                # affiche « -> 200 » (loggé après write(), avant livraison).
                # Cause racine n°1 du « device invisible dans l'app ».
                resp_hdrs = dict(hdrs)
                if not any(k.lower() == "content-length" for k in resp_hdrs):
                    resp_hdrs["Content-Length"] = str(len(out))
                keep = headers.get("connection", "").lower() != "close"
                if not keep:
                    resp_hdrs["Connection"] = "close"
                # Server header sur le :1400 NU (GT réel — live review 20:47 :
                # « Linux UPnP/1.0 Sonos/<fw> (<model>) » sur les GET ; absent
                # des réponses TLS :1443/:1843 réelles, non signalées par la
                # revue). GENA a déjà le sien (même forme, _server_hdr).
                if so is None and not any(k.lower() == "server"
                                          for k in resp_hdrs):
                    resp_hdrs["Server"] = self._server_hdr()
                # Code absent de _REASON → ne JAMAIS tuer la réponse avec un
                # KeyError (observé 22/12 20:35 sur 499 : curl « empty reply »,
                # log « -> 499 » MAIS rien livéré). Repli : phrase HTTPStatus
                # standard, sinon vide (ligne de statut valide quand même).
                reason = _REASON.get(code)
                if reason is None:
                    try:
                        reason = http.HTTPStatus(code).phrase
                    except ValueError:
                        reason = ""
                resp = (f"HTTP/1.1 {code} {reason}\r\n"
                        + "".join(f"{k}: {v}\r\n" for k, v in resp_hdrs.items())
                        + "\r\n").encode() + out
                writer.write(resp)
                await writer.drain()
                if not keep:
                    break
        except (ConnectionResetError, asyncio.IncompleteReadError):
            pass
        except Exception:
            import traceback, sys
            traceback.print_exc()
            sys.stdout.flush()
        finally:
            writer.close()

    # --------------------------------------------------------- websocket
    WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    @staticmethod
    def _ws_frame(opcode: int, payload: bytes) -> bytes:
        ln = len(payload)
        if ln < 126:
            head = bytes([0x80 | opcode, ln])
        elif ln < 65536:
            head = bytes([0x80 | opcode, 126]) + ln.to_bytes(2, "big")
        else:
            head = bytes([0x80 | opcode, 127]) + ln.to_bytes(8, "big")
        return head + payload

    # Répondeur de commandes WebSocket.
    #
    # Format de message capturé en live 2026-12-22 19:05 (app officielle
    # 92.1.7 @ .126 + Music Assistant @ .2), schéma confirmé par aiosonos
    # v0.5.2 (client WS de MA, tests GitHub) et par des SONDES LECTURE SEULE
    # vers l'Era 100 (.132, 19:11 — mêmes commandes que l'app, aucune
    # modification d'état, durationSecs:1 + fermeture immédiate) :
    #   requête device  = [command, options]   (array JSON, toujours 2 dicts)
    #     command = {namespace, command, cmdId, householdId?, playerId?,
    #                + champs app : apiVersion, async, authorization (JWT) ;
    #                MA suffixe le namespace « :1 »}
    #   réponse device  = [header, payload]    (array JSON de 2 éléments —
    #     le client dépaquette les 2, un payload non-dict ferait planer MA)
    #       header  = {namespace, householdId, locationId, response:<cmd>,
    #                  success, type, cmdId?, playerId?}   (sonde Era)
    #       payload = {} pour subscribe ACK ; données _objectType sinon
    #   événement= [ {namespace, householdId, locationId, name, type:<event>},
    #                payload ]                  (sonde Era : groups)
    #
    # Implémenté ici (tout observé, RIEN d'inventé) :
    # - subscribe/unsubscribe → ACK type:"none" payload {} ; sur subscribe
    #   « groups »/« devices »/« zones »/« upnpAlarmClock » → l'Era pousse
    #   IMMÉDIATEMENT les événements d'état après l'ACK (sondes 19:11 et
    #   20:17, docs/WS_EVENTS_CONFORMANCE.md) → on pousse notre vue honnête
    #   (nous seul) : groups, localDevices (devices[] NON vide + householdId
    #   au header exigés par le dispatcher f.java), 2× zones:[]
    #   (activeZonesChange/zoneDefinitionsChange), et pour upnpAlarmClock un
    #   ACK GENA type:"upnpResponse" + event upnpEvent (body base64 XML
    #   propertyset). L'app s'abonne au connect à 10 namespaces (alarms,
    #   devices, groups, localContentLibrary, favorites, playlists,
    #   assignedPlayer, upnpContentDirectory, entitlements, portableSurrounds)
    #   {durationSecs:3600}.
    # - upnpSystemProperties.call GetString → variable connue : upnpResponse
    #   result:0 + parameters[{upnpParameter StringValue}] ; variable
    #   inconnue : EXACTEMENT ce que l'Era renvoie pour
    #   R_AutoUpdateWindowStart (succès:false, upnpError, ERROR_COMMAND_FAILED,
    #   « return code 800 », result:800) — l'app tolère cette erreur (observé).
    # - settings.getRestrictedAdminSettings → forme sonde Era ; hhSwgenState
    #   auto:<swGen> (identité) ; museHHName = nom du foyer (identité donateur,
    #   fichier gitignoré — jamais dans le code commité).
    # - groups.getGroups (MA poll toutes les 15 s, timeout ~10 s → reconnexion)
    #   → même payload Groups que l'événement.
    # - groupVolume/playerVolume getVolume (MA poll ~15 s) → {_objectType,
    #   fixed, muted, volume} ; setVolume/setMute/setRelativeVolume mettent à
    #   jour dev.player et ACKent {} (schemas aiosonos v0.5.2 + docs Sonos).
    # - playback.getPlaybackStatus + settings.getPlayerSettings (MA poll ~15 s)
    #   → formes ground-truth sondées sur l'Era 19:14 (lecture seule) ; voir
    #   commentaires de branche pour les adaptations donateur.
    # Pas encore : événements des namespaces restants (schemas non observés),
    # autres commandes — silence (timeout client gracieux observé). Les
    # méthodes upnp* restantes (SetString…, play/stop, Browse…) sont désormé
    # dispatchées (MED-1 : UPNP_WS_SVC + _upnp_generic_call). Le JWT «
    # authorization » n'est PAS validé (mode local/hors-ligne) et jamais
    # stocké.
    # Table partagée avec la couche SOAP (device.WS_UPNP_VARIABLES —
    # provenance des valeurs observées et garde-fous : commentaires là-bas).
    _WS_UPNP_VARIABLES = WS_UPNP_VARIABLES

    async def _ws_respond(self, cmd: dict, opts: dict,
                          conn: dict | None = None) -> list[bytes]:
        """Frames réponse (TEXT) à une commande [command, options] ; [] = silence.
        ASYNC depuis l'implémentation groupage : groups#modifyGroupMembers/
        setGroupMembers/createGroup attendent les joins SOAP BGCAS (dev.
        _group_join) avant d'ACKer l'état final ; tous les autres handlers
        restent purement synchrones (aucun await dans leur chemin).
        `conn` = registre de connexion WS (_ws_subs) pour les subscribes à
        événements poussés (playerVolume/groupVolume) et l'unsubscribe."""
        ns = cmd.get("namespace", "")
        command = cmd.get("command", "")
        idn = self.dev.idn
        hh = cmd.get("householdId") or idn.muse_household_id
        header = {"namespace": ns, "householdId": hh, "locationId": idn.location_id}
        if cmd.get("playerId"):
            header["playerId"] = cmd["playerId"]
        if cmd.get("groupId"):
            header["groupId"] = cmd["groupId"]
        if cmd.get("cmdId"):
            header["cmdId"] = cmd["cmdId"]
        frames = []

        if command in ("subscribe", "unsubscribe"):
            base_ns = ns.split(":")[0]
            if command == "subscribe" and base_ns == "upnpAlarmClock" \
                    and cmd.get("playerId"):
                # ACK GENA-in-WS + push état horloge — ground truth Era 20:17
                # (frames 7-8, sonde LECTURE SEULE) : ACK type « upnpResponse
                # » {parameters:[], logicalSID:"uuid:<playerId>_sub<10 chiffres>",
                # result:0, subscriptionDurationSecs:<demandé>} puis event
                # {playerId, name « alarmClock » (≠ type), type « upnpEvent »}
                # + payload {logicalSID identique, eventKey:0, body:base64(XML
                # GENA propertyset)}. L'app (.126) unsubscribes immédiatement
                # quand l'ACK est type « none » (cycles 19:48/19:56) — le
                # wrapper UPnP marque le cycle d'énumération en échec.
                pid = cmd["playerId"]
                # compteur séquentiel PARTAGÉ avec GENA :1400 (GT réel : ZP
                # sub0000000089 WS → sub0000000090/91 GENA — live review
                # 20:50/20:51) ; l'ancien format temporel donnait une valeur
                # aléatoire là où le réel incrémente.
                sid = self._next_sid(pid)
                h = dict(header, response=command, success=True,
                         type="upnpResponse")
                pay = {"_objectType": "upnpResponse", "parameters": [],
                       "logicalSID": sid, "result": 0,
                       "subscriptionDurationSecs":
                           opts.get("durationSecs", 3600)}
                frames.append(self._ws_frame(
                    0x1, json.dumps([h, pay]).encode()))
                ev = {"namespace": ns, "householdId": hh,
                      "locationId": idn.location_id, "playerId": pid,
                      "name": "alarmClock", "type": "upnpEvent"}
                pay2 = {"_objectType": "upnpEvent", "logicalSID": sid,
                        "eventKey": 0,
                        "body": base64.b64encode(
                            self._ws_alarm_clock_xml(pid).encode()).decode()}
                frames.append(self._ws_frame(
                    0x1, json.dumps([ev, pay2]).encode()))
                return frames
            if command == "subscribe" and base_ns.startswith("upnp") \
                    and cmd.get("playerId"):
                # ACK upnpResponse pour TOUS les autres upnp* (upnpQueue,
                # upnpRenderingControl, upnpAudioIn…) — RE statique APK
                # 92.01.7 (23/12 07:40, agent) : le subscribe upnp* passe
                # par la machine q6j/k5j ; le body ACK est désérialisé en
                # UpnpResponse {result, logicalSID, subscriptionDurationSecs}
                # — result≠0 = échec dur ; SID/durée ≤0 = « unexpected
                # response » ; type none + {} ⇒ TimedOut ~10,2 s (ec3.n =
                # 10224 ms) + unsubscribe — OBSERVÉ : upnpQueue
                # 23/12 07:29:14→24 = exactement 10 s. upnpAlarmClock
                # gardé à part au-dessus (événement initial GT Era 20:17).
                # PAS d'événement initial ici : forme par namespace non GT
                # (« rien d'inventé ») — le subscribe réussit par le seul
                # ACK (result:0 + SID + durée echo).
                pid = cmd["playerId"]
                sid = self._next_sid(pid)
                h = dict(header, response=command, success=True,
                         type="upnpResponse")
                pay = {"_objectType": "upnpResponse", "parameters": [],
                       "logicalSID": sid, "result": 0,
                       "subscriptionDurationSecs":
                           opts.get("durationSecs", 3600)}
                frames.append(self._ws_frame(
                    0x1, json.dumps([h, pay]).encode()))
                return frames
            h = dict(header, response=command, success=True, type="none")
            frames.append(self._ws_frame(0x1, json.dumps([h, {}]).encode()))
            if command == "unsubscribe" and isinstance(conn, dict):
                conn.get("subs", {}).pop(base_ns, None)
            if command == "subscribe" and base_ns in ("playerVolume",
                                                      "groupVolume"):
                # Subscribe → ACK type « none » (accepté par l'app :
                # APP_DEVICE_CONTRACT §3.1 — 10/10 subscribes ACKés sans
                # plainte 22/12 19:14) + ÉVÉNEMENT D'ÉTAT IMMÉDIAT (même
                # pattern que groups/devices/zones ci-dessous). Cause du
                # slider absent « Virtual Room » (dump WS 23/12
                # 07:27-07:29) : l'app (.126) ne poll JAMAIS getVolume —
                # playerVolume#subscribe {playerId VM, durationSecs 3600}
                # puis ~6 min de pings seuls ; sans événement, pas de
                # valeur → pas de slider. Forme : aiosonos v0.5.2
                # (event_type = namespace, event_key = playerId|groupId,
                # models PlayerVolume/GroupVolume {_objectType, fixed,
                # muted, volume}) + GT réel ZP120 {volume, muted, fixed}
                # (sonde 22/12 20:55, elr_out_ws.txt).
                p = self.dev.player
                is_pv = base_ns == "playerVolume"
                if is_pv:
                    key = cmd.get("playerId") or idn.uuid
                else:
                    key = cmd.get("groupId") or self.dev.group_id
                if isinstance(conn, dict):
                    conn.setdefault("subs", {})[base_ns] = {"key": key,
                                                            "hh": hh}
                ev = {"namespace": base_ns, "householdId": hh,
                      "locationId": idn.location_id,
                      "playerId" if is_pv else "groupId": key,
                      "name": base_ns, "type": base_ns}
                pay = {"_objectType": base_ns, "volume": p.volume,
                       "muted": p.mute, "fixed": False}
                frames.append(self._ws_frame(
                    0x1, json.dumps([ev, pay]).encode()))
            if command == "subscribe" and base_ns == "groups":
                ev = {"namespace": "groups", "householdId": hh,
                      "locationId": idn.location_id, "name": "groups",
                      "type": "groups"}
                frames.append(self._ws_frame(
                    0x1, json.dumps([ev, self._ws_groups_payload()]).encode()))
            if command == "subscribe" and base_ns == "devices":
                # Push localDevices immédiat (Era 20:17 frame 3) — le wizard
                # s'abonne à « devices » à CHAQUE cycle (MuseDelegate.
                # subscribeLocalDevicesEvent, jadx l.1668) et attend cet
                # event pour seed le canal TOPOLOGY ; notre silence laissait
                # le wizard sans topologie (écart #1 HAUTE,
                # WS_EVENTS_CONFORMANCE.md). Contraintes f.java l.736-780 :
                # householdId OBLIGATOIRE au header, devices[] NON vide.
                # deviceFeatures INCLUS : 18 features matérielles re-sondées
                # sur .214 (fw 86.10, 22/12 21:00) — l'ancienne assertion
                # « .214 sans » venait d'une capture tronquée, contredite par
                # la revue live 20:49 + re-sonde (cf. _device_info).
                ev = {"namespace": "devices", "householdId": hh,
                      "locationId": idn.location_id,
                      "name": "localDevices", "type": "localDevices"}
                pay = {"_objectType": "localDevices",
                       "devices": [self._device_info(idn)],
                       "vanishedDevices": [], "quarantinedDevices": []}
                frames.append(self._ws_frame(
                    0x1, json.dumps([ev, pay]).encode()))
            if command == "subscribe" and base_ns == "zones":
                # Les 2 événements zones d'Era (frames 5-6) — zones:[] (ce
                # namespace décrit les définitions utilisateur, pas les
                # groupes actifs) ; flux génériques, pas de preprocessing
                # topologique (conformité, écart #4).
                for zt in ("activeZonesChange", "zoneDefinitionsChange"):
                    ev = {"namespace": "zones", "householdId": hh,
                          "locationId": idn.location_id, "name": zt,
                          "type": zt}
                    frames.append(self._ws_frame(
                        0x1, json.dumps(
                            [ev, {"_objectType": zt, "zones": []}]).encode()))
            return frames

        if ns == "upnpSystemProperties" and command == "call" \
                and opts.get("method") == "GetString":
            inputs = {x.get("name"): x.get("value")
                      for x in opts.get("input", []) if isinstance(x, dict)}
            var = inputs.get("VariableName", "")
            if var in self._WS_UPNP_VARIABLES:
                h = dict(header, response=command, success=True, type="upnpResponse")
                pay = {"_objectType": "upnpResponse", "result": 0,
                       "parameters": [{"_objectType": "upnpParameter", "secure": False,
                                       "name": "StringValue",
                                       "value": self._WS_UPNP_VARIABLES[var]}]}
            else:
                h = dict(header, response=command, success=False, type="upnpError")
                pay = {"_objectType": "upnpError", "errorCode": "ERROR_COMMAND_FAILED",
                       "reason": "Upnp command failed with return code 800",
                       "result": 800}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # upnpContentDirectory.call — l'app (.126) l'a posé pendant
        # l'énumération de l'ajout (22/12 19:48, playerId=cible, householdId
        # absent) et l'a laissé sans réponse. Ground truth Era fw 97 (sonde
        # 19:52, LECTURE SEULE, playerId Era) : GetAlbumArtistDisplayOption →
        # upnpResponse result:0 + parameters[{upnpParameter
        # AlbumArtistDisplayOption="WMP"}]. Autres méthodes (Browse,
        # GetSearchCapabilities, GetSortCapabilities, GetSystemUpdateID…) :
        # dispatch unifié MED-1 vers le handler SOAP ContentDirectory
        # (branche générique plus bas) — avant MED-1 elles tombaient en
        # upnpError 800 par défaut.
        if ns == "upnpContentDirectory" and command == "call" \
                and opts.get("method") == "GetAlbumArtistDisplayOption":
            h = dict(header, response=command, success=True,
                     type="upnpResponse")
            pay = {"_objectType": "upnpResponse", "result": 0,
                   "parameters": [{"_objectType": "upnpParameter",
                                   "secure": False,
                                   "name": "AlbumArtistDisplayOption",
                                   "value": "WMP"}]}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # upnpDeviceProperties.call — LED / verrou boutons / infos zone /
        # autoplay. L'app (.126) les a pollées ×4+ SANS réponse pendant
        # l'ajout (22/12 20:26:56→20:27:20 : GetAutoplayRoomUUID,
        # GetAutoplayLinkedZones, GetAutoplayVolume, GetUseAutoplayVolume —
        # Source LINEIN0 puis LINEIN1) → « TimedOut » 6 s + « Async method
        # threw error » com.sonos.sdk.settings : blocage n°1 du wizard.
        # Ground truth Era fw 97 (sonde 20:33, LECTURE SEULE, 7 Get*) :
        # toutes répondent upnpResponse result:0 — les autoplay ÉCHOENT
        # l'entrée Source dans parameters. Catalogue complet (14 méthodes) :
        # n75.java (app 92.01.7) ; parsing app i4l.java : result==0, TOUTES
        # les sorties demandées présentes avec valeurs non null. Dispatch
        # partagé avec la facade REST (_upnp_call_payload).
        if ns == "upnpDeviceProperties" and command == "call":
            pay, _code = self._upnp_call_payload(ns, opts, err_code=800)
            success = pay.get("_objectType") == "upnpResponse"
            h = dict(header, response=command, success=success,
                     type="upnpResponse" if success else "upnpError")
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # MED-1 — `call` upnp* unifié : 12 namespaces restaient SILENCIEUX
        # sur call WS/REST (ENDPOINT_REVIEW_STATIC.md §4.3 gap 1 — l'app a
        # un CallBody pour les 15 ; upnpAVTransport play/stop = constantes
        # muse les plus probables à être appelées). Dispatch vers le même
        # handler SOAP que :1400 (UPNP_WS_SVC) ; échec → 800 = seul pattern
        # d'échec WS observé (Era ×2 : propriétés/méthodes inconnues, toléré
        # par l'app). Les branches GT dédiées plus haut gardent la priorité
        # (DeviceProperties n75, SystemProperties GetString, ContentDirectory
        # GetAlbumArtistDisplayOption).
        if ns in UPNP_WS_SVC and command == "call":
            pay, ok = await self._upnp_generic_call(ns, opts)
            if ok:
                h = dict(header, response=command, success=True,
                         type="upnpResponse")
            else:
                h = dict(header, response=command, success=False,
                         type="upnpError")
                pay = {"_objectType": "upnpError",
                       "errorCode": "ERROR_COMMAND_FAILED",
                       "reason": "Upnp command failed with return code 800",
                       "result": 800}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # localContentLibrary.getShares — household-level (householdId dans la
        # commande, PAS de playerId). Ground truth Era fw 97 (sonde 19:52,
        # LECTURE SEULE) : header type « sharesList » + payload {_objectType,
        # shares:[], version:<token b64 32 octets>}. Notre VM n'a aucun
        # partage → liste vide. Le « version » de l'Era est un token opaque
        # (probablement un haché d'état pour la détection de changements — sa
        # valeur ne correspond pas à sha256 du vide) ; on utilise un token
        # STABLE dérivé de sha256 (état invariant → pas de changement ;
        # sémantique exacte inconnue, documenté).
        if ns.split(":")[0] == "localContentLibrary" and command == "getShares":
            h = dict(header, response=command, success=True, type="sharesList")
            pay = {"_objectType": "sharesList", "shares": [],
                   "version": base64.b64encode(
                       hashlib.sha256(b"sonosvm-shares-v1").digest()).decode()}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        if ns == "settings" and command == "getRestrictedAdminSettings":
            h = dict(header, response=command, success=True,
                     type="restrictedAdminSettings")
            pay = {"_objectType": "restrictedAdminSettings",
                   "explicitContentFiltering": False,
                   "userMetricsTracking": True,
                   "recentlyPlayed": True,
                   "autoUpdatesEnabled": False,
                   "hhSwgenState": f"auto:{idn.sw_generation}",
                   "museHHName": getattr(idn, "household_name", "Sonos")}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        if ns.split(":")[0] == "groups" and command == "getGroups":
            # GT réel (live review 20:50) : header type « groups » (et non
            # « none ») + playbackState par groupe dans le payload — UNIQUEMENT
            # dans getGroups (l'événement subscribe groups n'en a pas, réel aussi).
            h = dict(header, response=command, success=True, type="groups")
            frames.append(self._ws_frame(
                0x1, json.dumps(
                    [h, self._ws_groups_payload(with_playback=True)]).encode()))
            return frames

        # Groupes — modifyGroupMembers / setGroupMembers / createGroup :
        # API groups d'aiosonos 0.5.2 (docs.sonos.com/reference/groups-*) :
        # la commande est émise AU coordinateur du groupe (groupId au header
        # pour modify/set ; householdId seul pour createGroup) et la réponse
        # est un GroupInfo {_objectType:"groupInfo", group:{id,name,
        # coordinatorId,playerIds}}. ⚠️ GROUND TRUTH : jamais observée sur
        # vrai appareil (commande d'ÉTAT → pas de probe .214/.132) ; forme
        # dérivée d'aiosonos + pattern interne (header type reflète
        # l'_objectType — comme sharesList/playbackStatus). Exécution VM :
        # join des cibles via dev._group_join (BGCAS = verbe réel fw86
        # observé sur le fil) ; cible introuvable (discovery → 716) ou échec
        # SOAP (717/719) → ignorée (pas d'entrée membre). Retrait = simple
        # filtrage (pas de BCOSG émis au retiré — sémantique réelle inconnue,
        # documenté). groupId inconnu → SILENCE (aucun code d'erreur inventé).
        # VM absente de la liste cible setGroupMembers → VM debout seule
        # (_become_standalone ; repli documenté — la VM n'a pas autorité sur
        # un groupe d'externes). createGroup : la VM est toujours
        # coordinatrice/trice (cas limite VM hors playerIds non observé).
        # Si la VM est MEMBRE (non coordinatrice, join BGCAS received), les
        # joins émis la prétendent coordinatrice — cas limite non observé.
        # Pas de push WS « groups » aux abonnés existants (mécanisme
        # broadcast absent — écart P4 documenté WS_EVENTS_CONFORMANCE) ;
        # GENA ZGT/GroupManagement émis par _group_join / explicitement ici.
        if ns.split(":")[0] == "groups" and command in (
                "modifyGroupMembers", "setGroupMembers", "createGroup"):
            d = self.dev
            me = d.idn.uuid

            def _strs(key):
                v = opts.get(key)
                return [x for x in v if isinstance(x, str)] \
                    if isinstance(v, list) else []

            if command != "createGroup" \
                    and cmd.get("groupId") != d.group_id:
                return []       # groupe inconnu → silence (rien d'inventé)
            if command == "modifyGroupMembers":
                targets = _strs("playerIdsToAdd")
                removed = _strs("playerIdsToRemove")
            else:
                targets, removed = _strs("playerIds"), []
            if command == "setGroupMembers" and me not in targets:
                await d._become_standalone()   # émet déjà ZGT/GM/AVT
            else:
                if command == "createGroup":
                    d.group_id = _gid(me)
                    d.members = [{"uuid": me, "name": d.idn.zone_name,
                                  "icon": d.idn.icon_url,
                                  "coordinator": True}]
                elif command == "setGroupMembers":
                    d.members = [m for m in d.members if m["uuid"] == me]
                for uid in removed:
                    d.members = [m for m in d.members if m["uuid"] != uid]
                for uid in targets:
                    if uid != me and not any(m["uuid"] == uid
                                             for m in d.members):
                        await d._group_join({"MemberID": uid})
                await d._emit("urn:upnp-org:serviceId:ZoneGroupTopology",
                              d._props_zgt())
                await d._emit("urn:upnp-org:serviceId:GroupManagement",
                              d._props_gm())
            coord = d.members[0] if d.members else {"uuid": me}
            pay = {"_objectType": "groupInfo",
                   "group": {"_objectType": "group", "id": d.group_id,
                             "name": coord.get("name") or d.idn.zone_name,
                             "coordinatorId": d.coordinator_uuid,
                             "playerIds": [m["uuid"] for m in d.members]}}
            h = dict(header, response=command, success=True,
                     type="groupInfo")
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # Volume — observé de MA (.2) : getVolume groupVolume:1/playerVolume:1
        # pollé toutes les ~15 s (silence → MA ferme la WS ~20 s et se relance).
        # Schemas : aiosonos v0.5.2 (api/namespaces/group_volume.py,
        # player_volume.py + models GroupVolume/PlayerVolume) = docs.sonos.com
        # types#groupvolume|playervolume → {_objectType, fixed, muted, volume}.
        # ACK set* : pattern observé (subscribe → type:"none" + {}) ; le type
        # d'ACK getVolume reflète l'_objectType du payload (pattern upnp/settings
        # observés ; aiosonos websockets.py:258 dispatche sur success+cmdId,
        # le type est ignoré pour les réponses de commande).
        if ns.split(":")[0] in ("groupVolume", "playerVolume") \
                and command in ("getVolume", "setVolume", "setMute",
                                "setRelativeVolume"):
            kind = ns.split(":")[0]
            p = self.dev.player
            # Bornes de règle utilisateur : ≤30 ABSOLU sur tout set actif
            # (22/12 « ne monte jamais le volume au-dessus de 30% »). Le
            # miroir passif du coordinateur (follow.py) ne borne PAS — il
            # suit le knob réel de l'utilisateur, pas une action de test.
            if command == "setVolume" and isinstance(opts.get("volume"), int):
                await self._apply_volume(opts["volume"])
            elif command == "setMute" and isinstance(opts.get("muted"), bool):
                p.mute = opts["muted"]
                self.dev.emit_sync(
                    "urn:upnp-org:serviceId:RenderingControl",
                    {"Mute": str(int(p.mute))})
            elif command == "setRelativeVolume":
                await self._apply_volume(
                    p.volume + int(opts.get("relativeVolume", 0)))
            if command == "getVolume":
                h = dict(header, response=command, success=True, type=kind)
                # Ordre {volume, muted, fixed} = GT réel (ZP120 sonde 22/12
                # 20:55) ; l'ancien {fixed, muted, volume} = aiosonos (cosmétique).
                pay = {"_objectType": kind, "volume": p.volume,
                       "muted": p.mute, "fixed": False}
            else:
                h = dict(header, response=command, success=True, type="none")
                pay = {}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # Playback — MA (.2) poll playback:1 getPlaybackStatus (~15 s).
        # Ground truth sonde Era 19:14 (LECTURE SEULE, idempotente) : header
        # type « playbackStatus » + groupId echoé ; payload {_objectType
        # playbackStatus, playbackState, isDucking, positionMillis,
        # previousItemId?, previousPositionMillis, playModes{_objectType
        # « playMode » SINGULIER (terrain > aiosonos « playModes »), repeat,
        # repeatOne, shuffle, crossfade}, availablePlaybackActions{_objectType
        # playbackAction, can*}, sourceIsLanSwappable?}.
        # Device virtuelle : état IDLE (machine play/pause/queue = futur travail
        # — dev.queue existe mais les transitions ne sont pas implémentées) ;
        # previousItemId omis (jamais joué, NotRequired aiosonos) ;
        # sourceIsLanSwappable=False — GT réel (ZP120 fw86.10 false, Era
        # fw97 true — live review 20:50 ; VM = identité ZP120) ; flags
        # canPlay/canStop=True miroir de l'IDLE Era observé.
        if ns.split(":")[0] == "playback" and command == "getPlaybackStatus":
            h = dict(header, response=command, success=True, type="playbackStatus")
            p = self.dev.player   # 23/12 : état live (crossfade ci-dessous)
            # 23/12 : playbackState LIVE. Avant : « PLAYBACK_STATE_IDLE » codé
            # en dur → MA/HA (.2) pollant playback:1 affichait « Inactif » même
            # quand la lecture tournait (radio TuneIn 09:00 : SetAVTransportURI
            # + Play → p.state=PLAYING côté UPnP, mais ce poll restait IDLE).
            # Mapping état transport UPnP (player.state) → vocabulaire
            # PlayBackState aiosonos (IDLE/Buffering/Paused/Playing — models.py
            # §PlayBackState ; PAUSED et non « PAUSED_PLAYBACK », BUFFERING
            # pour la transition).
            _pb_state = {"STOPPED": "PLAYBACK_STATE_IDLE",
                         "PLAYING": "PLAYBACK_STATE_PLAYING",
                         "PAUSED_PLAYBACK": "PLAYBACK_STATE_PAUSED",
                         "TRANSITIONING": "PLAYBACK_STATE_BUFFERING"}
            _playing = p.state == "PLAYING"
            _paused = p.state == "PAUSED_PLAYBACK"
            pay = {"_objectType": "playbackStatus",
                   "playbackState": _pb_state.get(p.state,
                                                  "PLAYBACK_STATE_IDLE"),
                   "isDucking": False,
                   # 23/12 : position live (avant : 0 codé en dur).
                   "positionMillis": p.position_millis(),
                   "previousPositionMillis": 0,
                   "playModes": {"_objectType": "playMode", "repeat": False,
                                 "repeatOne": False, "shuffle": False,
                                 # 23/12 : LIVE — avant : False codé en dur.
                                 # Le toggle app envoie SetCrossfadeMode
                                 # (mémorisé, device.py:442 ; probe 08:45 :
                                 # GetCrossfadeMode=1) mais le poll WS ~15 s
                                 # relisait False → l'UI rebondissait.
                                 "crossfade": p.crossfade not in ("0", "")},
                   "availablePlaybackActions": {
                       "_objectType": "playbackAction",
                       # GT IDLE (Era observé) : canPlay/canStop=True, reste
                       # False. 23/12 : canPause/canSeek suivent l'état live
                       # (False à l'arrêt = GT ; True en lecture/pause).
                       "canPlay": True, "canSkip": False, "canSkipBack": False,
                       "canSkipToPrevious": False,
                       "canSeek": _playing or _paused,
                       "canPause": _playing, "canStop": True, "canRepeat": False,
                       "canRepeatOne": False,
                       # GT ZP120 fw86.10 réel (live review 22/12 §6.2.3 :
                       # canCrossfade true chez le vrai ZP) ; le false VM
                       # miroitait l'Era IDLE — Connect:Amp = GT ZP.
                       "canCrossfade": True,
                       "canShuffle": False},
                   "sourceIsLanSwappable": False}  # GT ZP120 (Era : true)
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # playbackMetadata:1 getMetadataStatus — MA (.2) le poll toutes les
        # ~12-15 s. Avant : AUCUN handler → fallback `return []` (silence,
        # httpd.py §926) → timeout MA à chaque poll → « rien n'apparait ».
        # 23/12 : réponse VALIDE mais VIDE — tous les champs de MetadataStatus
        # sont NotRequired (aiosonos models.py §636 : container/currentItem/
        # nextItem/currentShow/streamInfo/playbackSession). Un objet vide est
        # honnête (la VM n'a pas de GT du schéma metadata en lecture ni de
        # résolution de station) et stoppe le timeout sans inventer de piste
        # fantôme. À enrichir quand la résolution TuneIn donnera nom/stream.
        if ns.split(":")[0] == "playbackMetadata" and \
                command == "getMetadataStatus":
            h = dict(header, response=command, success=True,
                     type="metadataStatus")
            pay = {"_objectType": "metadataStatus"}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # Settings joueur — MA (.2) poll settings:1 getPlayerSettings.
        # Ground truth sonde Era 19:14 + revue live 20:50 (LECTURE SEULE,
        # ENDPOINT_LIVE_REVIEW.md §6.2.2) : header type « playerSettings » +
        # playerId echoé ; payload {_objectType, volumeMode,
        # volumeScalingFactor, monoMode, enableSpatialAudio, enableSemiSleep,
        # enableHTSourceSleep, wifiDisable, meshDisable, sonosnetEnabled,
        # gainTrimDB, roomName, voice?, lineIn?, homeTheater, eq,
        # bluetoothPolicy?}. Adaptation donateur (Connect:Amp ZP120) :
        # voice OMITTED (GT : clé propre à l'ère/fw97 à micro — le vrai ZP120
        # fw86.10 ne l'émet pas) ; bluetoothPolicy INCLUS avec le seul
        # _objectType confirmé par GT (MED-10) : le vrai ZP120 fw86.10, sans
        # matériel BT lui non plus, émet la clé — capture tronquée après
        # l'objet → sous-champs UNKNOWN, délibérément non inventés ;
        # littéraux binaires fw86.0 : clé @0xbc74e4 (parmi les clés de
        # sérialisation getPlayerSettings), valeur @0xc04c18 (vocabulaire
        # _objectType) ; l'ère fw97 NE l'émet pas (clé propre aux ZP fw86).
        # lineIn inclus (capability LINE_IN) ; eq LIVE depuis le joueur
        # (23/12 — cf. ci-dessous) ; roomName = zone_name ;
        # enableSpatialAudio True cohérent avec swGen 2 présenté.
        if ns.split(":")[0] == "settings" and command == "getPlayerSettings":
            h = dict(header, response=command, success=True,
                     type="playerSettings")
            p = self.dev.player   # 23/12 : état live (eq ci-dessous)
            pay = {"_objectType": "playerSettings",
                   "volumeMode": "VARIABLE", "volumeScalingFactor": 1.0,
                   "monoMode": False, "enableSpatialAudio": True,
                   "enableSemiSleep": False, "enableHTSourceSleep": False,
                   "wifiDisable": False, "meshDisable": False,
                   "sonosnetEnabled": True, "gainTrimDB": 0.0,
                   "bluetoothPolicy": {"_objectType":
                                       "bluetoothPolicySettings"},
                   "roomName": idn.zone_name,
                   "lineIn": {"_objectType": "lineInSettings",
                              "sourceLatency": 75, "instanceId": "0"},
                   "homeTheater": {"_objectType": "homeTheaterOptions",
                                   "nightMode": False, "enhanceDialog": False,
                                   "enhanceDialogLevel": 0,
                                   "enableTrueRoom": False},
                   # 23/12 : LIVE — avant : 0/0/False codés en dur. SetTreble/
                   # SetBass SOAP mémorisent (device.py:591-592 ; probe 08:45 :
                   # treble=4 bass=4) mais le poll relisait 0 → sliders
                   # rebondissaient.
                   "eq": {"_objectType": "eqSettings", "treble": p.treble,
                          "bass": p.bass, "loudness": bool(p.loudness)}}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # Settings protégés (famille household) — l'app officielle (.126) les
        # poll toutes les 6 s pendant « Ajouter un produit » ; le silence fait
        # piétiner la session (~10 polls sans réponse → teardown) et
        # « Virtual Room » disparaît de l'app. Ground truth agent RE
        # (anacapad.orig fw86, vérifié octet par octet) : _objectType
        # « protectedSettings » / « protectedAdminSettings ».
        # GT LIVE (revue 22/12 20:50, .214 fw86.10 + Era fw97) : un vrai
        # appareil répond TOUJOURS globalError ERROR_NO_PERMISSION à
        # getProtectedSettings SANS le scope admin — jamais succès+vide.
        # Le challenge wwwAuthenticate est capturé tel quel ci-dessous.
        if ns.split(":")[0] == "settings" and command == "getProtectedSettings":
            h = dict(header, response=command, success=False,
                     type="globalError")
            pay = {"errorCode": "ERROR_NO_PERMISSION",
                   "wwwAuthenticate":
                       "Bearer realm=\"service\",error=\"insufficient_scope\","
                       "error_description=\"Permissions are insufficient\""}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames
        if ns.split(":")[0] == "settings" and command == "getProtectedAdminSettings":
            # Pas de GT réel pour celle-ci (l'app ne la poll pas pendant
            # l'ajout ; revue live non couvrante) → on ne FABRIQUE PAS une
            # erreur : succès+vide conservé (comportement précédent, documenté).
            obj = "protectedAdminSettings"
            h = dict(header, response=command, success=True, type=obj)
            pay = {"_objectType": obj}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # systemTime.getTimeZoneInfo — household-level (householdId dans la
        # commande, PAS de playerId). L'app (.126) l'a posée pendant « Ajouter
        # un produit » (22/12 20:38:22) → notre silence = « Command
        # systemTime.getTimeZoneInfo failed: MuseTransportError$TimedOut » +
        # « com.sonos.sdk.settings: Unable to get timezone null » (logcat) —
        # écart device-side n°1 de la session #4. Ground truth ZP120 .214
        # fw 86.10 (sonde LECTURE SEULE 22/12 20:41, authorization user) :
        # header type « timeZoneInfo » + payload {_objectType, id:27,
        # autoAdjustDST:true}, une seule frame puis silence. id = fuseau du
        # foyer (même household que la VM) ; jadx : modèle TimeZoneInfo
        # (id int / autoAdjustDST bool), client app wm8.java (seuls getTime-
        # ZoneInfo/setTimeZoneInfo ; set = POST cloud UI réglages, pas de
        # ground truth device-side → silence gardé, toléré par l'app).
        if ns == "systemTime" and command == "getTimeZoneInfo":
            h = dict(header, response=command, success=True,
                     type="timeZoneInfo")
            pay = {"_objectType": "timeZoneInfo", "id": 27,
                   "autoAdjustDST": True}
            frames.append(self._ws_frame(0x1, json.dumps([h, pay]).encode()))
            return frames

        # musicServiceAccounts.getPreferredMusicServiceAccount — l'app (.126)
        # l'a posé pendant l'énumération (22/12 19:48, household-level) sans
        # réponse de notre part ; le silence a été TOLÉRÉ (session WS restée
        # vivante 4 min+ en pings). Ground truth Era fw 97 (sonde 19:52,
        # LECTURE SEULE) : header type « musicServiceAccount » + payload
        # {_objectType, nickname, id, isGuest, service:{_objectType service,
        # name, id, images}} — mais l'Era a un compte Spotify lié. La forme
        # « aucun compte » (notre cas : VM sans service de musique) est
        # inconnue → on garde le SILENCE plutôt que d'inventer une forme qui
        # pourrait faire afficher un compte fantôme par l'app. En attente de
        # l'analyse côté app (agent → sonosvm/docs/APP_DEVICE_CONTRACT.md).
        # portableSurrounds#getHouseholdDockingStatus (household, apiVersion 3)
        # observé SANS réponse pendant l'ajout (22/12 20:26:50) → TimedOut
        # côté app mais TOLÉRÉ (flux continué, teardown propre 20:27:26) ;
        # pas de portableSurrounds ni dans le donateur fw 86 (anacapad) ni
        # dans l'Era fw 97 → namespace hors périmètre ZP120, silence gardé.
        # Autres commandes (SetString, namespaces non observés…) : schéma non
        # capturé → silence (le client a un timeout par commande et se relance).
        return []

    # --- upnpDeviceProperties : dispatch (WS + facade REST) ------------------
    # L'état vit dans Device (_devprops_state/_autoplay_for/_dp_get_values/
    # _dp_set — source de vérité unique partagée avec SOAP :1400, HIGH-1
    # review statique). Défauts + ground truth Era fw 97 (sondes 20:33/20:34,
    # LECTURE SEULE) : commentaires dans device.py.

    def _upnp_call_payload(self, ns: str, opts: dict,
                           err_code: int = 800) -> tuple[dict, int]:
        """Dispatch {method, input[], output[]} → (payload, code REST).

        Partagé : branche WS upnpDeviceProperties (err_code=800, pattern
        upnpSystemProperties déjà toléré par l'app) et facade REST
        /api/v1/players/{pid}/{ns} (err_code=401 + HTTP 499 = forme Era
        ground truth 20:33 pour méthode inconnue). Catalogue : n75.java
        (app 92.01.7) — 7 Get*, 7 Set* + EnterConfigMode/ExitConfigMode
        (wizard TrueRoom, k48.java l.149/201). input/output peuvent être
        ABSENTS ou NULL sur le fil (q4l.java : output null pour les Set et
        le wizard) → `or []` défensif."""
        method = opts.get("method") or ""
        inputs = {x.get("name"): x.get("value")
                  for x in (opts.get("input") or []) if isinstance(x, dict)}
        outputs = [x.get("name") for x in (opts.get("output") or [])
                   if isinstance(x, dict) and x.get("name")]

        def err():
            return ({"_objectType": "upnpError",
                     "errorCode": "ERROR_COMMAND_FAILED",
                     "reason": f"Upnp command failed with return code {err_code}",
                     "result": err_code}, 499)

        # --- EnterConfigMode/ExitConfigMode (k48.java l.149/201) : sortie
        # NULL → result:0 SEUL, pas de parameters (même pattern que les Sets).
        # Entrées Mode="trueroom"/Options="volume="/"success=" non validées :
        # aucun GT d'échec, le wizard doit pouvoir continuer. ---------------
        if method in ("EnterConfigMode", "ExitConfigMode"):
            return ({"_objectType": "upnpResponse", "result": 0}, 200)

        # --- Set* : persistance mémoire + ACK result:0 SANS parameters
        # (la app n'en extrait pas : q4l(10, method, list, null), i4l.java ;
        # « parameters » optionnel d'après le codec g6l.java) ---------------
        if method.startswith("Set"):
            if not self.dev._dp_set(method, inputs):
                return err()
            return ({"_objectType": "upnpResponse", "result": 0}, 200)

        # --- Get* : catalogue n75.java --------------------------------------
        if method not in ("GetAutoplayRoomUUID", "GetAutoplayLinkedZones",
                          "GetAutoplayVolume", "GetUseAutoplayVolume",
                          "GetLEDState", "GetButtonLockState", "GetZoneInfo"):
            return err()
        values = self.dev._dp_get_values(method, inputs)
        params = []
        for name in outputs:
            if name not in values:
                # sortie inconnue → erreur visible plutôt qu'omission :
                # l'app exige TOUTES les sorties non null (i4l.java :
                # omission = « Async method threw error », pire que 800).
                return err()
            params.append({"_objectType": "upnpParameter", "secure": False,
                           "name": name, "value": values[name]})
        # Écho des entrées — Era 20:33 : GetAutoplay* renvoie aussi Source
        for name, value in inputs.items():
            if name not in outputs:
                params.append({"_objectType": "upnpParameter", "secure": False,
                               "name": name, "value": value})
        return ({"_objectType": "upnpResponse", "result": 0,
                 "parameters": params}, 200)

    async def _upnp_generic_call(self, ns: str,
                                 opts: dict) -> tuple[dict, bool]:
        """MED-1 — `call` upnp* unifié : dispatch {method, input[], output[]}
        vers le MÊME handler de service UPnP que le SOAP :1400
        (dev.handle_control via UPNP_WS_SVC) → (payload, ok) ; ok=False →
        l'appelant émet l'erreur GT de sa surface (WS 800 / REST 499+401).

        Enveloppe = le seul pattern upnp* WS observé (Era fw97, sondes
        19:52 + 20:33 LECTURE SEULE) : succès → upnpResponse result:0 +
        parameters[upnpParameter{name, value, secure:false}] = args out SOAP
        (filtrés par `output` si présent — l'app exige TOUTES les sorties
        non null, i4l.java : omission = « Async method threw error », pire
        que 800) ; méthodes Set/sans args out (Play, Stop, Set*) → result:0
        SANS parameters (GT Set DeviceProperties + q4l.java : output null).
        Méthode/service inconnu → 401 SOAP → ok=False."""
        method = opts.get("method") or ""
        inputs = {x.get("name"): x.get("value")
                  for x in (opts.get("input") or []) if isinstance(x, dict)}
        outputs = [x.get("name") for x in (opts.get("output") or [])
                   if isinstance(x, dict) and x.get("name")]
        out, code = await self.dev.handle_control(
            UPNP_WS_SVC.get(ns, ""), method, inputs)
        names = outputs or list(out.keys())
        if code != 0 or any(n not in out for n in names):
            return {}, False
        params = [{"_objectType": "upnpParameter", "secure": False,
                   "name": n, "value": str(out[n])} for n in names]
        pay = {"_objectType": "upnpResponse", "result": 0}
        if params:
            pay["parameters"] = params
        return pay, True

    def _ws_groups_payload(self, with_playback: bool = False) -> dict:
        """Payload Groups vu DEPUIS ce device — dérivé de dev.members
        (coordinateur en tête). Formes 100 % observées sur l'Era 100 (sonde
        19:11) pour le membre-soi : groups[], players[] (websocketUrl,
        softwareVersion, apiVersion, minApiVersion, isUnregistered,
        capabilities, zoneInfo{activeZone/activeZoneMember/zoneMemberState},
        deviceIds[], devices[deviceInfo]). Membres EXTERNES (join BGCAS /
        modifyGroupMembers) : entrée minimale {_objectType:"player", id,
        name} — seul format documenté (fixtures tests aiosonos 0.5.2
        group.py) ; deviceInfo/websocketUrl inconnus pour eux → omis (rien
        d'inventé). Clé « partial » retirée : absente d'Era ground-truth
        (sonde 20:17) ; ignorée par l'app de toute façon
        (ignoreUnknownKeys=true, WS_EVENTS_CONFORMANCE.md a.2). Valeurs :
        identité donateur + capabilities observées sur le vrai ampli .214
        (ZP120 fw 86.10, même famille fw 86 que le donateur — binaire fw86.0-67170).
        with_playback=True (getGroups UNIQUEMENT — GT live review 20:50) :
        playbackState par groupe ; l'événement subscribe groups n'en a PAS
        (le réel non plus)."""
        i = self.dev.idn
        d = self.dev
        wss = f"wss://{i.host}:1443/websocket/api"
        players = []
        for m in d.members:
            if m["uuid"] == i.uuid:
                players.append({
                    "_objectType": "player", "id": i.uuid,
                    "name": i.zone_name,
                    "websocketUrl": wss,
                    "softwareVersion": i.software_version,
                    "apiVersion": i.api_version,
                    "minApiVersion": i.min_api_version,
                    "isUnregistered": False,
                    "capabilities": ["PLAYBACK", "CLOUD", "LINE_IN",
                                     "AUDIO_CLIP"],
                    "zoneInfo": {"_objectType": "activeZone",
                                 "name": i.zone_name,
                                 "members": [{"_objectType":
                                              "activeZoneMember",
                                              "id": i.uuid, "channelMap": [],
                                              "state": {"_objectType":
                                                        "zoneMemberState",
                                                        "disconnected":
                                                        False}}]},
                    "deviceIds": [i.uuid],
                    "devices": [self._device_info(i)],
                })
            else:
                players.append({"_objectType": "player", "id": m["uuid"],
                                "name": m.get("name") or m["uuid"]})
        coord = d.members[0] if d.members else {"uuid": i.uuid}
        grp = {"_objectType": "group", "id": d.group_id,
               "name": coord.get("name") or i.zone_name,
               "coordinatorId": d.coordinator_uuid,
               "playerIds": [m["uuid"] for m in d.members]}
        if with_playback:
            # GT réel getGroups (live review 20:50) : playbackState par groupe.
            # 23/12 : LIVE (avant : IDLE codé en dur — « VM jamais jouée »).
            # La VM est coordinatrice standalone → l'état du groupe = l'état
            # transport du player VM. Même mapping vocab aiosonos que
            # playback:1 getPlaybackStatus (IDLE/Buffering/Paused/Playing).
            grp["playbackState"] = {
                "STOPPED": "PLAYBACK_STATE_IDLE",
                "PLAYING": "PLAYBACK_STATE_PLAYING",
                "PAUSED_PLAYBACK": "PLAYBACK_STATE_PAUSED",
                "TRANSITIONING": "PLAYBACK_STATE_BUFFERING",
            }.get(d.player.state, "PLAYBACK_STATE_IDLE")
        return {
            "_objectType": "groups",
            "groups": [grp],
            "players": players,
        }

    @staticmethod
    def _ws_alarm_clock_xml(player_id: str) -> str:
        """XML GENA propertyset horloge — forme EXACTE ground truth Era 20:17
        (frame upnpEvent décodée, sonde LECTURE SEULE). Valeurs TimeZone /
        TimeServer / TimeGeneration reprises de l'Era (même foyer ; blob
        timezone opaque) ; AlarmListVersion = <playerId>:0 (notre device,
        liste d'alarmes vide)."""
        return (
            '<e:propertyset xmlns:e="urn:schemas-upnp-org:event-1-0">'
            '<e:property><TimeZone>ffc40a000503000003000502ffc4</TimeZone>'
            '</e:property>'
            '<e:property><TimeServer>0.sonostime.pool.ntp.org,'
            '1.sonostime.pool.ntp.org,2.sonostime.pool.ntp.org,'
            '3.sonostime.pool.ntp.org</TimeServer></e:property>'
            '<e:property><TimeGeneration>20000001</TimeGeneration></e:property>'
            f'<e:property><AlarmListVersion>{player_id}:0</AlarmListVersion>'
            '</e:property>'
            '<e:property><TimeFormat>INV</TimeFormat></e:property>'
            '<e:property><DateFormat>INV</DateFormat></e:property>'
            '<e:property><DailyIndexRefreshTime></DailyIndexRefreshTime>'
            '</e:property>'
            '</e:propertyset>')

    @staticmethod
    def _device_info(i) -> dict:
        """Bloc deviceInfo — /api/v1/.../info ET événements WS groups.

        Ground truth génération fw 86 (la nôtre — donateur binaire fw86.0-67170,
        identité VM 86.11-82170) : vrai
        ampli .214 (ZP120, fw 86.10) observé via getGroups de l'Era (sonde
        LECTURE SEULE 19:20, entrée complète consignée dans docs/API_V1.md) :
        - model = TAG COMPLET « ZP120 » (l'Era fw 97 épingle « S57 » —
          différence de génération fw, corrélation agent RE : ZP120 est le
          codename fw 86) ; notre « 120 » épinglé était une invention —
          suspecté de faire ignorer le device par le catalogue de l'app ;
        - color « White », hwVersion « 1.17.3.1-2.1 », versions 4 clés
          (controlAPI/trueplaySDK/audioTxProtocol/htAudioTxProtocol),
          capabilities 4 (+AUDIO_CLIP) — toutes observées sur .214 ;
        - deviceFeatures : 18 features matérielles Connect:Amp observées sur
          .214 (fw 86.10, re-sonde LECTURE SEULE 22/12 21:00 — noms + ordre
          capturés) ; l'ancienne affirmation « .214 sans » venait d'une
          capture TRONQUÉE, contredite par la revue live 20:49 (18 features) ;
        - ordre des clés = .214 (revu 22/12 : versions APRÈS minApiVersion).
        ⚠️ color donateur (identity color:1) non mappée — « White » = valeur
        .214 (même modèle) ; confirmation agent RE en attente.

        Sourcing modèle : capabilities/deviceFeatures/color/versions viennent
        du bloc profil (« DEFAULT_CONSTS » = miroir des valeurs .214 ci-dessus ;
        era_100 : capabilities[8] + deviceFeatures USB_LINEIN + controlAPI
        3.7.3/1.54.1 — WS_EVENTS_CONFORMANCE b.2/b.3).
        """
        mac_hex = i.mac.replace(":", "").upper()
        # Era : serialNumber = « <MAC-tirets>:<suffixe> » (02-00-00-00-00-02:3) ;
        # serial identité exemple = 020000000001G → suffixe « G ».
        # ⚠️ Anomalie PRÉEXISTANTE (gap documenté docs/MODEL_PROFILES.md) : la
        # tranche [12:] suppose un serial compact ; avec un serial au format GT
        # tireté (19 car.) elle duplique une portion (« …E1-E2:E1-E2:9 »).
        # Inchangée — la byte-identité des épingles (addendum 23/12) l'impose.
        serial = (f"{i.mac.replace(':', '-')}:{i.serial[12:]}"
                  if len(i.serial) > 12 else i.serial)
        return {
            "_objectType": "deviceInfo",
            "id": i.uuid,
            "serialNumber": serial,
            "deviceId": mac_hex,
            "model": i.zp_tag,  # .214 fw 86 : tag COMPLET « ZP120 »
            "modelDisplayName": i.display_name,
            "color": pget(i, "color"),   # .214 observé ; map color donateur inconnue
            "capabilities": pget(i, "capabilities"),
            # deviceFeatures GT — re-sonde .214 (ZP120 fw 86.10, 22/12 21:00,
            # LECTURE SEULE) : 18 features matérielles Connect:Amp ; position
            # dans l'ordre de clés = après capabilities, avant apiVersion (.214).
            # VM = même modèle → mêmes 18 (bloc profil « device_features »).
            "deviceFeatures": [{"_objectType": "feature", "name": n}
                               for n in pget(i, "device_features")],
            "apiVersion": i.api_version,
            "minApiVersion": i.min_api_version,
            "versions": {"_objectType": "sdkVersions",
                         # .214 observé : controlAPI = [apiVersion] ; Era GT
                         # b.2 = ["3.7.3","1.54.1"] (bloc profil si défini).
                         "controlAPI": (profile_of(i).get("control_api_versions")
                                        or [i.api_version]),
                         "trueplaySDK": [pget(i, "trueplay_sdk_versions")],
                         "audioTxProtocol": [int(pget(i, "node_proto_versions"))],
                         "htAudioTxProtocol": [int(pget(i, "hta_frame_versions"))]},
            "name": i.zone_name,
            "websocketUrl": f"wss://{i.host}:1443/websocket/api",
            "softwareVersion": i.software_version,
            "hwVersion": i.hw_version_str or "1.17.3.1-2.1",  # .214 (fw 86 ZP120)
            "swGen": i.sw_generation,
            "quarantineReasons": [],
        }

    async def _websocket(self, reader, writer, path, headers):
        """Serveur RFC 6455 (handshake + boucle de frames).

        Objectif immédiat : apprendre le protocole message par message —
        chaque frame reçue est journalisée (l'app officielle 92.1.7 se
        connecte dès qu'elle parse discoveryInfo ; ses premiers messages
        donneront le schéma exact à implémenter). ping→pong et close gérés.
        """
        peer = writer.get_extra_info("peername") or ("", 0)
        key = headers.get("sec-websocket-key", "")
        print(f"[{time.strftime('%H:%M:%S')}] ws upgrade {peer[0]}:{peer[1]} {path}"
              f" ver={headers.get('sec-websocket-version', '-')}"
              f" proto={headers.get('sec-websocket-protocol', '-')}", flush=True)
        if not key:
            writer.write(b"HTTP/1.1 400 Bad Request\r\n"
                         b"Connection: close\r\n\r\n")
            await writer.drain()
            return
        accept = base64.b64encode(
            hashlib.sha1((key + self.WS_GUID).encode()).digest()).decode()
        head = ("HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                # GT réel (live review 20:50) : les réels mettent Server au
                # handshake 101 ; la VM ne le mettait pas.
                f"Server: {self._server_hdr()}\r\n")
        proto = headers.get("sec-websocket-protocol")
        if proto:
            head += f"Sec-WebSocket-Protocol: {proto.split(',')[0].strip()}\r\n"
        writer.write((head + "\r\n").encode())
        await writer.drain()
        print(f"[{time.strftime('%H:%M:%S')}] ws 101 OK {peer[0]}:{peer[1]}",
              flush=True)
        # Registre de connexion (subscribes à événements poussés :
        # playerVolume/groupVolume — voir _ws_broadcast_volume) ; retiré à
        # chaque sortie de boucle (close / coupure / exception).
        conn = {"writer": writer, "peer": peer[0], "subs": {}}
        self._ws_subs.append(conn)
        frag = b""
        frag_op = 1
        while True:
            try:
                b1, b2 = await reader.readexactly(2)
                fin, opcode = b1 & 0x80, b1 & 0x0F
                masked, ln = b2 & 0x80, b2 & 0x7F
                if ln == 126:
                    ln = int.from_bytes(await reader.readexactly(2), "big")
                elif ln == 127:
                    ln = int.from_bytes(await reader.readexactly(8), "big")
                mask = await reader.readexactly(4) if masked else None
                payload = await reader.readexactly(ln) if ln else b""
                if mask:
                    payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            except (asyncio.IncompleteReadError, ConnectionResetError):
                print(f"[{time.strftime('%H:%M:%S')}] ws closed (client) "
                      f"{peer[0]}:{peer[1]}", flush=True)
                self._disconnect(conn)
                break
            except Exception:
                import traceback, sys
                traceback.print_exc()
                sys.stdout.flush()
                self._disconnect(conn)
                break
            if opcode == 0x8:  # close
                print(f"[{time.strftime('%H:%M:%S')}] ws CLOSE frame {peer[0]} "
                      f"({len(payload)} o)", flush=True)
                try:
                    writer.write(self._ws_frame(0x8, payload[:125]))
                    await writer.drain()
                except Exception:
                    pass
                self._disconnect(conn)
                break
            if opcode == 0x9:  # ping -> pong
                print(f"[{time.strftime('%H:%M:%S')}] ws ping {peer[0]} "
                      f"({len(payload)} o)", flush=True)
                try:
                    writer.write(self._ws_frame(0xA, payload))
                    await writer.drain()
                except Exception:
                    pass
                continue
            if opcode == 0xA:  # pong
                print(f"[{time.strftime('%H:%M:%S')}] ws pong {peer[0]} "
                      f"({len(payload)} o)", flush=True)
                continue
            if opcode in (0x0, 0x1, 0x2):
                if opcode != 0x0:
                    frag, frag_op = payload, opcode
                else:
                    frag += payload
                if not fin:
                    continue
                data, frag = frag, b""
                if frag_op == 1:
                    print(f"[{time.strftime('%H:%M:%S')}] ws TEXT {peer[0]}: "
                          f"{data.decode('utf-8', 'replace')}", flush=True)
                else:
                    try:
                        # MA (Music Assistant) envoie du JSON binaire —
                        # loggé EN ENTIER pour apprendre le schéma live.
                        print(f"[{time.strftime('%H:%M:%S')}] ws BIN/json "
                              f"{peer[0]}: {data.decode('utf-8')}", flush=True)
                    except UnicodeDecodeError:
                        print(f"[{time.strftime('%H:%M:%S')}] ws BIN {peer[0]}: "
                              f"{len(data)} o {data[:40]!r}", flush=True)
                # Réponse aux commandes [command, options] — voir _ws_respond.
                try:
                    arr = json.loads(data.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    arr = None
                if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                    opts = arr[1] if len(arr) > 1 and isinstance(arr[1], dict) else {}
                    try:
                        frames = await self._ws_respond(arr[0], opts, conn)
                    except Exception:
                        import traceback, sys
                        traceback.print_exc()
                        sys.stdout.flush()
                        frames = []
                    if frames:
                        try:
                            for fr in frames:
                                writer.write(fr)
                            await writer.drain()
                            print(f"[{time.strftime('%H:%M:%S')}] ws -> {peer[0]}: "
                                  f"{len(frames)} frame(s) "
                                  f"{arr[0].get('namespace')}#"
                                  f"{arr[0].get('command')}", flush=True)
                        except Exception:
                            pass

    async def _read_req(self, reader):
        line = await reader.readline()
        if not line:
            return None
        parts = line.decode("latin1").split()
        if len(parts) < 2:
            return None
        meth, path = parts[0].upper(), parts[1]
        headers = {}
        while True:
            ln = await reader.readline()
            if ln in (b"\r\n", b"\n", b""):
                break
            k, _, v = ln.decode("latin1").partition(":")
            headers[k.strip().lower()] = v.strip()
        body = b""
        if "content-length" in headers:
            body = await reader.readexactly(int(headers["content-length"]))
        return meth, path, headers, body

    # ------------------------------------------------------------- route
    async def _route(self, meth, path, headers, body, peer=("127.0.0.1", 0)):
        d = self.dev
        xmlhdr = {"Content-Type": "text/xml; charset=utf-8"}
        if path == "/":
            # GT 23/12 00:29 : racine = 403 Sonos (cf. _ROOT_403_BODY/HDRS),
            # pas un 404 nu — le probe TopologyMonitorProbe de ZP120 fingerprinte.
            return 403, dict(_ROOT_403_HDRS), _ROOT_403_BODY
        if path in ("/xml/device_description.xml", "/rootDesc.xml"):
            return 200, xmlhdr, templates.device_description(
                self.htdocs, d.idn).encode()
        if path == "/xml/group_description.xml":
            m0 = d.members[0]["name"] if d.members else d.idn.zone_name
            if d.idn.sw_generation >= 2:
                return 200, xmlhdr, templates.group_description_v2(
                    d.idn, m0, group_uuid=d.idn.uuid).encode()
            return 200, xmlhdr, templates.group_description(
                self.htdocs, d.idn, m0, group_uuid=d.idn.uuid).encode()
        if path == "/status" and d.idn.sw_generation >= 2:
            return 200, {"Content-Type": "text/html"}, \
                templates._STATUS_MENU.encode()
        if path == "/status/zp" and d.idn.sw_generation >= 2:
            sd = d.idn.mac.replace(":", "-")
            return 200, xmlhdr, templates.status_zp_xml(
                d.idn, host_ip=d.idn.host, serial_dash=sd + ":3").encode()
        if path in ("/status", "/status.php"):
            if d.idn.sw_generation >= 2:      # removed on S2 (Era capture: 404)
                return 404, {}, b""
            g = (d.members[0]["name"] + "/" + d.group_id) if d.members else None
            return 200, xmlhdr, templates.status_xml(d.idn, group=g).encode()
        if path.startswith("/xml/"):
            f = self.htdocs / path.lstrip("/")
            if f.is_file():
                return 200, xmlhdr, f.read_bytes()
            return 404, {}, b""
        if path.startswith("/img/"):
            f = self.htdocs / path.lstrip("/")
            if f.is_file():
                return 200, {"Content-Type": "image/png"}, f.read_bytes()
            return 404, {}, b""
        if meth == "POST" and path.endswith("/Control"):
            svc = self._svc_from_path(path)
            action, args = soap.parse_request(body.decode("latin1"))
            if action is None:
                return 400, xmlhdr, soap.fault(401, "no action").encode()
            out, code = await d.handle_control(svc, action, args, peer=peer)
            if code:
                # Action inconnue / service inconnu : journaliser pour voir
                # ce que les clients réels (app Sonos, Music Assistant…)
                # appellent et implémenter au fur et à mesure.
                keys = list(args) if hasattr(args, "__iter__") else args
                print(f"[{time.strftime('%H:%M:%S')}] soap FAIL {svc}/{action} "
                      f"code={code} peer={peer[0]} args={keys}", flush=True)
                return 500, xmlhdr, soap.fault(code, action).encode()
            # Trace d'ACTION (le log path-only ne montrait que le POST sans
            # l'action SOAP) : diagnostic groupement MA 22/12 23:45 — les
            # actions réelles (app .126, MA .2) restent invisibles sinon.
            # SetAVTransportURI : URI journalisée (query/fragment coupés).
            if action == "SetAVTransportURI" and hasattr(args, "get"):
                u = str(args.get("CurrentURI", "")).split("?", 1)[0].split("#", 1)[0]
                print(f"[{time.strftime('%H:%M:%S')}] soap OK {svc}/{action} "
                      f"peer={peer[0]} uri={u[:80]}", flush=True)
            else:
                print(f"[{time.strftime('%H:%M:%S')}] soap OK {svc}/{action} "
                      f"peer={peer[0]}", flush=True)
            st = SVC_TYPES.get(svc, "urn:schemas-upnp-org:service:upnp:1")
            return 200, xmlhdr, soap.response_xml(action, out, st).encode()
        if meth in ("SUBSCRIBE", "UNSUBSCRIBE") and path.endswith("/Event"):
            return await self._gena(meth, path, headers)
        # NOTIFY GENA entrant (fix 1, 23/12) : un pair livre nos abonnements
        # (callback http://<vm>:<port>/notify, http_notify.py). Dispatch
        # GenaClient par SID ; 412 = SID inconnu (précondition GENA échouée).
        if meth == "NOTIFY" and path == "/notify":
            gena = getattr(d, "_gena", None)
            if gena is None:
                return 404, {}, b""
            ok = await gena.dispatch_notify(headers, body)
            return (200, {}, b"") if ok else (412, {}, b"")
        if meth == "POST" and path == "/Support/...":
            return 200, xmlhdr, b""
        if path.startswith("/Support"):
            return 200, xmlhdr, b"<Support/>"
        # --- REST API locale /api/v1/ (capture app Sonos 2026-12-22) --------
        if path.startswith("/api/v1/"):
            i = d.idn
            # Journaliser les en-têtes de la requête : savoir ce que l'app
            # envoie (clé API ? jeton ?) et affiner le schéma réellement
            # attendu au fil des essais.
            print(f"[{time.strftime('%H:%M:%S')}] api/v1 {peer[0]} {meth} {path} "
                  f"hdrs={headers}", flush=True)
            if path.rstrip("/").endswith("/info"):
                # Route confirmée par (a) la clé TXT mDNS `info=` de l'ampli
                # réel (.214, fw récent) et (b) la table de routes d'anacapad
                # (`players/{playerId}/info`, triplet `playerId,info,getInfo`).
                # SCHÉMA RÉEL capturé de l'Era 100 (.132, fw 97.1) le 22 déc.
                # 2026 — GET avec la clé API de l'app officielle → 200, identique
                # sur /players/local/info et /players/<uuid>/info (donc schéma
                # compatible MA). L'ancien schema PLAT (deviné) n'était pas
                # exploitable par l'app officielle (.126, Sonos/92.1.7) : device
                # invisible dans « Ajouter un produit » malgré TLS OK + 200.
                # fw donateur 86.0 antérieur à la validation de clé API → on
                # répond 200 quelle que soit la clé.
                # TODO (agent RE anacapad fw86.0-67170) : confirmer les champs
                # propres fw 86 — capabilities, deviceFeatures, versions, hwVersion,
                # color, dérivation de `model`.
                mac_hex = i.mac.replace(":", "").upper()
                wss = f"wss://{i.host}:1443/websocket/api"  # sslport 1443
                body_obj = {
                    "_objectType": "discoveryInfo",
                    "device": self._device_info(i),
                    "householdId": i.muse_household_id,
                    "locationId": i.location_id,
                    "playerId": i.uuid,
                    "deviceId": mac_hex,
                    "groupId": d.group_id,
                    "websocketUrl": wss,
                    "restUrl": f"https://{i.host}:1443/api",
                    "allowGuestAccess": True,
                    "credentialTypeAllowed": "API_KEY",
                }
                return 200, {"Content-Type": "application/json"}, \
                    json.dumps(body_obj).encode()
            # --- Facade REST v1 = UPnP over JSON ----------------------------
            # Ground truth Era fw 97 (sonde 20:33, LECTURE SEULE) :
            # POST /api/v1/players/{pid}/{namespace} avec corps
            # {method, input[], output[]} (même schéma que la commande WS
            # « call ») → 200 + UpnpResponse JSON ; méthode inconnue → HTTP
            # 499 + upnpError result 401. L'app (wizard gwb.java l.564 →
            # rge.java) POSTe upnpZoneGroupTopology/CheckForUpdate — observé
            # 22/12 20:28:24 vers notre VM → 404 (étape firmware du wizard
            # bloquée). Le corps ne contient PAS de JWT (il est dans les
            # en-têtes, déjà journalisés) ; on ne journalise que ns+méthode.
            segs = [s for s in path.rstrip("/").split("/") if s]
            # --- MED-6 : PUT /api/v1/players/{pid}/devices/transfer ---------
            # GT table de routes anacapad fw86.0 (.orig c146747d, fichier
            # 0xb65be4) : « players/{playerId}/devices/transfer » + triplet
            # « playerId,devices,transferDeviceRegistration » + variante
            # « households/{householdId}/players/{playerId}/devices/transfer ».
            # Côté app (oae.java:85) : transferDeviceRegistration, lc3.d = PUT
            # (enum lc3 : a=DELETE b=GET c=POST d=PUT e=PATCH ; lc3.b=GET
            # confirmé live sur .../devices/registration), API 1.38.0, corps =
            # chaîne JSON (MUSE_SETUP_TARGET/NAME — MuseDelegate ~l.1756),
            # réponse EmptySerializable = corps VIDE. Préfixe /api/v1 observé
            # live (.126 → VM sur /info ; sonde Era 20:33 sur la variante
            # registration). La route « nue » players/... de la table binaire
            # = entrée du routeur (préfixe ajouté par le transport app).
            # Comportement VM : ACK 200 corps vide ; log des CLÉS du corps
            # uniquement (valeurs jamais loggées — peuvent porter un HHID).
            # Le transfert de registration est un chemin cloud/muse : hors-
            # ligne il n'y a rien à transférer. JAMAIS de probe PUT sur un
            # vrai device (mutant d'état — hors autorisation lecture seule).
            if meth == "PUT" and (
                    (len(segs) >= 6 and segs[2] == "players"
                     and segs[4] == "devices" and segs[5] == "transfer")
                    or (len(segs) >= 8 and segs[2] == "households"
                        and segs[4] == "players" and segs[6] == "devices"
                        and segs[7] == "transfer")):
                try:
                    bo = json.loads(body.decode("utf-8")) if body else {}
                    keys = sorted(bo.keys()) if isinstance(bo, dict) else []
                except Exception:
                    keys = []
                print(f"[{time.strftime('%H:%M:%S')}] MED-6 transfer "
                      f"{peer[0]} {path} body_keys={keys} len={len(body)}",
                      flush=True)
                return 200, {}, b""
            if len(segs) >= 5 and segs[2] == "players" and segs[4] != "info":
                ns = segs[4]
                if meth == "POST":
                    try:
                        opts = json.loads(body.decode("utf-8")) if body else {}
                        if not isinstance(opts, dict):
                            opts = {}
                    except Exception:
                        opts = {}
                    mname = opts.get("method")
                    print(f"[{time.strftime('%H:%M:%S')}] api/v1 POST "
                          f"{peer[0]} {path} ns={ns} method={mname}", flush=True)
                    if ns == "upnpZoneGroupTopology" and mname == "CheckForUpdate":
                        # Device.java (~l.3224) : ManifestURL vide → « checkForUpdate
                        # returned no manifestURL » → null = PAS de mise à jour →
                        # le wizard continue. Ne JAMAIS annoncer de version
                        # supérieure (hors-ligne : téléchargement impossible).
                        # Forme XML = Era ground truth 20:33 — helper partagé
                        # avec le chemin SOAP :1400 (MED-2 groupe 1).
                        xml = d.update_item_xml()
                        pay = {"_objectType": "upnpResponse", "result": 0,
                               "parameters": [{"_objectType": "upnpParameter",
                                               "secure": False,
                                               "name": "UpdateItem",
                                               "value": xml}]}
                        return 200, {"Content-Type": "application/json"}, \
                            json.dumps(pay).encode()
                    if ns == "upnpDeviceProperties":
                        pay, code = self._upnp_call_payload(ns, opts,
                                                            err_code=401)
                        return code, {"Content-Type": "application/json"}, \
                            json.dumps(pay).encode()
                    if ns == "upnpZoneGroupTopology" \
                            and mname == "ReportUnresponsiveDevice":
                        # Méthode ZGT légitime (UpnpCallBody jadx n4l.java) :
                        # l'app (.126) l'a POSTée à notre VM le 22/12
                        # 20:38:24 → notre 499+401 → logcat « Upnp command
                        # failed with return code 401 with error code
                        # ERROR_COMMAND_FAILED » — écart device-side n°2 de la
                        # session #4. Un vrai appareil ACK ; l'app n'attend
                        # que result:0 (aucune sortie demandée — forme exacte
                        # non sondée sur .214/Era : méthode de REPORTAGE, pas
                        # une lecture → pas de probe). ACK minimal standard.
                        pay = {"_objectType": "upnpResponse", "result": 0,
                               "parameters": []}
                        return 200, {"Content-Type": "application/json"}, \
                            json.dumps(pay).encode()
                    if ns == "upnpZoneGroupTopology":
                        # autre méthode ZGT : hors catalogue observé → la
                        # forme d'erreur Era (401/499) plutôt que le silence.
                        pay = {"_objectType": "upnpError",
                               "errorCode": "ERROR_COMMAND_FAILED",
                               "reason": "Upnp command failed with return code 401",
                               "result": 401}
                        return 499, {"Content-Type": "application/json"}, \
                            json.dumps(pay).encode()
                    if ns in UPNP_WS_SVC:
                        # MED-1 — upnp* REST unifié : même dispatch que WS
                        # (UPNP_WS_SVC → handler SOAP :1400) ; erreur = GT
                        # REST Era 20:33 (HTTP 499 + upnpError 401). ZGT et
                        # DeviceProperties gardent leurs branches dédiées
                        # au-dessus (propres GT observés).
                        pay, ok = await self._upnp_generic_call(ns, opts)
                        if not ok:
                            pay = {"_objectType": "upnpError",
                                   "errorCode": "ERROR_COMMAND_FAILED",
                                   "reason": "Upnp command failed with return code 401",
                                   "result": 401}
                            return 499, {"Content-Type": "application/json"}, \
                                json.dumps(pay).encode()
                        return 200, {"Content-Type": "application/json"}, \
                            json.dumps(pay).encode()
                elif meth == "GET" and len(segs) >= 6 \
                        and segs[4] == "devices" and segs[5] == "registration":
                    # Ground truth Era 20:33 (oae.getRegistrationStatus,
                    # rca.E("1.37.0")) : RegistrationState. Notre VM n'est
                    # pas enregistrée cloud ; « SECURE_REGISTERED » = seule
                    # valeur ground-truth connue → évite de déclencher un
                    # chemin d'enregistrement (cloud = §9, mort hors-ligne).
                    pay = {"_objectType": "RegistrationState",
                           "deviceId": i.mac.replace(":", "").upper(),
                           "regStatus": "OK",
                           "regState": "SECURE_REGISTERED"}
                    return 200, {"Content-Type": "application/json"}, \
                        json.dumps(pay).encode()
            return 404, {}, b""
        return 404, {}, b""

    def _svc_from_path(self, path: str) -> str:
        seg = [s for s in path.split("/") if s]
        for cand in (seg[-2] if len(seg) >= 2 else "", seg[0] if seg else ""):
            if cand in SVC_TYPES:
                return cand
        return ""

    async def _gena(self, meth, path, headers):
        sid = headers.get("sid", "")
        if meth == "SUBSCRIBE":
            raw_cb = headers.get("callback")
            cb = (raw_cb or "").strip().strip("<>").strip('"')
            if not cb.startswith("http://") and not cb.startswith("https://"):
                # 23/12 : SUBSCRIBE de l'app (.2) ConnectionManager +
                # RenderingControl (timeout 540) sans Callback exploitable
                # (08:21/08:28/08:29/08:37 → « dropped » → NOTIFY KO en
                # ConnectionRefused vers 127.0.0.1:80). Tracer le BRUT + SID
                # + noms d'en-têtes : format réel sera identifié au prochain
                # re-subscribe (~5-8 min d'après le log), puis adaptation
                # (renouvellement GENA avec SID ? callback sans schéma ?).
                print(f"[{time.strftime('%H:%M:%S')}] gena cb INVALIDE "
                      f"raw={raw_cb!r} sid={sid!r} hdrs={sorted(headers)}",
                      flush=True)
                cb = "http://127.0.0.1:0/dropped"
            timeout = int(headers.get("timeout", "Second-1800").replace("Second-", "") or 1800)
            svc = self._svc_from_path(path)
            stype = EVENT_URN.get(svc, "urn:upnp-org:serviceId:" + svc)
            init = self._init_state(svc)
            newsid = self.events.subscribe(cb, stype, timeout, init,
                                           sid=self._next_sid())
            # diaggena 23/12 : le callback fourni par le réel (ZP120/Era)
            # conditionne toute la convergence GENA — le tracer.
            print(f"[{time.strftime('%H:%M:%S')}] gena SUBSCRIBE svc={svc} "
                  f"cb={cb} timeout={timeout}", flush=True)
            # GT réel (live review 22/12 20:51, ZP120+Era) : la réponse
            # SUBSCRIBE a un corps VIDE ; l'état initial COMPLET part dans un
            # NOTIFY immédiat. Fire-and-forget avec réf. forte (la réponse ne
            # doit pas attendre le callback — le réel répond d'abord).
            t = asyncio.create_task(self.events.notify_initial(newsid))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)
            return 200, {"SID": newsid, "TIMEOUT": f"Second-{timeout}",
                         "CONTENT-TYPE": "text/xml",
                         "SERVER": self._server_hdr()}, b""
        # UNSUBSCRIBE
        ok = self.events.unsubscribe(sid.strip("<>")) if sid else False
        return (200 if ok else 412), {}, b""

    def _init_state(self, svc: str) -> dict[str, str]:
        f = getattr(self.dev, f"_{_prop(svc)}")
        try:
            return f()
        except Exception:
            return {}


def _prop(svc):
    return {"AVTransport": "props_avt", "RenderingControl": "props_rc",
            "GroupManagement": "props_gm", "ZoneGroupTopology": "props_zgt",
            "DeviceProperties": "props_dp", "SystemProperties": "props_sys",
            "Queue": "props_queue", "GroupRenderingControl": "props_grc",
            }.get(svc, "props_ml")


# GENA event key namespace (matches device._emit service ids / serviceId urns)
EVENT_URN = {
    "Queue": "urn:sonos-com:serviceId:Queue",
    "GroupRenderingControl": "urn:upnp-org:serviceId:GroupRenderingControl",
}


_REASON = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
           412: "Precondition Failed", 500: "Internal Server Error",
           # 499 « No Reason » : phrase EXACTE du vrai device — sonde Era .132
           # 20:35 (LECTURE SEULE, POST méthode inconnue → « HTTP/1.1 499 No
           # Reason »). Utilisé par la facade REST upnpError (forme Era 20:33).
           499: "No Reason"}
