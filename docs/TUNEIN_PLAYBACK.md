# Lecture TuneIn / moteur audio — diagnostic & fix « reste inactif » (23/12)

> **⚠ Correction 23/12 après-midi — attribution.** Toutes les mentions
> « Music Assistant / MA » des sections historiques de cette doc désignent en
> réalité **l'intégration Sonos cœur de Home Assistant** (pair `192.0.2.2`).
> Prouvé par analyse du source `home-assistant/core` →
> `homeassistant/components/sonos/` : l'intégration parle **les deux**
> protocoles observés sur .2 — soco/UPnP-SOAP (replay des favoris,
> `GetAutoplay*` de `switch.py`) et la librairie **`sonos-websocket`**
> (`manifest.json` : `sonos-websocket==0.2.0` ; `speaker.py:19` `SonosWebsocket`)
> pour l'API WS v1 (`playback:1`, `playbackMetadata:1`, `playerVolume:1`,
> `settings:1`, `groups:1`). Correction user : « Non pas Music Assistant !! ».
> Preuve complète : section « ⚡ Favoris cloud Sonos » en bas de doc.

> **📖 RE firmware (23/12, agent TuneIn)** — `docs/TUNEIN_CLOUD_RE.md` : ce que
> le **vrai firmware** fw86.10 fait des IDs TuneIn legacy. Verdict : conversion
> locale synchrone (handler SetAVT `FUN_1033daa0`) → traduction d'ID via le
> **service cloud « translate »** (`GET /content/api/catalog/id/<objId>?destinationServiceId=<sid>`
> → `targetSid` + `audioSrcUUID`), **ménage requis** (gate compte RSvcAccount
> 77575 = `(303<<8)|7`, sid 303 = TuneIn legacy « Sonos Radio », sous-domaine
> `translate-<hhid>.lower-sslauth.sonos.com`, headers HHID/Serial/Api-Key/DeviceCert/Bearer).
> **Aucun endpoint public** : « opml » = 0 hit dans le binaire, « radiotime » =
> MIME seul — le firmware **n'utilise pas** opml.radiotime.com. Conséquence VM :
> la voie translate cloud est inexploitable sans enrôlement ménage → la cascade
> universelle déployée (Tune.ashx direct + Search.ashx par titre) reste le bon
> chemin, et l'échec honnête sur les IDs legacy sans titre est cohérent avec la
> réalité firmware (qui exige lui-même le ménage).

## Symptôme (user)

> « quand je lance une radio tunein depuis HA rien n'apparait, ça reste inactif »

Lancement d'une radio TuneIn depuis Home Assistant (via Music Assistant, pair
`192.0.2.2`) sur la VM « Virtual Room » : le lecteur reste affiché **Inactif**
et rien ne semble se passer.

## Trace réseau (log serve)

À `09:00:28` (tentative user) puis reproduit en test `09:05` :

```
soap OK AVTransport/SetAVTransportURI peer=192.0.2.2 uri=x-sonosapi-stream:tunein%3A4371
soap OK AVTransport/Play            peer=192.0.2.2
```

Les deux commandes UPnP/SOAP sont acceptées (**HTTP 200**). Côté UPnP
(`GetTransportInfo`), `p.state` passe bien à `PLAYING`. Pourtant HA/MA affiche
**Inactif**. D'où un diagnostic en **trois couches**.

## Racines (3 couches)

### 1. `playbackState` codé en dur à IDLE — le vrai « reste inactif »

Music Assistant (.2) poll le **WS v1 API** `playback:1 getPlaybackStatus` toutes
les ~15 s (et appelle aussi `getGroups`). Or `httpd.py` renvoyait
`"playbackState": "PLAYBACK_STATE_IDLE"` **codé en dur**, sans lire `p.state`.
MA lisait donc IDLE même pendant une lecture → affichage « Inactif ».
(`getGroups` avait la même codation en dur par groupe.)

