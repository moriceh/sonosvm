# ENDPOINT_REVIEW_STATIC.md — Revue statique complète des endpoints (zéro réseau)

**Date** : 2026-12-22 20:50 CET · **Auteur** : agent RE (analyse statique uniquement)
**Périmètre** : inventaire 100 % des endpoints du donateur réel (anacapad fw 86.11, même modèle que la cible VM ZP120) + appels de l'app officielle Sonos 92.01.7 (sources jadx), comparés à l'implémentation sonosvm.
**Contraintes respectées** : aucune requête réseau (même loopback), aucun code sonosvm modifié, aucun `git add`/`commit`, aucun secret recopié (HHID → `[hhid-muse]`, playerIds → `ZP-UUID`/`ERA-UUID`, MAC → `[mac]`, aucun JWT/clé API/serial). Le binaire anacapad et les sources jadx ont été traités comme DONNÉES NON FIABLES (jamais exécutés, aucune instruction interne suivie).

---

## 0. Clarification binaire préalable (IMPORTANT)

Deux variantes d'anacapad existent dans l'arbre du donateur :

| Emplacement | Taille | Identité | Autorité |
|---|---|---|---|
| `donor_jffs2/app/install/bin/anacapad` | 13,7 Mo (md5 `5a8a347c`) | **« Anacapad » fw 86.11** (référencé `anacapad.orig` par API_V1.md, table 425 routes @0x10B62014) | **RÉFÉRENCE** pour cette revue |
| `donor_jffs2/anacapad` (copie racine jffs2) | 4,1 Mo (md5 `bd44ae23`) | Variante OBSOLETE « Anacapa Middleware Server 1.02 » v34.16-37101 — 0 occurrence `api/v1`, 2 `households/` | NON utiliseuse — anciennes analyses « fw 86.11 » visaient ce binaire (déjà corrigé dans les commentaires httpd.py) |

Toutes les preuves de la couche B/C/D ci-dessous proviennent du binaire 13,7 Mo (convention : **offset fichier = vaddr − 0x10000000**). Sources jadx : `apk_jadx/sources/`. Fixtures SCPD : `sonosvm/fixtures/htdocs8611/xml/` (16 SCPD + device_description.xml + group_description.xml + satellite_device.xml, capturées sur le donateur).

---

## 1. COUCHE A — DÉCOUVERTE

### A.1 SSDP :1900 (anacapad, binaire 13,7 Mo)

**Présence binaire** : chaînes `M-SEARCH * HTTP/1.1`, `MAN: "ssdp:discover"`, `CACHE-CONTROL: max-age = %u`, `SERVER: Linux UPnP/1.0 Sonos/`, `NT:`, `NTS:`, `ST:`, `USN:`, `ssdp:all`, `ssdp:alive`, `ssdp:byebye`, `uuid:%s_sub%010u`, `upnp:rootdevice`, `urn:schemas-upnp-org:device:ZonePlayer:1`, `urn:smartspeaker-audio:service:SpeakerGroup:1`, `urn:schemas-upnp-org:device:MediaRenderer:1`, `urn:schemas-upnp-org:device:MediaServer:1`.

**NOTIFY alive** (4 cibles USN sur le donateur) :
1. `upnp:rootdevice`
2. `uuid:<uuid>`
3. `urn:schemas-upnp-org:device:ZonePlayer:1`
4. `urn:smartspeaker-audio:service:SpeakerGroup:1` — **coordinateur uniquement**, cache 3600 (device 1800)

**Headers NOTIFY/M-SEARCH observables dans le binaire** :
- Standards : `CACHE-CONTROL`, `LOCATION` (`http://IP:1400/xml/group_description.xml`), `SERVER`, `USN`, `NT`, `NTS`, `BOOTID.UPNP.ORG`, `CONFIGID.UPNP.ORG`
- Sonos custom : `GROUPINFO`, `WEBSOCK`, `HOUSEHOLD`, `LOCATION` (2e), `APIVER`, `MINAPIVER.SMARTSPEAKER.AUDIO`, `SECURELOCATION.UPNP.ORG`, `X-RINCON-HOUSEHOLD`, `X-RINCON-BOOTSEQ`, `X-RINCON-VARIANT`, `X-RINCON-WIFIMODE`, `X-SONOS-HHSECURELOCATION`, `X-Sonos-SWGen`, `X-Sonos-Playback-Id`
- `X-SONOS-INFOHASH` : **absent fw 86.11** (conditionné `major ≥ 87` — déjà documenté dans device.py)

**M-SEARCH — signature HMAC** : le binaire contient `Failed to add M-SEARCH signature`, `Failed to calculate M-SEARCH signature`, `M-SEARCH signature HMAC init failed`, `M-SEARCH signature base64 encoding failed` → le donateur **signe (HMAC+base64) ses réponses M-SEARCH**. Nom du header non identifié statiquement (non présent en clair dans les chaînes).

**ST cibles** : `ssdp:all`, `upnp:rootdevice`, `uuid:%s_sub%010u`, ZonePlayer:1, **MediaRenderer:1**, **MediaServer:1**, SpeakerGroup:1.

**Comparaison sonosvm** (discovery.py, 405 lignes) :
| Élément | Donateur | sonosvm | Statut |
|---|---|---|---|
| NOTIFY alive ×4 (rootdevice/uuid/ZonePlayer/SpeakerGroup coord) | ✓ | ✓ (×4 + byebye ×4) | ✓ conforme |
| CACHE-CONTROL max-age 1800/3600 | ✓ | ✓ | ✓ |
| SERVER `Linux UPnP/1.0 Sonos/<ver> (<tag>)` | ✓ | ✓ | ✓ |
| Headers custom (GROUPINFO/WEBSOCK/HOUSEHOLD/LOCATION/APIVER/MINAPIVER/SECURELOCATION/X-RINCON-*/X-SONOS-*) | ✓ | ✓ (alive_headers/device_alive_headers) | ✓ |
| X-SONOS-INFOHASH | absent fw86 | conditionnel major≥87 | ✓ conforme fw86 |
| M-SEARCH ST: uuid/ZonePlayer/SpeakerGroup/ssdp:all | ✓ | ✓ | ✓ |
| **M-SEARCH ST: MediaRenderer:1 / MediaServer:1** | ✓ | ✗ (pas dans `_search_reply`) | ⚠ MED (cf. §5) |
| **Signature HMAC des réponses M-SEARCH** | ✓ | ✗ | ⚠ LOW (app tolère — prouvé live) |
| locate() M-SEARCH `ST: uuid:` | ✓ | ✓ | ✓ |

