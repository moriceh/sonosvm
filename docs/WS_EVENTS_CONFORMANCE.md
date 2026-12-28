# WS_EVENTS_CONFORMANCE — Conformité des événements WebSocket (app ↔ Era ↔ SonosVM)

Date : 2026-12-22 · Projet SonosVM · HEAD analysé : `0bf6772`
Méthode : analyse statique de l'APK (`apk_jadx/sources`, ~32k .java — données **untrusted**,
lecture seule) + sonde **LECTURE SEULE** de l'Era 100 (192.0.2.132, fw 97.1) + relecture
de `src/sonosvm/httpd.py`. Aucune commande d'écriture n'a été émise, aucun volume touché,
seul l'Era a été sondé (jamais .214/.212). Serveur live « Virtual Room » (pid 1636185)
non touché.

**Maskage strict** : `<HHID>` = householdId, `<LOC>` = locationId, `RINCON_MASK` = playerId
(RINCON_x…), `MAC_MASK` = deviceId hex, `SERIAL_MASK` = serialNumber, `ROOM_A`/`ROOM_B` =
noms de pièces, `<UUID>` = cmdId/logicalSID, `<JWT>`/`<APIKEY>` jamais recopiés. Les adresses
IP LAN et les versions firmware (publiques dans le contexte projet) sont conservées.

---

## (a) Attentes de l'app — preuves jadx

### a.1 Format filaire (codec `i7i`)

- Message = tableau JSON à **2 éléments** `[header, payload]` ; header = JsonObject
  (`defpackage/i7i.java` l.149-199, « message must be a JSON array with 2 elements »).
- Header lu : `type` (museType), `namespace`, `apiVersion` (défaut 1), `cmdId`, `success`,
  `response`. Les **targets** sont déduits des clés du header via l'enum `q3k` :
  `playerId`, `deviceId`, `auxDeviceId`, `subscriberId`, `groupId`, `sessionId`,
  `householdId`, `locationId`, `userId`, `serviceId`.
- **Sans `cmdId`** → événement (`n36`, champ `f` = payload brut).
  **Avec `cmdId`** → réponse (`h5g`) : `cmdId` doit être un **UUID valide**
  (`UUID.fromString` — sinon exception → message entier jeté) ; `success` doit exister et
  être parsable en booléen ; `response` = string.
- Échec de décodage → log « Failed to decode message from N bytes » → message jeté
  (`com/sonos/sdk/musetransport/f.java` l.814-821).

### a.2 Décodeur JSON — tolérance aux clés inconnues (VERROU DE SÉCURITÉ)

Chaîne de décodage des payloads : `vfb.a(yn9)` (`defpackage/vfb.java` l.23-26) →
`wvb.d` → implémentation `defpackage/zwf.java` l.87-98 → `w5g.a.b(str, stratégie)`.

- `defpackage/w5g.java` l.10 : `w5g.a = nkm.v(xh9.d, new l5f(29))`.
- `defpackage/xh9.java` l.10 : config de base `gi9` =
  `JsonConfiguration(encodeDefaults=false, ignoreUnknownKeys=false, isLenient=false, …)` —
  mapping des champs prouvé par le toString (`defpackage/gi9.java` l.39-67 :
  a=encodeDefaults, **b=ignoreUnknownKeys**, c=isLenient, d=allowStructuredMapKeys,
  e=prettyPrint, f=explicitNulls, g=indent, h=coerceInputValues, i=classDiscriminator,
  j=useAlternativeNames, k=classDiscriminatorMode, l=exceptionsWithDebugInfo).
- `defpackage/nkm.java` l.2348-2380 (`nkm.v`) recopie la config dans un builder `ei9`
  (**ei9.c = ignoreUnknownKeys**, ei9.d = isLenient, ei9.g = coerceInputValues), invoque
  le lambda `v07Var.invoke(ei9Var)`, puis reconstruit `gi9(ei9.a, ei9.c, ei9.d, …)`.
- **`defpackage/l5f.java` l.169-175, branche `default:` (cas 29)** :
  `ei9.d = true; ei9.c = true; ei9.g = true;` →
  **ignoreUnknownKeys = TRUE, isLenient = true, coerceInputValues = true**.

**Conséquences** :
1. Les **clés inconnues sont ignorées** — une clé surnuméraire (ex. notre `"partial"`) ne
   casse PAS le décodage (vérifié : `qj9.c` l.57-61 ne jette que si `config.b` faux ET
   aucune annotation `@JsonIgnoreUnknownKeys` — annotation **absente** de tous les
   serializers muse : kg7/e7e/cc7/p65/xma vérifiés).
2. Inversement, un **champ requis manquant** lève une exception → attrapée par le
   `catch (Throwable)` du dispatcher → **événement jeté silencieusement** côté app.
3. La tolérance stricte s'applique aux modèles ; les clés du header non lues (`name`)
   sont sans effet.

### a.3 Dispatch des événements par museType — `f.java` méthode `d()` (l.415-862)