Le vocabulaire terrain est celui d'`aiosonos` (`api/models.py`, classe
`PlayBackState`) : `PLAYBACK_STATE_IDLE` / `_BUFFERING` / `_PAUSED` /
`_PLAYING` — **`PAUSED`** (et non « PAUSED_PLAYBACK ») et **`BUFFERING`** pour
la transition. Mapping depuis l'état transport UPnP (`player.state`) :

| `player.state` (UPnP) | `playbackState` (aiosonos) |
|---|---|
| `STOPPED` | `PLAYBACK_STATE_IDLE` |
| `PLAYING` | `PLAYBACK_STATE_PLAYING` |
| `PAUSED_PLAYBACK` | `PLAYBACK_STATE_PAUSED` |
| `TRANSITIONING` | `PLAYBACK_STATE_BUFFERING` |

### 2. `getMetadataStatus` sans handler → silence (« rien n'apparait »)

MA poll `playbackMetadata:1 getMetadataStatus` toutes les ~12-15 s. Aucun
handler ne correspondait → le dispatcher WS `_ws_respond` tombait sur son
fallback `return []` (**silence**) → timeout MA à chaque poll. Le schéma
référence (`aiosonos` `MetadataStatus`) a tous ses champs `NotRequired`
(`container`, `currentItem`, `nextItem`, `currentShow`, `streamInfo`,
`playbackSession`) : un objet **vide mais valide** est donc honnête et stoppe
le timeout, sans inventer de piste fantôme.

### 3. Moteur audio : `x-sonosapi-stream:tunein:…` non résoluble hors-ligne

`player.py::_start_proc` ne lance `ffplay` que pour les URI
`http://` / `https://` / `file:` / `x-file-cifs`. L'URI TuneIn
`x-sonosapi-stream:tunein:4371` ne matche aucun → **aucun son**.

Surtout, la résolution de cette URI est **cloud Sonos** : les strings de
`anacapad.orig` (donateur fw86, analyse statique) ne contiennent aucun
endpoint TuneIn local — seulement les services cloud
`https://%s-%s.lower-sslauth.sonos.com%s` et `https://sonar.ws.sonos.com`.
Une VM **sans credentials cloud** ne peut pas obtenir l'URL de flux d'une
station TuneIn. Limite structurelle, pas un bug.

> **⚡ MISE À JOUR 23/12 09:28 — limite LEVÉE** pour les IDs TuneIn valides :
> l'endpoint **OPML public** (`opml.radiotime.com/Tune.ashx?id=sNNNN`) résout
> station → URL de flux **sans cloud Sonos ni credential**. Résolveur implémenté
> dans `player.py`. Voir « ⚡ Résolution OPML public TuneIn » en bas de doc.
> (Le format `tunein:4371` — favori cloud Sonos replayé par l'intégration
> Sonos cœur de HA — a été **résolu** le 23/12 après-midi par la cascade
> **universelle** OPML public + titre (carte locale supprimée — décision
> user). Voir « ⚡ Favoris cloud Sonos » en bas de doc.)

## Fix appliqué (23/12)

- **`httpd.py` `getPlaybackStatus`** : `playbackState` câblé sur `p.state`
  (mapping ci-dessus) ; `positionMillis` live (helper `player.position_millis()`,
  avant : `0` codé en dur) ; `canPause`/`canSeek` suivent l'état (False à
  l'arrêt = GT Era observé, True en lecture/pause). `canPlay`/`canStop`/
  `canCrossfade` conservés (GT).
- **`httpd.py` `_ws_groups_payload` (getGroups)** : `playbackState` du groupe
  câblé sur `d.player.state` (la VM est coordinatrice standalone → état du
  groupe = état du player). Avant : IDLE codé en dur.
- **`httpd.py` `getMetadataStatus`** : handler ajouté → `metadataStatus` valide
  mais **vide** (stoppe le timeout MA ; honnête hors-ligne). À enrichir si une
  résolution de station devient possible.
