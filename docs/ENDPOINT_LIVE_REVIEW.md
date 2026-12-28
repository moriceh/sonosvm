# ENDPOINT_LIVE_REVIEW — Revue LIVE des endpoints : VM vs ZP120 vs Era 100

**Date des sondes : 2026-12-22, 20:47 → 20:52 CET** (`date` fait foi ; horodatages réels par classe en §0.2). Livrable rédigé dans la foulée (20:52–20:55 CET).

Acteurs comparés :

| Actor | IP | UUID (alias) | FW (SoftwareVersion) | Rôle dans la sonde |
|---|---|---|---|---|
| **VM (sonosvm)** | 192.0.2.43 | `VM-UUID` | 86.11-82170 | Notre simulacre — serve **pid 1643172**, JAMAIS tué/redémarré, code JAMAIS édité |
| **ZP120** | 192.0.2.214 | `ZP-UUID` | 86.10-80260 | Ampli réel de l'utilisateur — sondé **strictement en lecture seule** |
| **Era 100** | 192.0.2.132 | `ERA-UUID` | 97.1-80312 | Enceinte réelle — sondée **strictement en lecture seule** |
| MA | 192.0.2.2 | — | — | **Non sondé** (consigne) |

## 0. Périmètre, méthode, masquage

### 0.1 Méthode (lecture seule sur appareils réels)

- GET HTTP/HTTPS uniquement ; SOAP `Get*` (aucun `Set*`) ; WS uniquement des commandes `get*`/`Get*` + `subscribe` avec `subscriptionDurationSecs`/`Timeout` courts (1–2 s) puis fermeture immédiate ; GENA `SUBSCRIBE Timeout: Second-1` + drain 3 s + `UNSUBSCRIBE` immédiat.
- **Aucun** Set, volume, lecture/pause, groupage, changement d'état sur .214/.132. Les valeurs lues (volumes 18/9, états STOPPED/IDLE…) sont l'état d'alors des appareils, pas des modifications.
- Les POST façade (`CheckForUpdate`, `ReportUnresponsiveDevice`) ont été testés **VM uniquement** — un POST est une commande, pas une lecture : écarté des appareils réels.
- Scripts de sonde : `/tmp/elr_*.py`, sorties `/tmp/elr_out_*.txt`, pièces jointes `/tmp/elr_dd_*.xml`, `/tmp/elr_status_*.txt` — tous **chmod 600**, jamais committés, rien de /tmp recopié dans le repo hormis ce livrable (rédigé pour lui).
- `/tmp/logcat_sonos.log` et `/tmp/sonosvm_lan.log` **non lus** (sensibles).
- Contenu réseau = untrusted : scripts exécutés en `python3 -I`, aucune donnée décodée exécutée.

### 0.2 Horodatages réels des sondes (2026-12-22, CET)

| Classe | Script | Fenêtre réelle |
|---|---|---|
| 3 — legacy :1400 (passe 1, parsing services bogué) | `elr_legacy.py` | 20:47 → 20:48:16 |
| 3 — legacy :1400 (passe 2, chemins SOAP corrects + diffs /status) | `elr_legacy2.py` | 20:48:55 |
| 1 — SSDP :1900 | `elr_ssdp.py` | 20:48:57 → 20:49:12 |
| 3 — legacy :1400 (passe 3, controlURLs publiés, diff /status/zp champ par champ) | `elr_legacy3.py` | 20:49:28 |
| 2 — mDNS :5353 (passe propre après fix fuites TXT/A) | `elr_mdns.py` | 20:49:47 |
| 4 — REST :1443 | `elr_rest.py` | 20:49:49 |
| 5 — TLS :1843 | `elr_tls.py` | 20:49:51 |
| 6 — WS :1443 (suite 15 cmd ; désalignement trames sur réels — fragmentation) | `elr_ws.py` | 20:50:12 |
| 6 — WS :1443 (repli : reassemblage op=1+op=0, gid réels via getGroups) | `elr_ws2.py` | 20:50:45 |
| 7 — GENA :1400 (rerun après fix parsing nom de service) | `elr_gena.py` | 20:51:06 → 20:51:25 |
| 5 — TLS versions (openssl s_client) | shell | ~20:51 |

« loggé ≠ livré » : chaque réponse citée ici a été vérifiée comme réellement livrée (code HTTP + taille de corps > 0 + exit 0 des sondes). Les formes exactes ci-dessous sont celles reçues sur le fil, redactées.

### 0.3 Légende de masquage (impérative — livrable ET sorties)

- `[hhid-muse]` : HHID du foyer (préfixe « Sonos » + alphanumériques, valeur omise), y compris `X-RINCON-HOUSEHOLD`, `HOUSEHOLD.SMARTSPEAKER.AUDIO`, TXT mDNS `hhid=`/`mhhid=`.
- `[locid]` : locationId réel (`lc_…`, TXT `locationid=`, `LOCATION.SMARTSPEAKER.AUDIO`).
- `VM-UUID` / `ZP-UUID` / `ERA-UUID` : playerIds RINCON réels aliasés. `[rincon-ext]` : UUID d'un membre du foyer non sondé (apparaît encode en base64 dans certains corps — non reproduit).
- `[nom]` : noms de pièces ; `[nom-foyer]` : nom du foyer ; `[serial]`/`[mac]` : numéros de série/MAC ; `Sonos-[serial].local` : hôte mDNS.
- Jeton public WS `123e4567-…` non reproduit (pas un secret, copie inutile). JWT/apikey : aucun observé dans les sorties livrées.
- Valeurs corrélant l'appareil non reproduites en clair : `X-SONOS-INFOHASH`/TXT `infohash` (43 car. base64url), `version` de `getShares`, `previousItemId`, `SerialNumber` — forme décrite, valeur omise.

---

## 1. Classe SSDP — :1900 M-SEARCH

Sonde : M-SEARCH unicast (`ST: urn:schemas-upnp-org:device:ZonePlayer:1`) vers les 3 IP, puis multicast (`ZonePlayer:1`, `ssdp:all`, `upnp:rootdevice`).

### 1.1 Matrice réponse (unicast + multicast `ZonePlayer:1`)

| Header | VM .43 | ZP120 .214 | ERA .132 |
|---|---|---|---|
| Réponse au M-SEARCH **unicast** | **OUI** (1 réponse) | **AUCUNE** (0) | **AUCUNE** (0) |
| `CACHE-CONTROL` | `max-age=1800` | `max-age = 1800` | `max-age = 1800` |
| `EXT` | **absent** | présent (vide) | présent (vide) |
| `SERVER` | `Linux UPnP/1.0 Sonos/86.11-82170 (ZP120)` | `Linux UPnP/1.0 Sonos/86.10-80260 (ZP120)` | `Linux UPnP/1.0 Sonos/97.1-80312 (ZPS57)` |
| `ST` / `USN` | `urn:…:device:ZonePlayer:1` / `uuid:VM-UUID::urn:…:ZonePlayer:1` | idem shape (`ZP-UUID`) | idem shape (`ERA-UUID`) |
| `LOCATION` | `http://192.0.2.43:1400/xml/device_description.xml` | idem shape (.214) | idem shape (.132) |
| `BOOTID.UPNP.ORG` / `CONFIGID.UPNP.ORG` | 29 / **CONFIGID: 1 présent** | 353 / **absent** | 25 / **absent** |
| `X-RINCON-HOUSEHOLD` | `[hhid-muse]` | `[hhid-muse]` | `[hhid-muse]` |
| `X-RINCON-BOOTSEQ` | 29 | 353 | 25 |
| `X-RINCON-VARIANT` | 1 | 1 | 1 |
| `HOUSEHOLD.SMARTSPEAKER.AUDIO` | `[hhid-muse]` | `[hhid-muse]` | `[hhid-muse]` |
| `LOCATION.SMARTSPEAKER.AUDIO` | `[locid]` | `[locid]` | `[locid]` |
| `SECURELOCATION.UPNP.ORG` | `https://192.0.2.43:1443/xml/device_description.xml` | idem shape | idem shape |
| `X-SONOS-HHSECURELOCATION` | `https://192.0.2.43:1843/xml/device_description.xml` | idem shape | idem shape |
| `X-SONOS-INFOHASH` | **ABSENT** | présent (43 car. base64url, valeur omise) | présent (43 car., valeur omise) |

