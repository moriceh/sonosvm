"""UPnP control-plane state for one virtual zone player.

Covers what the Sonos app exercises for discovery, grouping and basic
playback; state-variable names/contracts follow the firmware SCPDs
(fixtures/htdocs8611/xml) and captured wire formats (docs/PROTOCOL.md).
"""
from __future__ import annotations

import asyncio
import functools
import time
import re
import uuid

from . import templates
from .follow import QueueFollower, parse_queue_uri
from .gena_client import GenaClient, parse_zone_group_state
from .identity import Identity
from .player import Player
from .profiles import pget


def _didl_items(items):
    from xml.sax.saxutils import escape
    inner = []
    for n, (uri, meta) in enumerate(items, 1):
        meta_in = f"<upnp:{meta}>" if False else ""
        inner.append(
            '<item id="Q:1:%d" parentID="Q:1" restricted="1">'
            '<dc:title>Track %d</dc:title>'
            '<upnp:class>object.item.audioItem.musicTrack</upnp:class>'
            '<res protocolInfo="x-rincon-queue:*:*:*">%s</res>'
            '</item>' % (n, n, escape(uri)))
    return ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
            + "".join(inner) + "</DIDL-Lite>")


def _gid(coordinator_uuid: str, seed: int = 0) -> str:
    # observed: gid=RINCON_xxx:857309510 (uuid:numeric)
    return f"{coordinator_uuid}:{seed or int(time.monotonic()*1000) % 100000000}"


# Table partagée des variables UPnP SystemProperties — namespace WS
# upnpSystemProperties (httpd) ET service SOAP SystemProperties
# (GetString/SetString/Remove, device.py). Provenance des valeurs observées :
# R_BrowseByFolderSort="Tracknum" (Era fw 97, 19:11) ; R_AudioInEncodeType=
# "AUTO" (Era fw 97, sonde 19:52 LECTURE SEULE, playerId requis — sans
# playerId l'Era renvoie ERROR_MISSING_PARAMETERS). R_AutoUpdateWindowStart →
# erreur 800 MÊME sur Era fw 97 (l'app tolère, re-sondé 19:52) ;
# R_AirplayIncludeLinked → 800 aussi (19:52) : on les laisse inconnues → notre
# upnpError 800 réplique le vrai device.
# ⚠️ L'enum « File/Tracknum/NONE/DEFAULT/PINYIN/ITUNES/BOTH @0x31f254 »
# venait du VIEUX binaire S1 (donor0_jffs2/anacapad 4,1 Mo) — correction
# agent RE 19:15 ; dans le vrai fw86 (anacapad.orig 13,7 Mo = fw86.0-67170-dev-secbuild)
# R_BrowseByFolderSort = 0 hit (grep 19:25).
WS_UPNP_VARIABLES = {
    "R_BrowseByFolderSort": "Tracknum",
    "R_AudioInEncodeType": "AUTO",
}