- **`player.py`** : helpers `position_secs()` / `position_millis()` ;
  `_start_proc` journalise maintenant les URI au scheme non résoluble
  (`scheme non résoluble hors-ligne (cloud Sonos requis)`) au lieu du silence.

## Moteur audio — état

`ffplay` + `ffmpeg` **installés** sur la machine (23/12, user). Le moteur lit
les URI `http://` / `https://` / `file:` / `x-file-cifs` via `ffplay -nodisp`.
Les services cloud Sonos (TuneIn, `x-sonosapi-stream:` / `x-sonosapi-radio:`)
restent **non jouables hors-ligne** (résolution cloud requise) — l'état
`PLAYING` est simulé (côté protocole) mais **aucun son** n'est rendu, et le log
le dit explicitement.

## Vérification (23/12, VM standalone)

- **SOAP** : `SetAVTransportURI` (tunein) + `Play` → `GetTransportInfo` =
  **PLAYING** ; `Stop` → **STOPPED** (reset propre).
- **Log WS** : la VM répond désormais `1 frame(s)` à `playback:1#
  getPlaybackStatus` **et** à `playbackMetadata:1#getMetadataStatus` (avant :
  silence sur metadata).
- **Log player** : `player: URI « x-sonosapi-stream:tunein:4371 » — scheme non
  résoluble hors-ligne (cloud Sonos requis) — PLAYING simulé, AUCUN son`.
- MA reapporte ses polls après le restart (re-souscription automatique).

## Déploiement

Restart serve `09:05` → **pid 1718065**, cwd `sonosvm`, `PYTHONPATH=src`, log
`/tmp/sonosvm_deploy.log`. VM standalone (groupe propre `…E1E201400:1`).

## Reste à faire / limites

- **Audio TuneIn réel** : ~~exige la résolution cloud Sonos~~ → **RÉSOLU via
  l'OPML public TuneIn** pour les IDs `sNNNN` valides (voir section ci-dessous).
  Le mapping cloud `tunein:4371` a ensuite été **résolu** le 23/12
  après-midi (cascade universelle OPML public + titre — voir « ⚡ Favoris
  cloud Sonos » en bas de doc).
- **`getMetadataStatus`** : vide (pas de nom de station hors-ligne). Enrichir
  avec `currentItem`/`streamInfo` si résolution disponible.
- **Fraîcheur état** : MA poll `getPlaybackStatus` (~15 s) ; il n'y a **pas**
  d'émission WS push sur changement d'état (seulement GENA AVTransport côté
  SOAP :1400). L'état « Playing » donc visible sous ~15 s. Un broadcast WS
  `playback` sur `_play`/`_stop`/`_pause` rendrait ce temps réel (amélioration
  future).
- **`playbackState` IDLE hardcodé** mentionné dans `EQ_CROSSFADE_READBACK.md`
  (« futur travail (moteur) ») : **clos par ce fix**.

---

## ⚡ Résolution OPML public TuneIn — la limite « cloud » est levée (23/12 09:28)

**Indice user** : `https://opml.radiotime.com/Tune.ashx?id=sXXXX` — endpoint
**OPML public** de TuneIn qui résout un ID de station en URL de flux, **sans
cloud Sonos ni credential**.

### Vérifications (curl, GET lecture seule)

- **NRJ France = station TuneIn `s2339`** (via `Search.ashx?query=NRJ` :
  `type="audio" text="NRJ" … guide_id="s2339"`).
- `Tune.ashx?id=s2339` → **URL de flux nue** :
  `https://streaming.nrjaudio.fm/oumvmk8fnozc?origine=tuneinradio`
  (Content-Type `audio/x-mpegurl`). Octets vérifiés : `ff fb 92 04` = trame
  MPEG ADTS layer III, `file` = « MPEG ADTS, layer III, 128 kbps, 44.1 kHz,
  Stereo » → **flux MP3 réel, jouable**.