### 1.2 ST annoncés en multicast `ssdp:all` (snapshot unique, fenêtre ~3 s)

- **VM — 4 ST** : `upnp:rootdevice`, `uuid:VM-UUID`, `urn:…:device:ZonePlayer:1`, **`urn:smartspeaker-audio:service:SpeakerGroup:1`** (en-têtes propres : `GROUPINFO.SMARTSPEAKER.AUDIO: gc=1; gid=VM-UUID:1; gname="[nom]"`, `WEBSOCK.SMARTSPEAKER.AUDIO: wss://192.0.2.43:1443/websocket/api`, `APIVER.SMARTSPEAKER.AUDIO: 1.54.1`, `MINAPIVER…: 1.1.0`, `LOCATION: …/xml/group_description.xml`).
- **ZP120 — 22 ST distincts** (23 entrées : `ConnectionManager:1` ×2 MS+MR, même URN ; table VM : 23) : `uuid:ZP-UUID`, `ZonePlayer:1`, `upnp:rootdevice`, `uuid:ZP-UUID_MS`, `urn:…:device:MediaServer:1`, `uuid:ZP-UUID_MR`, `urn:…:device:MediaRenderer:1`, + services : `AlarmClock:1`, `MusicServices:1`, `AudioIn:1`, `DeviceProperties:1`, `SystemProperties:1`, `ZoneGroupTopology:1`, `GroupManagement:1`, **`urn:schemas-tencent-com:service:QPlay:1`**, `ContentDirectory:1`(MS), `ConnectionManager:1`(MS), `RenderingControl:1`, `ConnectionManager:1`(MR), `AVTransport:1`(MR), `Queue:1`(MR), `GroupRenderingControl:1`(MR), `VirtualLineIn:1`(MR).
- **ERA — 22 ST distincts** : même peigne que ZP120 (`ERA-UUID*`, `MediaServer:1`, `QPlay:1` inclus).

Remarques : les en-têtes Sonos (`X-RINCON-*`, `*.SMARTSPEAKER.AUDIO`, `SECURELOCATION`, `X-SONOS-HHSECURELOCATION`) accompagnent **chaque** ST répondu par les réels (y compris `upnp:rootdevice`) ; côté VM ils accompagnent `uuid:`, `ZonePlayer:1` et `SpeakerGroup:1` mais **pas** la réponse `upnp:rootdevice`. Les appareils réels **servent** `/xml/group_description.xml` (§3) mais ne l'ont **pas advertise** en `SpeakerGroup:1` pendant la fenêtre — annonce possiblement périodique/événementielle hors snapshot (caveat).

### 1.3 Divergences VM

| Pri | Écart |
|---|---|
| MED | `X-SONOS-INFOHASH` absent de la réponse SSDP (présent chez les 2 réels ; idem TXT mDNS §2). |
| MED | Aucune annonce ST de niveau **service** ni sous-périphériques `_MS`/`_MR` (4 ST vs 21 chez les réels). Un découverte par ST service (AlarmClock, ZoneGroupTopology, QPlay…) ne voit pas la VM. |
| LOW | VM répond au M-SEARCH **unicast** ; les réels n'y répondent pas (0). La VM est plus conforme UPnP que le réel — pas d'impact app observé. |
| LOW | `EXT:` absent ; `CONFIGID.UPNP.ORG: 1` présent côté VM seulement ; `max-age=1800` (VM) vs `max-age = 1800` (réel) ; ordre des en-têtes différent. |
| LOW | Réponse `upnp:rootdevice` de la VM sans les en-têtes Sonos que les réels mettent sur chaque ST. |
| OBS | VM annonce `SpeakerGroup:1` (GROUPINFO/WEBSOCK/APIVER 1.54.1) — non observé sur les réels dans la fenêtre (cf. §1.2 caveat). |

---

## 2. Classe mDNS — :5353 `_sonos._tcp.local`

Sonde : DNS brut (PTR/SRV/TXT/A, décodage compression), requêtes unicast vers les 3 IP + multicast. Passe propre 20:49:47 (une première passe ~20:49 a fuité `hhid=`/`locationid=`/enregistrement A — corrigée au redacteur, relancée, 0 fuite vérifiée par grep).

### 2.1 Matrice

| Élément | VM .43 | ZP120 .214 | ERA .132 |
|---|---|---|---|
| PTR instance | `VM-UUID@[nom]._sonos._tcp.local`, **ttl=120** | `ZP-UUID@[nom]…`, ttl=10 | `ERA-UUID@[nom]…`, ttl=10 |
| PTR multicast (fenêtre 3 s) | instance VM vue (ttl 120) | non re-captée dans la fenêtre | non re-captée dans la fenêtre |
| SRV | `pri=0 wt=0 port=1443 target=Sonos-[serial].local`, ttl=120 | idem, ttl=10 | idem, ttl=10 |
| A (`Sonos-[serial].local`) | 192.0.2.43 (ttl 120) | 192.0.2.214 (ttl 10) | 192.0.2.132 (ttl 10) |

### 2.2 TXT — clés observées

- **VM (15 clés)** : `wss=/websocket/api`, `variant=1`, `uuid=VM-UUID`, `sslport=1443`, `location=http://192.0.2.43:1400/xml/device_description.xml`, `mhhid=[hhid-muse]`, `hhsslport=1843`, `hhid=[hhid-muse]`, `bootseq=29`, `minApiVersion=1.1.0`, **`protovers=1.44.1`**, `mdnssequence=0`, `vers=5`, `locationid=[locid]`, `info=/api/v1/players/VM-UUID/info`.
- **ZP120 (16 clés)** : mêmes clés que VM **plus `infohash=…`** (43 car. base64url, omise) ; `protovers=1.54.1` ; `bootseq=353`.
- **ERA (17 clés)** : mêmes que ZP **plus `hpctrlport=8000`** ; `protovers=1.54.1` ; `bootseq=25` ; ordre des clés différent (non sémantique).

### 2.3 Divergences VM

| Pri | Écart |
|---|---|
| MED | `protovers=1.44.1` (VM) vs `1.54.1` (2 réels). Hardcodé `device.py:737` (commentaire « capture 24 fév., fw donateur 86.11 »). **Incohérence interne VM** : sa propre annonce SSDP `SpeakerGroup` met `APIVER 1.54.1` et son REST/WS `apiVersion=1.54.1`. |
| MED | Clé `infohash` absente (ZP+ERA la présentent ; corrélé au `X-SONOS-INFOHASH` SSDP §1.3). |
| LOW | TTL 120 (VM) vs 10 (réels) — fraîcheur de cache divergente, pas d'impact apparent. |
| LOW | Ordre des clés TXT différent (non sémantique). |
| OBS | `hpctrlport` absent VM/ZP : propre à l'Era (`headphoneControlPort=8000` dans son dd §3) — pas un écart VM. |

---

## 3. Classe legacy HTTP — :1400

### 3.1 Matrice GET

| Chemin | VM .43 | ZP120 .214 | ERA .132 |
|---|---|---|---|
| `/xml/device_description.xml` | 200, `text/xml; charset=utf-8`, 9832 o, **Server absent** | 200, `text/xml`, 10022 o, `Server: Linux UPnP/1.0 Sonos/86.10-80260 (ZP120)` | 200, `text/xml`, 10014 o, `Server: … 97.1-80312 (ZPS57)` |
| `/device_description.xml` | 404, len **0** | 404, len **97** (HTML) | 404, len 97 |
| `/status` | 200 HTML, **499 o** — lien `/status/leds` **présent** | 200 HTML, 465 o — lien `/status/leds` **absent** | 200 HTML, **499 o — identique à VM** (lien leds présent) |
| `/status/zp` | 200 XML, 1541 o | 200 XML, 1397 o | 200 XML, 1552 o |
| `/status.php` | 404, len 0 | 404, len 97 | 404, len 97 |
| `/xml/group_description.xml` | 200, 826 o | 200, 830 o | 200, 829 o |

`/status` : menu « Diagnostics » — liens `/status/{enetports,leds,wireless,zp,VERSION,proc/ath_rincon/status,ifconfig,showstp}`. **VM == ERA octet pour octet** (499 o, leds inclus) ; ZP120 (465 o) n'a pas le lien `leds` — c'est une différence **réel-réel**, pas un écart VM.