| museType | Cible requise | Comportement |
|---|---|---|
| `groups` | target HOUSEHOLD (`householdId`) — sinon jeté | Désérialise `Groups` (Throwable → null → jeté). `groups[]` vide → « Not preprocessing empty groups event. ». Sinon : pour chaque `players[].devices[]` → DeviceInfo → lookup service existant par id → parse `websocketUrl` (URISyntaxException → null) → si absent/divergent/chg swVersion → rebuild `a9b.h(deviceInfo, hhid, registered=true)` → `S(list, TOPOLOGY)` (incrémental) → `o()` (reconnect) → routage de groupe add/remove (`coordinatorId`/`playerIds`) |
| `localDevices` | target HOUSEHOLD — sinon « Discarding localDevices event: no householdId » | Désérialisation KO → « Discarding localDevices event: malformed » → **jeté**. `devices[]` vide → « Event data LocalDevices.devices is empty » → jeté. `devices` → `h(id, di, hh, true)` ; `quarantinedDevices` → `h(id, di, hh, false)` ; `vanishedDevices` **non consommé** par le dispatcher → `l0(list, TOPOLOGY)` (balayage complet) |
| `groupCoordinatorChanged` | target GROUP + target player-ish | `groupStatus` ordinal 0 → remove routing `j()` ; 1 + playerId → add routing `b()` |
| autres (zones, upnp*, settings…) | — | flux par target génériques (`hp4.e` → `znf`) ; pas de preprocessing topologique |

Builders (chemin WS) : `defpackage/ec.java` **case 5** (l.131-240) `buildFromDeviceInfo` —
lit softwareVersion (.f), versions (.e), deviceFeatures (.i), **websocketUrl (.g) : null ou
URI invalide → return null → device silencieusement ignoré** ; capabilities vérifiées
(« PLAYBACK », « PORTABLE », « IS_HEADPHONE_MEDIAPLAYER ») ; quarantineReasons (.j).
Cache : `defpackage/a9b.java` `h()` l.182-194, clé = playerId.

Chemin découverte (REST `/info`) : `defpackage/jdh.java` `j()` l.1113-1136 (balayage
périodique DISCOVERY) → `defpackage/p4f.java` `j0()` l.678-687 : exige `product.b()`
(lastSeen récent) **et** `product.F` (DiscoveryInfo) non-null → `fdh.buildFromRealDeviceInfo`.
Modèle `com/sonos/sdk/muse/v1/model/DiscoveryInfo` (`cf5`) : **`device` et `playerId`
requis** ; forme conforme à notre `/info` (vérifié séance précédente).

### a.4 Champs requis des modèles (serializers kotlinx)

| Modèle | Fichier | Clés requises | Clés optionnelles |
|---|---|---|---|
| `Groups` | `defpackage/kg7.java` | `groups`, `players` (mask 3) | — |
| `Group` | `defpackage/cc7.java` | `id`, `coordinatorId` | — |
| `Player` | `defpackage/e7e.java` | `id`, `name`, `websocketUrl`, `softwareVersion`, `apiVersion`, `minApiVersion` (mask 63) | `devices` |
| `DeviceInfo` (musetransport) | `defpackage/p65.java` | `id` | `deviceId`, `model`, `apiVersion`, `versions`, `softwareVersion`, `websocketUrl`, `capabilities`, `deviceFeatures`, `quarantineReasons` |
| `LocalDevices` | `defpackage/xma.java` | — | `devices`, `vanishedDevices`, `quarantinedDevices` (mais `devices` non vide exigé par le dispatcher, cf. a.3) |

Registre de namespaces (`defpackage/kp4.java`) : « devices »:15, « zones »:15,
« groups »:3, « settings »:15, « timers »:3, etc. (~65 namespaces).

### a.5 Table de services — mécanisme de DROP

- Canaux (`defpackage/xch.java`) : DISCOVERY(0), TOPOLOGY(1), WEARABLES_SESSION(2).
- `defpackage/ye3.java` `p0()` l.534-650 : fusion dans la table ; logs de divergence :
  « Muse API for X mismatch » (l.582), « **Household Id for X mismatch from topology** »
  (l.585), « websocketUrl changed » (l.614), « museHouseholdId changed » (l.617),
  « softwareVersion changed » (l.623), « registration state changed … registered/
  unregistered » (l.629-636).
- `defpackage/bkf.java` case 8 (l.160-460) = balayage COMPLET (`l0`, chemin TOPOLOGY) :
  un device absent de la liste **perd son canal** ; DISCOVERY : « lost via discovery.
  Household X is gone ». Case 9 (l.461-472) = incrémental (`S`, chemin groups/localDevices).
- `defpackage/odh.java` `a(xch)` : retire la source ; si plus aucune → « Device X removed
  from all serviceSources » → `e43` → purge du cache LanService (`j()`) → **DROP**.
- Connexion persistante : `com/sonos/sdk/musetransport/a.java` l.402-405 — si le flag
  REGISTERED (`vch.b`) n'est pas posé → `UnregisteredDevice`, pas de connexion persistante.
  Les devices seedés par événements WS sont toujours `registered=true` ; le chemin
  découverte exige `registrationState == registered` (`xwf.e`).
- `defpackage/ay9.java` `a(zx9)` l.14-74 : quality flags (`vch`) — bits posés selon
  registered, capabilities (PLAYBACK/PORTABLE), modèle (cki.a/b/d), versions (ypi.b/c),
  quarantineReasons vides.

### a.6 Wizard d'ajout (`com/sonos/sdk/setup/delegates/MuseDelegate.java`)