- `Tune.ashx?id=s4371` → `#STATUS: 400` ; `id=4371` → 404 « Invalid method » :
  `tunein:4371` ne mappe **pas** sur l'ID OPML TuneIn (espace d'ID legacy
  Sonos-cloud — voir « ⚡ Favoris cloud Sonos » en bas de doc).
  (NB : le `4371` tracé à 09:00 = favori **NRJ** du compte Sonos, replayé par
  l'intégration Sonos cœur de HA ; NRJ France en OPML public = `s2339`,
  pas `s4371`.)

### Format d'URI TuneIn réel (GT `anacapad.orig`, analyse statique)

```
x-sonosapi-radio:ST:%s?sid=%d&flags=%x
x-sonosapi-radio:ST:%s?sid=%d&flags=%x&sn=%d
x-sonosapi-stream:
```

→ le Sonos **réel** forme `x-sonosapi-radio:ST:<stationId>?sid=..&flags=..`.
**Aucun** `radiotime.com` / `Tune.ashx` dans le firmware : Sonos résout via son
**cloud** (`sonar.ws.sonos.com`, `*.lower-sslauth.sonos.com`), pas via l'OPML
public. D'où le décalage : l'app Sonos officielle utiliserait `ST:sNNNN` (ID
TuneIn OPML → résoluble publiquement), mais le **favori cloud Sonos** (replayé
par l'intégration Sonos cœur de HA) envoie `tunein:NNNN` (espace d'ID
**legacy TuneIn Sonos-cloud**, ≠ OPML public).

### Fix implémenté — `player.py`

- **`_tunein_station_id(uri)`** (helper module) : extrait l'ID station des
  formats `x-sonosapi-stream:tunein:NNNN`, `x-sonosapi-radio:ST:sNNNN?…`,
  `x-sonosapi-stream:sNNNN`, `tunein:sNNNN` (retire préfixe de schéma +
  marqueurs `tunein:`/`ST:`, coupe la query `?sid=..&flags=..`).
- **`Player._resolve_tunein_stream(station_id)`** (async) : GET
  `https://opml.radiotime.com/Tune.ashx?id=s<id>` (UA `Sonos/9.2`, timeout 8 s,
  via `asyncio.to_thread` + `urllib.request`) → renvoie l'URL de flux (réponse =
  URL nue `audio/x-mpegurl`, **ou** OPML XML avec `<outline URL="http…">` →
  regex), `None` si non résoluble (400 / erreur réseau).
- **`_start_proc`** : branche TuneIn — si URI `x-sonosapi-*` et ID numérique,
  résout via OPML public ; succès → `raw` = URL flux (ffplay joue) ; échec →
  log « NON résoluble (ID Sonos/MA ≠ ID TuneIn OPML) » + PLAYING simulé (pas de
  crash). La branche ne s'active **que** sur `x-sonosapi-stream:` /
  `x-sonosapi-radio:` (chemins http/https/file/x-rincon inchangés).

### Vérification VM (bout-en-bout, 09:27-09:28)

| URI posée (SOAP SetAVTransportURI + Play) | Log player | ffplay | État |
|---|---|---|---|
| `x-sonosapi-radio:ST:s2339?sid=250&flags=8224&sn=0` | `TuneIn s2339 résolu via OPML public → https://streaming.nrjaudio.fm/…` | joue le flux NRJ TuneIn | **PLAYING** (réel, RelTime avance) |
| `x-sonosapi-stream:tunein:4371` (format MA) | `TuneIn 4371 NON résoluble via OPML public (ID Sonos/MA ≠ ID TuneIn OPML) — PLAYING simulé` | absent | PLAYING (simulé, **pas de crash**) |

- `test_wire` : **0 failure** (non-régression).
- Helper `_tunein_station_id` : unit-test **5/5 OK** (formats Sonos réels + MA).

### Déploiement