class Device:
    def __init__(self, idn, htdocs: str):
        self.idn = idn
        self.htdocs = htdocs
        self.player = Player(idn)
        self.group_id = _gid(idn.uuid, seed=1)          # standalone coordinator
        self.members: list[dict] = [{"uuid": idn.uuid, "name": idn.zone_name,
                                     "icon": idn.icon_url,
                                     "coordinator": True}]
        self._discovery = None     # set by __main__ (SSDP browser)
        self._mdns = None          # set by __main__ (mDNS responder)
        self.bootid = idn.boot_seq
        self.queue: list[tuple[str, str]] = []
        self.queue_update_id = 0
        # MED-2 groupe 2 (22/12) — états RC/VLI étendus :
        #  * eq_ext : réglages haut-parleurs Connect:Amp. GT binaire fw86
        #    (REA : GetEQ FUN_10017e78 — lookup strcmp {SpeakerSize, SubGain,
        #    SubCrossover, SubPolarity, SubEnable, BondedState}, inconnu → 402,
        #    InstanceID≠0 → 702 ; SetEQ FUN_10019974 — mêmes noms + internes
        #    FV0/ValidateBondedState, et « poser SpeakerSize remet SubGain à 0 »).
        #    L'app 92.01.7 envoie exactement ces chaînes (c8j.java :
        #    SubEnable/SubGain/SubCrossover/SubPolarity). Défauts 0 : le
        #    localsettings.txt donateur ne contient aucune clé Sub*/Speaker.
        #    Les CLÉS viennent du profil (« speaker_settings », squelette
        #    MODEL_CATALOG §6.3 — sub : 5 clés sans SpeakerSize) ; défauts
        #    DEFAULT_CONSTS = les 6 clés Connect:Amp ci-dessus.
        #  * output_fixed : GT Era fw97 = 0 (sonde 21:10).
        #  * room_cal_* : GT Era fw97 = 1/1 (modèle Sonar) ; localsettings
        #    donateur sans clé RoomCalibration → défaut 0/0 (hypothèse ;
        #    sonde ZP120 fw86.10 réelle à faire — appareil hors ligne 21:20).
        #  * vli_volume : volume du flux de transmission line-in (SCPD VLI
        #    DesiredVolume → A_ARG_TYPE_Volume distinct du Volume principal).
        #    Aucun GT → hypothèse documentée : gain unité « 100 » (profil).
        self.eq_ext = {n: 0 for n in pget(idn, "speaker_settings")}
        self.output_fixed = "0"
        self.room_cal_enabled = "0"
        self.room_cal_available = "0"
        self.vli_volume = pget(idn, "vli_volume")
        # MED-2 groupe 3 (22/12) — AlarmClock / AudioIn / MusicServices / QPlay :
        #  * alarms + _alarm_id_seq : CRUD d'alarmes. GT oracle fw86
        #    (fixtures/oracle_fw86/alarms.xml) : ListAlarms runtime émet les
        #    clés LEGACY <Alarms></Alarms><AlarmIDCounter>0</AlarmIDCounter>
        #    (valeurs vides) alors que le SCPD fw86.11 déclare
        #    CurrentAlarmList/CurrentAlarmListVersion ( diverence SCPD-vs-runtime
        #    confirmée ; l' Era fw97 utilise les noms SCPD avec la valeur
        #    complète « <Alarms></Alarms> » échappée + version « <uuid>:0 »,
        #    sonde 21:25). GT runtime oracle > SCPD pour le modèle donateur :
        #    les clés legacy sont conservées. Sérialisation non-vide (hypothèse,
        #    aucun GT d'appareil fw86 avec alarmes) : entrées
        #    « <Alarm><ID>%u</ID><Time>%s</Time><Recurrence>%s</Recurrence></Alarm> »
        #    — champs exacts du binaire fw86 (REA fragments 0x10326ccc
        #    « <Alarms> », 0x10326dfc « <Alarm> », 0x10326ebc « <ID>%u</ID> »,
        #    0x10326ec8 « <Time>%s</Time> », 0x10326ed8 « <Recurrence>%s</Recurrence> ») ;
        #    <Time> = StartLocalTime tel quel (format binaire « %04d-%02d-%02d
        #    %02d:%02d:%02d » 0x1034b494, espace — PAS « T »). Les autres champs
        #    CreateAlarm (Duration/Enabled/RoomUUID/ProgramURI/ProgramMetaData/
        #    PlayMode/Volume/IncludeLinkedZones) sont stockés mais non sérialisés
        #    (aucun fragment binaire fw86 correspondants).
        #  * time_* : GT Era fw97 sonde 21:10 — format/date « INV » (GetFormat),
        #    TimeZone Index 27 + AutoAdjustDst 1, blob règle « ffc40a000503000003000502ffc4 »
        #    (GetTimeNow CurrentTimeZone + GetTimeZoneRule(27)), TimeGeneration
        #    « 20000001 », TimeServer 0-3.sonostime.pool.ntp.org,
        #    DailyIndexRefreshTime « ». Le donateur et l' Era partagent le fuseau
        #    foyer (France) → blob GT réutilisé (hypothèse documentée).
        #  * audio_input_* / line_in_level_* : GT Era fw97 — Name « Audio
        #    Component », Icon « AudioComponent », niveaux 1/1. ZP120 fw86
        #    réel hors ligne → GT Era supposé transverse (hypothèse).
        self.alarms: list[dict] = []
        self._alarm_id_seq = 0          # dernier ID attribué (0 = aucune)
        self.time_format = "INV"
        self.date_format = "INV"
        self.tz_index = "27"
        self.tz_auto_dst = "1"
        self.tz_rules = {27: "ffc40a000503000003000502ffc4"}
        self.time_generation = "20000001"
        self.time_server = ("0.sonostime.pool.ntp.org,1.sonostime.pool.ntp.org,"
                            "2.sonostime.pool.ntp.org,3.sonostime.pool.ntp.org")
        self.daily_index_refresh_time = ""
        self._set_time_now = ("", "")     # SetTimeNow stocké, non appliqué
        # audio_input / line_in_level : valeurs de modèle → profil (bloc
        # « audio_input » + « line_in_level » ; DEFAULT_CONSTS = GT Era 21:10
        # supposé transverse, cf. commentaire __init__ ci-dessus).
        _ai = pget(idn, "audio_input")
        self.audio_input_name = _ai["name"]
        self.audio_input_icon = _ai["icon"]
        _lil = pget(idn, "line_in_level")
        self.line_in_level_left = _lil
        self.line_in_level_right = _lil
        # MED-2 groupe 4 (22/12) — ContentDirectory + SystemProperties :
        #  * cd_* : GT Era fw97 (sondes 22/12, chemin canonique
        #    /MediaServer/ContentDirectory/Control = controlURL GT oracle fw86
        #    ET Era ; namespace upnp-org dans les DEUX device_description) :
        #    GetAlbumArtistDisplayOption « WMP », GetBrowseable « 1 »,
        #    GetShareIndexInProgress « 0 ». GetLastIndexChange Era =
        #    « S2024-10-21 19:32:01 » (DONNÉE propre à l'Era — JAMAIS recopiée
        #    dans la VM) ; format GT « S » + datetime espace (binaire fw86
        #    0x1034b494) → défaut VM hors-ligne « » (aucun index change).
        #    CreateObject fw86 = partages (« createObject: invalid share %s »
        #    REA 0x1032ef18) → pas de backend partage hors-ligne → ACK
        #    structurel valeurs vides (hypothèse documentée).
        #  * rdm_value : GT Era GetRDM = « 0 » (sonde 21:50).
        #  * _accounts : registre de comptes EN MÉMOIRE (VM hors-ligne, pas
        #    de backend cloud). Format GT accounts.xml donateur
        #    (donor_jffs2/settings/, FICHIER SENSIBLE — structure seule citée
        #    ici, valeurs jamais recopiées) : <Account Type="numérique"
        #    SerialNum="n" Id="UUID-36"> + enfants UN/MD/OADevID/Hash/Tier/
        #    Token/Key/NN (NN optionnel) → AccountUDN = format UUID
        #    (str(uuid4())) ; hypothèse AccountUDN == attribut Id. Mots de
        #    passe : mémoire UNIQUEMENT, jamais persistés, jamais émis.
        #    Suppression/édition d'un compte inconnu → ACK silencieux
        #    (lenient, documenté ; les flux app appellent en défensif).
        self.cd_browseable = "1"
        self.cd_album_artist_display_option = "WMP"
        self.cd_last_index_change = ""
        self.share_index_in_progress = "0"
        self.rdm_value = "0"
        self._accounts: list[dict] = []
        self._account_serial = 0
        self._listeners: list = []                      # async callables(changed:dict)
        self._follower = None                           # QueueFollower when group member
        self._emit_bg: set = set()                      # réf. fortes tâches emit_sync
        # Client GENA (fix 1, 23/12) : la VM était serveur GENA uniquement
        # (events.py) ; les vrais players tournent en maillage — chaque device
        # s'abonne au GENA des autres et ingère les payloads (coordinateur ←
        # GM membres, membre ← ZGT coord ; GROUPING_LOCAL_FW_RE §3, terrain
        # 23/12 00:31). Callback NOTIFY = notre propre httpd (route NOTIFY
        # /notify). Gap honnête : les vrais annoncent https://<ip>:1843/notify
        # (mTLS household) — la VM annonce son http clair ; prouvé VM↔VM,
        # NON prouvé vers vrais devices (gena_client.py).
        self._gena = GenaClient(self, f"http://{idn.host}:{idn.port}")
        # Adhésions CONFIRMÉES par le ZGT du coordinateur (set de coord_uuid) :
        # un membre jamais vu dans la vue du coord (joiner x-rincon vers un
        # coord VM — le coord VM n'apprend pas les joiners x-rincon, gap
        # GROUPING_LOCAL_RE #10) n'est PAS dépromu par l'ingestion : il garde
        # sa croyance joiner-side, le roster des autres suit la vue du coord.
        self._coord_confirmed: set = set()

    # ---------------------------------------------------------------- util
    def subscribe_changes(self, cb):
        self._listeners.append(cb)

    async def _emit(self, svc: str, vars_: dict[str, str]):
        for cb in self._listeners:
            r = cb(svc, vars_)
            if asyncio.iscoroutine(r):
                await r

    def emit_sync(self, svc: str, vars_: dict[str, str]):
        # Réf. forte à la tâche (docs asyncio : la boucle ne rétient que des
        # réf. faibles aux tasks planifiées — même pattern que httpd._bg).
        t = asyncio.ensure_future(self._emit(svc, vars_))
        self._emit_bg.add(t)
        t.add_done_callback(self._emit_bg.discard)

    # ------------------------------------------------------- group helpers
    @property
    def coordinator_uuid(self) -> str:
        return self.members[0]["uuid"] if self.members else self.idn.uuid

    @property
    def is_coordinator(self) -> bool:
        return self.cool_check()

    def cool_check(self) -> bool:
        return bool(self.members) and self.members[0]["uuid"] == self.idn.uuid

    def group_uuid(self) -> str:
        return self.group_id

    # ZoneGroupState doc (what GetZoneGroupState returns / event carries)
    def zone_group_state(self) -> str:
        loc = f"http://{self.idn.host}:{self.idn.port}/xml/device_description.xml"
        mems = []
        for m in self.members:
            mems.append({
                "uuid": m["uuid"],
                "name": m["name"] or m["uuid"],
                "icon": m.get("icon") or self.idn.icon_url,
                "location": m.get("location") or (
                    loc if not m.get("external")
                    else getattr(self, "coordinator_location", loc)),
                "bootseq": m.get("bootseq", self.idn.boot_seq),
                "swversion": m.get("swversion") or None,
            })
        if self.idn.sw_generation >= 2:   # S2 wire format (Era 100 capture)
            return templates.zone_group_state_xml_v2(
                self.idn, mems, coordinator_uuid=self.coordinator_uuid,
                location=loc, group_id=self.group_id)
        return templates.zone_group_state_xml(
            self.idn,
            [(m["uuid"], m["name"] or m["uuid"], m["icon"] or
              self.idn.icon_url, m["location"]) for m in mems],
            coordinator_uuid=self.coordinator_uuid,
            location=loc, group_id=self.group_id)

    # --------------------------------------------------------- state vars
    def _props_avt(self) -> dict:
        p = self.player
        return {
            "RoomName": self.idn.zone_name,
            "TransportState": p.state,
            "TransportStatus": p.status,
            "PossiblePlaybackStorageMedia": "NONE,NETWORK,CD-LINEIN",
            "PossibleRecordStorageMedia": "NONE",
            "CurrentPlayMode": p.play_mode,
            # 23/12 : HA lit current_crossfade_mode dans les events AVT
            # (speaker.py:587) — absent de _props_avt → toggle crossfade jamais
            # mis à jour côté HA (snap-back, SonosSwitchEntity sans polling).
            "CurrentCrossfadeMode": str(p.crossfade),
            "CurrentTransportActions": p.transport_actions(),
            "NewRecordSessionUri": "",
            "RecordStorageMedium": "NONE",
            "RecordMediaFormatProfile": "",
            "CurrentTransportSettings": p.transport_settings(),
            "AVTransportURI": p.uri,
            "AVTransportURIMetaData": p.uri_meta,
            "EnqueuedTransportURI": p.uri,
            "NextAVTransportURI": p.next_uri,
            "NextAVTransportURIMetaData": p.next_uri_meta,
            "PlaybackStorageMedium": p.playback_storage(),
            "CurrentMediaDuration": p.duration_iso(),
            "CurrentPlayPosition": p.position_iso(),
            "CurrentCollectionCount": "0",
            "CurrentSectionCount": "0",
            "CurrentTrackURI": p.track_uri or p.uri,
            "CurrentTrackMetaData": p.uri_meta,
            "CurrentTrackNumber": "0",
            "EnqueuedTransportURIMetaData": "",
            "PlaybackConnected": "1",
            "ContentDirectoryUpdateID": "0",
            "PlayMedia": "",
            "SlideshowStatus": "",
            "PlaylistPlayMode": "NORMAL",
            "SelectedQueue": self.idn.uuid + "0",
            "Source": p.source(),
        }

    def _props_rc(self) -> dict:
        # GENA RC = LastChange Sonos RÉEL (events._rc_lastchange_xml) : Volume
        # Master/LF/RF, Mute/Loudness channel="Master", Bass/Treble plats.
        # « RoomName » et « EQ (deprecated) » retirés : tag XML invalide
        # (« EQ (deprecated) » → crash parse soco → NOTIFY 500) et nom de pièce
        # déjà porté par DP/ZGT (pas une variable d'événement RC).
        r = self.player
        return {"Loudness": str(int(r.loudness)),
                "Volume": str(r.volume), "LF": str(r.lf), "RF": str(r.rf),
                "Mute": str(int(r.mute)),
                "Bass": str(r.bass), "Treble": str(r.treble),
                "AudioInputLatency": str(r.latency)}

    def _props_gm(self) -> dict:
        # GT réel (live review 22/12 20:51, NOTIFY GroupManagement ZP120+Era) :
        # 1/0 NUMÉRIQUE (pas « true »/« false ») + SourceAreaIds = 4e propriété.
        return {"GroupCoordinatorIsLocal": "1" if self.cool_check() else "0",
                "LocalGroupUUID": self.group_id,
                "VirtualLineInGroupID": "",
                "SourceAreaIds": ""}

    def _props_zgt(self) -> dict:
        names = ",".join(m["name"] for m in self.members)
        return {"ZoneGroupState": self.zone_group_state(),
                "ZoneGroupName": self.members[0]["name"],
                "ZoneGroupID": self.group_id,
                "ZonePlayerUUIDsInGroup": ",".join(m["uuid"] for m in self.members),
                "MuseHouseholdId": self.idn.muse_household_id}

    def _props_dp(self) -> dict:
        # DeviceProperties S2 conforme fw86.10 — GT réel capturé 23/12 00:12
        # (NOTIFY DP du ZP120, 26 variables, listener /tmp/gena_listener.py) :
        # PAS de RoomName/HouseholdID/ZoneUUID (forme S1 abolie). Les device
        # réels construisent les attributs de pair depuis sa NOTIFY DP : la VM
        # en forme S1 (sans ZoneName ni SecureRegState) était perçue non
        # enregistrée (ZGS du ZP120 : SecureRegState="0", ZoneName="" pour la
        # VM) → join refusé (714 x-rincon-queue, 800 AddMember « ungroupable »).
        # Conformité DP = hypothèse principale du fix groupement 23/12 nuit.
        # SettingsReplicationState : forme réelle = paires uuid,count plates
        # (table du ZP120 : 18 entrées avec doublons = journal, pas table).
        # La VM publie son uuid + broadcast + pairs connus du household,
        # compteur 0 (aucune réplication effectuée). UUID RINCON = identifiants
        # de diffusion publique (précédent PROTOCOL.md, non masqués).
        i = self.idn
        peer_uuids = [m["uuid"] for m in self.members
                      if m.get("uuid") and m["uuid"] != i.uuid]
        srs = ",".join(
            [f"{i.uuid},0", "RINCON_FFFFFFFFFFFF99999,0"]
            + [f"{u},0" for u in peer_uuids]
        )
        return {"ZoneName": i.zone_name, "Icon": "",
                "Configuration": "1", "Invisible": "0",
                "WirelessMode": "0", "ConnectionType": "1",
                "ChannelFreq": "2412", "BehindWifiExtender": "0",
                "WifiEnabled": "1", "EthLink": "1",
                "SettingsReplicationState": srs,
                "SecureRegState": "3", "IsIdle": "1",
                "MoreInfo": "", "ChannelMapSet": "", "ActiveZoneID": "",
                "HTSatChanMapSet": "", "HTBondedZoneCommitState": "0",
                "Orientation": "0",
                "LastChangedPlayState": "STOPPED,,,,LAN-SWAPPABLE",
                "AvailableRoomCalibration": "", "RoomCalibrationState": "4",
                "ConfigMode": "", "AlexaCBLSupported": "0",
                "SupportsAudioIn": "1", "SupportsAudioClip": "1"}

    def _props_sys(self) -> dict:
        return {"Region": str(self.idn.region)}

    def _props_grc(self) -> dict:
        return {"RoomName": self.idn.zone_name,
                "GroupVolume": str(self.player.volume),
                "GroupMute": str(int(self.player.mute))}

    def _props_queue(self) -> dict:
        return {"UpdateID": str(self.queue_update_id)}

    def _props_ml(self) -> dict:  # MusicServices / AudioIn / AlarmClock
        return {}

    def full_state(self) -> dict[str, dict]:
        return {
            "urn:upnp-org:serviceId:AVTransport": self._props_avt(),
            "urn:upnp-org:serviceId:RenderingControl": self._props_rc(),
            "urn:upnp-org:serviceId:GroupRenderingControl": {"RoomName": self.idn.zone_name,
                                                             "GroupVolume": str(self.player.volume),
                                                             "GroupMute": str(int(self.player.mute))},
            "urn:upnp-org:serviceId:GroupManagement": self._props_gm(),
            "urn:upnp-org:serviceId:ZoneGroupTopology": self._props_zgt(),
            "urn:upnp-org:serviceId:DeviceProperties": self._props_dp(),
            "urn:upnp-org:serviceId:SystemProperties": self._props_sys(),
        }

    # ------------------------------------------------------- control API
    async def handle_control(self, service: str, action: str, args: dict,
                             peer: tuple = ("127.0.0.1", 0)):
        """Returns (out_args, err_code). err_code 0 == success."""
        self._peer = peer
        h = getattr(self, "_ctl_" + service, None)
        if h is None:
            return {}, 401
        return await h(action, args)

    # ---- service dispatchers (key = serviceId short name) ----------------
    async def _ctl_ZoneGroupTopology(self, a, x):
        if a == "GetZoneGroupState":
            return {"ZoneGroupState": self.zone_group_state()}, 0
        if a == "GetZoneGroupAttributes":
            g = self._props_zgt()
            return {"ZoneGroupAttributes": (
                f'ZoneGroupName="{g["ZoneGroupName"]}" ZoneGroupID="{g["ZoneGroupID"]}" '
                f'ZonePlayerUUIDsInGroup="{g["ZonePlayerUUIDsInGroup"]}"')}, 0
        if a == "RegisterMobileDevice":
            return {"DiagnosticID": "0"}, 0
        if a == "CheckForUpdate":
            # GT Era 22/12 21:10 (SOAP :1400) : UpdateItem = XML complet,
            # même forme que le chemin REST api/v1 (helper partagé).
            return {"UpdateItem": self.update_item_xml()}, 0
        if a == "SubmitDiagnostics":
            return {}, 0
        if a in ("BeginSoftwareUpdate", "ReportAlarmStartedRunning",
                 "ReportUnresponsiveDevice"):
            # Miroir SOAP des ACK déjà servis en REST (3973c75).
            # ReportUnresponsiveDevice : GT app .126 22/12 20:38 — n'attend
            # que result:0 (méthode de REPORTAGE, aucune sortie demandée).
            return {}, 0
        return {}, 401

    async def _ctl_GroupManagement(self, a, x):
        if a == "AddMember":
            return await self._group_join(x)
        if a == "RemoveMember":
            return await self._group_leave(x.get("MemberID", ""))
        if a == "SetSourceAreaIds":
            return {}, 0
        if a == "ReportTrackBufferingResult":
            return {}, 0
        return {}, 401

    async def _ctl_AVTransport(self, a, x):
        p = self.player
        if a == "GetTransportInfo":
            return {"CurrentTransportState": p.state,
                    "CurrentTransportStatus": p.status,
                    "CurrentSpeed": "1"}, 0
        if a == "GetMediaInfo":
            return {"NrTracks": "1", "MediaDuration": p.duration_iso(),
                    "CurrentURI": p.uri, "CurrentURIMetaData": p.uri_meta,
                    "NextURI": p.next_uri, "NextURIMetaData": p.next_uri_meta,
                    "PlayMode": p.play_mode,
                    "RecMediaFormat": "NONE",
                    "RemainingStorageMinutes": "1", "RecTimeRemaining": "0"}, 0
        if a == "GetPositionInfo":
            return {"Track": "1", "TrackDuration": p.duration_iso(),
                    # membre joined : TrackURI = piste du coord mirorée ;
                    # sinon = uri locale (CurrentURI NU intact — fix 4 terrain)
                    "TrackMetaData": p.uri_meta,
                    "TrackURI": p.track_uri or p.uri,
                    "RelTime": p.position_iso(), "AbsTime": p.position_iso(),
                    "RelCount": "2147483647", "AbsCount": "2147483647"}, 0
        if a == "GetDeviceProperties":
            return {"DeviceName": "Sonos", "DeviceUDN": self.idn.uuid}, 0
        if a == "SetAVTransportURI":
            return await self._set_uri(x.get("CurrentURI", ""),
                                       x.get("CurrentURIMetaData", "")), 0
        if a == "Play":
            return await self._play(), 0
        if a == "Stop":
            return await self._stop(), 0
        if a == "Pause":
            return await self._pause(), 0
        if a == "Seek":
            await p.seek(x.get("Target", "00:00:00"))
            return {}, 0
        if a == "SetPlayMode":
            p.play_mode = x.get("NewPlayMode", "NORMAL")
            return {}, 0
        if a == "SetCrossfadeMode":
            # GT SCPD fw86 : argument d'entrée = CrossfadeMode (PAS
            # NewCrossfadeMode). Mémorisé pour GetCrossfadeMode (GT Era: 0).
            p.crossfade = x.get("CrossfadeMode", p.crossfade)
            # 23/12 : émettre l'event GENA AVT — HA met à jour le switch
            # crossfade via current_crossfade_mode (speaker.py:587) ; sans
            # event, snap-back (pas de polling SonosSwitchEntity).
            await self._emit("urn:upnp-org:serviceId:AVTransport",
                             {"CurrentCrossfadeMode": str(p.crossfade)})
            return {}, 0
        if a == "ConfigureSleepTimer":
            p.sleep_timer = x.get("NewSleepTimerDuration", "")
            return {}, 0
        if a in ("BecomeCoordinatorOfStandaloneGroup",):
            return await self._become_standalone(), 0
        if a == "BecomeGroupCoordinator":
            return await self._become_coordinator(x), 0
        if a == "BecomeGroupCoordinatorAndSource":
            return await self._become_coordinator(x), 0
        if a in ("AddURIToQueue", "AddMultipleURIsToQueue"):
            out, code = await self._ctl_Queue(
                "AddURI", {"EnqueuedURI": x.get("EnqueuedURI", ""),
                           "EnqueuedURIMetaData": x.get("EnqueuedURIMetaData", "")})
            return {"FirstResultNumber": out.get("FirstTrackNumberEnqueued", "1"),
                    "NumberAdded": out.get("NumTracksAdded", "0"),
                    "NewQueueLength": out.get("NewQueueLength", "0"),
                    "UpdateID": out.get("NewUpdateID", "0")}, code
        if a in ("ClearQueue", "RemoveAllFromQueue", "RefreshSectionList"):
            return {}, 0
        # ---- MED-2 (22/12) : 26 actions AVTransport manquantes du SCPD fw86.
        # GT Era 100 fw97 22/12 21:10 (SOAP :1400, sonde lecture seule) ;
        # hypothèses documentées quand aucun GT n'existe (« n'invente rien »).
        if a == "SetNextAVTransportURI":
            p.next_uri = x.get("NextURI", "")
            p.next_uri_meta = x.get("NextURIMetaData", "")
            return {}, 0
        if a == "GetDeviceCapabilities":
            # GT Era 21:10 : « NONE, NETWORK » / NOT_IMPLEMENTED ×2.
            return {"PlayMedia": "NONE, NETWORK",
                    "RecMedia": "NOT_IMPLEMENTED",
                    "RecQualityModes": "NOT_IMPLEMENTED"}, 0
        if a == "GetTransportSettings":
            # GT Era 21:10 : PlayMode courant + RecQualityMode NOT_IMPLEMENTED.
            return {"PlayMode": p.play_mode,
                    "RecQualityMode": "NOT_IMPLEMENTED"}, 0
        if a == "GetCrossfadeMode":
            return {"CrossfadeMode": str(p.crossfade)}, 0
        if a == "GetCurrentTransportActions":
            # GT Era 21:10 (à l'arrêt) : « Set, Stop, Play » (virgule+espace).
            # Variante PLAYING = hypothèse documentée (pas de GT sondé).
            if p.state == "PLAYING":
                return {"Actions": "Set, Stop, Play, Pause"}, 0
            return {"Actions": "Set, Stop, Play"}, 0
        if a == "GetRemainingSleepTimerDuration":
            # GT Era 21:10 : élément vide + génération « 0 » (pas de minuteur).
            return {"RemainingSleepTimerDuration": p.sleep_timer,
                    "CurrentSleepTimerGeneration": "0"}, 0
        if a in ("Next", "Previous"):
            # ACK : la VM hors-ligne n'a pas de sémantique de saut de piste
            # (hypothèse — la file unique est gérée via les actions Queue).
            return {}, 0
        if a == "NotifyDeletedURI":
            return {}, 0
        if a in ("DelegateGroupCoordinationTo", "ChangeCoordinator",
                 "ChangeTransportSettings"):
            # ACK structurel — R1 (validation contexte BGCAS) DIFFÉRÉE :
            # critères H1-H5 inconnus (JOIN_FLOW_RE.md / GROUPING.md §7).
            return {}, 0
        if a in ("RunAlarm", "StartAutoplay"):
            # ACK SANS appliquer l'argument Volume : règle utilisateur absolue
            # « volume jamais > 30 % » + pas de lecture réelle hors-ligne.
            # Aucune surprise sonore possible côté VM.
            return {}, 0
        if a == "GetRunningAlarmProperties":
            # Pas d'alarme courante en VM → champs vides ; GroupID = groupe
            # courant (hypothèse documentée, pas de GT).
            return {"AlarmID": "", "GroupID": self.group_id,
                    "LoggedStartTime": ""}, 0
        if a in ("SnoozeAlarm", "EndDirectControlSession"):
            return {}, 0
        # ---- file : miroir AVTransport des opérations Queue ----
        if a == "ReorderTracksInQueue":
            q = self.queue
            s = max(0, int(x.get("StartingIndex", 1)) - 1)
            n = int(x.get("NumberOfTracks", 1))
            ib = max(0, int(x.get("InsertBefore", 1)) - 1)
            chunk = q[s:s + n]
            for c in chunk:
                q.remove(c)
            q[ib:ib] = chunk
            self.queue_update_id += 1
            return {}, 0
        if a == "RemoveTrackFromQueue":
            # ObjectID au format Q:<qid>:<n> = convention DIDL propre à la VM
            # (_didl_items) ; index 1-based. Non matché → ACK sans effet.
            m = re.match(r"Q:\d+:(\d+)$", x.get("ObjectID", ""))
            if m:
                idx = int(m.group(1)) - 1
                if 0 <= idx < len(self.queue):
                    del self.queue[idx]
                    self.queue_update_id += 1
            return {}, 0
        if a == "RemoveTrackRangeFromQueue":
            s = max(0, int(x.get("StartingIndex", 1)) - 1)
            n = int(x.get("NumberOfTracks", 1))
            del self.queue[s:s + n]
            self.queue_update_id += 1
            return {"NewUpdateID": str(self.queue_update_id)}, 0
        if a == "RemoveAllTracksFromQueue":
            self.queue.clear()
            self.queue_update_id += 1
            return {}, 0
        if a == "CreateSavedQueue":
            # SCPD fw86 : Title + EnqueuedURI (+MetaData) → file sauvegardée.
            # HYPOTHÈSE : la VM a une file unique ; l'item est ajouté et
            # l'id « SQ:1 » suit la convention Queue SaveAsSonosPlaylist.
            items = self._parse_enqueue(x)
            self.queue.extend(items)
            self.queue_update_id += 1
            return {"NumTracksAdded": str(len(items)),
                    "NewQueueLength": str(len(self.queue)),
                    "AssignedObjectID": "SQ:1",
                    "NewUpdateID": str(self.queue_update_id)}, 0
        if a == "AddURIToSavedQueue":
            items = self._parse_enqueue(x)
            self.queue.extend(items)
            self.queue_update_id += 1
            return {"NumTracksAdded": str(len(items)),
                    "NewQueueLength": str(len(self.queue)),
                    "NewUpdateID": str(self.queue_update_id)}, 0
        if a == "SaveQueue":
            # HYPOTHÈSE : convention « SQ:1 » (cf. SaveAsSonosPlaylist).
            return {"AssignedObjectID": "SQ:1"}, 0
        if a == "BackupQueue":
            return {}, 0
        if a == "ReorderTracksInSavedQueue":
            # Format TrackList/NewPositionList inconnu (aucun GT) → ACK avec
            # longueurs cohérentes ; file VM unique, pas de réordonnancement.
            return {"QueueLengthChange": "0",
                    "NewQueueLength": str(len(self.queue)),
                    "NewUpdateID": str(self.queue_update_id)}, 0
        return {}, 401

    async def _ctl_RenderingControl(self, a, x):
        p = self.player
        if a == "GetVolume":
            # GT soco/HA (core.py:1291-1332 + number.py) : balance = trims
            # LF/RF INDÉPENDANTS du master. Channel = Master (défaut) | LF | RF.
            ch = (x.get("Channel") or "Master").upper()
            if ch == "LF":
                return {"CurrentVolume": str(p.lf)}, 0
            if ch == "RF":
                return {"CurrentVolume": str(p.rf)}, 0
            return {"CurrentVolume": str(p.volume)}, 0
        if a == "SetVolume":
            ch = (x.get("Channel") or "Master").upper()
            if ch in ("LF", "RF"):
                # Balance : trim de canal seul (master inchangé — GT HA
                # number.py : « master volume control is separate »). Émission
                # du triptyque Master+LF+RF (HA fait volume["Master"] sans
                # garde — event partiel → KeyError → soco 500).
                setattr(p, ch.lower(), max(0, min(100, int(x["DesiredVolume"]))))
                await self._emit_rc_volume()
                return {}, 0
            return await self._set_volume(x["DesiredVolume"]), 0
        if a == "GetMute":
            return {"CurrentMute": str(int(p.mute))}, 0
        if a == "SetMute":
            p.mute = x["DesiredMute"] in ("1", "true")
            await self._emit("urn:upnp-org:serviceId:RenderingControl",
                             {"Mute": str(int(p.mute))})
            return {}, 0
        for nm in ("Bass", "Treble", "Loudness"):
            if a == f"Get{nm}":
                return {f"Current{nm}": str(getattr(p, nm.lower(), 0))}, 0
            if a == f"Set{nm}":
                setattr(p, nm.lower(), int(x.get("Desired" + nm, 0)))
                # 23/12 : émettre l'event — HA met à jour bass/treble (int_var
                # plat) et loudness (dict Master) via async_update_volume ;
                # sans event, les sliders snap-back (état figé).
                await self._emit("urn:upnp-org:serviceId:RenderingControl",
                                 {nm: str(getattr(p, nm.lower(), 0))})
                return {}, 0
        # ---- MED-2 groupe 2 (22/12) : 17 actions RC manquantes du SCPD fw86.
        # GT : binaire anacapad fw86 (REA — décompilations ci-dessus), sonde
        # live Era fw97 21:10, hypothèses documentées sinon. Sonde ZP120
        # fw86.10 réelle différée (appareil hors ligne à 21:20).
        if a == "GetOutputFixed":
            # GT Era 21:10 : CurrentFixed = 0.
            return {"CurrentFixed": self.output_fixed}, 0
        if a == "SetOutputFixed":
            self.output_fixed = ("1" if x.get("DesiredFixed") in ("1", "true")
                                 else "0")
            return {}, 0
        if a == "GetSupportsOutputFixed":
            # GT Era 21:10 : 0. VM : pas de matériel sortie fixe → 0.
            return {"CurrentSupportsFixed": "0"}, 0
        if a == "GetHeadphoneConnected":
            # fw86 enregistre l'action (REA FUN_10218e1c) mais le
            # Connect:Amp n'a PAS de jack casque → 0 honnête. Présence du
            # jack = profil (« has_headphone_jack », indicatif — era_100 true) ;
            # l'état VM reste « 0 » (rien de branché — pas de simulation jack).
            # (Era fw97 renvoie 401 : gate modèle, pas pareil.)
            return {"CurrentHeadphoneConnected": "0"}, 0
        if a == "GetRoomCalibrationStatus":
            # GT Era fw97 : 1/1 (modèle Sonar). Donateur sans clé → 0/0
            # (hypothèse documentée, __init__).
            return {"RoomCalibrationEnabled": self.room_cal_enabled,
                    "RoomCalibrationAvailable": self.room_cal_available}, 0
        if a == "SetRoomCalibrationStatus":
            self.room_cal_enabled = ("1" if x.get("RoomCalibrationEnabled")
                                     in ("1", "true") else "0")
            return {}, 0
        if a == "GetEQ":
            return self._eq_get(x)
        if a == "SetEQ":
            return self._eq_set(x)
        if a == "ResetBasicEQ":
            # SCPD fw86 sorties : Bass/Treble/Loudness/LeftVolume/RightVolume.
            # HYPOTHÈSE : remise à 0 de l'EQ basique ; Left/RightVolume =
            # volume courant (cf. chaîne EQ donateur « LV100 RV100 »).
            p.bass = p.treble = p.loudness = 0
            return {"Bass": "0", "Treble": "0", "Loudness": "0",
                    "LeftVolume": str(p.volume), "RightVolume": str(p.volume)}, 0
        if a == "ResetExtEQ":
            # HYPOTHÈSE : remet le réglage EQ étendu nommé à 0.
            et = x.get("EQType", "")
            if et in self.eq_ext:
                self.eq_ext[et] = 0
            return {}, 0
        if a in ("GetVolumeDB", "GetVolumeDBRange", "SetVolumeDB"):
            # Era fw97 refuse GetVolumeDB/Range en 800 (gate modèle) ; fw86
            # ENREGISTRE l'action (REA FUN_1021800c, sortie CurrentVolume
            # SV VolumeDB i2 ; SetVolumeDB in DesiredVolume SV VolumeDB).
            # Mappage dB invérifié (sonde ZP120 hors ligne) → HYPOTHÈSE :
            # même échelle que GetVolume (ui2 0..100), volume interne partagé.
            if a == "GetVolumeDB":
                return {"CurrentVolume": str(p.volume)}, 0
            if a == "GetVolumeDBRange":
                return {"MinValue": "0", "MaxValue": "100"}, 0
            return await self._set_volume(x.get("DesiredVolume", str(p.volume))), 0
        if a == "SetRelativeVolume":
            # SCPD : Channel + Adjustment (i4 signé) → NewVolume.
            # HYPOTHÈSE (analogue GRC SetRelativeGroupVolume déjà documenté) :
            # delta borné 0-100.
            try:
                delta = int(x.get("Adjustment", 0))
            except (TypeError, ValueError):
                return {}, 402
            new = max(0, min(100, p.volume + delta))
            await self._set_volume(str(new))
            return {"NewVolume": str(new)}, 0
        if a == "RampToVolume":
            # SCPD sortie RampTime (ui4 s). Pas de moteur de rampe hors-ligne
            # → application immédiate, RampTime « 0 » (hypothèse documentée).
            await self._set_volume(x.get("DesiredVolume", str(p.volume)))
            return {"RampTime": "0"}, 0
        if a == "RestoreVolumePriorToRamp":
            # Aucun snapshot pré-ramp pris (RampToVolume applique immédiat)
            # → ACK (hypothèse documentée).
            return {}, 0
        if a == "SetChannelMap":
            # SCPD : ChannelMap string libre. VM stéréo Master uniquement
            # → ACK (hypothèse documentée).
            return {}, 0
        return {}, 401

    def _eq_get(self, x):
        # GT fw86 (REA FUN_10017e78) : InstanceID ≠ 0 → 702 ; EQType
        # inconnu → 402 ; sinon valeur entière du réglage.
        if str(x.get("InstanceID", "0")) != "0":
            return {}, 702
        et = x.get("EQType", "")
        if et not in self.eq_ext:
            return {}, 402
        return {"CurrentValue": str(self.eq_ext[et])}, 0

    def _eq_set(self, x):
        # GT fw86 (REA FUN_10019974) : InstanceID ≠ 0 → 702 ; EQType
        # inconnu → 402 ; validation Sub* par le sous-système audio (VM sans
        # DSP → accepté tel quel) ; quirk binaire : poser SpeakerSize remet
        # SubGain à 0 ; FV0/ValidateBondedState/BondedState = internes.
        if str(x.get("InstanceID", "0")) != "0":
            return {}, 702
        et = x.get("EQType", "")
        try:
            val = int(x.get("DesiredValue", 0))
        except (TypeError, ValueError):
            return {}, 402
        if et == "FV0":
            # EQType interne (override volume fixe) : pas d'état équivalent
            # dans la VM → ACK (hypothèse documentée).
            return {}, 0
        if et == "ValidateBondedState":
            # Sonde de validation (binaire : retourne 0 si OK) → ACK.
            return {}, 0
        if et not in self.eq_ext:
            return {}, 402
        self.eq_ext[et] = val
        if et == "SpeakerSize" and "SubGain" in self.eq_ext:
            self.eq_ext["SubGain"] = 0   # quirk GT binaire fw86 (garde :
                                         # profils sans SubGain — ex. sub)
        return {}, 0

    async def _ctl_GroupRenderingControl(self, a, x):
        # SCPD GroupRenderingControl1.xml (fw 86.11) : GetGroupVolume/
        # SetGroupVolume/GetGroupMute/SetGroupMute/SetRelativeGroupVolume/
        # SnapshotGroupVolume (MED-3 review statique). Les anciens noms
        # GetMute/SetMute (pré-firmware, déjà servis ici) sont conservés en
        # alias — rien de cassé côté clients historiques.
        p = self.player
        if a == "GetGroupVolume":
            return {"CurrentVolume": str(p.volume)}, 0
        if a == "SetGroupVolume":
            return await self._set_volume(x["DesiredVolume"]), 0
        if a in ("GetGroupMute", "GetMute"):
            return {"CurrentMute": str(int(p.mute))}, 0
        if a in ("SetGroupMute", "SetMute"):
            p.mute = x["DesiredMute"] in ("1", "true")
            return {}, 0
        if a == "SetRelativeGroupVolume":
            # SCPD : InstanceID in, Adjustment in, NewVolume out.
            # HYPOTHÈSE (aucun GT observable) : Adjustment = delta signé
            # appliqué au volume courant, borné 0-100 comme SetGroupVolume.
            try:
                delta = int(x.get("Adjustment", 0))
            except (TypeError, ValueError):
                return {}, 401
            new = max(0, min(100, p.volume + delta))
            await self._set_volume(str(new))
            return {"NewVolume": str(new)}, 0
        if a == "SnapshotGroupVolume":
            # SCPD : InstanceID in, aucune sortie → ACK générique (placeholder
            # documenté, aucun GT : le snapshot n'a pas d'effet observable).
            return {}, 0
        return {}, 401

    # ---- DeviceProperties : source de vérité UNIQUE (SOAP :1400 + facade WS/
    # REST upnpDeviceProperties) ----------------------------------------------
    # Ground truth Era fw 97 (sondes 20:33/20:34, LECTURE SEULE) : les défauts
    # ci-dessous sont les valeurs renvoyées par la vraie Era ; le wizard/app
    # peut les Set (SetAutoplayRoomUUID MuseDelegate l.1437, SetLEDState…) →
    # persistance EN MÉMOIRE uniquement (redémarrage = défauts ; le donateur
    # fw 86 n'a aucune clé autoplay/LED dans localsettings.txt — rien à
    # restaurer, rien à inventer).
    def _devprops_state(self) -> dict:
        if not hasattr(self, "_devprops"):
            self._devprops = {"CurrentLEDState": "On",
                              "CurrentButtonLockState": "Off",
                              "autoplay": {}}
        return self._devprops

    def _autoplay_for(self, source: str) -> dict:
        return self._devprops_state()["autoplay"].setdefault(source, {
            "RoomUUID": self.idn.uuid,       # Era 20:33 : son propre UUID
            "IncludeLinkedZones": "0",       # Era 20:33
            "CurrentVolume": "0",            # Era 20:33 ; app : ≤0 → défaut 20
            "UseVolume": "0",                # Era 20:33
        })

    def _dp_zone_info(self) -> dict:
        """GetZoneInfo — 10 sorties, formes Era 20:33-20:34 (complément :
        CopyrightInfo/ExtraInfo/HTAudioIn/Flags)."""
        i = self.idn
        serial = (f"{i.mac.replace(':', '-')}:{i.serial[12:]}"
                  if len(i.serial) > 12 else i.serial)
        return {
            "SerialNumber": serial,
            "SoftwareVersion": i.software_version,
            # GT réel : == dd <displayVersion>, forme COURTE (pas le fw complet
            # — ZP120 fw86.10 → 17.2.7, Era fw97.1 → 18.8 ; live review 20:49).
            # Source = champ display_version du profil modèle (addendum 23/12 :
            # connect_amp 17.2.7, era_100 18.8) ou repli troncature — même
            # source que le #DISPLAY_VERSION# du dd
            # (identity.display_version_effective).
            "DisplaySoftwareVersion": i.display_version_effective,
            # = device_info.hwVersion (.214) — forme retail du profil/identité.
            "HardwareVersion": i.hw_version_str or "1.17.3.1-2.1",
            "IPAddress": i.host,
            "MACAddress": i.mac,
            "CopyrightInfo": "© 2003-2026, Sonos, Inc. All rights reserved.",
            "ExtraInfo": "",
            "HTAudioIn": "0",
            "Flags": "0",
        }

    def _dp_get_values(self, method: str, inputs: dict) -> dict:
        """Toutes les valeurs Get* DeviceProperties (SOAP + facade WS/REST).
        GetAutoplay* sont PAR Source (inputs["Source"], défaut LINEIN0)."""
        st = self._devprops_state()
        auto = self._autoplay_for(inputs.get("Source") or "LINEIN0")
        return {**self._dp_zone_info(),
                "CurrentLEDState": st["CurrentLEDState"],
                "CurrentButtonLockState": st["CurrentButtonLockState"],
                "RoomUUID": auto["RoomUUID"],
                "IncludeLinkedZones": auto["IncludeLinkedZones"],
                "CurrentVolume": auto["CurrentVolume"],
                "UseVolume": auto["UseVolume"]}

    # Get* → args de sortie SCPD (fixtures/htdocs8611/xml/DeviceProperties1.xml)
    _DP_GET_OUT = {
        "GetZoneInfo": ("SerialNumber", "SoftwareVersion",
                        "DisplaySoftwareVersion", "HardwareVersion",
                        "IPAddress", "MACAddress", "CopyrightInfo",
                        "ExtraInfo", "HTAudioIn", "Flags"),
        "GetLEDState": ("CurrentLEDState",),
        "GetButtonLockState": ("CurrentButtonLockState",),
        "GetAutoplayRoomUUID": ("RoomUUID",),
        "GetAutoplayLinkedZones": ("IncludeLinkedZones",),
        "GetAutoplayVolume": ("CurrentVolume",),
        "GetUseAutoplayVolume": ("UseVolume",),
    }

    def _dp_set(self, method: str, inputs: dict) -> bool:
        """Set* → persistance mémoire. False = méthode/arg inconnu (l'appelant
        renvoie son erreur). SetAutoplayVolume borné 1-100 (facade WS : même
        règle, ground truth app « ≤0 → défaut 20 » côté client)."""
        st = self._devprops_state()
        src = inputs.get("Source") or "LINEIN0"
        if method == "SetLEDState" and "DesiredLEDState" in inputs:
            st["CurrentLEDState"] = inputs["DesiredLEDState"]
        elif method == "SetButtonLockState" \
                and "DesiredButtonLockState" in inputs:
            st["CurrentButtonLockState"] = inputs["DesiredButtonLockState"]
        elif method == "SetAutoplayRoomUUID" and "RoomUUID" in inputs:
            self._autoplay_for(src)["RoomUUID"] = inputs["RoomUUID"]
        elif method == "SetAutoplayLinkedZones" \
                and "IncludeLinkedZones" in inputs:
            self._autoplay_for(src)["IncludeLinkedZones"] = \
                inputs["IncludeLinkedZones"]
        elif method == "SetUseAutoplayVolume" and "UseVolume" in inputs:
            self._autoplay_for(src)["UseVolume"] = inputs["UseVolume"]
        elif method == "SetAutoplayVolume" and "Volume" in inputs:
            try:
                self._autoplay_for(src)["CurrentVolume"] = str(
                    max(1, min(100, int(inputs["Volume"]))))
            except (TypeError, ValueError):
                return False
        elif method == "SetZoneAttributes" and "DesiredZoneName" in inputs:
            # DesiredIcon/DesiredConfiguration/DesiredTargetRoomName non
            # modélisés (pas d'icône/config sur ZP120 fw 86) → ignorés.
            self.idn.zone_name = inputs["DesiredZoneName"]
        else:
            return False
        return True

    async def _ctl_DeviceProperties(self, a, x):
        # Actions legacy (pré-firmware, observées anacapad/donor) conservées ;
        # actions SCPD fw 86.11 ajoutées (fixtures/htdocs8611/xml/
        # DeviceProperties1.xml — 27 actions, HIGH-1 review statique). Set*/
        # Get* partagent l'état avec la facade WS/REST via _dp_set/
        # _dp_get_values (source de vérité unique Device).
        if a == "GetDeviceProperties":
            return {"DeviceProperties": self._dp_xml()}, 0
        if a == "GetHouseholdID":
            # Confirmé SCPD (fixtures/htdocs8611/xml/DeviceProperties1.xml :
            # arg out `CurrentHouseholdID`) ; appelé toutes les ~10 s par
            # Music Assistant (capture 2026-12-22) — chaîne anacapad
            # GetHouseholdID→CurrentHouseholdID identique.
            return {"CurrentHouseholdID": self.idn.household_id}, 0
        if a == "GetRoomName":
            return {"RoomName": self.idn.zone_name}, 0
        if a == "SetRoomName":
            self.emit_sync("urn:upnp-org:serviceId:DeviceProperties",
                           {"RoomName": x.get("RoomName", self.idn.zone_name)})
            return {}, 0
        if a == "GetIcon":
            return {"Icon": self.idn.icon_url}, 0
        if a == "GetInvisible":
            return {"Invisible": "false"}, 0
        if a == "GetSecondGroupZones":
            return {"ZoneNames": ""}, 0
        if a == "AddBondedZone":
            return {}, 0
        if a in ("GetEdisonDebugLevel", "GetTalkScheme"):
            return {}, 0
        # --- fw 86.11 SCPD ---------------------------------------------------
        if a in self._DP_GET_OUT:
            vals = self._dp_get_values(a, x)
            return {k: vals[k] for k in self._DP_GET_OUT[a]}, 0
        if a.startswith("Set") and self._dp_set(a, x):
            return {}, 0
        if a == "GetZoneAttributes":
            # Args out SCPD CurrentZoneName/CurrentIcon/CurrentConfiguration/
            # CurrentTargetRoomName. Aucun GT → nom de zone (état partagé avec
            # SetZoneAttributes/SetRoomName), icône = chemin legacy GetIcon,
            # les deux autres vides (non modélisés sur ZP120 fw 86).
            return {"CurrentZoneName": self.idn.zone_name,
                    "CurrentIcon": self.idn.icon_url,
                    "CurrentConfiguration": "",
                    "CurrentTargetRoomName": ""}, 0
        if a in ("AddBondedZones", "RemoveBondedZones", "CreateStereoPair",
                 "SeparateStereoPair", "AddHTSatellite", "RemoveHTSatellite",
                 "EnterConfigMode", "ExitConfigMode",
                 "RoomDetectionStartChirping", "RoomDetectionStopChirping"):
            # Actions structurelles/wizard/config — aucun GT observable (le
            # wizard TrueRoom k48.java l.149/201 n'attend qu'un succès ;
            # RoomDetection* = détection chirp, non émulable sans HW) → ACK
            # générique documenté. EnterConfigMode a un arg out `State` côté
            # SCPD mais l'app n'extrait PAS sa sortie (k48 : output null) →
            # ACK vide conforme GT. GetButtonState : pas de GT → 401 honnête.
            return {}, 0
        return {}, 401

    async def _ctl_SystemProperties(self, a, x):
        # SCPD SystemProperties1.xml (fw 86.11, MED-3 review statique) :
        # SetString(VariableName, StringValue) / GetString(VariableName →
        # StringValue) / Remove(VariableName). Les anciens Get/Set
        # (pré-firmware) sont conservés en alias. Table de variables partagée
        # avec le namespace WS upnpSystemProperties (WS_UPNP_VARIABLES) ;
        # persistance SetString EN MÉMOIRE (pas de GT de restauration depuis
        # localsettings.txt — rien à inventer). Variable inconnue → "" (le
        # chemin WS renvoie 800, GT Era ; côté SOAP aucun GT → réponse vide
        # plutôt qu'erreur, comportement legacy conservé).
        if not hasattr(self, "_sysprops"):
            self._sysprops = {}
        if a in ("SetString", "Set"):
            if "VariableName" in x:
                self._sysprops[x["VariableName"]] = x.get("StringValue", "")
            return {}, 0
        if a in ("GetString", "Get"):
            var = x.get("VariableName", "")
            if var in self._sysprops:
                return {"StringValue": self._sysprops[var]}, 0
            if var in WS_UPNP_VARIABLES:
                return {"StringValue": WS_UPNP_VARIABLES[var]}, 0
            return {"StringValue": ""}, 0
        if a == "Remove":
            self._sysprops.pop(x.get("VariableName", ""), None)
            return {}, 0
        # ---- MED-2 groupe 4 : 14 actions SystemProperties manquantes.
        # Comptes : registre EN MÉMOIRE (VM hors-ligne, pas de backend
        # cloud). Format GT accounts.xml donateur (cf. __init__) : Type
        # numérique, SerialNum séquentiel, Id = UUID-36 → AccountUDN =
        # str(uuid.uuid4()) (hypothèse Id == UDN). Mdp/tokens : mémoire
        # uniquement. Comptes inconnus sur Remove/Edit → ACK silencieux
        # (lenient documenté ; flux app défensif).
        if a == "GetRDM":
            return {"RDMValue": self.rdm_value}, 0        # GT Era « 0 »
        if a == "EnableRDM":
            self.rdm_value = "1" if x.get("RDMValue") in ("1", "true") else "0"
            return {}, 0
        if a == "GetWebCode":
            # Hors-ligne : pas de code web cloud (flux d'appairage de
            # compte). « » = honnête (hypothèse documentée, pas de GT).
            return {"WebCode": ""}, 0
        if a == "AddAccountX":
            acc = self._add_account(x.get("AccountType", ""),
                                    x.get("AccountID", ""))
            acc["pwd"] = x.get("AccountPassword", "")
            return {"AccountUDN": acc["udn"]}, 0
        if a == "ProvisionCredentialedTrialAccountX":
            acc = self._add_account(x.get("AccountType", ""),
                                    x.get("AccountID", ""))
            acc["pwd"] = x.get("AccountPassword", "")
            acc["trial"] = True
            # IsExpired « 0 » : compte trial fraîchement provisionné non
            # expiré (hypothèse documentée, pas de GT).
            return {"IsExpired": "0", "AccountUDN": acc["udn"]}, 0
        if a == "AddOAuthAccountX":
            acc = self._add_account(x.get("AccountType", ""), "")
            acc.update({"token": x.get("AccountToken", ""),
                        "key": x.get("AccountKey", ""),
                        "oadevid": x.get("OAuthDeviceID", ""),
                        "authcode": x.get("AuthorizationCode", ""),
                        "redirect": x.get("RedirectURI", ""),
                        "hash": x.get("UserIdHashCode", ""),
                        "tier": x.get("AccountTier", "")})
            # AccountNickname : pas d'argument entrant → « » (NN optionnel
            # dans accounts.xml donateur ; hypothèse documentée).
            return {"AccountUDN": acc["udn"],
                    "AccountNickname": acc["nn"]}, 0
        if a == "RemoveAccount":
            acc = self._find_account(atype=x.get("AccountType", ""),
                                     aid=x.get("AccountID", ""))
            if acc is not None:
                self._accounts.remove(acc)
            return {}, 0
        if a == "EditAccountPasswordX":
            acc = self._find_account(atype=x.get("AccountType", ""),
                                     aid=x.get("AccountID", ""))
            if acc is not None:
                acc["pwd"] = x.get("NewAccountPassword", "")
            return {}, 0
        if a == "EditAccountMd":
            acc = self._find_account(atype=x.get("AccountType", ""),
                                     aid=x.get("AccountID", ""))
            if acc is not None:
                acc["md"] = x.get("NewAccountMd", "")
            return {}, 0
        if a == "SetAccountNicknameX":
            acc = self._find_account(udn=x.get("AccountUDN", ""))
            if acc is not None:
                acc["nn"] = x.get("AccountNickname", "")
            return {}, 0
        if a == "RefreshAccountCredentialsX":
            # AccountUID ≈ UDN du compte (hypothèse) ; repli (type, id).
            acc = self._find_account(udn=x.get("AccountUID", ""))
            if acc is None:
                acc = self._find_account(atype=x.get("AccountType", ""))
            if acc is not None:
                acc["token"] = x.get("AccountToken", acc["token"])
                acc["key"] = x.get("AccountKey", acc["key"])
            return {}, 0
        if a == "ReplaceAccountX":
            acc = self._find_account(udn=x.get("AccountUDN", ""))
            # « NewAccountUDN » (nom de la sortie) → NOUVEL uuid4 (hypothèse
            # documentée ; alternative « même UDN » écartée). Entrée mise à
            # jour sur place (serial conservé).
            if acc is not None:
                acc["udn"] = str(uuid.uuid4())
                acc["id"] = x.get("NewAccountID", acc["id"])
                acc["pwd"] = x.get("NewAccountPassword", acc["pwd"])
                acc["token"] = x.get("AccountToken", acc["token"])
                acc["key"] = x.get("AccountKey", acc["key"])
                acc["oadevid"] = x.get("OAuthDeviceID", acc["oadevid"])
                return {"NewAccountUDN": acc["udn"]}, 0
            return {}, 0
        if a == "ResetThirdPartyCredentials":
            for acc in self._accounts:
                acc["token"] = acc["key"] = acc["hash"] = ""
            return {}, 0
        if a == "DoPostUpdateTasks":
            return {}, 0   # ACK : rien à faire hors-ligne (pas d'upd cloud)
        return {}, 401

    def _add_account(self, atype: str, aid: str) -> dict:
        self._account_serial += 1
        acc = {"type": atype, "serial": self._account_serial,
               "udn": str(uuid.uuid4()),      # GT format UUID-36 (accounts.xml)
               "id": aid, "pwd": "", "un": "", "md": "", "nn": "",
               "token": "", "key": "", "hash": "", "tier": "",
               "oadevid": "", "trial": False}
        self._accounts.append(acc)
        return acc

    def _find_account(self, udn=None, atype=None, aid=None):
        for acc in self._accounts:
            if udn is not None and acc["udn"] == udn:
                return acc
            if (atype is not None and aid is not None
                    and acc["type"] == atype and acc["id"] == aid):
                return acc
        return None

    async def _ctl_MusicServices(self, a, x):
        if a == "GetServiceList":
            return {"ServiceList": ""}, 0
        # ---- MED-2 groupe 3 : 3 actions SCPD fw86 MusicServices1.
        # VM hors-ligne : AUCUN service cloud → liste vide. GT format Era
        # fw97 (sonde 21:10-21:30) : « <Services SchemaVersion="1">... »
        # (19 services cloud régionaux quand online ; réponse tronquée à
        # 20480 octets par l' Era → AvailableServiceTypeList/Version non
        # capturés). Le template binaire fw86 « <Services LastUpdateDevice=
        # "%s" Version="%u" SchemaVersion="%u"> » (REA 0x1031c1cc) siège dans
        # la région des documents d'ÉVÉNEMENTS WS (<Playmode>, <Radio>,
        # <SavedQueues>...) → pas le format SOAP ; GT Era SOAP prime.
        if a == "GetSessionId":
            # GT Era fw97 : FAULT 806 (ServiceId/Username vides, sonde 21:20).
            # VM sans services cloud → 806 pour tout appel (cohérent :
            # « service indisponible », code vendor). Pas de GT pour un
            # ServiceId valide (exigerait un appel cloud — hors périmètre
            # lecture seule).
            return {}, 806
        if a == "ListAvailableServices":
            return {"AvailableServiceDescriptorList":
                        '<Services SchemaVersion="1"></Services>',
                    "AvailableServiceTypeList": "",          # non capturé (GT)
                    "AvailableServiceListVersion": "0"}, 0   # hypothèse
        if a == "UpdateAvailableServices":
            return {}, 0   # ACK : pas de backend cloud hors-ligne
        return {}, 401

    async def _ctl_AudioIn(self, a, x):
        if a == "GetProperties":
            return {"LeftChannel": "0.00", "RightChannel": "0.00",
                    "Format": "PCM"}, 0
        if a in ("SetFormat", "SetSource"):
            return {}, 0
        # ---- MED-2 groupe 3 : 6 actions SCPD fw86 AudioIn1.
        # GT Era fw97 : Name « Audio Component » / Icon « AudioComponent » /
        # niveaux line-in 1/1 (sonde 21:10). ZP120 fw86 réel (line-in !)
        # hors ligne → GT Era supposé transverse (hypothèse documentée).
        if a == "StartTransmissionToGroup":
            # SCPD out CurrentTransportSettings → settings du transport VM
            # (miroir de VLI StartTransmission ; hypothèse documentée).
            return {"CurrentTransportSettings":
                    self.player.transport_settings()}, 0
        if a == "StopTransmissionToGroup":
            return {}, 0
        if a == "SetAudioInputAttributes":
            self.audio_input_name = x.get("DesiredName", self.audio_input_name)
            self.audio_input_icon = x.get("DesiredIcon", self.audio_input_icon)
            return {}, 0
        if a == "GetAudioInputAttributes":
            return {"CurrentName": self.audio_input_name,
                    "CurrentIcon": self.audio_input_icon}, 0
        if a == "SetLineInLevel":
            # Niveaux stockés tels quels (échelle inconnue — GT Era « 1 » ;
            # pas de validation inventée).
            self.line_in_level_left = x.get("DesiredLeftLineInLevel",
                                            self.line_in_level_left)
            self.line_in_level_right = x.get("DesiredRightLineInLevel",
                                             self.line_in_level_right)
            return {}, 0
        if a == "GetLineInLevel":
            return {"CurrentLeftLineInLevel": self.line_in_level_left,
                    "CurrentRightLineInLevel": self.line_in_level_right}, 0
        return {}, 401

    async def _ctl_Queue(self, a, x):
        """Sonos Queue service (S2 app's primary queue API). One queue (QueueID=1)."""
        q = self.queue
        if a == "AttachQueue":
            return {"QueueID": "1", "QueueOwnerContext": ""}, 0
        if a == "CreateQueue":
            return {"QueueID": "1"}, 0
        if a in ("AddURI", "AddMultipleURIs", "ReplaceAllTracks"):
            items = self._parse_enqueue(x)
            first = len(q) + 1
            if a == "ReplaceAllTracks":
                q.clear()
                first = 1
            q.extend(items)
            self.queue_update_id += 1
            await self._emit("urn:sonos-com:serviceId:Queue",
                             {"UpdateID": str(self.queue_update_id)})
            return {"FirstTrackNumberEnqueued": str(first),
                    "NumTracksAdded": str(len(items)),
                    "NewQueueLength": str(len(q)),
                    "NewUpdateID": str(self.queue_update_id)}, 0
        if a == "Browse":
            start = int(x.get("StartingIndex", 0)); cnt = int(x.get("RequestedCount", 0) or 0)
            items = q[start:start+cnt] if cnt else q[start:]
            res = _didl_items(items)
            return {"Result": res, "NumberReturned": str(len(items)),
                    "TotalMatches": str(len(q)),
                    "UpdateID": str(self.queue_update_id)}, 0
        if a == "RemoveAllTracks":
            q.clear(); self.queue_update_id += 1
            return {"NewUpdateID": str(self.queue_update_id)}, 0
        if a == "RemoveTrackRange":
            s = int(x.get("StartingIndex", 1)) - 1
            n = int(x.get("NumberOfTracks", 1))
            del q[s:s+n]; self.queue_update_id += 1
            return {"NewUpdateID": str(self.queue_update_id)}, 0
        if a == "ReorderTracks":
            s = int(x.get("StartingIndex", 1)) - 1
            n = int(x.get("NumberOfTracks", 1))
            ib = int(x.get("InsertBefore", 1)) - 1
            chunk = q[s:s+n]
            for c in chunk:
                q.remove(c)
            q[ib:ib] = chunk
            return {"NewUpdateID": str(self.queue_update_id)}, 0
        if a == "SaveAsSonosPlaylist":
            return {"AssignedObjectID": "SQ:1"}, 0
        if a == "Backup":
            return {}, 0
        if a == "GetQueueLockState":
            return {"Locked": "false"}, 0
        return {}, 401

    def _parse_enqueue(self, x: dict) -> list[tuple[str, str]]:
        import re as _re
        out = []
        blob = x.get("EnqueuedURIsAndMetaData") or ""
        for m in _re.finditer(r"<Enqueue>\s*<URI>(.*?)</URI>\s*(?:<URIAttributes>(.*?)</URIAttributes>\s*)?"
                              r"<MetaData>(.*?)</MetaData>\s*</Enqueue>", blob, _re.S):
            out.append((m.group(1), m.group(3)))
        if not out and x.get("EnqueuedURI"):
            out.append((x["EnqueuedURI"], x.get("EnqueuedURIMetaData", "")))
        return out

    # ---- MED-2 groupe 3 : helpers temps/alarmes --------------------------
    @staticmethod
    def _parse_sonos_time(s: str):
        """Parse « %04d-%02d-%02d %02d:%02d:%02d » (GT binaire fw86 0x1034b494,
        espace — PAS « T ») ; tolère le séparateur « T » et les millisecondes
        « .%03ld » (fragment 0x10390af8). None si illisible."""
        from datetime import datetime as _dt
        s = (s or "").strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                    "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S.%f"):
            try:
                return _dt.strptime(s, fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _household_tz():
        """Fuseau du foyer = Europe/Paris (GT : blob règle Index 27 Era =
        France ; donateur Brest). Fallback heure locale hôte si zoneinfo
        indisponible (hypothèse documentée)."""
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo("Europe/Paris")
        except Exception:
            return None

    def _alarm_entries_xml(self) -> str:
        """Sérialisation ListAlarms fw86. Champs par alarme = GT binaire
        (REA 0x10326dfc/0x10326ebc/0x10326ec8/0x10326ed8) : ID, Time,
        Recurrence uniquement. <Time> = StartLocalTime stocké tel quel.
        Liste vide → « » (GT oracle : <Alarms></Alarms> littéral)."""
        out = []
        for al in self.alarms:
            out.append(f"<Alarm><ID>{al['id']}</ID><Time>{al['start']}</Time>"
                       f"<Recurrence>{al['recurrence']}</Recurrence></Alarm>")
        return "".join(out)

    async def _ctl_AlarmClock(self, a, x):
        from datetime import datetime, timezone
        if a == "ListAlarms":
            # GT oracle fw86 runtime : clés LEGACY Alarms/AlarmIDCounter
            # (PAS CurrentAlarmList/CurrentAlarmListVersion du SCPD —
            # diverence SCPD-vs-runtime documentée __init__). Vide → « » :
            # réponse octet-pour-octet == fixtures/oracle_fw86/alarms.xml.
            return {"Alarms": self._alarm_entries_xml(),
                    "AlarmIDCounter": str(self._alarm_id_seq)}, 0
        # ---- format date/heure (GT Era : INV/INV)
        if a == "SetFormat":
            self.time_format = x.get("DesiredTimeFormat", self.time_format)
            self.date_format = x.get("DesiredDateFormat", self.date_format)
            return {}, 0
        if a == "GetFormat":
            return {"CurrentTimeFormat": self.time_format,
                    "CurrentDateFormat": self.date_format}, 0
        # ---- fuseau (GT Era : Index 27, AutoAdjustDst 1)
        if a == "SetTimeZone":
            try:
                idx = int(x.get("Index", self.tz_index))
            except ValueError:
                return {}, 402
            self.tz_index = str(idx)
            self.tz_auto_dst = "1" if x.get("AutoAdjustDst") in ("1", "true") else "0"
            return {}, 0
        if a == "GetTimeZone":
            return {"Index": self.tz_index,
                    "AutoAdjustDst": self.tz_auto_dst}, 0
        if a == "GetTimeZoneAndRule":
            return {"Index": self.tz_index, "AutoAdjustDst": self.tz_auto_dst,
                    "CurrentTimeZone": self.tz_rules.get(int(self.tz_index), "")}, 0
        if a == "GetTimeZoneRule":
            try:
                idx = int(x.get("Index", ""))
            except ValueError:
                return {}, 402
            rule = self.tz_rules.get(idx)
            if rule is None:
                # Index inconnu → 402 (hypothèse : pas de GT Era/ZP120 ;
                # seules les règles du tableau firmware sont connues).
                return {}, 402
            return {"TimeZone": rule}, 0
        # ---- serveur NTP (GT Era : 0-3.sonostime.pool.ntp.org)
        if a == "SetTimeServer":
            self.time_server = x.get("DesiredTimeServer", self.time_server)
            return {}, 0
        if a == "GetTimeServer":
            return {"CurrentTimeServer": self.time_server}, 0
        # ---- heure courante (GT Era : format espace, génération 20000001)
        if a == "SetTimeNow":
            # VM : l'horloge hôte (NTP) fait foi — DesiredTime stocké mais
            # non appliqué (hypothèse documentée __init__ ; appliquer un
            # offset casserait l'horloge VM si l'app synchronise une valeur
            # erronée).
            self._set_time_now = (x.get("DesiredTime", ""),
                                  x.get("TimeZoneForDesiredTime", ""))
            return {}, 0
        if a == "GetTimeNow":
            fmt = "%Y-%m-%d %H:%M:%S"   # GT Era « 2026-12-22 20:10:14 »
            tz = self._household_tz()
            local = datetime.now(tz) if tz else datetime.now().astimezone()
            utc = datetime.now(timezone.utc)
            return {"CurrentUTCTime": utc.strftime(fmt),
                    "CurrentLocalTime": local.strftime(fmt),
                    "CurrentTimeZone": self.tz_rules.get(int(self.tz_index), ""),
                    "CurrentTimeGeneration": self.time_generation}, 0
        if a == "GetHouseholdTimeAtStamp":
            # GT Era fw97 : ÉCHEC sur tous formats testés (space futur → 401,
            # space/ms/epoch/T → 402 ; sonde 21:20-21:30) — aucun GT succès.
            # Hypothèse documentée : TimeStamp = heure locale foyer → sortie
            # le même instant en UTC, format espace. Illisible → 402.
            dt = self._parse_sonos_time(x.get("TimeStamp", ""))
            if dt is None:
                return {}, 402
            tz = self._household_tz()
            if tz is not None:
                utc = dt.replace(tzinfo=tz).astimezone(timezone.utc)
            else:
                utc = dt   # fallback sans zoneinfo : identité (documenté)
            return {"HouseholdUTCTime": utc.strftime("%Y-%m-%d %H:%M:%S")}, 0
        # ---- CRUD alarmes
        if a == "CreateAlarm":
            rec = x.get("Recurrence", "")
            if rec not in ("ONCE", "WEEKDAYS", "WEEKENDS", "DAILY"):
                # allowedValueList SCPD GT → valeur invalide = 402 (hypothèse
                # du code de fault ; pas de GT live).
                return {}, 402
            self._alarm_id_seq += 1
            al = {"id": self._alarm_id_seq,
                  "start": x.get("StartLocalTime", ""),
                  "duration": x.get("Duration", ""),
                  "recurrence": rec,
                  "enabled": x.get("Enabled", "1"),
                  "room_uuid": x.get("RoomUUID", ""),
                  "uri": x.get("ProgramURI", ""),
                  "meta": x.get("ProgramMetaData", ""),
                  "play_mode": x.get("PlayMode", ""),
                  "volume": x.get("Volume", ""),
                  "include_linked": x.get("IncludeLinkedZones", "")}
            self.alarms.append(al)
            # AssignedID = str(dernier ID attribué) — hypothèse (pas de GT).
            return {"AssignedID": str(al["id"])}, 0
        if a == "UpdateAlarm":
            try:
                aid = int(x.get("ID", ""))
            except ValueError:
                return {}, 402
            al = next((al for al in self.alarms if al["id"] == aid), None)
            if al is None:
                return {}, 402   # ID inconnu (hypothèse documentée)
            al.update({"start": x.get("StartLocalTime", al["start"]),
                       "duration": x.get("Duration", al["duration"]),
                       "recurrence": x.get("Recurrence", al["recurrence"]),
                       "enabled": x.get("Enabled", al["enabled"]),
                       "room_uuid": x.get("RoomUUID", al["room_uuid"]),
                       "uri": x.get("ProgramURI", al["uri"]),
                       "meta": x.get("ProgramMetaData", al["meta"]),
                       "play_mode": x.get("PlayMode", al["play_mode"]),
                       "volume": x.get("Volume", al["volume"]),
                       "include_linked": x.get("IncludeLinkedZones",
                                               al["include_linked"])})
            return {}, 0
        if a == "DestroyAlarm":
            try:
                aid = int(x.get("ID", ""))
            except ValueError:
                return {}, 402
            before = len(self.alarms)
            self.alarms = [al for al in self.alarms if al["id"] != aid]
            if len(self.alarms) == before:
                return {}, 402   # ID inconnu (hypothèse documentée)
            return {}, 0
        # ---- refresh index quotidien (GT Era : « »)
        if a == "SetDailyIndexRefreshTime":
            self.daily_index_refresh_time = x.get(
                "DesiredDailyIndexRefreshTime", self.daily_index_refresh_time)
            return {}, 0
        if a == "GetDailyIndexRefreshTime":
            return {"CurrentDailyIndexRefreshTime":
                    self.daily_index_refresh_time}, 0
        return {}, 401

    async def _ctl_ContentDirectory(self, a, x):
        if a == "GetSearchCapabilities":
            return {"SearchCaps": ""}, 0
        if a == "GetSortCapabilities":
            return {"SortCaps": ""}, 0
        if a == "GetSystemUpdateID":
            return {"Id": "0"}, 0
        if a == "Browse":
            did = x.get("ObjectID", "0")
            if "x-rincon-queue" in did:
                # group members fetch the coordinator's queue through this
                # container (virtual wire — see follow.py)
                items = self.queue
                res = _didl_items(items)
                return {"Result": res, "NumberReturned": str(len(items)),
                        "TotalMatches": str(len(items)),
                        "UpdateID": str(self.queue_update_id)}, 0
            res = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/" '
                   'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
                   'xmlns:refID="urn:refID" />')
            return {"Result": res, "NumberReturned": "0",
                    "TotalMatches": "0", "UpdateID": "0"}, 0
        # ---- MED-2 groupe 4 : 12 actions CD manquantes du SCPD fw86.
        # GT Era fw97 (sondes 22/12) : WMP / browseable 1 / indexing 0 /
        # LastIndexChange « S2024-10-21 19:32:01 » (donnée Era NON recopiée).
        # Bibliothèque de partage absente hors-ligne → actions structurelles.
        if a == "GetAlbumArtistDisplayOption":
            return {"AlbumArtistDisplayOption":
                    self.cd_album_artist_display_option}, 0
        if a == "GetBrowseable":
            return {"IsBrowseable": self.cd_browseable}, 0
        if a == "SetBrowseable":
            self.cd_browseable = "1" if x.get("Browseable") in ("1", "true") else "0"
            return {}, 0
        if a == "GetLastIndexChange":
            return {"LastIndexChange": self.cd_last_index_change}, 0
        if a == "GetShareIndexInProgress":
            return {"IsIndexing": self.share_index_in_progress}, 0
        if a == "RefreshShareIndex":
            # Option stockée ; hors-ligne aucun ré-indexage cloud →
            # IsIndexing reste « 0 » (GT Era). ACK.
            opt = x.get("AlbumArtistDisplayOption")
            if opt:
                self.cd_album_artist_display_option = opt
            return {}, 0
        if a == "RequestResort":
            return {}, 0   # ACK : pas de bibliothèque à trier hors-ligne
        if a == "FindPrefix":
            # Bibliothèque vide → aucun préfixe (StartingIndex « 0 » =
            # hypothèse documentée ; pas de GT fw86).
            return {"StartingIndex": "0", "UpdateID": "0"}, 0
        if a == "GetAllPrefixLocations":
            return {"TotalPrefixes": "0", "PrefixAndIndexCSV": "",
                    "UpdateID": "0"}, 0
        if a == "CreateObject":
            # fw86 : création d'objets de PARTAGES (« createObject: invalid
            # share %s » REA 0x1032ef18) — pas de backend partage hors-ligne.
            # ACK structurel valeurs vides (hypothèse : i4l.java exige des
            # sorties non-null, les chaînes vides passent).
            return {"ObjectID": "", "Result": ""}, 0
        if a == "UpdateObject":
            return {}, 0   # ACK : pas de bibliothèque, tags non vérifiables
        if a == "DestroyObject":
            return {}, 0   # ACK : no-op hors-ligne
        return {}, 401

    async def _ctl_ConnectionManager(self, a, x):
        if a == "GetProtocolInfo":
            return {"Source": "",
                    "Sink": "x-rincon-mp3radio:*:*:*,"
                            "x-sonosapi-stream:*:*:*,"
                            "x-sonosapi-radio:*:*:*,"
                            "https-get:*:audio/mp4:*,"
                            "http-get:*:audio/mpeg:*"}, 0
        if a == "GetCurrentConnectionIDs":
            return {"ConnectionIDs": "0"}, 0
        if a == "GetCurrentConnectionInfo":
            return {"RcsID": "0", "AVTransportID": "0", "ProtocolInfo": "",
                    "PeerConnectionManager": "", "PeerConnectionID": "-1",
                    "Direction": "Output", "Status": "OK"}, 0
        return {}, 401

    async def _ctl_VirtualLineIn(self, a, x):
        if a == "GetProperties":
            return {"TransportState": "NULL", "CurrentStation": "",
                    "CurrentURI": "", "CurrentURIMetaData": "",
                    "PossiblePlaybackStorageMedia": "NONE",
                    "PlaybackStorageMedium": "NONE",
                    "RemoteLineInEnabled": "0"}, 0
        if a in ("Play", "Stop", "Pause", "SetChannel"):
            return {}, 0
        # ---- MED-2 groupe 2 : 5 actions VLI manquantes du SCPD fw86
        # (StartTransmission/StopTransmission/Next/Previous/SetVolume).
        # Aucun GT live possible : Era fw97 → 401 (modèle sans line-in) ;
        # ZP120 fw86.10 hors ligne. Hypothèses documentées.
        if a == "StartTransmission":
            # SCPD sortie CurrentTransportSettings → settings du transport VM.
            return {"CurrentTransportSettings":
                    self.player.transport_settings()}, 0
        if a == "StopTransmission":
            return {}, 0
        if a in ("Next", "Previous"):
            # ACK : pas de sémantique de saut hors-ligne (cf. AVT Next/Prev).
            return {}, 0
        if a == "SetVolume":
            # SCPD DesiredVolume → A_ARG_TYPE_Volume (SV DISTINCT du Volume
            # principal RC) → état vli_volume séparé (défaut « 100 » gain
            # unité, hypothèse documentée __init__).
            self.vli_volume = str(max(0, min(100, int(x.get("DesiredVolume", 100)))))
            return {}, 0
        return {}, 401

    async def _ctl_QPlay(self, a, x):
        if a == "GetDeviceIdInfo":
            return {"QDeviceId": "", "DeviceIdType": "", "DeviceIdVersion": ""}, 0
        # ---- MED-2 groupe 3 : QPlayAuth (SEUL action du SCPD fw86 QPlay1).
        # Auth Tencent QPlay (crypto réelle = clé device + backend Tencent,
        # INDISPONIBLE hors-ligne — ajourné, cf. docs). Code/MID/DID vides =
        # réponse « succès » tolérante pour l'app ; Seed vide → 402
        # (hypothèse, pas de GT). QPlay = fonctionnalité Chine uniquement.
        if a == "QPlayAuth":
            if not x.get("Seed"):
                return {}, 402
            return {"Code": "", "MID": "", "DID": ""}, 0
        return {}, 401

    # ---- helpers ---------------------------------------------------------
    def _dp_xml(self) -> str:
        p = self._props_dp()
        return "<DeviceProperties" + "".join(
            f' {k}="{v}"' for k, v in p.items() if v != "") + "/>"

    def update_item_xml(self) -> str:
        # Forme XML partagée entre REST api/v1 (httpd) et SOAP :1400 —
        # GT Era 20:33. ManifestURL vide = « pas de mise à jour » côté app
        # (Device.java ~l.3224) ; ne JAMAIS annoncer de version supérieure.
        i = self.idn
        return ('<UpdateItem xmlns="urn:schemas-rinconnetworks-com:update-1-0"'
                f' Type="Software" Version="{i.software_version}"'
                ' UpdateURL="" DownloadSize="0" ManifestURL=""'
                f' Swgen="{i.sw_generation}" LatestSwgen="{i.sw_generation}"'
                ' ManifestRevision=""/>')

    async def _set_uri(self, uri: str, meta: str):
        p = self.player
        # Join local legacy : SetAVTransportURI CurrentURI=x-rincon:<coordUuid>.
        # Scheme GT fw86 (anacapad.orig : protocolInfo « x-rincon:*:*:* » +
        # littéral nu « x-rincon: »). Observé EN LIVE le 22/12 23:45→23:48 :
        # Music Assistant (.2) a envoyé exactement ceci à la VM pendant une
        # tentative de groupement via MA — la VM stockait l'URI sans agir →
        # groupement silencieusement ignoré (diagnostic MA, GROUPING.md §6ter).
        # NB : startswith("x-rincon:") ne matche PAS x-rincon-queue:/-stream:/
        # -buzzer:… (le caractère après « x-rincon » est « : » pas « - »).
        if uri.startswith("x-rincon:") and len(uri) > len("x-rincon:"):
            return await self._join_remote(uri[len("x-rincon:"):].strip(), meta)
        await p.set_uri(uri, meta)
        await self._emit("urn:upnp-org:serviceId:AVTransport",
                         self._props_avt())
        await self._emit("urn:upnp-org:serviceId:GroupManagement", self._props_gm())
        return {}

    async def _join_remote(self, coord_uuid: str, meta: str, coord_loc: str = ""):
        """Join local legacy (x-rincon:<coord>) : CE player devient membre du
        groupe de <coord> (contrôleurs soco/HA époque S1, Music Assistant,
        app legacy). Équivalent virtuel : état membre + follow de la queue du
        coord (follow.py QueueFollower, poll-based) + topologie.

        Topologie (fix 1, 23/12) : le joiner ingère la topologie du coord —
        one-shot (GetZoneGroupState lecture seule au join : adopter la list
        COMPLÈTE de membres du coord, pas seulement [coord, soi]) puis
        continue (SUBSCRIBE GENA au ZoneGroupTopology du coord,
        gena_client.py). Le coord N'EST PAS notifié sur ce chemin : aucun
        verbe SOAP joiner→coord n'existe (soco n'en envoie pas ; le RE fw
        joiner-side valide localement + pull l'état AVT du coord,
        GROUPING_LOCAL_FW_RE §2). Un coord réel apprend les membres via son
        propre flux (AddMember) + maillage GENA (terrain 23/12 00:31 : ZP120
        a ingéré le GM NOTIFY du membre) ; VM↔VM par x-rincon:, le coord
        reste à l'ignorant — gap documenté (GROUPING_LOCAL_RE #10).

        Best-effort : gid + liste de membres via GetZoneGroupState du coord
        (lecture seule) ; si injoignable → gid minté, join local sans follow."""
        coord_uuid = (coord_uuid or "").strip()
        if not coord_uuid or coord_uuid == self.idn.uuid:
            return {}
        p = self.player
        gid, coord_base, coord_name = "", "", ""
        adopted: list = []
        loc = (coord_loc or "").strip() or None
        if not loc and self._discovery is not None:
            try:
                loc = await self._discovery.locate(coord_uuid, timeout=2.0)
            except Exception:
                loc = None
        if loc:
            from urllib.parse import urlparse
            u = urlparse(loc)
            coord_base = f"{u.scheme}://{u.netloc}"
            self.coordinator_location = loc
            try:
                from . import soap
                out, code = await soap.post_soap(
                    coord_base + "/ZoneGroupTopology/Control",
                    "urn:schemas-upnp-org:service:ZoneGroupTopology:1",
                    "GetZoneGroupState", {})
                if code == 200 and isinstance(out, dict):
                    zgs = out.get("ZoneGroupState", "")
                    # Le vrai fw échappe la valeur dans la réponse SOAP
                    # (&quot; pour les attributs) et post_soap/parse_request
                    # ne dé-échappent pas (regex tolérante) — observé
                    # 22/12 23:57 : join MA → gid fallback :1 au lieu du gid
                    # réel de ZP120. Dé-échapper avant le parsing.
                    if "&" in zgs:
                        import html as _html
                        zgs = _html.unescape(zgs)
                    # Adoption du groupe COMPLET du coord (fix 1) : tous
                    # les membres du ZoneGroup coordonné par <coord>, pas
                    # seulement [coord, soi] — rejoindre un groupe réel
                    # multi-membres doit rapporter la vraie topologie.
                    for gcoord, ggid, gmems in parse_zone_group_state(zgs):
                        if gcoord == coord_uuid:
                            gid = ggid
                            adopted = gmems
                            for u_, name in gmems:
                                if u_ == coord_uuid:
                                    coord_name = name
                                    break
                            break
            except Exception as e:
                print(f"[join] GetZoneGroupState {coord_base} échoué ({e!r})",
                      flush=True)
        if not gid:
            gid = _gid(coord_uuid, seed=1)
        members = []
        for u_, name in adopted:
            members.append({"uuid": u_, "name": name, "icon": "",
                            "coordinator": u_ == coord_uuid,
                            "external": u_ != self.idn.uuid})
        if self.idn.uuid not in [m["uuid"] for m in members]:
            members.append({"uuid": self.idn.uuid, "name": self.idn.zone_name,
                            "icon": self.idn.icon_url,
                            "coordinator": False, "external": False})
        if not any(m["uuid"] == coord_uuid for m in members):
            members.insert(0, {"uuid": coord_uuid, "name": coord_name,
                               "icon": "", "coordinator": True,
                               "external": True})
        # Coordinateur en premier (coordinator_uuid == members[0]).
        members.sort(key=lambda m: 0 if m["uuid"] == coord_uuid else 1)
        self.members = members
        self.group_id = gid
        # CurrentURI esclave NU (fix 4, 23/12) : le membre réel rapporte
        # CurrentURI = x-rincon:<coord> (soco snapshot.py:37 ; détection
        # précoce HA speaker.py:598-617 exige startswith("x-rincon:") ET
        # av_transport_uri == current_track_uri). La forme conteneur
        # x-rincon-queue:<coord>#0 est l'ObjectID Browse de la queue du coord
        # (follow.py fetch_queue), PAS le CurrentURI esclave. Le _apply_queue
        # du follower reste gardé sur la forme queue (no-op ici) — les
        # changements de piste sont possédés par member_align (poll TrackURI).
        await p.set_uri(f"x-rincon:{coord_uuid}", meta)
        if coord_base:
            if self._follower is not None:
                await self._follower.stop()
            self._follower = QueueFollower(self, coord_uuid, coord_base)
            await self._follower.start()
        # Maillage GENA (fix 1) : ingestion continue de la topologie du coord.
        if coord_base and self._gena is not None:
            await self._gena.subscribe(
                coord_base, "ZoneGroupTopology",
                functools.partial(self._ingest_coord_zgt, coord_uuid))
        await self._emit("urn:upnp-org:serviceId:GroupManagement", self._props_gm())
        await self._emit("urn:upnp-org:serviceId:ZoneGroupTopology", self._props_zgt())
        await self._emit("urn:upnp-org:serviceId:AVTransport",
                         self._props_avt())
        return {}

    async def auto_join(self, attempts: int = 3, timeout: float = 3.0) -> bool:
        """``--auto-join`` : au boot, browse le LAN (M-SEARCH générique
        ``urn:schemas-upnp-org:device:ZonePlayer:1`` — tous les Sonos y
        répondent, uuid inconnu compris) et rejoint le premier coordinateur
        trouvé. Zéro uuid/IP/nom codé en dur.

        **Lecture seule vers le coordinateur** : M-SEARCH + GetZoneGroupState
        (lecture d'état) + SUBSCRIBE GENA — le groupe réel n'est PAS modifié
        (le coord n'est même pas notifié du join, gap GROUPING_LOCAL_RE #10) ;
        la VM miroite le groupe en sortie locale (ffplay). Aucune musique n'est
        envoyée aux vrais Sonos.

        Échec honnête : découverte off / aucun Sonos / aucun coordinateur
        lisible → reste coordinateur autonome (return False), pas de crash.
        """
        if self._discovery is None:
            print("[auto-join] découverte désactivée — browse impossible, "
                  "reste standalone", flush=True)
            return False
        for attempt in range(1, attempts + 1):
            try:
                devs = await self._discovery.browse_devices(
                    "urn:schemas-upnp-org:device:ZonePlayer:1", timeout)
            except Exception as e:                       # browse best-effort
                print(f"[auto-join] essai {attempt}/{attempts} : browse "
                      f"échoué ({e!r})", flush=True)
                devs = []
            others = [(u, l) for (u, l) in devs if u != self.idn.uuid]
            if not others:
                print(f"[auto-join] essai {attempt}/{attempts} : aucun autre "
                      f"Sonos détecté", flush=True)
                if attempt < attempts:
                    await asyncio.sleep(2.0)
                continue
            coord_uuid = ""
            peer_uuid, peer_loc = "", ""
            for u, loc in others:
                coord_uuid = await self._zgt_first_coordinator(loc)
                if coord_uuid:
                    peer_uuid, peer_loc = u, loc
                    break
            if not coord_uuid:
                print(f"[auto-join] essai {attempt}/{attempts} : {len(others)} "
                      f"Sonos vu(s) mais aucun coordinateur lisible", flush=True)
                if attempt < attempts:
                    await asyncio.sleep(2.0)
                continue
            await self._adopt_household(peer_uuid, peer_loc)
            print(f"[auto-join] coordinateur {coord_uuid} trouvé — join "
                  f"(miroir local, groupe réel inchangé)", flush=True)
            coord_loc = next((l for u, l in others if u == coord_uuid), "")
            if coord_loc:
                await self._join_remote(coord_uuid, "", coord_loc)
            else:
                await self._join_remote(coord_uuid, "")
            return True
        print("[auto-join] aucun coordinateur trouvé après "
              f"{attempts} essai(s) — reste coordinateur autonome", flush=True)
        return False

    async def _adopt_household(self, peer_uuid: str, location: str) -> bool:
        """Adopte dynamiquement (en mémoire uniquement, jamais persisté) le
        foyer du LAN découvert lors de ``auto_join``, seulement si l'identité
        courante porte encore le placeholder neutre d'``Identity``."""
        if self.idn.household_id != Identity.household_id:
            return False
        bh = (self._discovery.browse_headers(peer_uuid)
              if hasattr(self._discovery, "browse_headers") else {})
        hhid = bh.get("X-RINCON-HOUSEHOLD", "").strip()
        mhhid = bh.get("HOUSEHOLD.SMARTSPEAKER.AUDIO", "").strip()
        locid = bh.get("LOCATION.SMARTSPEAKER.AUDIO", "").strip()
        if not hhid and location:
            try:
                from urllib.parse import urlparse
                from . import soap
                u = urlparse(location)
                base = f"{u.scheme}://{u.netloc}"
                out, code = await soap.post_soap(
                    base + "/DeviceProperties/Control",
                    "urn:schemas-upnp-org:service:DeviceProperties:1",
                    "GetHouseholdID", {})
                if code == 200 and isinstance(out, dict):
                    hhid = str(out.get("CurrentHouseholdID", "")).strip()
            except Exception:
                pass
        if not hhid or hhid == self.idn.household_id:
            return False
        self.idn.household_id = hhid
        self.idn.muse_household_id = mhhid or f"{hhid}.00000000000000000000"
        if locid:
            self.idn.location_id = locid
        print("[auto-join] foyer LAN adopté en mémoire (masqué)", flush=True)
        if hasattr(self._discovery, "reannounce"):
            await self._discovery.reannounce()
        mdns = getattr(self, "_mdns", None)
        if mdns is not None and hasattr(mdns, "reannounce"):
            await mdns.reannounce()
        return True

    async def _zgt_first_coordinator(self, location: str) -> str:
        """GetZoneGroupState (lecture seule) sur le device annoncé par
        ``location`` (SSDP LOCATION) → uuid du coordinateur d'un groupe ≠ soi.
        ``''`` si injoignable / sans groupe. La ZGT d'un Sonos liste les zones
        du réseau ; le premier Coordinator ≠ notre uuid est la cible de join."""
        try:
            from urllib.parse import urlparse
            from . import soap
            u = urlparse(location)
            base = f"{u.scheme}://{u.netloc}"
            out, code = await soap.post_soap(
                base + "/ZoneGroupTopology/Control",
                "urn:schemas-upnp-org:service:ZoneGroupTopology:1",
                "GetZoneGroupState", {})
            if code != 200 or not isinstance(out, dict):
                return ""
            zgs = out.get("ZoneGroupState", "")
            if "&" in zgs:                       # fw échappe la valeur SOAP
                import html as _html
                zgs = _html.unescape(zgs)
            for gcoord, _ggid, _gmems in parse_zone_group_state(zgs):
                if gcoord and gcoord != self.idn.uuid:
                    return gcoord
            return ""
        except Exception:
            return ""

    async def _play(self):
        p = self.player
        await p.play()
        await self._emit("urn:upnp-org:serviceId:AVTransport",
                         self._props_avt())
        return {}

    async def _stop(self):
        p = self.player
        await p.stop()
        await self._emit("urn:upnp-org:serviceId:AVTransport",
                         self._props_avt())
        return {}

    async def _pause(self):
        p = self.player
        await p.pause()
        await self._emit("urn:upnp-org:serviceId:AVTransport",
                         self._props_avt())
        return {}

    async def _set_volume(self, v: str):
        p = self.player
        p.volume = max(0, min(100, int(v)))
        await self._emit_rc_volume()
        await self._emit("urn:upnp-org:serviceId:GroupRenderingControl",
                         {"GroupVolume": str(p.volume)})
        return {}

    async def _emit_rc_volume(self):
        # 23/12 : Volume TOUJOURS émis en triptyque Master+LF+RF — HA fait
        # int(volume["Master"]) inconditionnellement + balance=(LF,RF) si
        # présents (speaker.py:662-668) ; un event partiel (LF seul) →
        # KeyError → soco renvoie 500. LastChange RC (events.py) mappe
        # Volume→channel Master, LF/RF→channel LF/RF.
        p = self.player
        await self._emit("urn:upnp-org:serviceId:RenderingControl",
                         {"Volume": str(p.volume), "LF": str(p.lf),
                          "RF": str(p.rf)})

    async def _group_join(self, x: dict):
        """GroupManagement.AddMember(MemberID, BootSeq) on the coordinator:
        invite MemberID into our group. The invite is delivered by POSTing
        BecomeGroupCoordinatorAndSource to the target — the verb the real
        firmware uses on the wire (observed: oracle fw86 POSTs BGCAS on
        coordinator handoff; plain BecomeGroupCoordinator is the legacy/simple
        form, both defined by the AVTransport SCPD 86.11 with
        CurrentGroupID/OtherMembers-style args). Target location via SSDP
        browse of uuid:<MemberID>."""
        member = x.get("MemberID", "")
        if member == self.idn.uuid:
            return self._avt_out(), 0
        loc = None
        if self._discovery is not None:
            loc = await self._discovery.locate(member)
        if loc is None:
            return {}, 716            # no such member / not found
        from urllib.parse import urlparse
        u = urlparse(loc)
        base = f"{u.scheme}://{u.netloc}"
        from . import soap
        out, status = await soap.post_soap(
            base + "/MediaRenderer/AVTransport/Control",
            "urn:schemas-upnp-org:service:AVTransport:1",
            "BecomeGroupCoordinatorAndSource",
            {"InstanceID": "0", "CurrentCoordinator": self.idn.uuid,
             "CurrentGroupID": self.group_id,
             "OtherMembers": ",".join(m["uuid"] for m in self.members),
             "CurrentURI": self.player.uri or f"x-rincon-queue:{self.idn.uuid}#0",
             "CurrentURIMetaData": self.player.uri_meta,
             "SleepTimerState": "", "AlarmState": "",
             "StreamRestartState": "RESTART",
             "CurrentAVTTrackList": "", "CurrentQueueTrackList": "",
             "CurrentSourceState": "", "ResumePlayback": ""})
        if status != 200:
            return {}, 717 if status == 0 else 719
        if not any(m["uuid"] == member for m in self.members):
            # dedup: a member that left via BCOSG is never reported back to us
            # (observed gap), so a re-add must not duplicate the entry
            self.members.append({"uuid": member, "name": "", "icon": "",
                                 "coordinator": False, "external": True,
                                 "location": loc})
        await self._emit("urn:upnp-org:serviceId:ZoneGroupTopology",
                         self._props_zgt())
        await self._emit("urn:upnp-org:serviceId:GroupManagement",
                         self._props_gm())
        # Maillage GENA coordinateur (fix 1) : s'abonner au GM du membre —
        # terrain 23/12 00:31 : le vrai coord s'abonne au GENA de son membre
        # (GM+DP) et ingère son LocalGroupUUID. Côté VM : signal de cohérence
        # uniquement (voir _ingest_member_gm).
        if self._gena is not None:
            await self._gena.subscribe(
                base, "GroupManagement",
                functools.partial(self._ingest_member_gm, member))
        return self._avt_out(), 0

    def _avt_out(self):
        p = self.player
        return {"CurrentTransportSettings": p.transport_settings(),
                "CurrentURI": p.uri, "GroupUUIDJoined": self.group_id,
                "ResetVolumeAfter": "false", "VolumeAVTransportURI": ""}

    async def _group_leave(self, member: str):
        """GroupManagement.RemoveMember(MemberID) côté coordinateur (SCPD :
        MemberID en entrée, AUCUNE sortie). Vrai fw : gm_impl porte
        RemoveMember/localRemoveMember (0x10bb6c80/0x10bb7028 —
        JOIN_FLOW_RE §5) + validations 800-séries (rôle/contexte du membre —
        non modélisées ici, gap honnête). Émulation virtuelle : retirer le
        membre de la topologie, re-émeter ZGT/GM, et dire best-effort au
        membre retiré de redevenir standalone (BecomeCoordinatorOfStandalone
        Group — miroir du motif locate+post de _group_join ; le membre
        retiré converge aussi seul via l'ingestion GENA de notre ZGT)."""
        member = (member or "").strip()
        if not member or member == self.idn.uuid:
            return {}, 716              # rien à retirer / soi-même coord
        if member == self.coordinator_uuid:
            return {}, 716              # retrait du coordinateur non modélisé
        if not any(m["uuid"] == member for m in self.members):
            return {}, 716              # pas un membre du groupe
        self.members = [m for m in self.members if m["uuid"] != member]
        # Le coordinateur reste toujours (défensif).
        if not any(m["uuid"] == self.idn.uuid for m in self.members):
            self.members.insert(0, {"uuid": self.idn.uuid,
                                    "name": self.idn.zone_name,
                                    "icon": self.idn.icon_url,
                                    "coordinator": True})
        # Best-effort : le membre retiré redevient standalone.
        if self._discovery is not None:
            try:
                loc = await self._discovery.locate(member)
            except Exception:
                loc = None
            if loc:
                from urllib.parse import urlparse
                u = urlparse(loc)
                from . import soap
                await soap.post_soap(
                    f"{u.scheme}://{u.netloc}/MediaRenderer/AVTransport/Control",
                    "urn:schemas-upnp-org:service:AVTransport:1",
                    "BecomeCoordinatorOfStandaloneGroup", {"InstanceID": "0"})
        await self._emit("urn:upnp-org:serviceId:ZoneGroupTopology",
                         self._props_zgt())
        await self._emit("urn:upnp-org:serviceId:GroupManagement",
                         self._props_gm())
        return {}, 0

    # ------------------------------------------------- GENA ingestion (fix 1)
    async def _ingest_coord_zgt(self, coord_uuid: str, service: str,
                                props: dict):
        """Ingestion du ZoneGroupState du coordinateur (NOTIFY GENA) — la vue
        topologique du membre converge vers la vue autoritaire du coord
        (propagation réelle = maillage GENA, GROUPING_LOCAL_FW_RE §3).
        Trois issues :
          * le groupe du coord nous contient → adoption du roster COMPLET
            (ex. 3e membre ajouté via AddMember après notre join — « ZGS
            stale » corrigé en continu) et adhésion CONFIRMÉE ;
          * on était CONFIRMÉ et le groupe du coord ne nous contient plus →
            retiré → standalone (sémantique BCOSG, _become_standalone) ;
          * jamais confirmé (joiner x-rincon vers un coord VM : le coord VM
            n'apprend pas les joiners x-rincon — gap GROUPING_LOCAL_RE #10)
            → la croyance joiner-side est conservée, mais le roster des
            AUTRES membres suit la vue autoritaire du coord.
        Détection de changement : n'émet que si la vue change réellement
        (pas de tempête de NOTIFY dans le maillage)."""
        if self.cool_check():
            return                      # ingestion côté MEMBRE uniquement
        zgs = props.get("ZoneGroupState", "")
        if not zgs:
            return
        grp = None
        for g in parse_zone_group_state(zgs):
            if g[0] == coord_uuid or any(u == coord_uuid for u, _ in g[2]):
                grp = g
                break
        if grp is None:
            return
        gcoord, ggid, gmems = grp
        me = self.idn.uuid
        uuids = [u for u, _ in gmems]
        if me in uuids:
            new_members = []
            for u, name in gmems:
                if u == me:
                    new_members.append({"uuid": u, "name": self.idn.zone_name,
                                        "icon": self.idn.icon_url,
                                        "coordinator": u == gcoord,
                                        "external": False})
                else:
                    new_members.append({"uuid": u, "name": name, "icon": "",
                                        "coordinator": u == gcoord,
                                        "external": True})
            new_members.sort(key=lambda m: 0 if m["uuid"] == gcoord else 1)
            changed = ({m["uuid"] for m in self.members} != set(uuids)
                       or self.coordinator_uuid != gcoord
                       or self.group_id != ggid)
            if changed:
                self.members = new_members
                self.group_id = ggid
                await self._emit("urn:upnp-org:serviceId:ZoneGroupTopology",
                                 self._props_zgt())
                await self._emit("urn:upnp-org:serviceId:GroupManagement",
                         self._props_gm())
            self._coord_confirmed.add(coord_uuid)
            return
        if coord_uuid in self._coord_confirmed:
            # Adhésion confirmée perdue → le coordinateur nous a retiré.
            self._coord_confirmed.discard(coord_uuid)
            if self.coordinator_uuid == coord_uuid \
                    and me in [m["uuid"] for m in self.members]:
                await self._become_standalone()
            return
        # Jamais confirmé (joiner x-rincon, gap #10) : on garde sa croyance
        # d'appartenance, le roster des autres suit la vue autoritaire.
        new_members = [{"uuid": u, "name": n, "icon": "",
                        "coordinator": u == gcoord, "external": True}
                       for u, n in gmems]
        new_members.append({"uuid": me, "name": self.idn.zone_name,
                            "icon": self.idn.icon_url,
                            "coordinator": False, "external": False})
        new_members.sort(key=lambda m: 0 if m["uuid"] == gcoord else 1)
        changed = ({m["uuid"] for m in self.members}
                   != {m["uuid"] for m in new_members}
                   or self.coordinator_uuid != gcoord
                   or self.group_id != ggid)
        if changed:
            self.members = new_members
            self.group_id = ggid
            await self._emit("urn:upnp-org:serviceId:ZoneGroupTopology",
                             self._props_zgt())
            await self._emit("urn:upnp-org:serviceId:GroupManagement",
                             self._props_gm())

    async def _ingest_member_gm(self, member_uuid: str, service: str,
                                props: dict):
        """Ingestion du GroupManagement d'un MEMBRE (côté coordinateur).
        Terrain 23/12 00:31 : le vrai coord ingère le LocalGroupUUID du membre
        dans son ZGS (maintien du maillage GENA). Émulation virtuelle : signal
        de cohérence SEULEMENT — une divergence est loggée, sans changement
        d'état (les verbes de renegotiation réels ne sont pas RE ; gap honnête,
        cf. TopologyMonitorProbe réel à ~3,4 Hz pour la même fonction)."""
        gid = props.get("LocalGroupUUID", "")
        if gid and gid != self.group_id:
            print(f"[{time.strftime('%H:%M:%S')}] gena ingest: membre "
                  f"{member_uuid[-8:]} LocalGroupUUID={gid} != nôtre "
                  f"{self.group_id} (signal cohérence — sans action)",
                  flush=True)

    async def _become_standalone(self):
        delegated = self.coordinator_uuid if not self.cool_check() else ""
        new_gid = _gid(self.idn.uuid, seed=1)
        self.members = [{"uuid": self.idn.uuid, "name": self.idn.zone_name,
                         "icon": self.idn.icon_url, "coordinator": True}]
        self.group_id = new_gid
        if self._follower is not None:
            await self._follower.stop()
            self._follower = None
        if self._gena is not None:
            await self._gena.unsubscribe_all()     # sortie du maillage (fix 1)
        self._coord_confirmed.clear()              # plus d'adhésion à confirmer
        await self.player.stop()
        # URI de former member périmée après disband : x-rincon: /
        # x-rincon-queue: sont des formes MEMBRE — incohérentes sur un device
        # standalone (risque lecture membership côté HA ; terrain 23/12 14:39 :
        # le NU x-rincon: restait après BCOSG). Les URI de CONTENU
        # (x-rincon-mp3radio:, http…, linein…) sont CONSERVÉES : un BCOSG sur
        # un device standalone avec son propre contenu ne doit rien effacer.
        # [DÉDUIT — pas de preuve capture directe de l'URI réel post-BCOSG ;
        # règle précise : formes membre uniquement]
        if self.player.uri.startswith(("x-rincon:", "x-rincon-queue:")):
            self.player.uri = self.player.uri_meta = self.player.track_uri = ""
        # emit_sync (non-bloquant) : observé 23/12 00:13:10 — await _emit
        # bloquait la réponse SOAP BGCAS 3 s pendant l'attente de l'ACK NOTIFY
        # du destinataire (ZP120), qui lui attendait cette réponse →
        # TimeoutError sur le delta GENA, ZP120 n'a JAMAIS traité le handoff.
        # Répondre d'abord, notifier ensuite (comme le réel).
        self.emit_sync("urn:upnp-org:serviceId:ZoneGroupTopology", self._props_zgt())
        self.emit_sync("urn:upnp-org:serviceId:GroupManagement", self._props_gm())
        self.emit_sync("urn:upnp-org:serviceId:AVTransport",
                       self._props_avt())
        return {"DelegatedGroupCoordinatorID": delegated, "NewGroupID": new_gid}

    async def _become_coordinator(self, x: dict):
        """Join an existing group as *member* (SCPD args: CurrentCoordinator,
        CurrentGroupID, OtherMembers, TransportSettings, CurrentURI, ...).
        The real flow: coordinator or app POSTs this on us."""
        # Trace d'orchestration fw86.10 (observé 23/12 00:03 : ZP120 envoie
        # BGCAS sur :1843 mTLS après DelegateGroupCoordinationTo) — les args
        # bruts renseignent la sémantique réelle du handoff.
        print(f"[{time.strftime('%H:%M:%S')}] bgc-args coord="
              f"{x.get('CurrentCoordinator', '')} gid={x.get('CurrentGroupID', '')} "
              f"others={x.get('OtherMembers', '')} "
              f"uri={str(x.get('CurrentURI', ''))[:60]} "
              f"restart={x.get('StreamRestartState', '')}", flush=True)
        coord = x.get("CurrentCoordinator", "")
        gid_arg = x.get("CurrentGroupID", "")
        others = [m for m in x.get("OtherMembers", "").split(",") if m]
        uri = x.get("CurrentURI", "")
        meta = x.get("CurrentURIMetaData", "")
        if not coord:
            return {}, 0
        if (coord != self.idn.uuid and not gid_arg
                and uri.startswith("x-rincon-queue:%s#" % self.idn.uuid)):
            # Handoff délégué fw86.10 — bgc-args observés 23/12 00:05 :
            # coord externe, CurrentGroupID VIDE, OtherMembers VIDE,
            # uri = x-rincon-queue:<destinataire>#0. Signature de
            # DelegateGroupCoordinationTo(NewCoordinator=nous, RejoinGroup=1) :
            # l'émetteur délègue la coordination, le destinataire DEVIENT coord
            # d'un nouveau groupe dont l'émetteur redevient membre. ZP120 est
            # abonné GENA (GM/DeviceProperties) : nos NOTIFY sont le canal de
            # convergence côté réel.
            self.members = [
                {"uuid": self.idn.uuid, "name": self.idn.zone_name,
                 "icon": self.idn.icon_url,
                 "coordinator": True, "external": False},
                {"uuid": coord, "name": "", "icon": "",
                 "coordinator": False, "external": True},
            ]
            self.group_id = _gid(self.idn.uuid)
            print(f"[{time.strftime('%H:%M:%S')}] bgc-handoff: coordination "
                  f"déléguée par {coord} — VM coord, gid {self.group_id}",
                  flush=True)
        else:
            gid = gid_arg or _gid(coord, 1)
            members = []
            for u in ([coord] + [o for o in others if o != coord]):
                members.append({"uuid": u, "name": "", "icon": "",
                                "coordinator": u == coord,
                                "external": u != self.idn.uuid})
            # place ourselves in the group too
            if self.idn.uuid not in [m["uuid"] for m in members]:
                members.append({"uuid": self.idn.uuid,
                                "name": self.idn.zone_name,
                                "icon": self.idn.icon_url,
                                "coordinator": False, "external": False})
            self.members = members
            self.group_id = gid
            # Maillage GENA membre (fix 1) : ingestion continue du ZGT du
            # coordinateur (la convergence vient du maillage, pas d'un push
            # SOAP — GROUPING_LOCAL_FW_RE §3).
            if coord != self.idn.uuid and self._gena is not None \
                    and self._discovery is not None:
                try:
                    loc = await self._discovery.locate(coord)
                except Exception:
                    loc = None
                if loc:
                    from urllib.parse import urlparse
                    u = urlparse(loc)
                    await self._gena.subscribe(
                        f"{u.scheme}://{u.netloc}", "ZoneGroupTopology",
                        functools.partial(self._ingest_coord_zgt, coord))
        self.coordinator_location = f"http://{getattr(self,'_peer',('127.0.0.1',0))[0]}:{self.idn.port}/xml/device_description.xml"
        await self.player.set_uri(uri, meta)
        if x.get("StreamRestartState") == "RESTART" or x.get("ResumePlayback"):
            await self.player.play()
        if uri.startswith("x-rincon-queue:"):
            cuc, _inst = parse_queue_uri(uri)
            if cuc and cuc != self.idn.uuid:
                # member of a coordinator's queue group: follow it (virtual sync)
                asyncio.ensure_future(self._start_follower(cuc))
        # emit_sync : voir _become_standalone ( deadlock réponse SOAP vs ACK
        # NOTIFY du même pair — 23/12 00:13:10 observé sur ZP120).
        self.emit_sync("urn:upnp-org:serviceId:GroupManagement", self._props_gm())
        self.emit_sync("urn:upnp-org:serviceId:ZoneGroupTopology", self._props_zgt())
        self.emit_sync("urn:upnp-org:serviceId:AVTransport",
                       self._props_avt())
        return {}

    async def _start_follower(self, coord_uuid: str):
        """Locate the coordinator and start following its queue (background)."""
        if self._discovery is None:
            return
        try:
            loc = await self._discovery.locate(coord_uuid)
        except Exception:
            loc = None
        if not loc:
            return
        from urllib.parse import urlparse
        u = urlparse(loc)
        if self._follower is not None:
            await self._follower.stop()
        self._follower = QueueFollower(self, coord_uuid,
                                       f"{u.scheme}://{u.netloc}")
        await self._follower.start()

    async def member_align(self, state: str, pos: float, track_uri: str = ""):
        """Mirror the coordinator's transport state/position/track — VIRTUAL
        sync (second granularity; real firmware aligns over
        hwptp/sonosClockGetTime, see follow.py). Position is not a GENA
        variable: only state/URI changes are emitted."""
        p = self.player
        prev = (p.state, p.uri, p.track_uri)
        # track advance: coordinator TrackURI is the truth; switch when it
        # changes (never downgrade to the queue-container URI).
        # Membre joined x-rincon NU (fix 4 terrain 23/12 14:34 [ZP120,VM]) :
        # le firmware réel garde CurrentURI = x-rincon:<coord> NU (soco
        # snapshot.py:37) — la piste du coord est mirrorée dans track_uri
        # (GetPositionInfo TrackURI), JAMAIS dans CurrentURI. ZP120 STOPPED
        # avec URI NRJ retenue écrasait le NU de la VM via p.uri avant ce
        # garde. Hors membre NU (standalone, forme queue) : comportement
        # hérité inchangé (p.uri = piste du coord).
        bare_member = p.uri.startswith("x-rincon:") \
            and not p.uri.startswith("x-rincon-queue:")
        if track_uri and not track_uri.startswith("x-rincon-queue:"):
            if bare_member:
                if track_uri != p.track_uri:
                    if p.state == "PLAYING":
                        await p.stop()
                    p.track_uri = track_uri
            elif track_uri != p.uri:
                await p.stop()
                p.uri, p.uri_meta = track_uri, ""
        if state == "PLAYING":
            if p.state != "PLAYING":
                p._seeked = pos
                await p.play()
            else:
                p._t0 = time.monotonic() - pos
        elif state in ("STOPPED", "PAUSED_PLAYBACK", "TRANSITIONING") \
                and p.state == "PLAYING":
            await p.stop()
        if (p.state, p.uri, p.track_uri) != prev:
            await self._emit("urn:upnp-org:serviceId:AVTransport",
                             self._props_avt())

    # --------------------------------------------------------- mDNS TXT
    # Clés : anacapad mdns_device_service.cxx (@0xbe7124..) + capture RÉELLE
    # du fil (bundle diagnostic donateur donor0_jffs2/dropout_triggered.xml →
    # /opt/log/mdnsd.log, 24 fév.) : TXT 466 o pour l'instance
    # RINCON_02000000000101400@Living\032Room._sonos._tcp.local :
    #   wss=/websocket/api, variant=1, uuid=…, sslport=1443,
    #   location=http://<ip>:1400/xml/device_description.xml,
    #   mhhid=<hhid>.<suffixe>, hhsslport=1843, hhid=…, bootseq=…,
    #   minApiVersion=1.1.0, protovers=1.44.1 (≠ api_version 1.54.1),
    #   infohash=<b64url 32 o>, mdnssequence=0, vers=5, locationid=lc_…
    # ⚠️ protovers : la capture donateur de fév. donnait 1.44.1, MAIS les 2
    # réels (live review 22/12 20:49, ZP120 fw86.10 + Era fw97.1) donnent
    # 1.54.1 → le code utilise api_version (cohérence interne aussi : SSDP
    # APIVER + REST apiVersion = 1.54.1).
    # infohash varie selon le nom d'instance (3 noms historiques donateur →
    # 3 valeurs) ; formule inconnue (pas un sha256 pur des htdocs — testé).
    def mdns_txt(self) -> dict[str, str]:
        i = self.idn
        t = {
            "wss": "/websocket/api",
            "variant": str(i.variant),
            "uuid": i.uuid,
            "sslport": "1443",
            "location": f"http://{i.host}:{i.port}/xml/device_description.xml",
            "mhhid": i.muse_household_id,
            "hhsslport": "1843",
            "hhid": i.household_id,
            "bootseq": str(self.bootid),
            "minApiVersion": i.min_api_version,
            "protovers": i.api_version,     # GT réels 1.54.1 (live review 20:49)
            "mdnssequence": "0",            # = 0 dans toutes les captures réelles
            "vers": "5",                    # présent dans la capture donateur
            "locationid": i.location_id,
            # 16e clé vue sur l'ampli réel .214 (capture 2026-12-22, fw récent) —
            # absente du TXT donateur de fév. mais l'app Sonos appelle
            # /api/v1/players/local/info en HTTPS :1443 pendant l'ajout :
            "info": f"/api/v1/players/{i.uuid}/info",
        }
        ih = getattr(i, "infohash", "")
        if ih:
            t["infohash"] = ih
        return t

    # --------------------------------------------------------- discovery
    def groupinfo(self) -> str:
        gname = self.members[0]["name"]
        return f'gc={"1" if self.cool_check() else "0"}; gid={self.group_id}; gname="{gname}"'

    def alive_headers(self) -> dict:
        i = self.idn
        return {
            "BOOTID.UPNP.ORG": str(self.bootid),
            "CONFIGID.UPNP.ORG": "1",
            "GROUPINFO.SMARTSPEAKER.AUDIO": self.groupinfo(),
            "WEBSOCK.SMARTSPEAKER.AUDIO": f"wss://{i.host}:1443/websocket/api",
            "HOUSEHOLD.SMARTSPEAKER.AUDIO": i.muse_household_id,
            "LOCATION.SMARTSPEAKER.AUDIO": i.location_id,
            "APIVER.SMARTSPEAKER.AUDIO": i.api_version,
            "MINAPIVER.SMARTSPEAKER.AUDIO": i.min_api_version,
        }

    def device_alive_headers(self) -> dict:
        i = self.idn
        h = {
            "X-RINCON-HOUSEHOLD": i.household_id,
            "X-RINCON-BOOTSEQ": str(self.bootid),
            "BOOTID.UPNP.ORG": str(self.bootid),
            "X-RINCON-VARIANT": str(i.variant),
            "HOUSEHOLD.SMARTSPEAKER.AUDIO": i.muse_household_id,
            "LOCATION.SMARTSPEAKER.AUDIO": i.location_id,
            "SECURELOCATION.UPNP.ORG": f"https://{i.host}:1443/xml/device_description.xml",
            "X-SONOS-HHSECURELOCATION": f"https://{i.host}:1843/xml/device_description.xml",
        }
        ih = getattr(i, "infohash", "")
        # Capture : le donateur fw 86 n'émet PAS X-SONOS-INFOHASH en SSDP
        # (chaîne absente des binaires fw86 .orig + variante patchée — vérifié
        # 22/12 strings ; idem S1 4,1 Mo fw34.16) ; l' Era fw 97.1 oui (fixture
        # SSDP). Portage sur la version majeure pour rester fidèle au donateur.
        try:
            major = int(str(i.software_version).split(".")[0])
        except ValueError:
            major = 99
        if ih and major >= 87:
            h["X-SONOS-INFOHASH"] = ih
        return h
