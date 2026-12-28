# FINAL_REVIEW_ENDPOINTS — Revue finale des endpoints, surface par surface

**Date** : 22/12/2026 ~21:40 CET — **HEAD** : `7e751ef` (master) — **Réseau** : AUCUN
(revue 100 % statique + tests locaux ; aucun appareil LAN sondé ; serve pid 1643172
intact ; `test_app_loopback.py` non exécuté — interdit, conflit 1900/5353).

**Question posée** : « 100 % des endpoints sont-ils identiques au GT ? » → **NON —
réponse détaillée en §8 (VERDICT GLOBAL : PARTIEL, 1 écart réel avec GT partielle,
le reste documenté ou sans GT)**.

**Légende verdicts** (par élément) :
- **IDENTIQUE** — code == GT (runtime oracle > binaire fw86 > réel live > jadx > SCPD ;
  hiérarchie `MED2_SCPD_GAP.md`).
- **ÉCART DÉJÀ DOCUMENTÉ** — divergence connue, référencée dans docs/.
- **MANQUE SANS GT** — élément absent côté VM, aucune GT disponible (toléré, listé).
- **MANQUE AVEC GT DISPONIBLE** — écart réel à corriger (le plus important).

**Outils de revue** (scripts hors repo, jamais commités) : `/tmp/final_review/scpd_compare.py`
(parse des 16 fixtures SCPD + dispatch device.py), `/tmp/final_review/scpd_args.py`
(comparaison d'arguments). Vérifications binaires par `strings -a`/offsets uniquement
(binaires = UNTRUSTED, jamais exécutés). Aucune valeur sensible reproduite ci-dessous
(pas de HHID, clé, JWT, locationId, auid, WEPKey — motifs masqués comme dans les docs).

---

## 1. Surface SOAP :1400 — `_ctl_<Service>` vs SCPD fixtures

### Inventaire

- **Fixtures SCPD** (`fixtures/htdocs8611/xml/`, 19 fichiers) : `device_description.xml`
  déclare **16 services** (8 racine : AlarmClock, MusicServices, AudioIn,
  DeviceProperties, SystemProperties, ZoneGroupTopology, GroupManagement, QPlay ;
  MediaServer imbriqué : ContentDirectory, ConnectionManager ; MediaRenderer imbriqué :
  RenderingControl, ConnectionManager, AVTransport, Queue, GroupRenderingControl,
  VirtualLineIn) = **204 actions SCPD déclarées**. `HTControl1.xml` existe (8 actions)
  mais le service est **absent du serviceList** ZP120 fw86 → arbitrage documenté
  (`ENDPOINT_REVIEW_STATIC.md` §6.6).
- **Handlers VM** : 15 `_ctl_*` dans `src/sonosvm/device.py:338-1454` (15 types de
  service — ConnectionManager apparaît 2× dans dd mais 1 handler) ; dispatch
  `handle_control` (`device.py:328-335`, getattr, absent → 401).
- **Enveloppes** : `src/sonosvm/soap.py:24-43` — `response_xml` (envelope +
  encodingStyle) et `fault` (SANS encodingStyle, errorCode/errorDescription = nom de
  l'action) **byte-identiques en structure aux fixtures oracle** (`oracle_fw86/csi.xml`
  pour le format 401 fault).

### Verdicts

| Élément | Verdict | Détail |
|---|---|---|
| 203/204 actions SCPD (16 services) | **IDENTIQUE** (forme) / **ÉCART DÉJÀ DOCUMENTÉ** (sémantique ciblée) | Comparaison action par action via `scpd_compare.py` : toutes les actions déclarées sont dispatchées. Divergences de *valeurs* documentées : GetMediaInfo renvoie des clés écartant son propre SCPD — prouvé GT par `oracle_fw86/mediainfo.xml` (le firmware dévie de son SCPD ; principe MED2 « GT runtime oracle > SCPD », VM = identique à l'oracle). ~25 actions **legacy extras** (pré-firmware) conservées et documentées. |
| **DeviceProperties.GetButtonState** (OUT `State`, SCPD fw86) | **MANQUE SANS GT** | Seul trou action-level : le handler retombe sur `return {}, 401` (`device.py:876`), commentaire « GetButtonState : pas de GT → 401 honnête » (`device.py:873-875`). ⚠️ **Trou de documentation** : ce choix n'apparaît que dans le commentaire de code — ni `MED2_SCPD_GAP.md` ni l'addendum `ENDPOINT_REVIEW_STATIC.md` ne le listent (l'addendum HIGH-1 prétend « 27 actions SCPD fw86 » traitées alors que 26 dispatchées + 1 → 401 volontaire). |
| HTControl (8 actions SCPD fixture) | **ÉCART DÉJÀ DOCUMENTÉ** | Service absent du serviceList fw86 ZP120 → pas de handler, `handle_control` → 401 ; en façade WS `upnpHTControl` → 800 honnête (`httpd.py:64-78`, commentaire LOW-9). |
| Args in/out par action | **ÉCART DÉJÀ DOCUMENTÉ** (majoritairement bénin) | `scpd_args.py` : InstanceID souvent non utilisé (VM mono-instance), ACK structurels vides là où le SCPD déclare des outs — cohérent avec les fixtures oracle (ACK vides observés sur le firmware réel). Quirks GT conservés : InstanceID≠0 → 702, EQType inconnu → 402, SpeakerSize → SubGain=0 (`device.py:645-679`). |
| Format temps `GetPositionInfo` | **ÉCART DÉJÀ DOCUMENTÉ — GT concurrentes** | VM `0:00:00` heures non zéro-paddées (fix L8 `9e095eb`, GT réel live 20:48, `ENDPOINT_LIVE_REVIEW.md:435`) vs fixture oracle `posinfo.xml` en `00:00:00` (padded). Deux GT se contredisent ; la VM suit le réel (hiérarchie : réel live au-dessus de la capture oracle pour le format filaire observé). Contradiction oracle non traitée dans les docs — à signaler. |
| Déclaration XML + leniency chemin | **ÉCART DÉJÀ DOCUMENTÉ** (LOW) | VM ajoute `<?xml version…?>` (réels omettent) ; VM accepte `/<Svc>/Control` non publié (réels → 405 HTML 97 o) — `ENDPOINT_REVIEW_STATIC.md`/`ENDPOINT_LIVE_REVIEW.md` §3.4-3.5. |
| MED-2 G1-G4 (103 actions ajoutées) | **IDENTIQUE** (présence) | Commits `4103f77` (G1, 29), `c9afce7` (G2, 22), `a4a58cf` (G3, 26), `dcc122d` (G4, 26) — tests `test_med2_g3` (`test_wire.py:558`) et `test_med2_g4` (`test_wire.py:721`) verts. |
| AlarmClock legacy | **IDENTIQUE** | Clés legacy `Alarms`/`AlarmIDCounter` conformes à `oracle_fw86/alarms.xml` ; CreateAlarm valide Recurrence {ONCE,WEEKDAYS,WEEKENDS,DAILY} → 402 (`device.py:1186-1327`). |
| Queue mono-QueueID=1, ConnectionManager, VirtualLineIn, QPlay (Seed vide → 402) | **IDENTIQUE** (forme) / **MANQUE SANS GT** (gating) | `device.py:1084-1135`, `1396-1410`, `1412-1440`, `1442-1454`. |
| SystemProperties (MED-2 G4, 14 actions) | **IDENTIQUE** (forme) | Registre in-memory, UDN via uuid4 = hypothèse documentée, lenient (`device.py:878-998`). |

**Bilan surface 1 : 204 actions SCPD évaluées → 203 couvertes, 1 manque sans GT
(GetButtonState), 0 écart réel non documenté.**

---

## 2. Surface WebSocket `/websocket/api` (:1443)

### Inventaire (`src/sonosvm/httpd.py`, `_ws_respond` 262-722)

- **Handshake** : RFC 6455, 101 + sous-protocole + `Server` header (fix L5 `9e095eb` ;
  GT réel 20:50).
- **ACK subscribe + push immédiat** : `upnpAlarmClock` (`httpd.py:283`, ACK
  `upnpResponse` + push GENA base64 + `logicalSID` format `_sub<10>` — compteur
  séquentiel partagé GENA↔WS, `_next_sid` `httpd.py:100-106`), `groups` (320),
  `devices`/`localDevices` (326), `zones` (346) = **4 namespaces** (écarts #1-#4 de
  `WS_EVENTS_CONFORMANCE.md` §(d) — traités par `a4c730b`/`8108884`/`13f7371` + file L).
- **14 namespaces upnp\* en `call`** : 3 branches GT dédiées (`upnpSystemProperties`
  GetString `httpd.py:360`, `upnpContentDirectory` GetAlbumArtistDisplayOption « WMP »
  `389`, `upnpDeviceProperties` `413`) + **13 namespaces génériques** `UPNP_WS_SVC`
  (`httpd.py:64-78`, dispatch MED-1 `430`). `upnpZoneGroupTopology` : **REST uniquement**
  (cf. écart doc ci-dessous).
- **Muse** : `localContentLibrary.getShares` (454), `settings.getRestrictedAdminSettings`
  (462), `groups.getGroups` type « groups » + `playbackState` (475, fix L2), famille
  `groups` modifyGroupMembers/setGroupMembers/createGroup (508-560, raccourci
  simulation — « jamais observée sur vrai appareil », GROUPING.md §6-§7 /
  JOIN_FLOW_RE.md), `groupVolume`/`playerVolume` get/set/setMute/setRelativeVolume
  (566-578), `playback.getPlaybackStatus` + `sourceIsLanSwappable: False` (602, fix L3),
  `settings.getPlayerSettings` (633), `settings.getProtectedSettings` →
  `ERROR_NO_PERMISSION` (664, fix L4) + `getProtectedAdminSettings` succès+vide « pas de
  GT » (673), `systemTime.getTimeZoneInfo` id:27 (696).
- **Silences documentés** : `musicServiceAccounts`, `portableSurrounds`,
  `getPreferredMusicServiceAccount` (écart #6, toléré par l'app — ignoreUnknownKeys,
  `WS_EVENTS_CONFORMANCE.md` a.2) ; default `return []` = MED-7 (~50 namespaces non
  modélisés, ouvert, toléré).

### Verdicts

| Élément | Verdict | Détail |
|---|---|---|
| Handshake + shapes subscribe (groups/devices/zones/alarmClock) | **IDENTIQUE** | `ENDPOINT_LIVE_REVIEW.md` §9 (conformes) ; écarts WS_EVENTS #1-#4 fermés. |
| `getGroups` type « groups » + playbackState ; `getPlaybackStatus` sourceIsLanSwappable ; `getProtectedSettings` ERROR_NO_PERMISSION ; `DisplaySoftwareVersion` forme courte (L7) | **IDENTIQUE** (après `9e095eb`) | GT réels 20:48-20:51 ; `DisplaySoftwareVersion` = « 86.11 » donateur (dérivation 17.2.7/18.8 inconnue → « n'invente rien », ADDENDUM L7 `ENDPOINT_LIVE_REVIEW.md:434`). |
| **`getPlayerSettings` : clé `bluetoothPolicy` absente** | **MANQUE AVEC GT DISPONIBLE (GT partielle) — SEUL ÉCART RÉEL DE LA REVUE** | GT : le vrai ZP120 fw86.10 **émet bien** `bluetoothPolicy` (capture live tronquée après cette clé — `ENDPOINT_LIVE_REVIEW.md` §6.2.2 + §8 MED-10 l.365 + §11 l.408). La VM omet la clé avec la rationale « matériel sans micro ni bluetooth » (`httpd.py:628-632`) — **rationale contredite par le GT réel** (même modèle ZP120). La *valeur* interne n'est pas capturée → correctif possible pour la présence de la clé, pas pour la valeur. |
| `getProtectedAdminSettings` succès+vide | **MANQUE SANS GT** | Pas de GT (capture app hors périmètre) → rien d'inventé (ADDENDUM L4 `ENDPOINT_LIVE_REVIEW.md:431`). |
| `upnpZoneGroupTopology` sans branche WS | **ÉCART DOC + MANQUE SANS GT** | Le commentaire MED-1 (`httpd.py:50-63`) prétend que ZoneGroupTopology « garde sa branche GT dédiée » — **faux pour le WS** : ZGT n'a que des branches REST (`httpd.py:1272`, `1292`, `1307`). Aucune GT d'appel ZGT via WS capturé → manque toléré, mais **commentaire de code inexact** à corriger. |
| `groups` modify/set/createGroup (BGCAS-style) | **ÉCART DÉJÀ DOCUMENTÉ** | Raccourci simulation VM↔VM : le vrai fw refuse le groupage local (800 uniforme, JOIN_FLOW_RE.md ; groupage orchestré par le cloud). |
| MED-7 (~50 namespaces silencieux) + silences musicServiceAccounts/portableSurrounds | **ÉCART DÉJÀ DOCUMENTÉ** | OUVERT assumé (`ENDPOINT_REVIEW_STATIC.md` addendum : « toléré par l'app — fidelity limite »). |
| Écart WS #5 (clé `partial` en sus), #7 (robustesse ping/idle) | **ÉCART DÉJÀ DOCUMENTÉ** | FAIBLE / FAIBLE-MOYENNE (`WS_EVENTS_CONFORMANCE.md` §(d)). |

**Bilan surface 2 : ~33 commandes/namespaces WS évalués → 1 écart réel avec GT
partielle (bluetoothPolicy), 0 écart réel non documenté par ailleurs.**

---

## 3. Surface REST `/api/v1` (:1443)

### Inventaire (`httpd.py` `_route` 1130-1345)

**4 familles servies** (vs ~425 routes du binaire fw86.0 — delta documenté HIGH-3
PARTIEL) :
1. **GET info** : `/api/v1/players/{pid}/info` + `/api/v1/players/local/info` →
   `discoveryInfo` 18 clés + `deviceFeatures` 18 (re-sonde .214 21:00, fixes L9/L10) +
   `versions` 4 clés (.214 observé).
2. **POST façade upnp\*** (`httpd.py:1260-1331`) : `upnpZoneGroupTopology.CheckForUpdate`
   (1272, ManifestURL "" = GT Era 20:33, `device.py:1462-1471`), `upnpDeviceProperties`
   (1287), `ReportUnresponsiveDevice` (1292, ACK result:0), autres ZGT → 499+401 (1307),
   générique via `UPNP_WS_SVC` (1316) ; méthode inconnue → 499 ; namespace inconnu → 404.
3. **GET registration** : `…/devices/registration` → `SECURE_REGISTERED`
   (`httpd.py:1332-1344`, GT Era).
4. **PUT transfer** (MED-6 `314f565`) : `…/devices/transfer` nu + variante
   `…/households/{hh}/devices/transfer` (`httpd.py:1227-1259`) → 200 corps vide
   (EmptySerializable, lc3.d=PUT décodé). **Vérification binaire** : route présente à
   fichier `0xb65be4` dans `donor0_jffs2/app/install/bin/anacapad.orig` (fw86.0-67170,
   sha c146747d…) — l'extraction `/tmp/anacapad_re/routerecords.txt` l'avait **manquée**
   (fenêtre de scan insuffisante, confirmée par cette revue).

### Vérification binaire (strings uniquement, `.orig` = GT routes fw86)

- Fenêtre table de routes `0xb64000-0xb6b000` : 531 strings / 313 templates / 86
  templates `players/…` ; triplet « playerId,devices,transferDeviceRegistration »
  @`0xb65c19` ✓ ; stubs GET `0x100C3844` / PUT `0x100C382C`.
- **5 routes C.3 HORS fenêtre** (GT d'existence = strings binaire, forme de réponse
  absente) : `getRestrictedAdminSettings` @`0xb6b001`, `getTimeZoneInfo` @`0xb6b78b`,
  `getRelativeTime` @`0xb6b7f6`, `getZoneDefinition` @`0xb6eade`, `unjoinZone`
  @`0xb6ee77` → VM renvoie 404. **ÉCART DÉJÀ DOCUMENTÉ** (statique C.4 + HIGH-3
  PARTIEL de l'addendum « le delta global reste ouvert »). GT d'existence disponible,
  GT de comportement inexistante → classé documenté, pas « à corriger en aveugle ».

### Verdicts

| Élément | Verdict | Détail |
|---|---|---|
| GET info (2 chemins) | **IDENTIQUE** | VM == réels .214 + Era sur les 18 clés ; `deviceId` inclus (les réels l'émettent) ; `primaryDeviceId`/`vanishReason` volontairement non servis (« valeurs ZP120 inconnues », `PROTOCOL.md:883-884`). ⚠️ `API_V1.md` §2.5 (revue des 3 clés `versions`) **périmé** vs observation .214 (4 clés) — doc à réaligner. |
| Façade POST (13 ns + 2 dédiées ZGT/DP) | **IDENTIQUE** (forme) | `result: 0` / 499 / 401 / 404 conformes aux sondes ; tests verts (`test_websocket.py` bloc « facade REST v1 »). |
| GET registration | **IDENTIQUE** | `SECURE_REGISTERED` aux 3 (`ENDPOINT_LIVE_REVIEW.md` §9). |
| PUT transfer (MED-6) | **IDENTIQUE** (contrat) | 200 vide, PUT strict, variante households ; GT binaire fw86.0 + décodage lc3 ; probe PUT sur vraie Sonos INTERDITE (mutant) — contractuel. |
| ~421 routes binaires non servies (dont les 5 C.3) | **ÉCART DÉJÀ DOCUMENTÉ** | HIGH-3 PARTIEL / statique C.4 ; delta = routes cloud/fw97+ majoritairement (app via WS prouvé live). |
| POST `*/Control` :1400 → HTTP 500 soap.fault (`httpd.py:1167`) ; 400+fault(401) (1158) | **ÉCART DÉJÀ DOCUMENTÉ** | Comportement VM documenté (forms d'enveloppe conformes oracle, cf. §1). |
| 404 len 0 vs réel 97 o HTML | **ÉCART DÉJÀ DOCUMENTÉ** (LOW) | `ENDPOINT_LIVE_REVIEW.md` §3.5. |

**Bilan surface 3 : 4 familles + ~12 chemins évalués → 0 écart réel non documenté.**

---

## 4. Surface SSDP :1900 — table ST vs GT 23

### Inventaire (`src/sonosvm/discovery.py`, commit MED-5 `56d353a`)

- `_st_table()` (`discovery.py:69-111`) : **23 entrées** = 7 device-level (uuid nu,
  ZonePlayer:1 `dev_ih`, rootdevice, `_MS`/`_MR` UDNs, MediaServer:1, MediaRenderer:1)
  + 7 services racine (`_SSDP_ROOT_SVC` 35-36) + QPlay tencent + 2 MS
  (`_SSDP_MS_SVC` 37) + 3 MR (`_SSDP_MR_SVC` 38) + 3 queue (`_SSDP_MR_SVC_TAIL` 39-41,
  Queue en `urn:schemas-sonos-com`) — **correspondance exacte 1:1 avec la table GT de
  la capture `ssdp:all`** (`ENDPOINT_LIVE_REVIEW.md` section MED-5 l.463-475), y compris
  **ConnectionManager 2×** (USN `_MS::` et `_MR::` distincts → 2 réponses) et l'ordre.
- `_search_reply()` (`discovery.py:148-184`) : `ssdp:all` → 23 (+SpeakerGroup si
  coordinateur) ; ST précis → 1 (CM → 2) ; ST inconnu → 0 ; format GT : `EXT:` vide,
  `CACHE-CONTROL: max-age = 1800` (espaces), ordre d'en-têtes réel, **pas de
  CONFIGID.UPNP.ORG**, `X-SONOS-INFOHASH` **uniquement sur ZonePlayer:1**.
- `alive_packets()`/`byebye_packets()` (121-145) : 23 NOTIFY + byebye miroir de la
  table ; en-têtes Sonos complets sur **tous** les ST (rootdevice inclus — LOW §1.3
  corrigé par MED-5).
- `_grp_entry()` (113-119) : `SpeakerGroup:1` = **shortcut VM coordinator-only**,
  absent de la table réelle (divergence documentée GROUPING.md §6-§7 / JOIN_FLOW_RE.md).

### Verdicts

| Élément | Verdict | Détail |
|---|---|---|
| 23 ST (table + USN + ordre + USN _MS/_MR) | **IDENTIQUE** | Capture 22/12 20:49, mêmes 23 ST chez ZP120 fw86.10 et Era fw97.1 ; tests `test_wire` MED-5 (count 4→24 ×2) verts. |
| Format réponse M-SEARCH (EXT, espaces, ordre, sans CONFIGID) | **IDENTIQUE** | GT capture (l.477-484) ; CONFIGID retiré (n'appartenait qu'au routeur/VM d'avant MED-5). |
| En-têtes Sonos par ST + INFOHASH sur ZonePlayer:1 seul | **IDENTIQUE** (structure) / **ÉCART DÉJÀ DOCUMENTÉ** (valeur) | VM `infohash=""` → jamais émis ; la gate `fw ≥ 87` de `identity.py` est contredite par le GT (le réel 86.10 l'émet) mais **conservée** — formule de la valeur inconnue, « n'invente rien » (MED-5 l.505-507). |
| Réponse au M-SEARCH **unicast** (VM oui, réels non) | **ÉCART DÉJÀ DOCUMENTÉ** (LOW, permissif) | §1.3 + MED-5 « Reste LOW » ; sans impact app observé. |
| SpeakerGroup:1 advertised (VM coordinator, réels absents de la fenêtre) | **ÉCART DÉJÀ DOCUMENTÉ** | Caveat snapshot §1.2 + shortcut documenté GROUPING.md §6-§7. |
| `LOW-3` (`_smartspeaker-audio` superflu ? — question ouverte addendum) | **TRANCHÉ PARTIELLEMENT** | La table MED-5 des 23 ST réels ne contient PAS `_smartspeaker-audio` en ST SSDP — l'annonce SpeakerGroup VM reste un shortcut documenté ; la question LOW-3 peut être marquée « résidue known-divergence ». |

**Bilan surface 4 : 24 ST évalués (23 GT + 1 shortcut) → 0 écart réel non documenté.**

---

## 5. Surface mDNS :5353 — 3 services

### Inventaire (`discovery.py` classe MDNS, `SERVICES` 337-339)

1. **`_sonos._tcp`** : instance `<uuid>@<zone>` (`_instance` 354-370, GT capture
   donateur 24 fév.) ; SRV `pri=0 wt=0 port=1443 target=Sonos-<MAChex>.local`
   (`_srv_port` 372-380) ; **TXT 15 clés** (`device.py:1688-1713` : wss, variant, uuid,
   sslport, location, mhhid, hhsslport, hhid, bootseq, minApiVersion, **protovers =
   api_version 1.54.1** (fix L6), mdnssequence=0, vers=5, locationid, info) + clé
   `infohash` conditionnelle (VM "" → absente) ; A record `Sonos-<MAChex>.local`
   (régression casse-majuscules corrigée 22 déc., 457-463) ; PTR rdata finish `.local`
   (régression chaîne PTR→SRV corrigée, 415-422) ; réponse **toujours en unicast** au
   requêteur (498-502, comportement réel observé .214).
2. **`_smartspeaker-audio._tcp`** : même instance/hostname que `_sonos` (pas de
   logique dédiée) — pas de matrice TXT live propre dans `ENDPOINT_LIVE_REVIEW.md` §2
   (seul `_sonos._tcp` matricé) → verdict limité à la shape PTR/SRV.
3. **`_spotify-connect._tcp`** (MED-4 `6ffa7b3`) : instance `sonos<MAChex maj>` —
   GT binaire **fw34.16-37101** (`mdns_spotify_service.cxx`, FUN_100578d0/FUN_100573f0,
   MAC eth0 via SIOCGIFHWADDR 0x8927 — ⚠️ provenance corrigée 19:15 : ce binaire n'est
   PAS fw86.11) ; SRV **port 1400** (GT binaire contexte+0x48 = même champ que
   `http://%s:%d/xml/group_description.xml` ; corrélation Era fw97 live) ; TXT
   `VERSION=1.0` + `CPath=/spotifyzc` (@`0x10323e60`/`@0x10323e6c` ; fw97 divergent
   `VERSION=1` — GT binaire prioritaire selon la lignée) ; gating réel
   (FUN_10057820, 6 conditions) non modélisé → annonce inconditionnelle = comportement
   live Era observé (documenté `discovery.py:446-448`).

### Verdicts

| Élément | Verdict | Détail |
|---|---|---|
| `_sonos._tcp` PTR/SRV/A/TXT (14 clés communes) | **IDENTIQUE** | Matrice `ENDPOINT_LIVE_REVIEW.md` §2.1-2.2 + §9 ; tests `test_mdns` (`test_wire.py:157`) verts (instances, régressions .local/casse, unicast, question écho). |
| TXT `protovers` | **IDENTIQUE** (après L6 `9e095eb`) | 1.54.1 (= api_version) ; l'écart 1.44.1 (§2.3 MED-3, hardcodé device.py:737 avant fix) est **fermé** — `device.py:1701` utilise `i.api_version` avec commentaire GT réels. |
| Clé TXT `infohash` absente (+ corrélation SSDP) | **ÉCART DÉJÀ DOCUMENTÉ** | ZP+ERA la présentent (valeur omise) ; VM "" → absente ; formule inconnue (MED l.123 + l.445-449 « Différé »). |
| TTL 120 (VM) vs 10 (réels) ; ordre clés TXT | **ÉCART DÉJÀ DOCUMENTÉ** (LOW, non sémantique) | §2.3. |
| `_spotify-connect._tcp` (instance, port 1400, TXT 2 strings) | **IDENTIQUE** (GT binaire fw34.16 + corrélation fw86.0 .orig + Era live) | Strings `.orig` revérifiées par cette revue : `_spotify-connect._tcp` @`0xbd55c0`, `X-Spotify-Connect-Disabled` @`0xcafd14`, `/spotifyzc` @`0xb5f5e0`, `websocket/api` @`0xb5f5d1` ✓ ; test `test_med4_mdns` (`test_wire.py:202`) vert. |
| Gating spotify (6 conditions état interne) | **ÉCART DÉJÀ DOCUMENTÉ** | Non modélisé hors-ligne ; annonce inconditionnelle = observé live Era. |

**Bilan surface 5 : 3 services × (PTR/SRV/TXT/A) = 12 types d'enregistrements évalués →
0 écart réel non documenté.**

---

## 6. Autres surfaces

### 6.1 GENA :1400 (SUBSCRIBE/UNSUBSCRIBE/NOTIFY) — après fix L1 `9e095eb`

- SUBSCRIBE → 200 **corps vide** + `SID=uuid:<UUID>_sub<10>` compteur séquentiel
  **partagé** GENA↔WS alarmClock (`httpd.py:100-106`) + **NOTIFY immédiat** seq 1
  propertyset complet (`events.py` `notify_initial`, `_body_xml` 88-96 = corps oracle
  `gena_event_roomname.txt` à l'octet) ; UNSUBSCRIBE 200/412 (`_gena` `httpd.py:1355-1380`).
- `_props_gm` (`device.py:272-278`) : **4 props** — `GroupCoordinatorIsLocal`
  numérique « 1 »/« 0 » + `SourceAreaIds` (GT réels 20:51) ; `_props_zgt` 5 props ;
  ZGS 30 attributs même ordre que `oracle_fw86/zgs.xml` (`templates.py:144-153`).
- NOTIFY headers (`http_notify.py`) : ordre **identique** à l'fixture oracle
  (`zgt_subscribe_headers.txt` : HOST, CACHE-CONTROL max-age=1800, NTS, NT, SID, SEQ,
  CONTENT-LENGTH, CONTENT-TYPE, CONNECTION: close).
- Verdicts : **IDENTIQUE aux réels** sur le cycle complet (les écarts §7.1 de la revue
  live — corps SUBSCRIBE, SID uuid4, « true » vs « 1 », SourceAreaIds — sont **fermés
  par L1** ; l'affirmation oracle « no initial event » est contredite par les 2 réels,
  arbitrage documenté). **ÉCART DÉJÀ DOCUMENTÉ** (LOW, hérité fixture donateur) :
  guillemets ZGS bruts vs `&quot;`, `Icon` `/img/icon-ZP17.png` vs `""`,
  MinCompatibleVersion 80.0 vs 85.0-00000/96.0-00000 (§7.1 + §10 patchwork).

### 6.2 Legacy HTTP :1400 (dd, group_description, /status, /status/zp, /Support)

- `device_description.xml` : **template dérivé des fixtures** (`templates.py:73-76`,
  `_render` = substitution de tokens `#X#`) → structurellement identique à la fixture ;
  champ par champ vérifié dans `ENDPOINT_LIVE_REVIEW.md` §3.2 (« byte-identique à la
  fixture oracle après normalisation »). Les divergences avec les réels (modelNumber
  17, hardwareVersion 0x5c01, zoneType Bookshelf, featureN `:` vs `0x`, versions brutes,
  retailMode 1, icon-17.png…) = **patchwork donateur hérité**, pas régression →
  **ÉCART DÉJÀ DOCUMENTÉ** (§3.5 MED + §10 + addendum « Différé : toucher = décision
  utilisateur »).
- `group_description.xml` : **IDENTIQUE** (forme commune aux 3, §3.1 l.145).
- `/status` : **IDENTIQUE** — VM == Era octet pour octet (499 o, lien leds inclus) ;
  ZP120 (465 o, sans leds) = différence réel-réel (§3.1 l.143).
- `/status/zp` : fixture Era-like (`SoftwareDate`/`SoftwareScm` == empreinte Era) alors
  que SoftwareVersion revendique 86.11-82170 → **ÉCART DÉJÀ DOCUMENTÉ** (§3.3 + §8 MED-6
  + §10 incohérence interne assumée).
- `/Support` : stub GET → 200 `<Support/>` + POST 200 (`httpd.py:1172-1175`) —
  **MANQUE SANS GT** (non sondé par les revues live ; stub neutre, aucun impact app
  observé).
- `Server` header : `_server_hdr` (`httpd.py:93-98`) posé sur :1400 GET non-TLS,
  handshake WS 101, GENA (fix L5) ; **absent des réponses TLS :1443/:1843** = conforme
  GT réel (`_client` `httpd.py:109-188`). → **IDENTIQUE**.

### 6.3 TLS :1843 / :1443

- Certificat : structure conforme (CN=[serial], issuer Sonos Device Authentication
  Root CA — §5.1 l.253). **ÉCART DÉJÀ DOCUMENTÉ (MED)** : mTLS **non exigé** — la VM
  sert dd/status à un client sans cert client ; les réels rejettent (reset ZP /
  record-layer failure ERA) (§5.2-5.3). Différé volontaire (« risque MA/consommateurs »,
  ADDENDUM l.446-447).
- :1443 TLSv1.3 == Era (ZP TLSv1.2 = stack fw plus ancienne) — OBS.

**Bilan surface 6 : ~12 chemins + GENA + certificats évalués → 1 écart réel non
documenté : aucun (mTLS :1843 documenté et différé ; /Support sans GT).**

---

## 7. Vérification des commits réclamés (addendum `ENDPOINT_REVIEW_STATIC.md` l.315-345)

Les **10 commits réclamés existent et touchent les fichiers réclamés** (git log/show
vérifiés un à un) : `41f14aa` (MED-1, httpd.py) ✓ ; `4103f77`/`c9afce7`/`a4a58cf`/
`dcc122d` (MED-2 G1-G4, device.py + test_wire.py) ✓ ; `9e095eb` (file L, 8 fichiers
+306/−74) ✓ ; `56d353a` (MED-5, discovery.py) ✓ ; `6ffa7b3` (MED-4, discovery.py) ✓ ;
`314f565` (MED-6, httpd.py) ✓ ; `7e751ef` (provenance docs) ✓. DUALITÉ BINAIRE confirmée
par offsets : `.orig` sha c146747d… = « 86.0-67170-dev-secbuild-20250717 » ✓, route
transfer @`0xb65be4` ✓.

**Incohérences documentaires trouvées (à corriger par un autre fil — cette revue est
read-only)** :
1. **Addendum HIGH-1 « 27 actions SCPD fw86 »** : en réalité 26 dispatchées +
   GetButtonState → 401 volontaire (`device.py:876`).
2. **Addendum MED-2 « (77 actions) »** : 77 = G1+G2+G3 (29+22+26) ; le commit listé
   `dcc122d` (G4) ajoute **26 actions de plus** → total 4 commits = **103 actions**.
   Le décompte parentétique exclut G4 alors que le commit est listé.
3. **`MED2_SCPD_GAP.md` périmé en tête** : lignes 4/25/26 disent encore G4 « à faire »
   (état 21:40) alors que `dcc122d` est commité, que le §G4 (l.193) et la conclusion
   (l.269 « MED-2 terminé ») le décrivent, et que `test_med2_g4` existe
   (`test_wire.py:721`) — document **internement incohérent**.
4. **Commentaire MED-1 `httpd.py:50-63`** : prétend que ZoneGroupTopology « garde sa
   branche GT dédiée » en WS — elle n'existe qu'en REST (`httpd.py:1272/1292/1307`).
5. **`API_V1.md` §2.5** : revue des 3 clés `versions` périmée vs observation .214
   (4 clés, re-sonde 21:00).
6. **GetButtonState absent des tables MED2** : seul tracé en commentaire de code
   (`device.py:873-875`) — à répertorier dans `MED2_SCPD_GAP.md` (§ « points sans GT »).

**Tests (autorisés, exécutés 21:34 depuis `sonosvm/`)** : `test_wire.py` **263 PASS /
0 fail** (exit 0) ; `test_websocket.py` **ALL OK** (blocs facade REST v1, SOAP Device
fw86, GENA L1, handshake — exit 0) ; `test_group_two_instances.py` **0 fail** (exit 0) ;
`test_hwptp.py` **OK** (exit 0). `test_app_loopback.py` : **non exécuté** (interdit —
lie 1900/5353, conflit avec le serve live). Aucun port 1400/1443/1843/1900/5353 lié par
cette revue.

---

## 8. VERDICT GLOBAL

### « 100 % des endpoints sont-ils identiques au GT ? » — **NON. Réponse : PARTIEL.**

L'immense majorité des endpoints est **identique au GT** (203/204 actions SCPD, 23/23 ST
SSDP, 3/3 services mDNS, 4 familles REST, cycle GENA complet après L1, ~33 commandes WS
après L1-L10), et **chaque écart connu est tracé dans docs/**. Il reste :

**1 écart réel avec GT disponible (le seul à corriger)** :
- **WS `settings.getPlayerSettings` : clé `bluetoothPolicy` absente** — le vrai ZP120
  fw86.10 l'émet (GT partielle : présence confirmée, valeur tronquée en capture ;
  `httpd.py:628-633` omet la clé sur une rationale matériel contredite par le GT).

**Écarts réels « sans GT » ou GT d'existence seule (tolérés, mais à connaître)** :
- SOAP `DeviceProperties.GetButtonState` → 401 (SCPD déclaré, aucun GT runtime) —
  **MANQUE SANS GT**, mal documenté (code uniquement).
- REST : ~421 routes binaires fw86.0 non servies dont 5 identifiées en strings
  (C.3 : getRestrictedAdminSettings, getTimeZoneInfo, getRelativeTime,
  getZoneDefinition, unjoinZone) — GT d'existence seule, forme de réponse inconnue ;
  HIGH-3 PARTIEL documenté.
- WS : MED-7 (~50 namespaces au silence `return []`) + silences
  musicServiceAccounts/portableSurrounds — sans GT de forme, tolérés par l'app.
- SSDP/mDNS : valeur `infohash` jamais émise (formule inconnue, gate conservée).
- :1843 : mTLS non exigé (GT réel = rejet ; différé volontaire, risque consommateur).
- WS `upnpZoneGroupTopology` : aucune branche (sans GT d'appel WS capturé) +
  commentaire de code inexact.

**Divergences documentées LOW/héritées fixture (non régressions, décision utilisateur)** :
patchwork identité dd//status-zp vs REST-WS (§10 revue live), format temps `0:00:00`
(GT réels) vs oracle padded, leniency chemins SOAP, 404 len 0, TTL mDNS, unicast
M-SEARCH, SpeakerGroup shortcut VM, `partial` en sus, guillemets ZGS.

### Tableau récapitulatif final

| Surface | Inventaire | Identiques | Écarts documentés | Manques sans GT | Manques AVEC GT |
|---|---|---|---|---|---|
| SOAP :1400 | 204 actions / 16 services / 15 handlers | 203 actions + enveloppes oracle | leniency, XML decl, format temps (GT concurrentes) | **GetButtonState (1)** | 0 |
| WS /websocket/api | 4 subscribes + 14 upnp\* ns + ~15 commandes muse | ~31 (après 9e095eb + file L) | MED-7, silences, BGCAS shortcut, #5/#7 | getProtectedAdminSettings, upnpZGT-WS | **bluetoothPolicy (1)** |
| REST /api/v1 | 4 familles + ~12 chemins | info, façade, registration, transfer (MED-6) | ~421 routes (C.3 : 5 en strings), 404 len | — | 0 (GT existence seule → documenté) |
| SSDP :1900 | 23 ST GT + SpeakerGroup | 23/23 ST + format réponse | unicast, SpeakerGroup, infohash valeur | infohash (formule) | 0 |
| mDNS :5353 | 3 services × 4 types RR | _sonos (14 clés TXT), spotify (GT binaire fw34.16) | TTL, ordre, protovers fermé par L6 | infohash TXT | 0 |
| GENA :1400 | SUBSCRIBE/NOTIFY/UNSUBSCRIBE + 4 propertysets | cycle complet (L1) + headers oracle | ZGS bruts/Icon/MinCompat (hérité) | — | 0 |
| Legacy :1400 + TLS | dd, gd, /status, /status/zp, /Support, :1843, Server hdr | gd, /status (==Era octet), Server hdr | dd patchwork donateur, /status/zp Era-like, mTLS 1843 | /Support (stub) | 0 |

### Compte d'éléments vérifiés

**≈ 315 éléments** : 212 actions SCPD (204 + 8 HTControl) + 24 ST SSDP + 12 enregistrements
mDNS + ~33 éléments WS (4 subscribes + 14 ns upnp + 15 commandes muse) + ~12 chemins REST
+ ~12 chemins legacy/TLS/headers + cycle GENA (3 verbes + 4 propertysets) + 10 commits +
4 suites de tests (263 PASS wire + WS/group/hwptp ALL OK).

### Conclusion opérationnelle

- **Aucune régression** détectée par cette revue : tout ce que les docs réclament
  (commits, fixes L1-L10, MED-1..6) est réellement dans l'arbre à `7e751ef`.
- **Un seul correctif endpoint justifié par une GT** : émettre `bluetoothPolicy` dans
  `getPlayerSettings` (valeur GT inconnue → à capter avant d'émettre, sinon présence
  seule avec valeur neutre documentée).
- **6 incohérences documentaires** à réaligner (§7 ci-dessus) — aucune ne change le
  comportement servi.
- Le serve live pid **1643172 tourne toujours sur `3973c75` (12 commits en retard)** —
  redéploiement intentionnel à faire (hors périmètre de cette revue read-only ; NE PAS
  tuer en dehors d'un redéploiement planifié).

*Rien n'est inventé : toute valeur inconnue est marquée UNKNOWN/sans GT. Aucune valeur
sensible (HHID, clés, JWT, locationId, auid, WEPKey) n'est reproduite dans ce fichier.
Aucun code modifié, aucun commit, aucun réseau.*