Restart serve 09:27 → **pid 1720738** (old 1719835), cwd `sonosvm`,
PYTHONPATH=src, log `/tmp/sonosvm_deploy.log`. VM standalone/coordinator.

⚠ **Cleanup ffplay** : le restart (SIGTERM sur le serve) ne propage **pas** le
terminate au child `ffplay` → un ffplay stale (flux Radio Browser précédent,
pid 1720005) a subsisté au restart et a dû être tué à la main. Souci
**préexistant** de cleanup (non lié au résolveur) ; piste : gestionnaire de
signal / `atexit` pour terminer `self._proc` à l'arrêt du serve.

### Ce qui reste (mapping `tunein:4371`) — ✅ RÉSOLU le 23/12 après-midi

L'« espace d'ID différent » (cloud `tunein:NNNN` vs OPML `sNNNN`) n'est plus
une impasse : la cascade **universelle** (OPML public direct pour les IDs
`sNNNN` + recherche par `dc:title` pour le reste) résout les favoris cloud —
sans aucune carte d'IDs locale (décision user : code propre et universel).
Le chemin **Radio Browser** (URL de flux directe via `x-rincon-mp3radio://`,
voir `RADIOBROWSER_PLAYBACK.md`) reste un contournement sans mapping, et
l'**app Sonos officielle** (`ST:sNNNN`) est résolue par le résolveur OPML
public. Preuve et vérification bout-en-bout ci-dessous.

---

## ⚡ Favoris cloud Sonos — origine prouvée de `tunein:NNNN` + fix mapping (23/12 après-midi)

### Question user

> « J'ai essayé de lancer 3 radios tunein différentes via HA, tu regardes les IDs ? »

Trois IDs `tunein:NNNN` tracés dans le log serve (peer `192.0.2.2` ;
paramètres coupés à 56 caractères par le log `player.py`) :

| Heure | URI (`SetAVTransportURI` SOAP) | Station |
|---|---|---|
| 09:00:28 (puis 09:09:05, 09:09:19, 09:29:45) | `x-sonosapi-stream:tunein%3A4371?sid=303&amp;flags=8292&amp;sn=1` | **NRJ** (prouvé) |
| 09:29:16 (puis 09:29:44) | `x-sonosapi-stream:tunein%3A4660?sid=303&amp;flags=8292&…` | ? (à identifier) |
| 09:29:41 | `x-sonosapi-stream:tunein%3A20579?sid=303&amp;flags=8292&…` | ? (à identifier) |

La forme 4371 est complète (observée via `GetPositionInfo`), 4660/20579 en
forme tronquée du log. `sid=303`/`flags=8292` identiques sur les 3 radios
(paramètres session cloud — même famille que le GT
`x-sonosapi-radio:ST:%s?sid=%d&flags=%x&sn=%d`).

### Origine PROUVÉE : l'intégration Sonos **cœur** de Home Assistant (pas Music Assistant)

Analyse du source `home-assistant/core` → `homeassistant/components/sonos/`
(sparse clone `/tmp/ha_sonos_integration_src`, **statique uniquement**,
autorisation user) :