`/xml/group_description.xml` (les 3) : même forme — `deviceType urn:smartspeaker-audio:device:SpeakerGroup:1`, `friendlyName [nom/serial]`, `manufacturer SONOS`, `UDN uuid:<UUID>`, `apiVersion 1.54.1`, `minApiVersion 1.1.0`, service SpeakerGroup avec `controlURL/eventSubURL/SCPDURL = /ssdp/notfound`. **Conforme.**

### 3.2 device_description.xml — champs clés (forme exacte redactée)

| Champ | VM (= fixture `oracle_fw86`, identique octet à octet après normalisation) | ZP120 | ERA |
|---|---|---|---|
| `deviceType` | `urn:schemas-upnp-org:device:ZonePlayer:1` | idem | idem |
| `friendlyName` | `192.0.2.43 - Sonos Connect:Amp - VM-UUID` | `192.0.2.214 - Sonos Connect:Amp - ZP-UUID` | `192.0.2.132 - Sonos Era 100 - ERA-UUID` |
| `modelName` / `modelDescription` | `Sonos Connect:Amp` | `Sonos Connect:Amp` | `Sonos Era 100` |
| **`modelNumber`** | **`17`** | `ZP120` | `S57` |
| **`hardwareVersion`** | **`0x5c01`** | `1.17.3.1-2.1` | `1.49.1.4-2.1` |
| `softwareVersion` | `86.11-82170` | `86.10-80260` | `97.1-80312` |
| **`displayVersion`** | **`86.11`** | `17.2.7` | `18.8` |
| `extraVersion` | (vide) | `OTP: 1.1.1(1-17-3-2.1)` | (vide) |
| **`minCompatibleVersion`** | **`80.0`** | `85.0-00000` | `96.0-00000` |
| **`legacyCompatibleVersion`** | **`58.1`** | `58.0-00000` | `58.0-00000` |
| `apiVersion` / `minApiVersion` | `1.54.1` / `1.1.0` | idem | idem |
| **`zoneType`** | **`Bookshelf`** (chaîne) | `3` (numérique) | `58` (numérique) |
| **`retailMode`** | **`1`** | `0` | `0` |
| **`feature1..4`** | listes décimales `:` (`74:90:150:178:180`, `200:211:212:213:214`, `215:…:222`, `223:224`) | hex `0x…` (`0x05000001`, `0x00006172`, `0x000b3071`, `0x00000000`) | hex `0x…` |
| **`versions`** | **valeurs brutes** : `<audioTxProtocol>4.1,4.2,4.3,4.4,4.5</audioTxProtocol>`, `<htAudioTxProtocol>1.0,2.0,2.1</htAudioTxProtocol>`, `<controlAPI>1</controlAPI>`, `<trueplaySDK>3.9.0</trueplaySDK>` | **enfants `<version>`** : audioTxProtocol `3`, htAudioTxProtocol `7`, controlAPI `1.54.1`, trueplaySDK `6` | idem ZP + controlAPI **`3.7.3` et `1.54.1`** (2 valeurs) |
| `icon`/`url` | `/img/icon-17.png` | `/img/icon-ZP120.png` | `/img/icon-S57.png` |
| `ampOnTime` / `internalSpeakerSize` / `flash` / `memory` | `0` / `40` / `256` / `128` | `425` / `-1` / `64` / `64` | `140` / `12` / `8192` / `2048` |
| `nsVersion` | (vide) | `42` | `42` |
| `serialNum` | hex continu + suffixe lettre (`[serial]G`, forme masquée) | format tireté type MAC + suffixe (`[serial]:9`, masqué) | tireté + suffixe (`[serial]:3`, masqué) |
| `MACAddress` / `UDN` | `[mac]` / `uuid:VM-UUID` (+ `_MS`, `_MR`) | `[mac]` / `uuid:ZP-UUID` (+ `_MS`, `_MR`) | `[mac]` / `uuid:ERA-UUID` (+ `_MS`, `_MR`) |
| `swGen` / `seriesid` / `variant` | `2` / `C100` / `1` | `2` / `C100` / `1` | `2` / `A200` / `1` |
| `SSLPort` / `securehhSSLPort` | `1443` / `1843` | idem | idem |
| service QPlay | présent (`urn:schemas-tencent-com:service:QPlay:1`) **mais sans tag `qq:X_QPlay_SoftwareCapability`** | présent **+ `qq:X_QPlay_SoftwareCapability`** | présent + tag |
| `headphoneControlPort` | absent | absent | `8000` (propre Era) |
| services (15) | AVTransport, AlarmClock, AudioIn, ConnectionManager, ContentDirectory, DeviceProperties, GroupManagement, GroupRenderingControl, MusicServices, QPlay, Queue, RenderingControl, SystemProperties, VirtualLineIn, ZoneGroupTopology | **identiques** | **identiques** |

**Fait structurel** : le dd VM est **byte-identique à la fixture `fixtures/oracle_fw86/device_description.xml`** (tous champs vérifiés). Toutes les divergences du tableau sont **héritées de la capture donateur fw 86.11** (modèle « 17 »), pas introduites par du code VM récent.

### 3.3 /status/zp — diff champ par champ (valeurs normalisées, 20:49:28)

Divergents VM/ZP/ERA (extrait) :

- VM **aligné sur ERA** (fixture Era-like) : `HardwareVersion 1.49.1.4-2.1`, `HwFlags 0x30`, `MDP2Ver 5`, `MDP3Ver 2`, `MfgLocation 11`, `SoftwareDate 2026-08-31 19:20:37.284322`, `SoftwareScm d5c75ed5c78`, plus `AllowlistBuild 0x0`, `AuthFlags 0x0`, `FuseCfg OK`, `ProdUnit 1`, `RelBuild 1`, `RevokeFuse 0x1`, `SwFeatures 0x0` (présents VM==ERA, **absents ZP**).
- ZP seul : `ExtraInfo OTP: 1.1.1(1-17-3-2.1)`, `HwFeatures 0x20` (VM/ERA vides/`0x0`).
- Communes aux 3 mais divergentes (attendu, identité) : `SoftwareVersion` (86.11-82170 / 86.10-80260 / 97.1-80312), `MinCompatibleVersion` (80.0 / 85.0-00000 / 96.0-00000), `LegacyCompatibleVersion` (58.1 / 58.0-00000 / 58.0-00000), `SeriesID` (C100 / C100 / A200), `ZoneName` ([nom]×3, masqués).
- 19 tags présents aux 3 (identité normalisée : `LocalUID`, `SerialNumber`, `MACAddress`, `IPAddress`, `LocationId`, `HouseholdControlID`, `ZoneIcon`, `Variant`, `SWGen`, `BuildType`, `Configuration`, `Copyright`, `DateCode`, `DspVersion`, `GeneralFlags`, `HHSwgenState`, `HTAudioInCode`, `HTSNKPipelineVer`, `IdxTrk`).
- Structure commune : `<?xml-stylesheet … href="/xml/review.xsl"?>` + `<ZPSupportInfo><ZPInfo>` — conforme.

### 3.4 SOAP :1400 (chemins publiés `/MediaRenderer/<Svc>/Control`, passe 3 — 20:49:28)

| Action | VM | ZP120 | ERA |
|---|---|---|---|
| `RenderingControl#GetVolume` | 200 `<CurrentVolume>25</CurrentVolume>` | 200 `18` | 200 `9` |
| `AVTransport#GetTransportInfo` | 200 `STOPPED`/`OK`/`1` | idem | idem |
| `AVTransport#GetPositionInfo` | 200 `Track 1`, `00:00:00`, `AbsTime 00:00:00` | 200 `Track 0`, `0:00:00`, **`AbsTime NOT_IMPLEMENTED`** | 200 `Track 1`, `0:00:00`, `TrackMetaData DIDL-Lite…` |
| `ZoneGroupTopology#GetZoneGroupState` | 200, 1 groupe (`VM-UUID:1`), `Icon="/img/icon-ZP17.png"`, `MinCompatibleVersion="80.0"`, guillemets bruts | 200, **2 groupes** (maison), `Icon=""`, `85.0-00000`, `&quot;` | 200, 2 groupes, `96.0-00000`, `&quot;` |