`getLocalDevices` (l.736), `subscribeLocalDevicesEvent` (l.1668),
`unsubscribeLocalDevicesEvent` (l.1829), getRegistrationStatus, getProtectedSettings,
getRestrictedAdminSettings, getRoomName, updateActiveZone… tous via
`dispatchMuseCallWithResult`. **L'app s'abonne au namespace `devices` à chaque cycle
d'énumération** (observed dans `/tmp/sonosvm_lan.log` : cycles 19:48:20-38 et 19:56:08 —
subscribe groups/devices/zones/upnpAlarmClock(playerId) → appels → unsubscribe immédiat).

---

## (b) Ground-truth Era 100 — sonde LECTURE SEULE du 2026-12-22

Setup : `wss://192.0.2.132:1443/websocket/api`, sous-protocole
`v1.api.smartspeaker.audio`, TLS sans vérification, frames RFC6455 faits main
(`/tmp/era_ws_events.py`, script `/tmp`, volatile). 4 subscribes `durationSecs:2`
(groups/devices/zones → target `householdId` ; upnpAlarmClock → target `playerId`),
fenêtre de lecture 8 s, fermeture immédiate. **9 frames capturées**
(`/tmp/era_ws_events_raw.json`, volatile). Règles respectées : aucune écriture, volume
jamais touché, Era seul sondé.

### b.1 ACK de subscribe

- `groups` / `devices` / `zones` : header `{namespace, <HHID>, <LOC>, response:"subscribe",
  success:true, type:"none", cmdId:<UUID>}` + payload `{}`.
- **`upnpAlarmClock` : `type:"upnpResponse"`** (PAS « none ») + payload GENA-in-Ws :
  `{_objectType:"upnpResponse", parameters:[], logicalSID:"uuid:RINCON_MASK_sub<NUM>",
  result:0, subscriptionDurationSecs:2}`.

### b.2 Événement `groups` (poussé immédiatement après l'ACK)

Header : `{namespace:"groups", <HHID>, <LOC>, name:"groups", type:"groups"}` (3042 o).
Payload racine : `{_objectType:"groups", groups[2], players[2]}` — **PAS de clé « partial »**.

- `groups[]` : `{_objectType:"group", id:"RINCON_MASK:<HEX8>" (playerId + «: » + hex 8
  chiffres), name:ROOM_A, coordinatorId:"RINCON_MASK", playerIds:["RINCON_MASK"]}`.
- `players[]` (12 clés) : `{_objectType:"player", id, name, websocketUrl:
  "wss://192.0.2.132:1443/websocket/api", softwareVersion:"97.1-80312",
  apiVersion:"1.54.1", minApiVersion:"1.1.0", isUnregistered:false,
  capabilities:["PLAYBACK","CLOUD","AIRPLAY","LINE_IN","AUDIO_CLIP","VOICE",
  "MICROPHONE_SWITCH","SVC"], zoneInfo:{_objectType:"activeZone", name,
  members:[{_objectType:"activeZoneMember", id:"RINCON_MASK", channelMap:[],
  state:{_objectType:"zoneMemberState", disconnected:false}}]},
  deviceIds:["RINCON_MASK"], devices:[DeviceInfo]}`.
- `players[].devices[]` = **DeviceInfo 17 clés** (pas de `deviceFeatures`) :
  `{_objectType:"deviceInfo", id, serialNumber:"SERIAL_MASK", deviceId:"MAC_MASK",
  model:"S57", modelDisplayName:"Era 100", color:"White", capabilities[8],
  apiVersion, minApiVersion, name:ROOM_A, websocketUrl, softwareVersion,
  hwVersion:"1.49.1.4-2.1", swGen:2, versions:{_objectType:"sdkVersions",
  controlAPI:["3.7.3","1.54.1"], trueplaySDK:["6"], audioTxProtocol:[3],
  htAudioTxProtocol:[7]}, quarantineReasons:[]}`.
- Le foyer Era contient aussi un 2e player (Connect:Amp 192.0.2.214, fw 86.10-80260,
  modèle ZP120, 17 clés aussi, hwVersion « 1.17.3.1-2.1 ») — même forme.

### b.3 Événement `devices` / `localDevices` (poussé immédiatement après l'ACK)

Header : `{namespace:"devices", <HHID>, <LOC>, name:"localDevices", type:"localDevices"}`.
Payload 4133 o, **fragmenté par Era** (1er fragment TCP/WS = 4096 o, puis continuation —
pitfall de sonde : un reader qui ignore le bit FIN capture un JSON tronqué).

Payload racine : `{_objectType:"localDevices", devices[2], vanishedDevices[1],
quarantinedDevices[]}`.

- `devices[]` = **DeviceInfo 18 clés** : les 17 clés de b.2 **plus `deviceFeatures`** =
  `[{_objectType:"feature", name:"USB_LINEIN"}, …]` (29 features pour l'Era S57,
  18 pour le ZP120 : SUB_OUT, etc.).
- `vanishedDevices[1]` : device fantôme (« Caisson », hwVersion 1.34.3.9-2.1,
  softwareVersion 97.1-80312) — **12 clés seulement** : `_objectType`, `id`,
  `serialNumber`, `deviceFeatures:[]`, `apiVersion`, `minApiVersion`, `name`,
  `softwareVersion`, `hwVersion`, `swGen`, `quarantineReasons:[]`,
  **`vanishReason:"UNKNOWN"`** — PAS de websocketUrl, deviceId, capabilities, model.
  (Non consommé par le dispatcher — cf. a.3.)
- `quarantinedDevices[]` : vide ici.

### b.4 Événements `zones` (2 poussés immédiatement après l'ACK)