- **Replay des favoris** : `media_browser.py` (`favorites_folder_payload`,
  `media_content_type="favorite_item_id"`, `media_content_id=favorite.item_id`)
  → `media_player.py:597` → **`_play_favorite` (`media_player.py:405-427`)** :
  `uri = favorite.reference.get_uri()` ; si
  `soco.music_source_from_uri(uri) in [MUSIC_SRC_RADIO, MUSIC_SRC_LINE_IN]` →
  `soco.play_uri(uri, title=favorite.title, meta=favorite.resource_meta_data)`
  → `SetAVTransportURI` + `Play`. **Correspondance exacte avec le wire observé**
  (URI percent-encodée + DIDL cloud d'origine).
- Les favoris viennent du **compte Sonos** : `favorites.py:109`
  `soco.music_library.get_sonos_favorites(full_album_art_uri=True)` — l'user a
  enregistré ces radios via **l'app Sonos officielle** ; HA les replaye telles
  quelles (URI cloud + DIDL).
- `soco/core.py:3339` : `r"^x-sonosapi-stream:"` → `MUSIC_SRC_RADIO`.
- **Aucun** code `tunein`/`sonosapi`/`radiotime` dans l'intégration : elle ne
  *génère* pas `tunein:NNNN`, elle le **replaye** depuis le cloud Sonos.
- **Le client WS « v1 API » du .2 = la même intégration** : `manifest.json`
  requiert `sonos-websocket==0.2.0` ; `speaker.py:19-21` importe
  `SonosWebsocket` (`:117` `self.websocket`). Namespaces observés
  (`playback:1`, `playbackMetadata:1`, `playerVolume:1`, `settings:1`,
  `groups:1`) = API WS v1 émulée par la VM. Le polling
  `DeviceProperties/GetAutoplayRoomUUID` + `GetAutoplayLinkedZones` (dès
  08:55:44, toutes les ~30 s) = `switch.py:125-148 _get_tv_autoplay_state`.
- ⚠ **Correction d'attribution** : les mentions historiques « Music
  Assistant » de cette doc = **intégration Sonos cœur** (user : « Non pas
  Music Assistant !! » — prouvé par le source).

### Métadonnées du favori NRJ (récupérées via `GetPositionInfo` localhost)

```xml
<dc:title>NRJ</dc:title>
id="10092064tunein%3A4371"
upnp:class object.item.audioItem.audioBroadcast
desc id="cdudn" … SA_RINCON77575_X_#Svc77575-0-Token
```

→ **`tunein:4371` = NRJ** (France). `SA_RINCON77575_` = service TuneIn legacy
côté cloud Sonos (le GT porte `SA_RINCON1_/13_/3_/65031_`).

### Espace d'ID : `tunein:NNNN` = ID TuneIn **legacy** du cloud Sonos

- Grep statique `anacapad.orig` (donateur fw86 — `find -maxdepth 7` →
  `app/install/bin/`) : `enableTuneInMigration`, `enableTuneInReplacement`,
  « …igrated TuneIn account file and push. legacyTuneInReplaced UserIdHash [%s]
  already exists… », `x-sonosapi-stream:` adjacent à `TuneIn` → espace d'ID
  **legacy** migré côté cloud Sonos.
- **≠ ID OPML public** : `s4371`, `s4660`, `s20579` sondés → `Tune.ashx`
  HTTP **400** ; probe legacy `api.tunein.com` → 400 Bad Request. Pas de
  conversion `NNNN → sNNNN` publique.
- **Mais le titre résout** : `Search.ashx?query=NRJ France&feedback=no` →
  `<outline … text="NRJ" … Tune.ashx?id=s2339>` → NRJ France = **`s2339`**
  (déjà prouvé à 09:28).

### Fix VM implémenté (`player.py`, version finale déployée pid 1723239 @ 09:54)

1. **`_tunein_station_id`** : décode le percent-encoding de la tête avant `?`
   (`urllib.parse.unquote`) → `tunein%3A4371` → ID `4371`. Avant : l'URI
   favori percent-encodée échouait au `re.fullmatch(r"s?\d+")` → retombait sur
   « scheme non résoluble » **sans même tenter** l'OPML.
2. **`_didl_title(meta)`** : extrait `<dc:title>` du DIDL stocké
   (`html.unescape` — voir quirk parser ci-dessous).
3. **`_resolve_tunein_by_title(title)`** : GET
   `https://opml.radiotime.com/Search.ashx?query=<titre>&feedback=no` (UA
   `Sonos/9.2`, timeout 8 s, `asyncio.to_thread`) → garde les `<outline>` avec
   `Tune.ashx?id=s` (exclut shows/podcasts `c=pbrowse`) → préfère le match
   exact casefold du texte, sinon le premier → `sNNNN`.
4. **Cascade universelle dans `_start_proc` (2 niveaux)** : (1) ID déjà en
   forme OPML (`sNNNN` — ex. `ST:sNNNN` de l'app officielle) → `Tune.ashx`
   direct ; (2) sinon → recherche par titre (`dc:title` du favori). Échec
   total → log explicite « NON résoluble » + PLAYING simulé (**pas de crash**).

> **Décision user 23/12 (après-midi)** : « je ne veux pas de carte local, ce
> projet n'est pas que pour moi, c'est pour tout le monde, donc un code propre
> et universel. Si ça ne peut pas marcher alors ça ne marche pas, c'est tout. »
> → la carte `_TUNEIN_ID_MAP {"4371": "s2339"}` (intermédiaire 09:45) a été
> **supprimée** : aucun ID de station codé en dur, et un **garde-fou de test**
> (`test_tunein.py`) vérifie que `player.py` ne définit plus `_TUNEIN_ID_MAP`.
> Corollaire : **jamais de probe aveugle `sNNNN` sur un ID legacy nu**
> (`tunein:4371` → sonder `s4371`) — si `s4371` existait un jour dans
> l'espace OPML, on jouerait une station que l'utilisateur n'a pas choisie ;
> les IDs legacy passent uniquement par la résolution par titre.

### Quirk parser VM (documenté, NON corrigé — backlog)

`soap.py:9 parse_request` (regex) stocke le texte brut **sans** décodage des
entités (`&amp;`/`&lt;` conservés) → `response_xml` re-échappe à la sortie →
`GetPositionInfo` affiche le DIDL double-échappé (`&amp;lt;`). Décision : ne
**pas** changer le parser global — la chaîne NOTIFY de `events.py` fonctionne
actuellement par accident (émetteur simple-échappe → VM stocke échappé → VM
embarque brut → HA décode) ; un décodage global produirait du XML NOTIFY
malformé (régression façon KeyError 09:20). À la place `html.unescape` côté
consommation (`_didl_title`). Fidelity parser/émets = backlog.

### Vérification bout-en-bout (code final, serve pid 1723239 @ 09:54)

| Test | URI posée (SOAP) | Log player | Résultat |
|---|---|---|---|
| **A'** — favori NRJ exact | `tunein%3A4371?sid=303&amp;flags=8292&amp;sn=1` + DIDL favori NRJ | `TuneIn résolu (titre « NRJ » → s2339) → https://streaming.nrjaudio.fm/…` (09:54:33) | **PLAYING réel** (ffplay) — cascade **titre** universelle, sans carte |
| **C'/C''** — format app officielle | `x-sonosapi-radio:ST:s2339?sid=250&amp;flags=8224&amp;sn=0` (sans meta) | `TuneIn résolu (OPML public s2339) → https://streaming.nrjaudio.fm/…` (09:54:42) | **PLAYING réel** (ffplay pid 1723367 sur C'') — OPML **direct** |
| **D'** — ID legacy SANS titre | `tunein%3A12345678?sid=1&amp;flags=1&amp;sn=1` + meta vide | `TuneIn « 12345678 » NON résoluble (ID OPML inconnu / titre « inconnu » introuvable au catalogue public) — PLAYING simulé, AUCUN son` (09:54:51) | **Échec honnête** : pas de ffplay, pas de crash, état PLAYING simulé |
| Stop | — | — | **STOPPED**, ffplay 0, **0 traceback** ; .2 a re-souscrit GENA au restart (4 services seq 0 **tous 200** sur :1401) + `GetPositionInfo`/POST 200 |

(Historique : la version intermédiaire 09:45 avec carte locale `_TUNEIN_ID_MAP`
avait passé A (map) et B (`99999999` → titre) — la carte a ensuite été
supprimée sur décision user ; le chemin titre de B est redevenu le chemin
principal de A'.)

- **`tests/test_tunein.py`** (offline) : **11/11 vert** — extraction d'ID
  (favori NRJ percent-encodé, `tunein:4660` brut, `ST:s2339`, `s2339`,
  `tunein:s2339`, `""`), `_didl_title` sur le DIDL favori échappé exact + brut
  + vide + sans DIDL, **garde-fou `hasattr(player, "_TUNEIN_ID_MAP") == False`**
  (aucune carte locale — décision user). Ajouté à `run_all.sh`.
- Suite : wire 0 failure ; rouge **préexistant** intact (test_app_loopback :122
  nom instance mDNS).

### Résoudre « en tapant dans l'API Sonos » (cloud) ? — NON (preuve firmware)

Question user (23/12) : « On peut pas resolve en tapant dans l'API de sonos ?
Ca marche pas ? »

Preuves RE statiques `anacapad.orig` (fw86.0, grep -a) :

- La conversion est faite par le firmware **au moment du
  SetAVTransportURI** : « Successfully converted TuneIn while settingAVT »,
  « TuneIn Migration enabled from **FCS** » (feature-flag cloud),
  « legacyTuneInReplaced », « Failed to add migrated TuneIn account to
  accounts list » → le mapping ID legacy → station vit **chez le cloud Sonos,
  attaché au compte**.
- Hosts cloud Sonos : `https://sonar.ws.sonos.com` et
  `https://%s-%s.lower-sslauth.sonos.com%s` (sous-domaines par
  household/device). **Aucun chemin radiotime/TuneIn public dans le
  firmware** — la résolution passe uniquement par le cloud.
- Auth cloud = **identité household + device** : en-têtes
  `X-Sonos-Household-Id` / `X-Sonos-Muse-Household-Id` /
  `X-Sonos-MuseHouseholdId`, `X-Sonos-DeviceCert`, `X-Sonos-Device-Id`,
  `X-Sonos-Api-Key`.

→ **Il n'existe aucune API Sonos publique/sans compte** pour cette
résolution. L'utiliser imposerait d'envoyer le HHID de l'user (+ cert
device) vers des endpoints privés inférés en RE : (1) pas universel (compte
Sonos requis — contredit la décision user « pour tout le monde »), (2) les
secrets ne se mettent jamais dans le projet, (3) fragile (API non documentée,
flags FCS changeants, risque ToS/blocage — l'appareil donateur est un ancien
ampli **retiré du foyer**, état d'enregistrement cloud anomale), (4) aucune
alternative locale non plus : un vrai Sonos **n'expose jamais** l'URL de flux
résolue (`GetPositionInfo` renvoie l'URI d'origine — résolution interne
firmware↔cloud), et faire résoudre un vrai Sonos = le faire jouer = INTERDIT.

Voie **théorique optionnelle** (déconseillée) : résolveur « Sonos cloud »
par-user lisant SON PROPRE HHID dans une config locale hors repo — API
privée, risque ToS, casse possible, et toujours pas universel. L'équivalent
« sans Sonos » déjà en place : l'**OPML public TuneIn** (même catalogue
public) — direct pour `sNNNN`, par titre pour les IDs legacy.

### Ce qui reste

- **Stations `4660` et `20579`** : noms inconnus — mais la résolution **par
  titre** les couvre dynamiquement (tous les favoris Sonos portent un
  `<dc:title>` — prouvé pour NRJ). Aucun pinnage nécessaire, aucun ID codé en
  dur.
- Un ID cloud legacy **sans titre exploitable** (meta absente/vide) reste
  **non résoluble** hors-ligne : l'espace d'ID legacy ≠ OPML et, sans accès au
  cloud Sonos, la conversion est impossible — la VM le dit explicitement
  (« NON résoluble », PLAYING simulé, pas de son) au lieu d'inventer une
  station. Limite structurelle acceptée (décision user : « si ça ne peut pas
  marcher, ça ne marche pas »).