- Les 3 publient les **mêmes 15 services** ; formes d'enveloppe SOAP identiques.
- **VM ajoute la déclaration XML** `<?xml version="1.0" encoding="utf-8"?>` ; les réels l'omettent.
- **Leniency chemin** : la VM accepte `/MediaRenderer/<Svc>/Control` (publié) **et** `/<Svc>/Control` (non publié → 200) ; les réels renvoient **405** sur le chemin non publié (corps HTML 97 o). La VM est plus permissive.
- Format temps : VM `00:00:00` vs réel `0:00:00` (heure sans zéro leading).

### 3.5 Divergences VM (classe 3)

| Pri | Écart |
|---|---|
| MED | **`Server` header absent** sur les GET :1400 (les réels le mettent : `Linux UPnP/1.0 Sonos/<fw> (<model>)`). La VM le possède pourtant — elle s'en sert en SSDP et en handshake WS réel (§1.1, §6) mais pas ici. |
| MED | dd : patchwork donateur (`modelNumber 17`, `hardwareVersion 0x5c01`, `zoneType Bookshelf`, `featureN` en `:` vs `0x`, `versions` en valeurs brutes vs `<version>`, `displayVersion 86.11`, `minCompatibleVersion 80.0`/`58.1`, `retailMode 1`, `icon-17.png`) — **incohérent avec l'identité ZP120 revendiquée en REST/WS** (§4, §6, §10). |
| MED | `displayVersion 86.11` (dd) vs `DisplaySoftwareVersion 86.11-82170` (WS §6) — incohérence interne ; chez les réels `displayVersion` == `DisplaySoftwareVersion` (17.2.7 / 18.8). |
| MED | `/status/zp` : fixture Era-like (cf. §3.3) alors que `SoftwareVersion` revendique 86.11-82170 ; `SoftwareDate`/`SoftwareScm` == empreinte Era. |
| LOW | 404 : VM len 0 vs réel 97 o (HTML) ; `text/xml; charset=utf-8` (VM) vs `text/xml` (réel). |
| LOW | Déclaration XML présente dans les réponses SOAP VM (réel absent). |
| LOW | `GetPositionInfo` : `00:00:00` vs `0:00:00` ; `AbsTime 00:00:00` vs `NOT_IMPLEMENTED` (ZP) ; `Track` 1/0/1 (état). |
| OBS | `/status` : VM==ERA (lien leds) ; ZP sans — réel-réel. Leniency chemin SOAP (VM plus permissive). `QPlay` sans tag `qq:X_QPlay_SoftwareCapability`. |

---

## 4. Classe REST — :1443 (UPnP-over-JSON + façade)

### 4.1 Matrice GET

| Chemin | VM .43 | ZP120 .214 | ERA .132 |
|---|---|---|---|
| `/api/v1/players/<uuid>/info` | 200, `application/json`, **1081 o** | 200, **sans Content-Type**, 1926 o | 200, sans CT, 2504 o |
| `/api/v1/players/local/info` | 200 — **identique à `info`** | identique à son `info` | identique à son `info` |
| `/api/v1/players/<uuid>/devices/registration` | 200 `{"_objectType": "RegistrationState", "deviceId": "[serial]", "regStatus": "OK", "regState": "SECURE_REGISTERED"}` | idem (JSON compact) | idem |

### 4.2 `discoveryInfo` — diff de schéma (keytree)

- Clés **uniquement VM** : `[]`. Clés **uniquement réels** : `device.deviceFeatures`, `device.deviceFeatures.[]._objectType`, `device.deviceFeatures.[].name` — **ZP120 : 18 features ; ERA : 24+** (noms masqués, forme `[{"_objectType": "feature", "name": "…"}]`).
- Le commentaire `httpd.py:281` prétend « .214 ground truth fw86 **sans** deviceFeatures » — **CONTREDIT par la sonde live** : .214 (fw 86.10) renvoie bien 18 `deviceFeatures`.
- Reste identique aux 3 : `device.{_objectType, apiVersion, capabilities, color, deviceId, hwVersion, id, minApiVersion, model, modelDisplayName, name, quarantineReasons, serialNumber, softwareVersion, swGen, versions, websocketUrl}`, `householdId`, `locationId`, `playerId`, `deviceId`, `groupId`, `restUrl`, `websocketUrl`, `allowGuestAccess`, `credentialTypeAllowed`.
- Valeurs VM : `model ZP120`, `modelDisplayName Connect:Amp`, `hwVersion 1.17.3.1-2.1`, `softwareVersion 86.11-82170`, `serialNumber [serial]:G`, `capabilities [PLAYBACK, CLOUD, LINE_IN, AUDIO_CLIP]`, `versions {_objectType: sdkVersions, controlAPI: ["1.54.1"], trueplaySDK: ["6"], audioTxProtocol: [3], htAudioTxProtocol: [7]}`, `groupId VM-UUID:1`, `restUrl https://192.0.2.43:1443/api`, `allowGuestAccess true`, `credentialTypeAllowed API_KEY`. (ERA : `model S57`, capabilities +`AIRPLAY, VOICE, MICROPHONE_SWITCH, SVC`, `controlAPI ["1.54.1","3.7.3"]`.)

### 4.3 POST façade (VM uniquement)

- `CheckForUpdate` → 200 `{"_objectType": "upnpResponse", "result": 0, "parameters": [{"_objectType": "upnpParameter", "secure": false, "name": "UpdateItem", "value": "<UpdateItem xmlns=\"urn:schemas-rinconnetworks-com:update-1-0\" Type=\"Software\" Version=\"86.11-82170\" UpdateURL=\"\" DownloadSize=\"0\" ManifestURL=\"\" Swgen=\"2\" LatestSwgen=\"2\" ManifestRevision=\"\"/>"}]}`
- `ReportUnresponsiveDevice` → 200 `{"_objectType": "upnpResponse", "result": 0, "parameters": []}`

### 4.4 Divergences VM (classe 4)

| Pri | Écart |
|---|---|
| MED | `device.deviceFeatures` absent du `discoveryInfo` (18/24+ chez les réels) + commentaire de code factuellement erroné (`httpd.py:281`). |
| LOW | `Content-Type: application/json` envoyé par VM, absent chez les réels (inoffensif, plus correct). |
| LOW | JSON espacé VM (`{"_objectType": …}`) vs compact réel (`{"_objectType":…}`). |
| OBS | `serialNumber` VM porte un suffixe `:G` absent des réels (forme masquée §3.2). |

---

## 5. Classe TLS — :1843 (port household sécurisé)

### 5.1 Certificats (openssl s_client + GET python, ~20:49:51 / 20:51)

Les 3 : `subject=CN=[serial], DC=prod, OU=Sonos Devices, O=Sonos, Inc, L=Santa Barbara, ST=California, C=US` ; `issuer=… CN=Sonos Device Authentication Root CA`. Validités : VM 7 nov 2026 → 25 mai 2027 ; ZP 3 fév → 7 mar 2027 ; ERA 5 fév → 25 fév 2027. **Structure conforme.**

### 5.2 GET sans certiat client

| Path | VM .43 | ZP120 .214 | ERA .132 |
|---|---|---|---|
| `/xml/device_description.xml` | TLSv1.3 `TLS_AES_256_GCM_SHA384` → **HTTP 200** (9832 o, dd servi) | `ConnectionResetError [Errno 104]` | `SSLError RECORD_LAYER_FAILURE` |
| `/device_description.xml` | 404 len 0 | reset | record-layer failure |
| `/status` | 200 (499 o) | reset | record-layer failure |
| `/` | 404 len 0 | reset | record-layer failure |

Versions TLS négociées (client moderne) : **ZP TLSv1.2** (`AES128-GCM-SHA256`), **ERA TLSv1.3**, **VM TLSv1.3**.

### 5.3 Divergences VM (classe 5)

| Pri | Écart |
|---|---|
| MED | La VM **sert du HTTP sur :1843 sans exiger de certificat client (mTLS non appliqué)** : 200 sur dd/status pour un client non authentifié. Les réels rejettent tout client sans cert (reset ZP / record-layer failure ERA). Posture de sécurité divergente sur le port « secure household ». |
| OBS | VM TLSv1.3 == ERA ; ZP TLSv1.2 (stack fw 86.10 plus ancienne). |

---

## 6. Classe WebSocket — :1443 `/websocket/api`

### 6.1 Handshake et transport