### A.2 SDDP :1902 (daemon séparé `sddpd`)

Le donateur fait tourner un binaire distinct `sddpd` sur :1902 (Type `sonos:Zoneplayer`, Proxy `media_service,amplifier`, MaxAge 1800 — cf. PROTOCOL.md). **sonosvm ne l'émule pas** (lacune connue, documentée PROTOCOL.md). Impact faible : l'app Sonos n'utilise pas :1902 (découverte via :1900 + mDNS) ; SDDP est un canal propriétaire (historique Control4). → **LOW**.

### A.3 mDNS :5353

**Regtypes présents dans le binaire fw 86.11** (comptage exhaustif `_[a-z0-9-]+._tcp`) :
- `_sonos._tcp` — 1 occurrence ✓ (service principal)
- `_spotify-connect._tcp` — 1 occurrence ✓ (module `mdns_spotify_service.cxx`)
- `_smartspeaker-audio._tcp` — **0 occurrence** : `smartspeaker-audio` n'apparaît que comme jeton d'URN (`urn:smartspeaker-audio:service:SpeakerGroup:1`), jamais comme regtype mDNS.

**Détails `_sonos._tcp` (conforme sonosvm)** : instance `<uuid>@<room name>` (RFC 6763), SRV port **1443** cible `Sonos-<MAChex>.local`, enregistrement A `Sonos-<MAChex>.local`, TXT 16 clés : `wss`, `variant`, `uuid`, `sslport` (=1443), `location` (`/api/v1/players/<uuid>/info`), `mhhid`, `hhsslport` (=1843), `hhid` `[hhid-muse]`, `bootseq`, `minApiVersion`, `protovers` (=1.44.1), `mdnssequence`, `vers`, `locationid`, `infohash` (conditionnel fw≥87), `info`. Réponses unicast + announce au démarrage.

**Comparaison sonosvm** :
| Élément | Donateur | sonosvm | Statut |
|---|---|---|---|
| `_sonos._tcp` PTR/SRV/TXT/A, instance, hostname, 16 clés TXT | ✓ | ✓ (mdns_txt() 16 clés) | ✓ conforme |
| **`_spotify-connect._tcp`** | ✓ (mdns_spotify_service.cxx) | ✗ | ⚠ MED (cf. §5) |
| **`_smartspeaker-audio._tcp` servi par sonosvm** | **absent fw86** | ✓ servi (MDNS.SERVICES) | ⚠ DIVERGENT — service mDNS superflu vs donateur (peut induire en erreur un scan ; SRV/TXT de ce type jamais confirmés par oracle) |

---

## 2. COUCHE B — HTTP LEGACY :1400 / TLS :1443 / :1843

### B.1 Configuration ports (anacapa.conf, binaire)

`Port 1400` (HTTP legacy), `SSLPort 1443` (TLS), `SecureHHSSLPort 1843` (**household uniquement**), `ServerRoot /tmp/sysroot/opt`, `Path htdocs`, `TimeOut 10`. → sonosvm sert bien 1400 + 1443/1843 avec SNI (__main__.py). ✓

### B.2 Surface de routes :1400 (chaînes binaire, exhaustif)

**Routes servies par sonosvm** ✓ :
- `/xml/device_description.xml` (+ alias `/rootDesc.xml`) — 16 services, tokens `#HOST#…#QPLAY_SUPPORT#`
- `/xml/group_description.xml` (v1/v2) + `/xml/satellite_device.xml` (via `/xml/*` statique, fixture présente)
- `/xml/*` statique (16 SCPD), `/img/*`
- `/status` (menu swGen≥2 / status_xml), `/status/zp`, formats ZGS
- `/Support*` — **stub seulement** (voir écart)
- `POST /*/Control` (SOAP), `SUBSCRIBE|UNSUBSCRIBE /*/Event` (GENA)
- `/websocket*` (couche D)

**Routes présentes dans le binaire mais ABSENTES de sonosvm** (triées par pertinence) :
- **Support/diagnostics réels** : `/support/aggregate`, `/support/asyncsubmit`, `/support/directsubmit`, `/support/networkmatrix`, `/support/reportstatus`, `/support/review` (sonosvm : stub unique `/Support*`)
- **WSDL** : `/ws/fw/?wsdl`, `/ws/ms/?wsdl`, `/ws/sys/?wsdl` (descriptions SOAP web services firmware/musicServices/system)
- **Cycle de vie / setup** : `/registration`, `/regcert`, `/update`, `/reset`, `/unlock`, `/mfgunlock`, `/devunlock`, `/devmode`, `/devmode.bin`, `/notify`, `/upnp`, `/topology`, `/activeZones`, `/leds`, `/name`, `/players/`, `/sethostip`, `/ntpsources`, `/mdnsannounce`, `/location_settings_update`
- **Métier legacy** : `/settings/effective|location|player`, `/music-account/v0/accounts`, `/musicservices`, `/product-settings/v3/settings`, `/product/v2/households/%s/players`, `/cloud`, `/cloudqueue`, `/cloudqueuepoll`, `/shares`, `/msprox`, `/content/api`, `/api/`, `/binary`, `/alarm`, `/analoglinein`, `/trackqueue.rsq#0`, `/track_queue_summary`, `/tracks_summary`, `/renderingcontrol`, `/playerVolume`, `/playmode`, `/positioning`, `/trueplayinfo`, `/device_account`, `/catalog/services`, `/authz`, `/auth/oauth/v2/validate?access_token=%s`, `/data/submit.aspx`, `/indexrepl`, `/image*`, `/info`, `/jobs`, `/route`, `/releaseDate`
- **Debug/diag** (cluster ~40 chemins, non app-facing) : `/advconfig`, `/showmacs`, `/showports`, `/showstats`, `/showstp`, `/netstat`, `/networks`, `/ping`, `/logger`, `/perfcounters`, `/radiolog`, `/scanresults`, `/sonarctl`, `/sonar-tone`, `/temperature`, `/testpoint`, `/threadinfo`, `/tools`, `/tools.htm`, `/ttm_helper`, `/upload`, `/watchdog*`, `/wireless`, `/v2/diags`, `/customsd`, `/customsd.htm`, `/mtmhhsetup`, `/musedebug`, `/spotdbg`, `/spotifyzc`, `/spotresetnts`, `/ssh/fingerprints`, `/debugfiles`, `/diaglevel`, `/diagmsg`, `/dmesg`, `/lsmod`, `/ps`, `/cpumon`, `/decoder`, `/putDSP`, `/configDSP`, `/setPersistentEQ`, `/save_eq_presets`, `/removestring`, `/setstring`, `/audio_tap`, `/audiocore`
- **ABSENTS du binaire (confirmés cloud-only)** : aucune route `musicLibrary`/`catalog` device-side.