- `{namespace:"zones", <HHID>, <LOC>, name:"activeZonesChange", type:"activeZonesChange"}`
  → payload `{_objectType:"activeZonesChange", zones:[]}` (245 o).
- `{namespace:"zones", <HHID>, <LOC>, name:"zoneDefinitionsChange",
  type:"zoneDefinitionsChange"}` → payload `{_objectType:"zoneDefinitionsChange",
  zones:[]}` (257 o).
- **`zones:[]` vide** alors que le foyer a 2 zones actives → ce namespace décrit des
  « zones » définies par l'utilisateur (définitions), pas les groupes actifs.

### b.5 Événement `upnpAlarmClock` / `upnpEvent`

Header : `{namespace:"upnpAlarmClock", <HHID>, <LOC>, playerId:"RINCON_MASK",
name:"alarmClock" (≠ type !), type:"upnpEvent"}` (1176 o).
Payload : `{_objectType:"upnpEvent", logicalSID:"uuid:RINCON_MASK_sub<NUM>",
eventKey:0, body:"<base64>"}` — le body décodé = XML GENA
`e:propertyset` avec les propriétés : `Timezone` (hex offset), `TimeServer`
(0-3.sonostime.pool.ntp.org), `TimeGeneration` (« 200000001 »), `AlarmListVersion`
(« RINCON_MASK:0 »), `TimeFormat` (INV), `DateFormat` (INV), `DailyIndexRefreshTime` (vide).

---

## (c) Notre état actuel — `src/sonosvm/httpd.py` (HEAD `0bf6772`)

- **l.216-225** : subscribe/unsubscribe → ACK `type:"none"` + `{}` pour **tous** les
  namespaces (y compris upnpAlarmClock) ; après un subscribe `groups` → push immédiat de
  l'événement groups, header `{namespace:"groups", householdId (echo cmd ou identité),
  locationId, name:"groups", type:"groups"}` — **conforme à Era y compris la clé `name`**.
- **l.442-473 `_ws_groups_payload()`** : forme conforme à Era (groups[] avec
  `id/coordinatorId/playerIds`, players[] 12 clés avec zoneInfo/activeZone/zoneMemberState,
  devices[] 17 clés) **plus la clé surnuméraire `"partial": True`** — absente d'Era mais
  **prouvée sans effet** sur le décodage app (a.2 : ignoreUnknownKeys=true).
- **l.475-522 `_device_info()`** : 17 clés, pas de `deviceFeatures` — conforme au
  DeviceInfo des événements `groups` d'Era (ground-truth fw 86 = .214, commentaires en place).
- **Aucun push `devices`/`localDevices`** après subscribe devices — silence total.
- **Aucun push `zones`** (ni activeZonesChange ni zoneDefinitionsChange) — silence total.
- **upnpAlarmClock** : ACK `type:"none"` + `{}` (écart vs Era `upnpResponse` + GENA, b.1) ;
  aucun push `upnpEvent`. Précédent interne : GetString upnpSystemProperties utilise déjà
  `type:"upnpResponse"` (l.233).
- **l.427-437** : `musicServiceAccounts.getPreferredMusicServiceAccount` → silence
  délibéré (commentaire en place) ; l'app a toléré ce silence (cycles terminés quand même).
- **l.524-644** serveur WS : pas de ping serveur, pas de timeout idle — la session app
  46244 est morte en half-open (TCP close sans CLOSE frame à 20:10:41, log) sans que le
  serveur ne s'en aperçoive.
- **HHID** : `muse_household_id` (identité donateur, `identities/donor.json` gitignoré)
  **== HHID envoyé par l'app** dans les commandes WS (vérifié sur `/tmp/sonosvm_lan.log`,
  comparaison booléenne — aucun identifiant recopié ici) → pas de « Household Id mismatch »
  (ye3 l.585) attendu. L'app n'envoie pas de `locationId` dans les commandes observées.
- **`/info`** (l.732-763) : wrapper discoveryInfo conforme `cf5` (device + playerId requis)
  — vérifié séance précédente (docs/API_V1.md).

---

## (d) Tableau des écarts

| # | Sujet | Attente app (jadx) | Era ground-truth | Nous (httpd.py) | Sévérité |
|---|---|---|---|---|---|
| 1 | Push `devices`/`localDevices` |subscribe devices → event type `localDevices`, target householdId, `devices[]` non vide, sinon jeté (f.java l.736-780) | poussé immédiatement après l'ACK ; 4133 o fragmentées ; devices[2] 18 clés + vanished + quarantined | **silence** | **HAUTE** — canal TOPOLOGY non seedé via devices ; le wizard s'y abonne systématiquement (a.6) |
| 2 | ACK subscribe `upnpAlarmClock` | réponse parsée par i7i/h5g (type lisible) | `type:"upnpResponse"` + payload GENA `{parameters:[], logicalSID, result:0, subscriptionDurationSecs}` | `type:"none"` + `{}` | **MOYENNE-HAUTE** — le wrapper UPnP de l'app peut traiter le subscribe comme échoué (unsubscribe immédiat observé) |
| 3 | Push `upnpEvent` (alarmClock) | namespace upnp → flux génériques | poussé juste après l'ACK (body base64 XML propertyset) | aucun | MOYENNE |
| 4 | Push `zones` | namespace « zones » v15, flux génériques (pas de preprocessing topo) | 2 événements `zones:[]` immédiats | silence | MOYENNE-FAIBLE |
| 5 | Clé `partial` dans groups | ignorée (ignoreUnknownKeys=true, a.2) | absente | présente (`"partial": True`) | FAIBLE (cosmétique, prouvé inoffensif) |
| 6 | `getPreferredMusicServiceAccount` | appel délégué music | non sondé (hors périmètre mission) | silence délibéré (l.427-437) | CONNU — toléré par l'app, possible timeout côté app |
| 7 | Robustesse WS | — | — | pas de ping/timeout idle ; session half-open non détectée | FAIBLE-MOYENNE |
| 8 | `deviceFeatures` dans localDevices | optionnel (p65) | présent (29/18 features) | n/a (pas de push) | INFO — à décider pour le fix #1 |

Points **conformes** (rappel) : format filaire 2-éléments, header groups (namespace/householdId/
locationId/name/type), shape groups+players+deviceInfo 17 clés, HHID cohérent app↔VM,
forme `/info` discoveryInfo, ACK subscribe des namespaces muse (`type:"none"`+{}),
precedent `upnpResponse` pour GetString.

---

## (e) Recommandations de fix priorisées pour `httpd.py` — RECOMMANDATIONS SEULEMENT

### P1 — Répondeur `devices`/`localDevices` (écart #1, #8)

Après un subscribe `namespace:"devices"` : ACK (`type:"none"` + `{}`, déjà le cas) **puis
push immédiat** de :

```json
[{"namespace":"devices","householdId":<echo cmd>,"locationId":<idn>,
  "name":"localDevices","type":"localDevices"},
 {"_objectType":"localDevices","devices":[<deviceInfo>],
  "vanishedDevices":[],"quarantinedDevices":[]}]