- Les 3 : `HTTP/1.1 101 Switching Protocols`, `Sec-WebSocket-Protocol: v1.api.smartspeaker.audio`. Les réels ajoutent `Server: Linux UPnP/1.0 Sonos/<fw> (<model>)` ; **VM : pas de Server**. [MED]
- **Fragmentation** : VM = trames FIN complètes ; réels = messages longs fragmentés (`op=1` FIN=0 + continuation `op=0` FIN=1 — p.ex. `getGroups`). Les deux sont légaux ; un client naïf casse sur réel, pas sur VM. Premier run `elr_ws.py` désaligné pour cette raison → corrigé par reassemblage dans `elr_ws2.py`. [LOW]
- **JSON** : VM espacé (`{"namespace": "groups:1", …}`) ; réel compact (`{"namespace":"groups:1",…}`) + échappement `\/` dans les URLs. [LOW]
- **Position `cmdId`** : VM `(namespace, householdId, locationId, cmdId, response, success, type)` ; réel `(…, response, success, type, cmdId)`. [LOW]

### 6.2 Par commande (formes redactées)

1. **`getGroups`** — en-tête VM `…"response": "getGroups", "success": true, "type": "none"` vs réel `"type": "groups"` [MED]. Payload : VM `groups[0] = {_objectType: group, id: "VM-UUID:1", name: "[nom]", coordinatorId: "VM-UUID", playerIds: ["VM-UUID"]}` — **sans `playbackState`** ; réel ajoute `"playbackState": "PLAYBACK_STATE_IDLE"` par groupe [MED]. VM 1 groupe vs réel 2 (`ZP-UUID:857309511` + `ERA-UUID:45354066` avec membre `[rincon-ext]`@.129, nom `"<[nom]> + 1"`) — attendu (maison VM mono-groupe). `players[]`/`zoneInfo`/`deviceInfo` : **mêmes clés aux 3** (prouvé : `[_objectType, apiVersion, capabilities, deviceIds, devices, id, isUnregistered, minApiVersion, name, softwareVersion, websocketUrl, zoneInfo]` ; zoneMember `[._objectType, channelMap, id, state]` ; zoneMemberState `[._objectType, disconnected]`). `deviceInfo` VM : `model ZP120`, `hwVersion 1.17.3.1-2.1`, `serialNumber [serial]:G`, `versions.sdkVersions controlAPI ["1.54.1"]…` — shape == réel ZP.
2. **`getPlayerSettings`** — VM `{volumeMode: "VARIABLE", volumeScalingFactor: 1.0, monoMode: false, enableSpatialAudio: true, enableSemiSleep: false, enableHTSourceSleep: false, wifiDisable: false, meshDisable: false, sonosnetEnabled: true, gainTrimDB: 0.0, roomName: "[nom]", lineIn: {sourceLatency: 75, instanceId: "0"}, homeTheater: {…}, eq: {treble: 0, bass: 0, loudness: true}, …}`. Réel ZP : idem **plus `bluetoothPolicy: {_objectType: bluetoothPolicySettings}`**, `lineIn.sourceLatency 113`, `gainTrimDB 0.000000` ; ERA : idem + `voice: {confirmationTone: false, allowMicrophone: true}` (propre Era, micro), `eq.bass 2`. **`bluetoothPolicy` absent VM** [MED] ; `sonosnetEnabled` présent VM, réel tronqué dans la capture (non concluant) ; `voice` = fonction Era (pas un écart VM).
3. **`getPlaybackStatus`** — VM `{playbackState: "PLAYBACK_STATE_IDLE", isDucking: false, positionMillis: 0, previousPositionMillis: 0, playModes: {…}, availablePlaybackActions: {canPlay: true, canSkip: false, …, canStop: true, …}}`. Réel : idem **plus `sourceIsLanSwappable`** (ZP `false`, ERA `true`) — **absent VM** [MED]. ERA (IDLE) : `previousItemId <base64 omis>`, `previousPositionMillis 89184`, actions canPlay/canStop true (== pattern VM) ; ZP (IDLE) : canPlay false, canStop false, canRepeat/canRepeatOne/canCrossfade/canShuffle true — dépendant de l'état réel de l'appareil, pas un écart de protocole.
4. **`groupVolume#getVolume` / `playerVolume#getVolume`** — shape `{volume, muted, fixed}` aux 3 (valeurs état : VM 25, ZP 18, ERA 9). VM ordre de clés `{fixed, muted, volume}` vs réel `{volume, muted, fixed}` [LOW]. *Méthodologie* : premier run avec gid fallacieux (`ZP-UUID:1`) → les réels répondaient `{"success": false, "type": "groupCoordinatorChanged"}, {"groupStatus": "GROUP_STATUS_GONE"}` ; corrigé via gid réels extraits de `getGroups` (`ZP-UUID:857309511`, `ERA-UUID:45354066`) → réponses réelles correctes (`elr_ws2.py`).
5. **`systemTime#getTimeZoneInfo`** — `{_objectType: timeZoneInfo, id: 27, autoAdjustDST: true}` **aux 3. CONFORME** (fix session #4 confirmé live).
6. **`getRestrictedAdminSettings`** — `{explicitContentFiltering: false, userMetricsTracking: true, recentlyPlayed: true, autoUpdatesEnabled: false, hhSwgenState: "auto:2", museHHName: "[nom-foyer]"}` **aux 3. CONFORME.**
7. **`getProtectedSettings`** — VM : `success: true` + `{"_objectType": "protectedSettings"}` (vide). Réel : `success: false`, `type: "globalError"`, `{"errorCode": "ERROR_NO_PERMISSION", "wwwAuthenticate": "Bearer realm=\"service\",error=\"insufficient_scope\",error_description=\"Permissions are insufficient\""}`. [MED]
8. **`localContentLibrary#getShares`** — `{shares: [], version: "<base64 43 car., omis>"}` aux 3 (valeurs/version propres à chaque appareil). **CONFORME** (forme).
9. **`upnpDeviceProperties` `GetZoneInfo`** — VM params : `SerialNumber [serial]:G`, `SoftwareVersion 86.11-82170`, **`DisplaySoftwareVersion 86.11-82170`**, `HardwareVersion 1.17.3.1-2.1`, `IPAddress 192.0.2.43`, `MACAddress [mac]`, … (liste tronquée en capture — 500 car./ligne ; 9 props confirmées en session #4, hors périmètre de cette sonde). Réel ZP : `DisplaySoftwareVersion 17.2.7`, `HardwareVersion 1.17.3.1-2.1` ; ERA : `18.8`, `1.49.1.4-2.1`. **`DisplaySoftwareVersion` VM == SoftwareVersion vs version courte réelle** [MED] ; `HardwareVersion` WS VM == ZP mais dd VM `0x5c01` et /status/zp VM `1.49.1.4-2.1` → **3 valeurs différentes chez VM** (§10).
10. **`upnpDeviceProperties` `GetLEDState`** — VM `CurrentLEDState: "On"` vs réel `"Off"` (ZP+ERA). [LOW — état]
11. **`upnpContentDirectory#GetAlbumArtistDisplayOption`** — `"WMP"` aux 3. **CONFORME.**
12. **`upnpSystemProperties#GetString`** (`R_AutoUpdateWindowStart`) — aux 3 : `{"success": false, "type": "upnpError"}, {"errorCode": "ERROR_COMMAND_FAILED", "reason": "Upnp command failed with return code 800", "result": 800}`. **CONFORME** (forme identique).
13. **`upnpAlarmClock#subscribe`** — ACK aux 3 : `{parameters: [], logicalSID: "uuid:<UUID>_sub<10 chiffres>", result: 0, subscriptionDurationSecs: 1}`. VM `sub7969013041` (valeur aléatoire) vs réel `sub0000000089`/`sub0000001573` (compteurs séquentiels) [LOW]. Événement aux 3 : `{name: "alarmClock", type: "upnpEvent"}, {logicalSID, eventKey: 0, body: "<base64>"}` — body décodé : propertyset `TimeZone`, `TimeServer` (`0.sonos time.pool.ntp.org`…`3.`), `TimeGeneration 20000001`, `AlarmListVersion <UUID>:0` (VM : `VM-UUID:0` ; réel : UUID membre maison `[rincon-ext]`, encodé base64 — masqué). **CONFORME** (forme).
14. **`groups#subscribe`** — ACK aux 3 : en-tête `type: "none"` + payload `{}` ; puis événement `{name: "groups", type: "groups"}` + payload groups/players complet. **CONFORME** (forme) — au passage : le payload d'événement réel est **sans** `playbackState` (aligné VM), seul le payload `getGroups` réel l'a (§6.2.1).
15. Fermeture : abonnements ≤1–2 s expirés/annulés → connexion fermée aux 3. **CONFORME.**

### 6.3 Divergences VM consolidées (classe 6)

| Pri | Écart |
|---|---|
| MED | `Server` header absent du handshake WS (réel : fw+modèle). |
| MED | `getGroups` : `type: "none"` (VM) vs `"groups"` (réel) ; payload groups **sans `playbackState`**. |
| MED | `getPlaybackStatus` : `sourceIsLanSwappable` absent. |
| MED | `getPlayerSettings` : `bluetoothPolicy` absent. |
| MED | `getProtectedSettings` : succès+vide (VM) vs `ERROR_NO_PERMISSION` + `wwwAuthenticate` (réel). |
| MED | `GetZoneInfo` : `DisplaySoftwareVersion` == SoftwareVersion (VM) vs version courte réelle (17.2.7 / 18.8). |
| LOW | Fragmentation (VM non fragmentée), spacing JSON, position `cmdId`, ordre de clés volume/muted/fixed, `CurrentLEDState` On vs Off, compteur SID alarmClock. |

---

## 7. Classe GENA — :1400 SUBSCRIBE (20:51:06 → 20:51:25)

Sonde : `SUBSCRIBE` `Timeout: Second-1` sur `/ZoneGroupTopology/Event` et `/GroupManagement/Event` vers les 3 ; attendant NOTIFY sur `http://192.0.2.43:49152/notify`, drain 3 s, `UNSUBSCRIBE` immédiat. (Premier run muet — bug parsing nom de service ; corrigé, rerun ci-dessus.)

| | VM | ZP120 | ERA |
|---|---|---|---|
| SUBSCRIBE ZGT | 200, `SID=uuid:<uuid4>`, `TIMEOUT=Second-1`, **corps 1416 o = propertyset complet** | 200, `SID=uuid:ZP-UUID_sub0000000090`, corps **vide (0)** | 200, `SID=uuid:ERA-UUID_sub0000001574`, corps vide |
| NOTIFY initial ZGT | **AUCUN en 3 s** | **immédiat, 8348 o** (ZGS 2 groupes, `&quot;`) | **immédiat, 8463 o** |
| SUBSCRIBE GroupManagement | 200, `SID=uuid:<uuid4>`, corps 327 o | 200, `SID=…_sub0000000091`, corps vide | 200, `SID=…_sub0000001575`, corps vide |
| NOTIFY initial GroupManagement | AUCUN | immédiat **367 o** | immédiat **366 o** |
| UNSUBSCRIBE | 200 | 200 | 200 |

Formes exactes (redactées) :

- **VM GroupManagement** (corps SUBSCRIBE) : `<e:propertyset …><e:property><GroupCoordinatorIsLocal>true</GroupCoordinatorIsLocal></e:property><e:property><LocalGroupUUID>VM-UUID:1</LocalGroupUUID></e:property><e:property><VirtualLineInGroupID></VirtualLineInGroupID></e:property></e:propertyset>` — 3 props.
- **Réel GroupManagement** (NOTIFY) : `<e:propertyset …><e:property><GroupCoordinatorIsLocal>1</GroupCoordinatorIsLocal></e:property><e:property><LocalGroupUUID>ZP-UUID:857309511</LocalGroupUUID></e:property><e:property><VirtualLineInGroupID></VirtualLineInGroupID></e:property><e:property><SourceAreaIds></SourceAreaIds></e:property></e:propertyset>` — **4 props** (`1` numérique, `SourceAreaIds` inclus).
- **VM ZGT** (corps SUBSCRIBE) : propertyset ZGS 1 groupe, guillemets **bruts**, `Icon="/img/icon-ZP17.png"`, `MinCompatibleVersion="80.0"`, `LegacyCompatibleVersion="58.1"`.
- **Réel ZGT** (NOTIFY) : ZGS **2 groupes**, `&quot;`, `Icon=""`, `85.0-00000`/`96.0-00000`.
- NOTIFY réel : `NOTIFY /notify HTTP/1.1` + `SID` + `NT: upnp:event`.

### 7.1 Divergences VM (classe 7)

| Pri | Écart |
|---|---|
| MED | **État initial livré dans le corps de la réponse SUBSCRIBE (VM) vs NOTIFY initial immédiat + corps SUBSCRIBE vide (réels, fw 86.10 ET fw 97.1).** Le commentaire code (« delta NOTIFY only — oracle fw86 confirme ») est **CONTREDIT par la sonde live** sur les 2 appareils réels. Un consommateur GENA standard attend le NOTIFY initial pour semer l'état ; la VM ne l'émet jamais. |
| MED | **Format SID** : VM `uuid:<uuid4>` vs réel `uuid:<playerUUID>_sub<10 chiffres>` — même espace de compteurs que le `logicalSID` WS alarmClock côté réel (GENA `…sub0000000090` / WS `…sub0000000089`, consécutifs). **Incohérence interne VM** : son WS alarmClock utilise bien le format `_sub<10>`, pas son GENA. |
| MED | `GroupCoordinatorIsLocal` : VM `"true"` (chaîne) vs réel `"1"` ; VM **sans `SourceAreaIds`** (3 props vs 4). |
| LOW | ZGS : guillemets bruts vs `&quot;` ; `Icon` VM `/img/icon-ZP17.png` vs réel `""` ; `MinCompatibleVersion` 80.0 vs 85.0-00000/96.0-00000 (hérité dd §3.2) ; 1 groupe VM vs 2 réels (attendu, maison mono-groupe). |
| OBS | `TIMEOUT: Second-1` honoré aux 3 ; `UNSUBSCRIBE` 200 aux 3 ; structure propertyset conforme. |

---

## 8. Synthèse des divergences VM (priorisée)

**HIGH : aucune.** Les chemins du wizard app (SSDP multicast → mDNS → device_description → REST `info`/`registration` → WS handshake + Gets) répondent avec des formes conformes ; le wizard a par ailleurs été confirmé LIVE en session #4 (hors périmètre de cette sonde). Aucune sonde n'a nécessité de retry agressif ; aucune panne VM observée.

**MED (conformité protocole / identité) — 16 items :**

1. SSDP : `X-SONOS-INFOHASH` absent (+ TXT `infohash` mDNS absent).
2. SSDP : aucune annonce ST service-level ni `_MS`/`_MR` (4 ST vs 21).
3. mDNS : `protovers=1.44.1` vs `1.54.1` (hardcodé `device.py:737`) + incohérence avec son propre `APIVER 1.54.1` SSDP / `apiVersion 1.54.1` REST-WS.
4. `Server` header absent sur :1400 GET **et** handshake WS (présent en SSDP seulement).
5. dd : patchwork donateur — `modelNumber 17`, `hardwareVersion 0x5c01`, `zoneType Bookshelf`, `featureN` `:` vs `0x`, `versions` brutes vs `<version>`, `displayVersion 86.11`, `minCompatibleVersion 80.0`/`58.1`, `retailMode 1`, `icon-17.png` — vs identité ZP120 revendiquée REST/WS.
6. `/status/zp` : fixture Era-like (`HardwareVersion 1.49.1.4-2.1`, `SoftwareDate`/`SoftwareScm` == Era) vs `SoftwareVersion 86.11-82170`.
7. REST `info` : `device.deviceFeatures` absent + commentaire `httpd.py:281` contredit par le live (18 features sur .214).
8. WS `getGroups` : `type "none"` vs `"groups"` ; payload sans `playbackState`.
9. WS `getPlaybackStatus` : `sourceIsLanSwappable` absent.
10. WS `getPlayerSettings` : `bluetoothPolicy` absent VM au 20:50 → **TRAITÉ partiel** (correctif 22/12 soir : la VM émet `{_objectType: bluetoothPolicySettings}` — préfixe GT confirmé, capture tronquée, littéraux binaires fw86.0 @0xbc74e4/@0xc04c18 ; sous-champs UNKNOWN non inventés — sonde ZP120 fw86.10 = GT path).
11. WS `getProtectedSettings` : succès+vide vs `ERROR_NO_PERMISSION`+`wwwAuthenticate`.
12. WS `GetZoneInfo` : `DisplaySoftwareVersion` == SoftwareVersion vs version courte réelle.
13. GENA : état initial en corps SUBSCRIBE vs NOTIFY immédiat (oracle contredit) ; SID `uuid4` vs `_sub<10>` ; `GroupCoordinatorIsLocal "true"` vs `"1"` ; `SourceAreaIds` absent.
14. :1843 : mTLS non exigé (sert sans cert client ; réels rejettent).
15. `GetPositionInfo` : format temps `00:00:00` vs `0:00:00` (+ `AbsTime` vs `NOT_IMPLEMENTED` — état).
16. Incohérences internes VM (§10) : `hardwareVersion` 3 valeurs, `displayVersion` dd vs WS, suffixe `serialNumber :G`, `protovers` mDNS vs `apiVersion`.

**LOW (cosmétique / état) :** SSDP unicast (VM répond, réel non) / `EXT` / `CONFIGID` / spacing `max-age` / ordre en-têtes / rootdevice sans en-têtes Sonos ; mDNS TTL 120 vs 10 / ordre clés TXT ; :1400 404 len 0 vs 97 / `charset` / déclaration XML SOAP / leniency chemin SOAP / format temps ; WS fragmentation / spacing JSON / position `cmdId` / ordre volume keys / LED On-Off / compteur SID alarmClock ; GENA ZGS guillemets/Icon/MinCompatibleVersion ; REST Content-Type VM seul / spacing JSON.

---

## 9. Points conformes (VM == réel)

- **SSDP** : shape de base `ZonePlayer:1` (ST/USN/LOCATION/BOOTID/X-RINCON-*/HOUSEHOLD/LOCATION/SECURELOCATION/X-SONOS-HHSECURELOCATION), pattern `SERVER`.
- **mDNS** : PTR/SRV/A shape, instance `UUID@[nom]._sonos._tcp.local`, ports 1443/1843, clés TXT communes (`wss`, `variant`, `uuid`, `sslport`, `location`, `mhhid`, `hhsslport`, `hhid`, `bootseq`, `minApiVersion`, `mdnssequence`, `vers`, `locationid`, `info`).
- **dd** : `deviceType`, pattern `friendlyName`, `modelName` Connect:Amp, `manufacturer`, `apiVersion/minApiVersion 1.54.1/1.1.0`, **15 services identiques aux 3**, UDN pattern + `_MS`/`_MR`, `group_description.xml` shape.
- **:1400** : `/status` shape (VM==ERA octet), `/status/zp` structure (+ stylesheet `review.xsl`), SOAP `GetVolume`/`GetTransportInfo`/`GetZoneGroupState` shapes sur chemins publiés.
- **REST** : `discoveryInfo` shape (hors `deviceFeatures`), `local/info` == `info`, `registration` `SECURE_REGISTERED` aux 3, façade POST `result: 0`.
- **:1843** : structure certificat (CN=[serial], issuer Sonos Device Authentication Root CA).
- **WS** : handshake + sous-protocole, `getGroups` players/zoneInfo/devices shape, `getTimeZoneInfo {27, true}`, `getRestrictedAdminSettings` shape, `getShares` shape, `GetAlbumArtistDisplayOption WMP`, `GetString` erreur 800 identique, `alarmClock subscribe` shape + événement, `groups subscribe` shape, fermeture après expiration.
- **GENA** : SUBSCRIBE/UNSUBSCRIBE 200, `TIMEOUT: Second-1` honoré, structure propertyset.

---

## 10. Incohérences internes VM (patchwork donateur/fixture)

La VM juxtapose **trois identités** selon la surface :

| Surface | Identité portée |
|---|---|
| `device_description.xml` | donateur fw 86.11 « modèle 17 » : `hardwareVersion 0x5c01`, `zoneType Bookshelf`, `icon-17.png`, `versions` brutes, `retailMode 1` |
| `/status/zp` | fixture `oracle_fw86` Era-like : `HardwareVersion 1.49.1.4-2.1`, `SoftwareDate 2026-08-31…`, `SoftwareScm d5c75ed5c78` (== empreinte ERA) |
| REST `/info` + WS + SSDP `SERVER` | **ZP120** : `model ZP120`, `hwVersion 1.17.3.1-2.1`, `softwareVersion 86.11-82170`, `Server … (ZP120)` |

Dérivés : `hardwareVersion` existe en **3 valeurs** chez VM (`0x5c01` dd / `1.49.1.4-2.1` status-zp / `1.17.3.1-2.1` REST-WS) ; `displayVersion` dd `86.11` ≠ WS `DisplaySoftwareVersion 86.11-82170` ; `serialNumber` suffixe `:G` (REST/WS) vs forme dd ; `protovers` mDNS `1.44.1` vs `apiVersion` `1.54.1` partout ailleurs ; SID GENA `uuid4` vs SID WS alarmClock `_sub<10>`. Ces incohérences sont **héritées des fixtures** (dd == `oracle_fw86` byte-identique ; status_zp == fixture) — pas régressions du code récent.

---

## 11. Limites de la sonde

- `ssdp:all` = **snapshot unique** (~3 s) : les annonces périodiques/événementielles réelles (p.ex. `SpeakerGroup:1`) peuvent avoir lieu hors fenêtre.
- `GetZoneInfo` : liste de paramètres tronquée en capture (stdout limité) ; forme partiellement capturée (les 9 props upnpDeviceProperties ayant été confirmées en session #4, hors périmètre ici).
- `getPlayerSettings` réel : capture tronquée après `bluetoothPolicy` (divergence confirmée par présence réelle/absence VM, suite non lisible).
- Corps base64 (alarmClock, GENA NOTIFY) décodés pour analyse, **masqués/tronqués dans ce livrable**.
- POST façade : VM uniquement (consigne lecture seule sur réels). MA .2 : non sondé.
- Preuves brutes : `/tmp/elr_*` (chmod 600) — **jamais committées**, rien de /tmp recopié dans le repo hormis ce fichier.
- Références de lignes (`device.py:737`, `httpd.py:281`) valables sur l'arbre au moment de la revue (20:47–20:52). Des **modifications parallèles** (`device.py`, `httpd.py`, `test_websocket.py`, mtime 20:54 — agent de review lancé en parallèle) étaient en cours d'écriture pendant la rédaction ; elles n'ont **pas** été faites par cette sonde (qui n'a écrit que ce livrable) et peuvent avoir décalé ces lignes.

---

*Sonde produite en autonomie totale (utilisateur absent) : aucun Set/état modifié sur .214/.132, serve VM (pid 1643172) intact, code sonosvm intact, aucun `git add`/`commit`.*

---

## ADDENDUM — correctifs appliqués (commit `9e095eb`, 21:03)

La file L (§8 MED) a été implémentée intégralement dans `9e095eb` —
`fix(httpd,device,events): file de correctifs L de la revue live` (8 fichiers,
+306/−74) :

| # | Correctif | GT source |
|---|---|---|
| L1 | GENA : corps SUBSCRIBE vide + NOTIFY immédiat propertyset complet (`events.notify_initial`, seq 1) ; SID `uuid:<UUID>_sub<10>` compteur séquentiel **partagé** GENA :1400 ↔ WS alarmClock ; `_props_gm` = 4 props dont `GroupCoordinatorIsLocal` numérique `1`/`0` + `SourceAreaIds` | ZP sub89→90/91, Era 1573→1574/75 ; l'affirmation oracle fw86 « no initial event » est contredite par les 2 réels |
| L2 | WS `getGroups` : header `type: "groups"` + `playbackState: "PLAYBACK_STATE_IDLE"` par groupe — **uniquement** dans getGroups (pas dans l'événement subscribe groups) | sondes WS 20:48 |
| L3 | `getPlaybackStatus` : `sourceIsLanSwappable: false` (identité VM = ZP120) | ZP=false, Era=true |
| L4 | `getProtectedSettings` : erreur GT `{success: false, type: "globalError", errorCode: "ERROR_NO_PERMISSION", wwwAuthenticate: "Bearer realm=…"}` ; `getProtectedAdminSettings` **inchangé** (pas de GT → rien d'inventé) | capture WS 20:48 |
| L5 | `Server: Linux UPnP/1.0 Sonos/<fw> (<model>)` sur :1400 GET (non-TLS), handshake WS 101, GENA ; absent des réponses TLS :1443/:1843 | réels |
| L6 | mDNS `protovers` = `api_version` (1.54.1) — capture donateur fév. (1.44.1) écartée | réels 20:49 |
| L7 | `DisplaySoftwareVersion` = forme courte via `Identity.display_version` (« 86.11 » donateur, même source que dd `#DISPLAY_VERSION#`) | réels : ZP 17.2.7 / Era 18.8 — **formule de dérivation inconnue** (spécifique matériel) → VM aligne sur la forme courte donateur |
| L8 | format temps `0:00:00` — heures non zéro-paddées (`_iso`, `duration_iso`) | GetPositionInfo réel 20:48 |
| L9/L10 | `deviceFeatures` : 18 features Connect:Amp re-sondées sur .214 à 21:00 (lecture seule, noms+ordre exacts) ; `versions` repositionnée après `minApiVersion` ; commentaires « .214 sans deviceFeatures » corrigés (capture tronquée) | re-sonde .214 21:00 (`/tmp/probe_features.py`, jamais committé) |

**Tests** : `test_websocket` 6/6 ALL OK (dont nouveau `main_gena()` — SUBSCRIBE
corps vide + regex SID + NOTIFY immédiat 4 props GM + compteur partagé +
UNSUBSCRIBE + en-tête Server :1400 ; http.client synchrone wrappé dans
`asyncio.to_thread` sinon la boucle meurt) ; `test_wire` 71 PASS ;
`test_group_two_instances` 0 fail ; `test_app_loopback` = seul le FAIL mDNS
préexistant environnemental (pas d'avahi).

**Différé (documenté, non inventé)** : valeur `infohash` (algorithme inconnu) ;
sous-champs `bluetoothPolicy` (capture tronquée — la VM émet désormais le préfixe GT confirmé `{_objectType: bluetoothPolicySettings}`, MED-10 §8) ; enforced mTLS :1843 (risque MA/
consommateurs) ; patchwork identité §10 (fixtures = flux assistant fonctionnel,
toucher = décision utilisateur) ; LED On/Off par défaut (état, pas protocole) ;
dérivation `displayVersion` 17.2.7/18.8 (inconnue).

**Déploiement** : serve pid 1643172 tourne toujours sur `3973c75` — redéploiement
volontaire vers `9e095eb` (batch 3973c75→d6a3e20→1ea7cbb→9e095eb) à faire après
cette file : kill intentionnel + relance + vérif listeners (TCP 1400/1443/1843 +
UDP 1900/5353) + smoke GET /status.
## MED-5 — table SSDP service-level : IMPLÉMENTÉE (capture 22/12 ~21:05)

**GT nouvelle source** : capture M-SEARCH multicast `ST: ssdp:all`
(`/tmp/elr_out_ssdp.txt`, sonde 20:49, masquée ici — fichier sensiblé, jamais
commité). Les **deux réels** (ZP120 fw 86.10 @ .214, Era fw 97.1 @ .132)
répondent à un seul M-SEARCH ssdp:all par **23 réponses unicast**, même table,
même ordre :

| # | ST | USN | Notes |
|---|----|-----|-------|
| 1 | `uuid:<uuid>` | `uuid:<uuid>` | nu |
| 2 | `urn:schemas-upnp-org:device:ZonePlayer:1` | `uuid:<uuid>::<st>` | **seul ST avec X-SONOS-INFOHASH** (43 car. b64url) |
| 3 | `upnp:rootdevice` | `uuid:<uuid>::upnp:rootdevice` | en-têtes Sonos COMPLETS (LOW §1.3 corrigé) |
| 4 | `uuid:<uuid>_MS` | `uuid:<uuid>_MS` | UDN embarqué nu |
| 5 | `urn:...:device:MediaServer:1` | `uuid:<uuid>_MS::<st>` | |
| 6 | `uuid:<uuid>_MR` | `uuid:<uuid>_MR` | UDN embarqué nu |
| 7 | `urn:...:device:MediaRenderer:1` | `uuid:<uuid>_MR::<st>` | |
| 8-14 | services racine AlarmClock/MusicServices/AudioIn/DeviceProperties/SystemProperties/ZoneGroupTopology/GroupManagement `:1` | `uuid:<uuid>::<st>` | |
| 15 | `urn:schemas-tencent-com:service:QPlay:1` | `uuid:<uuid>::<st>` | **QPlay confirmé** (question (a) §MED-5 résolue) |
| 16-17 | ContentDirectory, ConnectionManager `:1` | `uuid:<uuid>_MS::<st>` | services MediaServer |
| 18-23 | RenderingControl, **ConnectionManager (2e)**, AVTransport, Queue (`urn:schemas-sonos-com`), GroupRenderingControl, VirtualLineIn `:1` | `uuid:<uuid>_MR::<st>` | ConnectionManager apparaît **deux fois** (USN distincts) |

Format de réponse M-SEARCH GT (tous ST, en-têtes Sonos sur **chaque** ST —
question (b) résolue) : `CACHE-CONTROL: max-age = 1800` (**espaces**), `EXT:`
(vide), `LOCATION` → device_description.xml **pour tous les ST**, `SERVER`,
`ST`, `USN`, puis X-RINCON-HOUSEHOLD/BOOTSEQ, BOOTID.UPNP.ORG,
X-RINCON-VARIANT, HOUSEHOLD/LOCATION.SMARTSPEAKER.AUDIO,
SECURELOCATION.UPNP.ORG, X-SONOS-HHSECURELOCATION (+ INFOHASH sur #2 seul).
**Pas de CONFIGID.UPNP.ORG** dans les 46 réponses Sonos de la capture
(CONFIGID = uniquement routeur miniupnpd/Synology/VM d'avant MED-5).

**Autres GT de la capture** : (i) les réels ignorent le **unicast** M-SEARCH
(0 réponse st:ZonePlayer:1 en direct) mais répondent au multicast ; (ii)
`SpeakerGroup:1` **absent** de la table des réels (ni en ssdp:all ni en ST
précis) — la VM le garde en shortcut coordinator-only (divergence documentée
GROUPING.md §6-§7 / JOIN_FLOW_RE.md) ; (iii) artefact grep « NT: 1 » ×54 =
sous-chaîne de `X-RINCON-VARIANT: 1` (rien d'anormal) ; (iv) aucun paquet
NOTIFY (NTS) dans cette capture — que des réponses M-SEARCH.

**Changements VM** (`discovery.py`, commit MED-5) :
- `_st_table()` (23 entrées GT, ordre capture) + `_grp_entry()` (SpeakerGroup) ;
- `alive_packets()` : 23 NOTIFY + SpeakerGroup coordinator-only (cache 3600
  conservé) ; INFOHASH repositionné sur ZonePlayer:1 uniquement ; en-têtes
  Sonos complets sur **tous** les ST (rootdevice inclus — LOW §1.3) ;
- `byebye_packets()` : miroir de la table (+ SpeakerGroup si coordinator —
  était inconditionnel, aligné sur alive) ;
- `_search_reply()` : ssdp:all → 23 (+SpeakerGroup coord) ; ST précis → 1
  réponse (ConnectionManager → 2) ; ST inconnu → 0 ; format réponse GT
  (EXT, espaces max-age, ordre en-têtes real, **CONFIGID retiré**) ;
  réponse SpeakerGroup limitée aux coordinators (era toujours « always ») ;
- `identity.py` : commentaire INFOHASH mis à jour — le GT live contredit la
  gate `major ≥ 87` (le réel 86.10 l'émet) ; gate **conservée** (formule de la
  valeur inconnue, « n'invente rien ») ; VM: `infohash=""` → jamais émis.

**Tests** : `test_wire` **100 PASS** 0 fail (count 4→24 ×2 + USN _MS/_MR +
QPlay + CM×2 + rootdevice headers + EXT/CONFIGID/max-age + ST inconnu → 0) ;
`test_websocket` 6/6 ALL OK exit 0 ; `test_group_two_instances` 0 fail ;
`test_hwptp` OK ; `test_app_loopback` : tous les checks SSDP PASS, seul le FAIL
mDNS préexistant environnemental (inchangé par MED-5).

**Reste LOW (volontaire, documenté)** : VM répond au unicast M-SEARCH (les
réels non — permissif, sans impact app observé) ; SpeakerGroup VM = shortcut ;
valeur INFOHASH différée (algorithme inconnu).