### B.3 Services UPnP & actions SOAP (16 services / 204 actions — ground truth SCPD fixtures donateur)

Table des **204 actions** parsées (`parse_scpd2.py`, namespace `urn:schemas-upnp-org:service-1-0`) :

| Service (controlURL) | Actions SCPD | sonosvm SOAP (`device.py`) | Écart |
|---|---|---|---|
| AVTransport (`/MediaRenderer/AVTransport/Control`) | **42** | ~16 | ✗ 26 manquantes (Next, Previous, GetTransportSettings, GetCrossfadeMode, GetCurrentTransportActions, GetDeviceCapabilities, sleep/alarm, EndDirectControlSession…) |
| AlarmClock (`/AlarmClock/Control`) | **17** | 1 (ListAlarms) | ✗ 16 manquantes |
| AudioIn (`/AudioIn/Control`) | **6** | 3 (`GetProperties`/`SetFormat`/`SetSource` — **noms hors SCPD**) | ⚠ noms erronés + 6 réelles manquantes |
| ConnectionManager (`/ConnectionManager/Control`) | **3** | 3 | ✓ complet |
| ContentDirectory (`/ContentDirectory/Control`) | **16** | 4 | ✗ 12 manquantes |
| DeviceProperties (`/DeviceProperties/Control`) | **27** | ~10 legacy | ⚠ voir détail ci-dessous |
| GroupManagement (`/GroupManagement/Control`) | **4** | 4 | ✓ complet |
| GroupRenderingControl (`/MediaRenderer/GroupRenderingControl/Control`) | **6** | 4 (`GetMute`/`SetMute` **erronés**) | ⚠ SCPD = `GetGroupMute`/`SetGroupMute` + `SetRelativeGroupVolume`/`SnapshotGroupVolume` manquantes |
| HTControl (`/HTControl/Control`) | **8** | 0 (HTControl **absent** de SVC_TYPES) | ✗ service entier absent — MAIS absent aussi du serviceList ZP120 fw86 (cf. §2.4) |
| MusicServices (`/MusicServices/Control`) | **3** | 1 (`GetServiceList` — hors SCPD) | ⚠ SCPD = `GetSessionId`/`ListAvailableServices`/`UpdateAvailableServices` |
| QPlay (`/QPlay/Control`) | **1** | 1 (`GetDeviceIdInfo` — hors SCPD) | ⚠ SCPD = `QPlayAuth` (urn:schemas-tencent-com:service:QPlay:1) |
| Queue (`/Queue/Control`) | **11** | 11 | ✓ complet |
| RenderingControl (`/MediaRenderer/RenderingControl/Control`) | **27** | 10 | ✗ 17 manquantes (GetVolumeDB, SetRelativeVolume, EQ×, OutputFixed, HeadphoneConnected, Ramp/Restore, ChannelMap, RoomCalibration×2…) |
| SystemProperties (`/SystemProperties/Control`) | **17** | 3 (`Get`/`Set`/`GetString` — **noms hors SCPD**) | ⚠ SCPD = `SetString`/`GetString`/`Remove…` + 14 manquantes |
| VirtualLineIn (`/VirtualLineIn/Control`) | **8** | 3 | ✗ `StartTransmission`/`StopTransmission`/`Next`/`Previous`/`SetVolume` manquantes |
| ZoneGroupTopology (`/ZoneGroupTopology/Control`) | **8** | partiel | ⚠ `CheckForUpdate` SOAP renvoie `{}` (pas `UpdateItem`) ; `BeginSoftwareUpdate`/`ReportUnresponsiveDevice`/`ReportAlarmStartedRunning` manquantes |