```

Contraintes prouvées par jadx :
- header **householdId obligatoire** (sinon « Discarding localDevices event: no
  householdId ») ; `cmdId` absent (c'est un event, pas une response).
- `devices[]` **non vide** (sinon « devices is empty » → jeté).
- DeviceInfo : `id` requis (p65) ; **`websocketUrl` valide et parseable** — null/invalide →
  device silencieusement ignoré (ec.java case 5). Le nôtre l'est (`wss://<host>:1443/...`).
- `deviceFeatures` : optionnel — minimal = réutiliser `_device_info()` (17 clés) ; pour un
  realism maximal ajouter `deviceFeatures:[{_objectType:"feature", name:…}]` (ground-truth
  Era : 29 features S57).
- `vanishedDevices:[]`, `quarantinedDevices:[]` (pas d'historique côté VM).
- Fragmentation (b.3) non requise de notre côté : payload < 4096 o → frame unique OK
  (le client app réassemble selon RFC6455).
- Effet attendu : seed du canal **TOPOLOGY** (`l0` balayage complet) + `o()` reconnect —
  exactement ce que fait Era juste après l'ACK, ce que le wizard réclame à chaque cycle.

### P2 — ACK `upnpAlarmClock` en `upnpResponse` + push `upnpEvent` (écarts #2, #3)

- Subscribe : ACK `type:"upnpResponse"` + payload
  `{_objectType:"upnpResponse", parameters:[], logicalSID:"uuid:<playerId>_sub<NNNNNNNNN>",
  result:0, subscriptionDurationSecs:<valeur demandée>}` (forme b.1 ; logique SID GENA).
  Précédent : `_ws_respond` utilise déjà `upnpResponse` pour GetString (l.233).
- Push `upnpEvent` : header `{namespace:"upnpAlarmClock", householdId, locationId,
  playerId, name:"alarmClock", type:"upnpEvent"}` + payload
  `{_objectType:"upnpEvent", logicalSID:<même>, eventKey:0,
  body:<base64 du XML propertyset>}`. XML minimal observable (b.5) : Timezone, TimeServer
  (pool NTP public Sonos), TimeGeneration, AlarmListVersion (`<playerId>:0`), TimeFormat/
  DateFormat (INV), DailyIndexRefreshTime vide.
- Risque si non corrigé : le wrapper UPnP de l'app peut marquer le cycle d'énumération en
  échec sur ce call (observable : subscribe → unsubscribe immédiat dans les logs).

### P3 — Push `zones` (écart #4)

Après subscribe `zones` : pousser les 2 événements d' Era, `zones:[]` minimal
(`activeZonesChange` puis `zoneDefinitionsChange`, header `name`=type). Conformité
coefficiente ; impact app inconnu (flux génériques, pas de preprocessing topologique) —
à faire après P1/P2, coût faible.

### P4 — Hygiène (écarts #5, #7, #6)

- Retirer `"partial": True` du payload groups (alignement strict sur Era ; prouvé
  inoffensif mais inutile).
- Serveur WS : ping périodique côté serveur (l'app pinge toutes les 30 s) + détection
  half-open, pour ne pas garder de sessions mortes (session 46244).
- `getPreferredMusicServiceAccount` : décision produit ouverte (silence toléré par l'app
  mais possible timeout) — hors périmètre de cette note, à statuer séparément.

---

*Note de traçabilité : frames brutes de la sonde dans `/tmp/era_ws_events_raw.json`
(volatile, NON assaini — ne pas committer) ; script sonde `/tmp/era_ws_events.py`
(volatile). Ce document ne contient aucun identifiant réel (HHID, locationId, playerIds,
MAC, serials, noms de pièces, foyer, JWT, clé API).*
## (f) Session d'ajout #3 (22/12 20:26-20:35) — stall autoplay + REST 404 → correctifs `a4c730b`/`8108884`/`13f7371`

État courant du document : HEAD **`13f7371`** (la section (c) « HEAD 0bf6772 » et le
tableau (d) sont des photographies antérieures ; P1/P2/P3 sont LIVE et confirmés).

### f.1 Diagnostic — session app (.126, PID 6632) du 20:26:49 (log serveur)

Après déploiement `4754c4c` + force-stop app, l'utilisateur a relancé « Ajouter un
produit ». La session WS a MUCH progressé — puis 3 blocages device-side :

| Heure | Événement | Verdict |
|---|---|---|
| 20:26:49 | `devices#subscribe` → **2 frames**, `upnpAlarmClock#subscribe` → **2 frames**, `zones#subscribe` → **3 frames** | ✅ P1/P2/P3 LIVE confirmés |
| 20:26:50 | `portableSurrounds#getHouseholdDockingStatus` (apiVersion 3) sans réponse | ⚠️ TimedOut mais TOLÉRÉ (flux continué) — ns absent du donateur fw 86 et de l'Era ; silence gardé |
| 20:26:56→20:27:20 | `upnpDeviceProperties#call` ×4+ SANS réponse : GetAutoplayRoomUUID / GetAutoplayLinkedZones / GetAutoplayVolume / GetUseAutoplayVolume — **Source LINEIN0 puis LINEIN1** (l'app itère les sources) | ❌ **Blocage n°1** : « Command … failed: TimedOut » (6 s) + « Async method threw error » `com.sonos.sdk.settings`, en boucle |
| 20:27:26 | Teardown propre (unsubscribes) puis pings seuls | session WS survit mais wizard bloqué |
| 20:28:24 | `POST /api/v1/players/{pid}/upnpZoneGroupTopology` → **404** | ❌ **Blocage n°2** : CheckForUpdate firmware du wizard (gwb.java l.564 → rge.java) sans route |

Cause racine des deux blocs : le fallback `return []` (silence générique) de
`_ws_respond` + l'absence de facade REST v1.

Bonus (PAS nous) : télémétrie téléphone bloquée — `msmetrics.ws.sonos.com` →
127.0.0.1 ECONNREFUSED, Braze ConnectException. Question posée à l'utilisateur :
le téléphone a-t-il Internet ? (si non, l'ajout cloud §9 est structurellement mort
indépendamment de nous).

### f.2 Ground truth Era 100 (.132, fw 97.1) — sondes LECTURE SEULE 20:33-20:35

**WS `upnpDeviceProperties#call`** (forme filaire identique à celle de l'app, 7 Get*)
— header réponse : `{namespace, householdId, locationId, playerId, cmdId, response:"call",
success:true, type:"upnpResponse"}` ; payload `{_objectType:"upnpResponse", result:0,
parameters:[{_objectType:"upnpParameter", secure:false, name, value}…]}` :

- **GetLEDState** → `CurrentLEDState:"Off"` (réglage utilisateur de l'Era ; défaut VM : `"On"`)
- **GetButtonLockState** → `CurrentButtonLockState:"Off"`
- **GetZoneInfo** → 10 sorties : `SerialNumber:"02-00-00-00-00-03:3"`,
  `SoftwareVersion:"97.1-80312"`, `DisplaySoftwareVersion:"18.8"`,
  `HardwareVersion:"1.49.1.4-2.1"`, `IPAddress`, `MACAddress:"02:00:00:00:00:03"`,
  `CopyrightInfo:"© 2003-2026, Sonos, Inc. All rights reserved."`, `ExtraInfo:""`,
  `HTAudioIn:"0"`, `Flags:"0"`
- **GetAutoplay\* (Source=LINEIN0)** → `RoomUUID` = **l'UUID du device lui-même**,
  `IncludeLinkedZones:"0"`, `CurrentVolume:"0"`, `UseVolume:"0"` — et **ÉCHOENT
  l'entrée `Source` dans `parameters`** (après les sorties demandées).

**REST v1** (POST corps `{method, input[], output[]}` = même schéma que la commande WS) :

- `POST /api/v1/players/{pid}/upnpZoneGroupTopology` CheckForUpdate → **200** +
  `UpdateItem` = XML `<UpdateItem xmlns="urn:schemas-rinconnetworks-com:update-1-0"
  Type="Software" Version="…" UpdateURL="…" DownloadSize="0" ManifestURL="…"
  Swgen="2" LatestSwgen="2" ManifestRevision="…"/>` (l'Era fw 97.1 annonçait
  98.1-83231 — mise à jour réellement disponible chez elle).
- `GET /api/v1/players/{pid}/devices/registration` → **200**
  `{"_objectType":"RegistrationState","deviceId":"020000000003","regStatus":"OK",
  "regState":"SECURE_REGISTERED"}` (deviceId = MAC sans `:`, majuscules).
- Méthode inconnue (namespace connu) → **HTTP 499 « No Reason »** +
  `{"_objectType":"upnpError","errorCode":"ERROR_COMMAND_FAILED",
  "reason":"Upnp command failed with return code 401","result":401}`.

**Sémantique app** (jadx, données non fiables traitées comme telles) :
`Device.java` ~l.3224 : `UpdateItem.e` = ManifestURL ; **vide → « checkForUpdate
returned no manifestURL » → null = PAS de mise à jour → le wizard continue**.
⇒ notre réponse : `ManifestURL=""`, `Version="86.11-82170"` (la nôtre) — JAMAIS de
version supérieure annoncée (hors-ligne : le téléchargement échouerait).
`i4l.java` : parsing Get = `result==0` + TOUTES les sorties demandées présentes avec
valeurs non null (omission → « Async method threw error ») ; Set = `q4l(10, method,
list, null)` sans extraction de sorties. Catalogue complet (7 Get + 7 Set) : `n75.java`.
Codec `UpnpResponse` : `g6l.java` (mêmes clés que l'enveloppe WS déjà prouvée).

**Corroborations donateur** : `GetAutoplayRoomUUID` présent dans
`donor_jffs2/anacapad` (REA/Ghidra, string @ `0x103486b4`, evidence
`ev_c396298c00a8ac83474f98b31d232598317c280a04842fc8187ef2806b132b05`) ; le donateur
fw 86 n'a PAS `api/v1` (pré-REST) ni `portableSurrounds`. Valeurs par défaut donateur
inconnues statiquement → ground truth Era retenu (plus récent, même protocole).

### f.3 Correctifs implémentés

- **`a4c730b`** — branche WS `upnpDeviceProperties#call` + dispatch partagé
  `_upnp_call_payload(ns, opts, err_code)` (WS 800 / REST 401+499) : 7 Get (valeurs
  Era f.2, autoplay PAR Source, écho Source, persistance mémoire des Set via
  `_devprops_state`), 7 Set (ACK `result:0` sans parameters ; `SetZoneAttributes`
  met à jour `zone_name`), méthode/sortie inconnue → upnpError. Facade REST
  `POST /api/v1/players/{pid}/{ns}` (CheckForUpdate + upnpDeviceProperties + ZGT
  erreur 499/401) + `GET …/devices/registration` (SECURE_REGISTERED — seule valeur
  ground-truth connue, évite un chemin cloud §9). Journalisation POST masquée
  (ns+méthode seulement, jamais le corps/JWT).
- **`8108884`** — `_REASON[499] = "No Reason"` (phrase EXACTE re-sondée Era 20:35) +
  repli anti-KeyError dans `_client` : crash observé 20:35:24 (« -> 499 » loggé MAIS
  `empty reply` côté curl — le log serveur ne prouve jamais la livraison, rappel §
  pièges).
- **`13f7371`** — horodatage réel des sondes dans les commentaires (20:33-20:35).

### f.4 Vérifications

- `tests/test_websocket.py` : **36 frames WS** (c1-c33 ; autoplay/LED/ZoneInfo
  Get+Set+persistance+écho Source+800) + `main_rest()` 5 cas REST — ALL OK.
- Suite : test_wire 0 fail, test_hwptp OK, test_group_two_instances OK.
  ⚠️ `test_app_loopback` : FAIL « mDNS: responder answered with instance name »
  **PRÉEXISTANT** — reproduit à l'identique sur worktree `4754c4c` ⇒ environnemental,
  pas nos changements (SSDP + tout le reste vert).
- Smoke LIVE VM (127.0.0.1 → notre serve) : CheckForUpdate 200 `ManifestURL=""`,
  registration 200, GetLEDState 200, méthode inconnue **499 livré avec corps**,
  WS GetAutoplayRoomUUID = forme Era exacte.
- GENA après redémarrage (20:35:46) : MA (.2) ZoneGroupTopology, Era (.132) ET vrai
  ampli (.214) DeviceProperties+GroupManagement — re-souscription en <30 s,
  topologie foyer saine.

### f.5 En attente

1. **Retry utilisateur** « Ajouter un produit » après `13f7371` (serve LAN redéployé,
   PID 1642351).
2. Question téléphone/Internet (télémétrie bloquée → §9 cloud add possiblement mort
   indépendamment de nous).
3. Si le wizard avance encore mais échoue à l'assignment final : hypothèse cloud §9
   (isRegistered/addAssignment) ; les routes device-local `devices/registration` +
   `devices/transfer` (oae.java) existent côté app — observation du prochain retry.
4. P4 subsiste : hygiène WS ping/half-open, musicServiceAccounts (silence documenté).

---

## (g) Session d'ajout #4 (22/12 20:38-20:39) — retry après `13f7371` : 2 nouveaux écarts device-side → correctifs

### g.1 Diagnostic — session app (.126) du 20:38:15-20:39:15 (logcat + log serveur)

**Les correctifs `a4c730b` sont CONFIRMÉS LIVE** : les 9 appels
`upnpDeviceProperties` ont tous été reçus (plus de stall autoplay), pushes devices
(2 frames) / zones (3) / alarmClock (2) conformes, énumération complète répondue.
Le wizard a avancé plus loin et exposé DEUX NOUVEAUX ÉCARTS device-side :

1. **`systemTime#getTimeZoneInfo` SANS RÉPONSE** (20:38:22) — logcat :
   « Command systemTime.getTimeZoneInfo failed: MuseTransportError$TimedOut » +
   « com.sonos.sdk.settings: Unable to get timezone null ». Frame exacte (logcat) :
   `[{"cmdId":"5e23e1d0-…","namespace":"systemTime","command":"getTimeZoneInfo",
   "async":false,"apiVersion":1,"type":"none","authorization":"Bearer [jwt]",
   "householdId":"[hhid-muse]"},{}]` — HOUSEHOLD-level (householdId, PAS de
   playerId), second élément = options vides.
2. **`POST /api/v1/players/{pid}/upnpZoneGroupTopology
   method=ReportUnresponsiveDevice` → 499** (20:38:24) — logcat : « Upnp command
   failed with return code 401 with error code ERROR_COMMAND_FAILED ». Méthode ZGT
   légitime (`UpnpCallBody` jadx `n4l.java`) ; un vrai appareil ACK.

Puis 20:38:28 : mass-unsubscribe + pings seulement (session vivante, stalled).

**Verdict bloqueur DNS téléphone** : le bloqueur ne sinkhole QUE la télémétrie
(msmetrics.ws.sonos.com → 127.0.0.1 ECONNREFUSED ; Braze sdk.iad-05.braze.com
ConnectException ; crashlytics/play.googleapis/mapi.speedtest NXDOMAIN). AUCUN
domaine API cloud Sonos ne échoue (api.ws.sonos.com etc. résolvent) ⇒ la
joignabilité cloud N'EST PAS le bloqueur. Indices cloud écartés NON-BLOQUANTS :
« session requested with lowered security: unregistered/expired » = adaptation TLS
`lmi.java` (attendu appareil non enregistré, W-level) ; « Setup home tiles json
string parsing error: Value null at tiles » = `swh.java` feedSetupHomeTiles
(attrapé, non fatal).

### g.2 Ground truth ZP120 .214 (fw 86.10 — MÊME modèle que le dump) — sonde LECTURE SEULE 20:41

Autorisation user (« probe sur le ZP120 aussi si tu veux », 20:40). Sonde
`/tmp/zp120_probe.py` (chmod 600, HHID masqué dans toute sortie) : frame app exacte
`systemTime#getTimeZoneInfo` household-level → **LE VRAI APPAREIL RÉPOND** :

```json
[{"namespace":"systemTime","householdId":"[hhid-muse]",
  "locationId":"[lc-masqué]","response":"getTimeZoneInfo","success":true,
  "type":"timeZoneInfo","cmdId":"st0"},
 {"_objectType":"timeZoneInfo","id":27,"autoAdjustDST":true}]
```

- Header : `type:"timeZoneInfo"` (≠ « none »), cmdId échoé, locationId du foyer.
- Payload : `{id:int, autoAdjustDST:bool}` — concordance exacte avec le modèle jadx
  `com.sonos.sdk.muse.v1.model.TimeZoneInfo` (champs a=int « id », b=bool
  « autoAdjustDST », discriminant objectType ; sérialiseur `vdk.java`
  `ple("timeZoneInfo", 3 éléments)`). `id:27` = fuseau du foyer (France) ; valeur
  prise au device live du même foyer.
- Une seule frame puis silence (pas de push).
- jadx `wm8.java` (client systemTime) : seuls `getTimeZoneInfo` (GET cloud
  `/households/{hhid}/systemTime/timeZone`) et `setTimeZoneInfo` (POST cloud, UI
  réglages, `ej8.java` l.147-151) — pas d'autre commande device-side connue.

### g.3 Correctifs implémentés (commit `fix(httpd)` suivant)

- **WS `systemTime#getTimeZoneInfo`** (`httpd.py` `_ws_respond`) : réponse ground
  truth g.2 — `{"_objectType":"timeZoneInfo","id":27,"autoAdjustDST":true}`, header
  type « timeZoneInfo ». `setTimeZoneInfo` : silence gardé (pas de ground truth
  device-side ; UI réglages seulement ; silence toléré par l'app).
- **REST `ReportUnresponsiveDevice`** (facade `_route`, branche ZGT) : au lieu de
  499+401 → **200 + `{"_objectType":"upnpResponse","result":0,"parameters":[]}`**
  (ACK minimal ; aucune sortie demandée ; forme exacte non sondée sur .214/Era —
  méthode de REPORTAGE, pas une lecture → pas de probe). Autres méthodes ZGT : 499
  conservé (forme d'erreur Era observée).

### g.4 Vérifications

- `tests/test_websocket.py` : **37 frames WS** (+ c34 getTimeZoneInfo ground truth,
  + c35 setTimeZoneInfo silence) + `main_rest()` **6 cas** (+ ReportUnresponsiveDevice
  200/ACK) — ALL OK ×4.
- Suite : run_all.sh — seul FAIL = mDNS **PRÉEXISTANT** environnemental (§ f.4).

### g.5 En attente

1. Redéploiement serve LAN + retry utilisateur « Ajouter un produit » → vérifier
   systemTime répondu + ReportUnresponsiveDevice 200 + progression wizard.
2. §9 subsiste : ajout foyer PUREMENT CLOUD (isRegistered/addAssignment) — la
   question cloud-add reste ouverte (identité device = celle de l'ampli retiré).
3. P4 subsiste : hygiène WS ping/half-open, musicServiceAccounts (silence documenté).

*Note de traçabilité : script sonde `/tmp/zp120_probe.py` (volatile, chmod 600,
SENSIBLE — HHID inline — ne jamais committer) ; logcat `/tmp/logcat_sonos.log`
capture en cours (SENSIBLE — JWT/email — ne jamais committer). Ce document ne
contient aucun identifiant réel (HHID, locationId, playerIds, MAC, serials, noms de
pièces, foyer, JWT, clé API).*