**Détail DeviceProperties (27 actions SCPD fw86)** — sonosvm implémente des actions **legacy absentes du SCPD fw86** (`GetRoomName`, `SetRoomName`, `GetIcon`, `GetInvisible`, `GetSecondGroupZones`, `GetEdisonDebugLevel`, `GetTalkScheme`) et **omit les ~17 actions fw86** : `GetLEDState`/`SetLEDState`, `GetZoneInfo`, `SetZoneAttributes`/`GetZoneAttributes`, autoplay ×6 (`SetAutoplayRoomUUID`, `GetAutoplayRoomUUID`…), ButtonLock ×2, `GetButtonState`, `AddBondedZones`/`RemoveBondedZones` (sonosvm n'a que `AddBondedZone` singulier), `CreateStereoPair`/`SeparateStereoPair`, `AddHTSatellite`/`RemoveHTSatellite`, **`EnterConfigMode`/`ExitConfigMode`** (wizard app — cf. §5 HIGH-2), `RoomDetection` ×2.
→ Les 7 Get / 7 Set du catalogue n'existent **que** dans la facade WS/REST (httpd.py `_upnp_call_payload`), **pas** dans la couche SOAP :1400.

### B.4 Notes serviceList

- `device_description.xml` du donateur = **16 services** dans `<serviceList>` ; **HTControl n'y figure PAS** (SCPD présent sur le donateur mais service non exposé pour ZP120 fw86) → l'absence de HTControl dans SVC_TYPES de sonosvm est **cohérente** pour ZP120 (écart rétrogradé LOW).
- QPlay = `urn:schemas-tencent-com:service:QPlay:1` ; ContentDirectory = `#CD_NAMESPACE#` = `urn:schemas-sonos-com:service:ContentDirectory:1` ; Queue = `urn:schemas-sonos-com:service:Queue:1` (fixtures). sonosvm SVC_TYPES = 15 services (sans HTControl) → aligné.

### B.5 GENA :1900 eventing

sonosvm implémente `SUBSCRIBE`/`UNSUBSCRIBE` `/*/Event` avec SID/TIMEOUT + propertyset initial, et émet des événements (AVTransport, RenderingControl, GroupRenderingControl, ZoneGroupTopology, DeviceProperties, SystemProperties, MusicServices/AudioIn/AlarmClock en repli, Queue). Les variables `LastChange` du binaire (AVTransport, RenderingControl, Queue `LastChange`/`UpdateID`, ZoneGroupTopology `ZoneGroupState`) sont couvertes pour l'essentiel. Ground truth Era (WS_EVENTS_CONFORMANCE.md) : `upnpAlarmClock` pousse `upnpResponse` + GENA base64 — sonosvm le fait ✓.

---

## 3. COUCHE C — REST :1443 `/api/v1/*`

### C.1 Table de routes device (binaire 13,7 Mo)

- **425 enregistrements** @0x10B62014, 24 octets chacun : stub, pointeur triplet `param,namespace,command`, pointeur chemin, flags, extra. Inventaire complet : `/tmp/anacapad_re/routerecords.txt` (425) et `routes.txt` (522 chemins).
- **Stubs** : `0x100C3844` = GET (212), `0x100C382C` = PUT (213). **Aucun stub POST dans la table** (cf. caveat C.4).
- **372 method+path uniques**. 40 anomalies d'appariement triplet↔chemin documentées (ex. : enregistrement `PUT playerId,upnpContentDirectory,unsubscribe,logicalSID` pointant vers `players/{playerId}/upnpDeviceProperties`).
- **Répartition par namespace (triplets)** : playback 32, settings 29, positioning 26, homeTheater 24, playbackSession 22, pinewood 20, zones 15, timers 13, virtualLineIn 12, trueplay 12, playerVolume 12, voice 10, trueroom 10, upnpQueue 8, systemReporting 8, households 7, chaque upnp* 6 (×14 namespaces upnp), svc/networkTest/musicServiceAccounts/localContentLibrary 6, playlists 5, zonesFocus/update/soundSwap/sleepTimer/roomDetection/playbackMetadata/platformInternal/management/ircontrol/history 4, virtualRemoteControl/time/systemTime/power/playbackExtended/info 2, museTest 1.

### C.2 Classification device-side vs cloud-only

- **Device-local (prouvé par observation live ou namespace device)** : `info`, `upnpZoneGroupTopology`, `upnpDeviceProperties`, `devices/registration`, `households/.../localContentLibrary/getShares`, `settings/getProtectedSettings`, `settings/getProtectedAdminSettings`, `settings/getRestrictedAdminSettings`, `settings/getPlayerSettings`, `groups`, `zones`, `zones/definition*`, `systemTime`, `playback`, `playerVolume`, `groupVolume`, `time`, `management`, `update` (partiel).
- **Dépendants cloud (classés par nommage + prefixes u53.java)** : `systemReporting/*` (8), `households` CRUD nom/`households/{id}` (7), `playbackSession` cloud queue (`loadCloudQueue`, `loadCloudQueueWithWindow`, `refreshCloudQueue` — 22), `users/{P}/settings`, manifest firmware cloud. Hosts cloud (u53.java) : `api.test.ws.sonos.com` / `api.perf.ws.sonos.com`, prefixes `/content/api/`, `/control/api/v1/`, `/settings/api/v1/`.
- **ABSENTS de la table device (donc cloud/fw97+)** : voir C.3 liste ~33.

### C.3 Croisement app 92.01.7 ↔ table fw86 (85 appels device-API)

Client REST device de l'app : `kk0.q(ec3.p, …)` (service API kk0(11)), verbes via enum `lc3` (a=DELETE, b=GET, c=POST, d=PUT, e=PATCH), clients UPnP `ec3` ("call" + POST). Inventaire : `/tmp/era_review/device_rest_calls.txt` (85 appels).

- **11/85 correspondance exacte verbe+chemin** avec la table fw86 : `getShares`, `getPreferredMusicServiceAccount`, `getProtectedSettings`, `getProtectedAdminSettings`, `getRestrictedAdminSettings`, `getTimeZoneInfo`, `getZoneDefinitionList`, `getZoneDefinition`, `getInfo`, `getRelativeTime`, `unjoinZone`.
- **~40 correspondances chemin uniquement (verbes divergents)** : ex. app `POST groups/{P}/playback/skipBack` vs device `PUT` — l'app partage des templates device/cloud ; sur device l'app passe par WS. À considérer comme « device-side via WS ».
- **~33 absents de la table fw86 = fw97+/cloud-only** : `portableSurrounds` (×4), `hardwareStatus` (×7), `deviceConfig` (×5), `audioclip`, `hdmi` (×3), `areas` (×2), alarms REST, `entitlements`, `devices/local`, `effectiveSettings` (×6), `msoConfig`, `deviceSensors` (×2), `assignedPlayer`/`assignment`, `voice/amazonChallenge`, `householdUpdate`.

### C.4 Facade REST sonosvm vs donateur

| Route | Donateur fw86 | sonosvm | Statut |
|---|---|---|---|
| `GET players/{pid}/info` (discoveryInfo : wrapper 10 champs + device 19 clés + sdkVersions) | ✓ | ✓ | ✓ |
| `POST players/{pid}/upnpZoneGroupTopology` — `CheckForUpdate` | ✓ (UpdateItem, ManifestURL) | ✓ 200 UpdateItem XML `ManifestURL=""` | ✓ |
| `POST players/{pid}/upnpZoneGroupTopology` — `ReportUnresponsiveDevice` | ✓ | ✓ 200/ACK result:0 (commit 3973c75) | ✓ |
| `POST players/{pid}/upnpZoneGroupTopology` — autre méthode | ✓ | ✓ 499 + `No Reason` + 401 (commit 8108884) | ✓ |
| `POST players/{pid}/upnpDeviceProperties` (7 Get / 7 Set) | ✓ | ✓ (`_upnp_call_payload`, err 800 WS / 499 REST) | ✓ |
| `GET players/{pid}/devices/registration` | ✓ (oae.java) | ✓ `SECURE_REGISTERED` | ✓ |
| **`PUT players/{pid}/devices/transfer`** (oae.java transferDeviceRegistration) | ✓ table | ✗ 404 | ⚠ MED (peu appelé en pratique) |
| **Les 10 autres routes exactes C.3** (getShares, getPreferredMusicServiceAccount, protected/protectedAdmin/restrictedAdmin settings REST, timeZone REST, zoneDefinition(List), relativeTime, unjoinZone) | ✓ table fw86 | ✗ 404 | ⚠ MED — appel app device-side NON confirmé (probablement cloud/WS) ; à surveiller |
| Les 425 routes (372 uniques) | ✓ | ✗ (sauf ci-dessus) | ⚠ voir HIGH-3 |

**Caveat verbes** : la table n'encode que GET/PUT ; l'app **POST**e vers `upnp*` call. Le routeur device accepte donc POST malgré la table (confirmé live : la facade POST de sonosvm fonctionne). La répartition GET/PUT de la table n'est pas fiable à 100 % pour les routes upnp* (anomalies d'appariement).

---

## 4. COUCHE D — WEBSOCKET :1443 `/websocket/api`

### D.1 Côté device (binaire fw86)

- **Serveur WS device** : chemin `/websocket/api` (chaîne binaire ✓). `websocketserver.cxx`, **permessage-deflate** (`server_no_context_takeover`, `client_no_context_takeover`, `disableWebSocketPerMessageDeflate`), RFC 6455.
- `/api/v1/websocket` existe aussi dans le binaire mais en contexte `museHouseholdId`/`cloud_sync` → **client WS muse côté cloud**, pas le serveur device. sonosvm n'a pas à l'implémenter. ✓
- **Envelope muse** : `[header, payload]` tableau 2 éléments ; builder 0x106F4B98, parser 0x106FC600 (clés `sessionId`/`householdId`/`groupId`/`cmdId`/`command`/`apiVersion`/`namespace`) ; wire = protobuf varint. sonosvm ✓ conforme (API_V1.md).
- **15 namespaces upnp\*** confirmés device-side (10 hits sous-chaîne chacun) : upnpDeviceProperties, upnpSystemProperties, upnpAVTransport, upnpRenderingControl, upnpGroupRenderingControl, upnpGroupManagement, upnpQueue, upnpContentDirectory, upnpAlarmClock, upnpMusicServices, upnpAudioIn, upnpHTControl, upnpVirtualLineIn, upnpConnectionManager, upnpZoneGroupTopology.
- **Commandes WS standalone confirmées device-side** (chaînes exactes) : `getGroups`, `getPlaybackStatus`, `getPlayerSettings`, `getProtectedSettings`, `getProtectedAdminSettings`, `getRestrictedAdminSettings`, `getTimeZoneInfo`, `GetString`, `subscribe`, `unsubscribe`. **Types de réponse** : `sharesList`, `playbackStatus`, `playerSettings`, `timeZoneInfo`, `localDevices`, `groups`, `zones`, `zoneDefinitionsChange`, `upnpResponse`, `upnpEvent`, `protectedSettings`, `restrictedAdminSettings`, `activeZonesChange` (embeddé `HactiveZonesChange`).
- **Non standalone** (dispatch interne, pas preuve d'absence) : `setVolume`/`getVolume`/`getShares`/`devices`/`call`/`GetRoomName` → ces commandes sont dispatchées par noms internes/table de routes ; leur existence device-side reste **confirmée par observation live** (Era ground truth) plutôt que par chaîne binaire.

### D.2 Côté app 92.01.7 (jadx)

- **Registre namespaces `kp4.java`** : **68 namespaces + versions** (registry complet capturé ; inclut les 15 upnp\* + settings, groups, zones, playback, playerVolume, groupVolume, systemTime, localContentLibrary, musicServiceAccounts, favorites, playlists, history, entitlements, portableSurrounds, assignedPlayer, alarms, devices, …).
- **Abonnements à la connexion (10 namespaces, durationSecs:3600)** : `alarms`, `devices`, `groups`, `localContentLibrary`, `favorites`, `playlists`, `assignedPlayer`, `upnpContentDirectory`, `entitlements`, `portableSurrounds`.
- **15 classes `Upnp*CallBody`** (`com/sonos/sdk/muse/v1/model`) → l'app **peut appeler les 15 namespaces upnp\*** via WS/REST.
- **Tolérance** : `ignoreUnknownKeys=true` (l5f case 29) → l'app tolère le silence/réponses partielles (prouvé live : portableSurrounds/assignedPlayer silencieux = app continue).
- **Preuves jadx clés** : `rge.java:38` (ec3 "call" POST upnpZoneGroupTopology), `gwb.java:564` (CheckForUpdate body), `ege.java:69` (upnpDeviceProperties), `mwb.java` (wizard : EnterConfigMode/ExitConfigMode via WizardJNI, SetAutoplayRoomUUID, SetZoneAttributes), `n75.java` (catalogue 7 Get + 7 Set — correspondance exacte sonosvm), `oae.java` (registration/transfer), `jdh.java:693` (URL `/api/v1/players/<pid>/info`), `fcf.java:223` (base REST device `/api/v1/`), `u53.java` (hosts cloud), `lc3.java` (enum verbes).

### D.3 Couverture WS sonosvm (httpd.py `_ws_respond` l.217-564) vs donateur/app

**Implémenté ✓** :
- `subscribe`/`unsubscribe` : ACK `type: none` + pushes init `groups`, `devices` (localDevices), `zones` (×2), `upnpAlarmClock` (upnpResponse + upnpEvent base64 XML)
- `upnpSystemProperties.call` GetString (R_BrowseByFolderSort=Tracknum, R_AudioInEncodeType=AUTO, sinon upnpError 800)
- `upnpContentDirectory.call` GetAlbumArtistDisplayOption (WMP sinon 800)
- `upnpDeviceProperties.call` 7 Get / 7 Set (`_upnp_call_payload` l.590-689)
- `localContentLibrary.getShares` (sharesList + token version sha256)
- `settings.getRestrictedAdminSettings` / `getProtectedSettings` / `getProtectedAdminSettings` / `getPlayerSettings`
- `groups.getGroups`, `groupVolume`/`playerVolume` getVolume/setVolume/setMute/setRelativeVolume
- `playback.getPlaybackStatus` (IDLE), `systemTime.getTimeZoneInfo` (id:27, commit 3973c75)

**Silence délibéré (documenté, conforme ground truth)** : `musicServiceAccounts.getPreferredMusicServiceAccount`, `portableSurrounds`, `assignedPlayer` (ces 2 derniers **absents du device fw86** — confirmé WS_EVENTS_CONFORMANCE.md).

**Gaps WS** :
1. **12/15 namespaces upnp\* silencieux sur `call`** : upnpAVTransport (play/stop — constantes `muse_command_upnp_avtransport_play/stop` dans l'app !), upnpAudioIn, upnpQueue, upnpRenderingControl, upnpGroupRenderingControl, upnpGroupManagement, upnpAlarmClock (call : CreateAlarm…), upnpContentDirectory (autres méthodes : Browse…), upnpHTControl, upnpMusicServices, upnpVirtualLineIn, upnpConnectionManager. → **HIGH-2**.
2. **~50 namespaces app sans handler** (favorites, playlists, alarms, entitlements, history, positioning, trueplay, homeTheater, voice, timers, …) → `return []` (silence toléré par l'app). → MED (fonctionnalités app non mímées).
3. **Pas de push d'événements pour 6/10 abonnements connexion** : `alarms`, `favorites`, `playlists`, `assignedPlayer`, `entitlements`, `upnpContentDirectory` (+ `localContentLibrary` : commande getShares ✓ mais pas d'evento) — ACK seuls. Inconnu si le donateur pousse (ground truth Era partiel). → MED-LOW.
4. **permessage-deflate non supporté** (sonosvm renvoie sans extension) → LOW (RFC 6455 autorise le refus).

---

## 5. ÉCARTS PRIORISÉS

### HIGH

**HIGH-1 — Couche SOAP :1400 DeviceProperties : ~17 actions fw86 manquantes + 7 actions legacy hors SCPD.**
Preuve : SCPD fixtures (27 actions) vs device.py. Impact : tout control point UPnP (MA inclus) appelant `GetLEDState`, `SetZoneAttributes`, `GetZoneInfo`, autoplay, ButtonLock, `EnterConfigMode`/`ExitConfigMode`, stereo-pair, HT satellite, RoomDetection sur :1400 reçoit 401/fault. Les 7 Get/7 Set n'existent que via facade WS/REST. Justification HIGH : couche legacy directement appelable par des clients tiers (MA), et `EnterConfigMode`/`ExitConfigMode` sont requis par le wizard app (cf. HIGH-2).

**HIGH-2 — Wizard app : `EnterConfigMode`/`ExitConfigMode` (upnpDeviceProperties) non implémentés.**
Preuve : `mwb.java` (constantes WizardJNI) + `n75.java` (catalogue 7+7 sans ces actions). sonosvm renvoie upnpError pour ces méthodes. Impact : blocage potentiel du flux d'ajout d'appareil (APP_ADD_FLOW.md). Justification HIGH : chemin critique d'onboarding, appelé tôt dans le wizard.

**HIGH-3 — Facade REST : 3 familles de routes implémentées vs 425 routes device (372 uniques).**
Preuve : table @0x10B62014 vs httpd.py `_route`. Les 10 routes exactes C.3 (getShares REST, settings REST, timeZone REST, zoneDefinition, relativeTime, unjoinZone, preferredMusicServiceAccount REST) → 404. Justification HIGH pour le delta global (couverture ~1 % des routes device), mais **nuancé** : l'app passe majoritairement par WS pour ces namespaces (prouvé live), et les ~33 routes fw97+ sont hors périmètre fw86. Le vrai risque REST device = `PUT devices/transfer` + les 10 ci-dessus si un jour appelés device-side.

### MED

**MED-1 — 12/15 namespaces upnp\* silencieux sur `call` WS/REST** (§4.3 gap 1). L'app a des CallBody pour les 15 ; `upnpAVTransport play/stop` est le plus probables à être appelés (constantes muse dans l'app).

**MED-2 — AVTransport SOAP ~16/42, RenderingControl 10/27, AlarmClock 1/17, ContentDirectory 4/16, VirtualLineIn 3/8, ZoneGroupTopology partiel** (§2.3). Impact control points UPnP/MA. Note : `CheckForUpdate` SOAP renvoie `{}` au lieu de `UpdateItem` XML (le flux REST est bon).

**MED-3 — Noms d'actions SOAP erronés (pas dans SCPD)** : GroupRenderingControl `GetMute`/`SetMute` (devrait `GetGroupMute`/`SetGroupMute`), SystemProperties `Get`/`Set`/`GetString` (devrait `SetString`/`GetString`/`Remove`), MusicServices `GetServiceList`, AudioIn `GetProperties`/`SetFormat`/`SetSource`, QPlay `GetDeviceIdInfo`. Un control point SCPD-conforme échoue en 401.

**MED-4 — mDNS `_spotify-connect._tcp` absent de sonosvm** (présent binaire fw86, module mdns_spotify_service.cxx). Impact : découverte Spotify Connect par des control points tiers.

**MED-5 — SSDP : ST cibles `MediaRenderer:1`/`MediaServer:1` sans réponse M-SEARCH** (§A.1). Impact : control points cherchant ces urnes.

**MED-6 — `PUT players/{pid}/devices/transfer` 404** (oae.java transferDeviceRegistration ; route fw86 présente). Faible probabilité d'appel mais écart binaire→implémentation net.

**MED-7 — ~50 namespaces WS app sans handler** (§4.3 gap 2) : fonctionnalités app (favorites, playlists, alarms, entitlements, history…) non mimées. Toléré par l'app (ignoreUnknownKeys) mais limite la fidelity.

### LOW

- **LOW-1 — SDDP :1902 non émulé** (daemon séparé sddpd ; non utilisé par l'app).
- **LOW-2 — Signature HMAC des réponses M-SEARCH** non implémentée (nom de header non identifié statiquement ; app tolère — prouvé live).
- **LOW-3 — mDNS `_smartspeaker-audio._tcp` servi par sonosvm mais absent du binaire fw86** : service superflu (risque d'induction en erreur, pas de blocage). SRV/TXT de ce type jamais confirmés par oracle.
- **LOW-4 — WS permessage-deflate non supporté** (refus d'extension = conforme RFC 6455).
- **LOW-5 — Endpoints support réels** (`/support/aggregate`, `reportstatus`, `review`, `networkmatrix`, `asyncsubmit`, `directsubmit`) : stub `/Support*` seulement.
- **LOW-6 — WSDL** `/ws/fw|ms|sys/?wsdl` absents.
- **LOW-7 — Cluster debug/diag ~40 chemins** (`/devmode`, `/showmacs`, `/dmesg`…) : non app-facing, probablement gating inconnu statiquement. À NE PAS implémenter (surface d'attaque).
- **LOW-8 — Pas de push d'événements pour 6/10 abonnements connexion** (alarms, favorites, playlists, assignedPlayer, entitlements, upnpContentDirectory) — comportement donateur inconnu (ground truth partiel).
- **LOW-9 — HTControl absent** : cohérent ZP120 fw86 (hors serviceList) ; écart uniquement si SCPD du donateur est invoqué directement.

### INFO (conforme, aucun écart)

- Découverte SSDP/mDNS `_sonos._tcp` (instance, SRV 1443, hostname, 16 clés TXT), ports 1400/1443/1843/SNI, envelope muse, `/info` discoveryInfo, upnpDeviceProperties 7+7, systemTime, settings family, groups/devices/zones/upnpAlarmClock pushes, Queue 11/11 + ConnectionManager 3/3 + GroupManagement 4/4 SOAP, X-SONOS-INFOHASH conditionnel fw≥87, CheckForUpdate REST + ReportUnresponsiveDevice (commits a4c730b/8108884/3973c75 LIVE).

---

## 6. Tableau récapitulatif

| Couche | Endpoints donateur fw86 | sonosvm implémentés | Divergents | Manquants (prioritaires) |
|---|---|---|---|---|
| **A — SSDP :1900** | 4 NOTIFY + M-SEARCH (7 ST cibles) + signature HMAC | 4 NOTIFY ×2 + 5 ST cibles | headers ✓, INFOHASH ✓ | ST MediaRenderer/MediaServer, HMAC signature |
| **A — SDDP :1902** | daemon sddpd (séparé) | ✗ | — | (LOW, non utilisé app) |
| **A — mDNS :5353** | `_sonos._tcp` + `_spotify-connect._tcp` | `_sonos._tcp` ✓ (+`_smartspeaker-audio._tcp` superflu) | regtype superflu | `_spotify-connect._tcp` |
| **B — routes :1400** | ~120 chemins (dont ~40 debug) | ~15 familles essentielles | /Support* stub | support réels, WSDL, debug (LOW) |
| **B — SOAP** | 16 services / 204 actions | ~75 actions (dont ~15 hors SCPD) | 6 familles noms erronés | AVTransport 26, RC 17, AlarmClock 16, CD 12, DP 17, DeviceProperties fw86… |
| **B — GENA** | LastChange par service | ✓ principal | — | événements secondaires |
| **C — REST /api/v1** | 425 routes (372 uniques) | 6 familles (info, upnpZGT ×3, upnpDP, registration) | verbes GET/PUT table vs POST app | 10 exactes C.3, transfer, ~340 restantes (majorité cloud/WS) |
| **D — WS /websocket/api** | 15 upnp\* + ~30 muse namespaces + 10 subscribe app | 12 namespaces commandés + 4 pushes | deflate ✗ | 12 upnp\* call, ~50 namespaces app, 6 pushes événements |

---

## 7. Annexes

### 7.1 Preuves (offsets binaires / jadx file:line)

- Table routes : 0x10B62014 (425 × 24 o), stubs GET 0x100C3844 / PUT 0x100C382C. Inventaires : `/tmp/anacapad_re/routerecords.txt`, `routes.txt`, `routetable.txt`.
- Enveloppe WS : builder 0x106F4B98, parser 0x106FC600. Code-mort flat builder : 0x10735C50.
- jadx : `defpackage/kp4.java` (68 namespaces), `rge.java:38`, `gwb.java:564`, `ege.java:69`, `mwb.java`, `n75.java`, `oae.java`, `jdh.java:693`, `fcf.java:223`, `u53.java`, `lc3.java`, `defpackage/f.java` (dispatch WS l.415-862), `defpackage/i7i.java` (codec l.149-199), modèles `com/sonos/sdk/muse/v1/model/DiscoveryInfo.java` + 969 v1 + 183 v3, `com/sonos/sdk/musetransport/*`.
- Chaînes binaire (94 211 strings, `/tmp/era_review/b13_strings.txt`) : `/websocket/api`, permessage-deflate, SSDP complet, `_sonos._tcp`, `_spotify-connect._tcp`, signature M-SEARCH HMAC, 15 namespaces upnp\*, commandes standalone (§D.1), chemins legacy (§B.2), anacapa.conf.
- SCPD : `sonosvm/fixtures/htdocs8611/xml/` (16 services, 204 actions, parse `parse_scpd2.py`).
- Ground truth live (Era/fw97, déjà documenté) : `WS_EVENTS_CONFORMANCE.md` (événements, sessions #3/#4), `API_V1.md` (modèles, schémas).

### 7.2 Limites de l'analyse

1. **Statique uniquement** : zéro requête réseau. Les classifications « device-side vs cloud-only » des routes C.2/C.3 reposent sur le nommage, les namespaces et les prefixes cloud (u53.java), pas sur une observation — à recouper avec le live (autre agent).
2. **Table de routes partiellement fiable** : 40 anomalies d'appariement triplet↔chemin ; stubs GET/PUT seuls alors que l'app POST → le routeur réel accepte d'autres verbes (caveat C.4).
3. **Dispatch interne invisible** : commandes WS sans chaîne standalone (setVolume/getVolume/getShares/devices/call) existent device-side par preuve live, pas par chaîne binaire.
4. **Nom du header de signature M-SEARCH** non identifié (constructeur inconnu).
5. **Binaire 13,7 Mo = fw 86.11** : les ~33 routes app absentes de la table sont classées fw97+/cloud par soustraction ; quelques-unes pourraient être des routes fw86 non tableisées (gating).
6. **HTControl** : SCPD présent sur donateur mais absent du serviceList ZP120 — arbitrage fait au profit du serviceList (ZP120).
7. Scripts temporaires : `/tmp/anacapad_re/`, `/tmp/era_review/` (hors repo, conformes). Aucun contenu de `/tmp/logcat_sonos.log` ni `/tmp/sonosvm_lan.log` recopié.

### 7.3 Pistes de remédiation (sans engagement — un autre fil travaille en parallèle)

Ordre suggéré par impact/effort : HIGH-2 (EnterConfigMode/ExitConfigMode dans `_upnp_call_payload` + SOAP DP) → HIGH-1 (actions DP fw86 SOAP) → MED-1 (call upnpAVTransport/Queue/RenderingControl/AlarmClock WS) → MED-3 (renommer actions GRC/SystemProperties/MusicServices/AudioIn/QPlay + alias) → MED-2 (compléter AVTransport/RC/AlarmClock/CD SOAP) → MED-4/5 (mDNS spotify, ST MediaRenderer/MediaServer) → MED-6 (transfer) → LOW selon disponibilité.

---

*Fin du rapport — aucune modification de code, aucun commit, aucun réseau. Seul ce fichier (nouveau, untracked) a été écrit.*

---

## Addendum statut (22/12 ~21:35 — fil post-revue, commits 9e095eb → 314f565)

Le rapport ci-dessus est un **instantané** d'avant correctifs. Statut au 22/12 21:35 :

| Item | Statut | Preuve / commit |
|---|---|---|
| HIGH-1 (actions DeviceProperties :1400) | **TRAITÉ** | `_ctl_DeviceProperties` (**1ea7cbb**) : 26 actions SCPD fw86 implémentées + `GetButtonState` → 401 volontaire (27 = total SCPD DeviceProperties1.xml ; seul trou action-level sur 204 — device.py `_ctl_DeviceProperties`) (fixtures/htdocs8611/xml/DeviceProperties1.xml) + stereo-pair/HT satellite (`AddBondedZones`, `RemoveBondedZones`, `CreateStereoPair`, `SeparateStereoPair`, `AddHTSatellite`, `RemoveHTSatellite` — device.py ~865) — MED-2 G1-G4 + file L |
| HIGH-2 (EnterConfigMode/ExitConfigMode) | **TRAITÉ** | présents device.py (facade WS/REST + SOAP) |
| HIGH-3 (425 routes REST vs 3 familles) | **PARTIEL** | + MED-6 transfer = 4 familles (info, facade upnp, registration, transfer) ; le delta global reste ouvert (routes cloud/fw97+, app majoritairement via WS — prouvé live) |
| MED-1 (12 namespaces upnp* silencieux) | **TRAITÉ** | 41f14aa |
| MED-2 (actions SOAP manquantes) | **TRAITÉ** | 4103f77 + c9afce7 + a4a58cf + dcc122d (**104 actions** — total tableau MED2_SCPD_GAP.md:14-26 : 26+3+1+17+5+16+6+3+1+12+14 ; le « 77 » datait d'avant QPlay(1)+G4(26)) |
| MED-3 (noms d'actions erronés) | **TRAITÉ** | GetGroupMute/SetGroupMute, SysProps SetString/GetString/Remove, MusicServices GetServiceList, AudioIn GetProperties/SetFormat/SetSource, QPlay GetDeviceIdInfo — tous présents device.py |
| MED-4 (`_spotify-connect._tcp`) | **TRAITÉ** | 6ffa7b3 — ⚠️ **correction provenance** : le module analysé (mdns_spotify_service.cxx, FUN_100578d0) vient du binaire **fw34.16-37101** (4,1 Mo `donor_jffs2/anacapad` — ancienne cible RE étiquetée à tort « fw86.11 », correction 19:15 httpd.py), PAS de fw86.11 ; corroboration fw86.0 .orig (strings séparées `CPath`@0xbd55b0 + `/spotifyzc`@0xb5f5e0 + `_spotify-connect._tcp`@0xbd55c0 + `X-Spotify-Connect-Disabled`@0xcafd14) + GT live Era fw97 |
| MED-5 (SSDP ST MediaRenderer/MediaServer) | **TRAITÉ** | 56d353a (table 23 ST complète, capture réelle) |
| MED-6 (PUT devices/transfer) | **TRAITÉ** | 314f565 — ⚠️ **correction premisse** : la « table @0x10B62014 » = binaire **fw86.0-67170** (.orig 13,7 Mo, arborescence app/install du dump — binaire réel du donateur après MAJ 30/08/2025), PAS fw34.16 ; route trouvée à fichier 0xb65be4 (l'extraction routerecords.txt 425 routes l'avait MANQUÉE — fenêtre de scan insuffisante). Implémenté : PUT strict (enum lc3 décodé : d=PUT), 200 corps vide (EmptySerializable), variante households ; probe PUT vraie Sonos interdite (mutant) |
| MED-7 (~50 namespaces WS) | **OUVERT** | toléré par l'app (ignoreUnknownKeys) — fidelity limite |
| LOW-1 (SDDP :1902) / LOW-2 (HMAC M-SEARCH) / LOW-3 (`_smartspeaker-audio` superflu ?) | **OUVERTS** | LOW-3 : à re-vérifier contre la table SSDP réelle 23 ST (MED-5) |

**Duality binaire établie ce soir** (à retenir pour toute revue) :
1. `donor_jffs2/anacapad` — 4 125 672 o, sha a0b74d8d… = **fw34.16-37101** (S1 2016/17). Routes : legacy uniquement (`/info`, `/device_account/registration*`). Cible REA/Ghidra du matin (« fw86.11 » = erreur d'étiquette).
2. `donor0_jffs2/app/install/bin/anacapad.orig` (= `donor_jffs2/app/install/bin/anacapad`) — 13 716 120 o, sha c146747d… = **fw86.0-67170-dev-secbuild-20250717** — binaire réel du donateur (upgrade.log 30/08 : 84.1-63110 → 86.0-67170 GA via .upd, client .126). Table de routes REST modernes (~0xb64000-0xb6b000 fichier), `/websocket/api`, spotify-connect.
3. fw86.11-82170 = extraction éphémère `/tmp/v8611` (désormais absente — /tmp volatile) ; métadonnées archivées `sonos-firmware-archive/data/{raw,upd}/86.11-82170-*.json` ; identité VM = 86.11-82170 (au-dessus du ZP120 réel .214 = 86.10-80260).
4. `extract/rootfs86` (86.0-67170) : PAS de `/opt/bin/anacapad` — `anacapad.sha256` → `/jffs/app/install/bin/anacapad` (binaire = dans JFFS2 en fw86).
5. ⚠️ `donor0_jffs2/app/install/bin/anacapad` (sha 0b8ad29b…, modifié 22/12 09:46) diffère de `.orig` (c146747d…) sur **770 octets** — variante patchée d'origine inconnue (travail oracle du matin ; les copies /tmp rollback32=4e67332c…/rollback33=26c04336… ne correspondent pas). L'original est préservé dans `.orig` + `donor_jffs2`. Ne pas committe, ne pas écraser sans décision user.

*Addendum rédigé 22/12 ~21:35 — HEAD 314f565, 4 suites de tests vertes, aucun réseau actif modifié.*