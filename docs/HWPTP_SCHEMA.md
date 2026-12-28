# HWPTP_SCHEMA — schéma de messages du bus `hm://hwptp` (esquisse 100 % texte)

Date : 2026-12-22. Cible : `<repo>/donor0_jffs2/app/install/bin/anacapad.orig`
(ELF PPC big-endian fw `86.0-67170`, sha256 `c146747d…`).
Méthode : analyse **exclusivement textuelle** des chaînes de
`/tmp/rea_cli_work/out/mystrings_big.txt` (92 722 chaînes ≥5 caractères, offsets de fichier),
fenêtres ±8 Ko autour de chaque cluster known (`/tmp/hwptp_schema/extract.py`).
**Pas de Ghidra, pas de qemu.** Toutes les chaînes citées sont **verbatim** avec leur offset
(**PREUVE**) ; les inférences de layout/sémantique sont marquées **[DÉDUCTION]**.
Complète REA_FINDINGS.md §4.2 et PROTOCOL.md « Sync horloge & grouping ».

---

## 0. Ce que le bus est (vue d'ensemble)

**PREUVES.** Le bushwptp est intégralement piloté depuis l'**eSDK Spotify embarqué** :
toutes les chaînes hwptp adjacentes portent des chemins source
`/var/lib/spotify/buildagent/teamcity/work/…/esdk/src/…` (`util.c` @0xca9d40,
`modules/mod_track_playback.c` @0xcaec34, `track.c` @0xcb03d4, `code/apio.c` @0xcb1c20,
`ap_send.c` @0xcb54b4, `code/cache_restrictions.c` @0xca9f9c) — le module hôte est
`mod_track_playback.c` de l'eSDK, hébergé par le zoneplayer (`../anacapa-1.0/oc/zone/zoneplayer/`).

Le bus est un **registre d'état playback par appareil + bus de commandes**, exposé sous forme
d'URN `hm://…` (une par sujet), consulté/mis à jour via des requêtes HTTP dont les erreurs sont
« Failed to send … (error %d) » et dont les payloads sont **nanopb** (voir §6). L'appareil
s'enregistre (« Will try again to register in HWPTP in %lu ms » @0xcaef98), publie son état
(PUT state), reçoit des commandes (« Got %s from hwptp » @0xcafa00) et publie de la
télémétrie sur un bus séparé `hm://hwp-events/v1/log_event` @0xcb68dc.

**[DÉDUCTION].** Rôle dans le grouping : le **coordinateur** détient la file (via
`x-rincon-queue:` / `queue` topic) ; quand l'app (ou un membre) pilote un autre appareil,
celui-ci « pull » le playback (`pull_playback`) et le coordinateur lui pousse la file complète
(`replace_state`). Les membres en délégation ignorent les événements locaux (voir §5.3).
Ce sont les mêmes briques que REA_FINDINGS §4.2(i), complétées ici par le vocabulaire complet.

---

## 1. Vocabulaire des topics (PREUVES)

Cluster @0xca9d8c–0xca9f1c + 0xcb0080 :

| Offset | Chaîne verbatim | Lecture |
|---|---|---|
| 0xca9db8 | `hm://hwptp/v1` | base du namespace v1 |
| 0xca9d8c | `hm://hwptp/v1/devices` | racine du registre d'appareils |
| 0xca9da4 | `hm://hwptp/v1/tsv` | historique TSV |
| 0xca9dc8 | `%s/devices/%s/state` | 1er %s = base, 2e = uuid appareil |
| 0xca9ddc | `%s/devices/%s/state_conflict` | |
| 0xca9dfc | `%s/devices/%s/volume` | |
| 0xca9e14 | `%s/devices/%s/play` | |
| 0xca9e28 | `%s/devices/%s` | **registre/dés-enregistrement de l'appareil** (cf. « Failed to send delete request » @0xcaffe0, « Delete device error » @0xcaf250) |
| 0xca9e38 | `%s/devices/%s/set_shuffle` | |
| 0xca9e54 | `%s/devices/%s/set_repeat` | |
| 0xca9e70 | `%s/devices/%s/pull_playback` | |
| 0xca9e8c | `%s/devices/%s/queue` | |
| 0xca9ea0 | `hm://hwptp/v2/resolve/%s/%d/%s` | résolution v2 (3 paramètres : %s/%d/%s) |
| 0xca9ec0 | `%s/content_encryption_key/%s` | clé de chiffrement de contenu |
| 0xca9ee0 | `%s/cache_key` | |
| 0xca9ef0 | `%s/offline/restrictions` | restrictions hors-ligne |
| 0xca9f08 / 0xca9f10 / 0xca9f1c | `random` / `encryption` / `checksum` | **[DÉDUCTION]** valeurs d'enum de restriction (adjacentes à `cache_restrictions.c` @0xca9f9c, `SpRestrictDrmMediaFormats` @0xca7a18) |
| 0xcb0080 | `hm://hwptp/v1/` | variante base (préfixe concaténé) |
| 0xcb68dc | `hm://hwp-events/v1/log_event` | bus télémétrie distinct (§4.9) |

**[DÉDUCTION]** `hm://` = schéma de messagerie interne Sonos (« hm »), résolu en HTTP par une
couche locale (pas libhwmessagelib/netlink : cf. PROTOCOL.md correction 2026-12-22).
Les topics `hm://hwp/v1/{notify,resolve,settings,state}` : 0 occurrence dans anacapad (autre composant).

---

## 2. Messages émis par l'appareil (encodeurs nanopb — PREUVES)

Format des erreurs d'émission : « Error encoding X! » / « Failed to send X (error %d) ».

| Offset | Encodeur | Erreur d'envoi | Topic |
|---|---|---|---|
| 0xcaebfc | `StateRequest` | « Failed to send put state request (error %d) » @0xcaed68 | `/state` |
| 0xcaf2d4 | `StateConflictRequest` | « Failed to send state conflict request (error %d) » @0xcaf2fc | `/state_conflict` |
| 0xcaf45c | `DevicesRequest` | « Failed to send register request (registered:%d) (error %d) » @0xcaf48c | `/devices/%s` |
| 0xcafcf0 | `PlayCommand` | « Failed to send play request (error %d) » @0xcafd30 | `/play` |
| 0xcafd94 | `ConnectShuffleRequest` | « Failed to send shuffle request (error %d) » @0xcafdbc | `/set_shuffle` |
| 0xcafde8 | `ConnectRepeatRequest` | « Failed to send repeat request (error %d) » @0xcafe10 | `/set_repeat` |
| 0xcb0024 | `ConnectPullPlaybackRequest` | « Failed to send pull playback request (error %d) » @0xcb0050 | `/pull_playback` |
| 0xcaeea8 | `AddToQueueCommand` | « Error sending queue request » @0xcaeecc | `/queue` |
| 0xcb0d74 | volume request | « Failed to send volume request (error %d), rate limited » @0xcb0d94 / (error %d) @0xcb0dcc | `/volume` |
| 0xcb0234 | `TSV` | « Failed to send tsv (error %d) » @0xcb0188 / « tsv response error %d » @0xcb01a8 | `/tsv` |

### 2.1 StateRequest (PUT state) — layout inféré

**PREUVES (champs)** :
- « %s: State machine: %s state: %s paused: %d seek_to: %i alias: %u » @0xcaea5c → machine,
  état, paused, seek_to (signé), alias (unsigned)
- « Schedule additional PUT state. state_id=%s, timestamp=%llu, reason=%d » @0xcaed94 →
  state_id (string), timestamp (uint64), reason (int)
- « pos=%u » @0xcaebd4 ; « current_pos=%u, previous_pos=%u » @0xcaebdc
- « State update, position: %lu previous position: %lu, empty: %d counter: %lu source: %d » @0xcaed10
- « Sending state conflict: machine: %s state: %s paused: %d available: %d position: %u » @0xcaf280
  (même trio machine/état/paused + available/position)

**[DÉDUCTION] schéma probable** (noms nanopb au pluriel de la famille `state_machine` vu en §3.1) :

```
StateRequest {
  string state_machine_id;   // ex. identifiant de machine à états (§3)
  string state_id;           // état courant
  bool   paused;
  int32  seek_to;            // position cible (-1 = pas de seek)
  uint32 alias;              // alias d'appareil (Spotify Connect multi-room)
  uint32 position;           // position courante (pos/current_pos)
  uint64 timestamp;          // horloge locale
  int32  reason;             // enum : periodic / progress / conflict / …
}
```

### 2.2 DevicesRequest / DevicesResponse (enregistrement)

**PREUVES** :
- « %s: first_state.state_index %d out of range [0, %d) » @0xcaf158 → champ imbriqué
  `first_state.state_index` (int) — la reprise se fait par **index d'état** dans la réponse
- « time_to_first_update_requested: %u ms, next_push_ms_played set to: %u ms,
  periodic_update_time_ms requested: %u ms » @0xcaf18c → trois délais ms dans la réponse
- « RE-REGISTERING » @0xcaf47c ; « Devices response error » @0xcaf088 ;
  « Devices put response error » @0xcaf264 ; « Failed to decode DevicesResponse: %s » @0xcaf0f8 ;
  « Setting next_push_ms_played to UINT_MAX - no periodic updates » @0xcaf530
- « Sending a per-track periodic update to track-playback. current-position %u
  periodic_update_counter %u » @0xcaf4c8 ; « Next per-track periodic update will happen in %u ms,
  (requested interval from backend: %u ms) » @0xcaf570

**[DÉDUCTION]** DevicesRequest = { registered(bool), device info…, first_state{state_index} } ;
DevicesResponse = { time_to_first_update_requested, next_push_ms_played, periodic_update_time_ms,
first_state{…} }. Le backend **pousse** la périodicité de mise à jour d'état par appareil.

### 2.3 ConnectPullPlaybackRequest / PlayCommand / queue / shuffle / repeat

**PREUVES** :
- Pull : « Delayed QueueUri (%d) » @0xcb000c ; « Clearing track pipeline due to pull playback: »
  @0xcacf60 ; événements ESDK `PULL_PLAYBACK` @0xcab100 et `PULL_PLAYBACK_NO_PLAYBACK_INTERRUPTION`
  @0xcab110 ; « Pull playback error » @0xcaf228 ; « pull playback » @0xcacf90
- Play : « Error encoding PlayCommand request! » @0xcafcf0 ; header `X-Spotify-Connect-Disabled`
  @0xcafd14 ; « Play command error » @0xcaf23c ; « PLAY_FILE %d: %s (seek to %d) bitrate: %u » @0xcaf720
- Queue : « Error encoding AddToQueueCommand! » @0xcaeea8 ; « Queueing delayed URI (%s) » @0xcaee8c ;
  « Queue reply error » @0xcaf3b4 ; asserts `index >= 0 && index < MAX_NUM_TRACKS` @0xcaeee8,
  « State has track_idx -1 » @0xcaef10, « Reference to non-existing track: %d >= %d » @0xcaef28,
  « index < MAX_NUM_STATES » @0xcaef54, « Reference to non-existing state: %d >= %d » @0xcaef6c
- Shuffle/repeat : « Set shuffle error » @0xcaf200, « Set repeat error » @0xcaf214

**[DÉDUCTION]** AddToQueueCommand porte un index de piste (0..MAX_NUM_TRACKS, -1 autorisé =
« State has track_idx -1 ») ; les states sont indexables (MAX_NUM_STATES) → la file/les états
sont des **tables indexées** dans l'eSDK, et l'index de state (`state_index`) sert de référence
de reprise entre appareils. ConnectShuffleRequest/ConnectRepeatRequest = booléen d'état
(SpPlaybackEnableShuffle/EnableRepeat @0xca7594/0xca75ac).

### 2.4 TSV (fin de lecture, topic `/tsv`)

**PREUVES** :
- « TSV: play_track: %s ** ms_played: %llu ** playback_id_v3: %s ** next_playback_id: %s » @0xcb01dc
- « Storage full, TSV lost! » @0xcb01c4 ; `tsv_lost` @0xca90f4 (contexte « Event overflow: » @0xca90e0)
- source `endsong.c` : « ms_played:%zu » @0xcb6714, « no track ID: played:%zu, ms:%zu » @0xcb67a4,
  « Overwriting EndSong track_id with new value! » @0xcb6774, « intent (%s) » @0xcb67f8
- événement `ENDSONG` @0xcaafc0, `ENDSONG_FAILED` @0xcaafc8 ; « Sending EsdkPlaybackStats log failed » @0xcacaac

**[DÉDUCTION] schéma TSV** :

```
TSV {
  string play_track;        // id/pbid de la piste lue
  uint64 ms_played;         // ms écoutés (varint → %llu)
  string playback_id_v3;    // identifiant v3 de session de lecture
  string next_playback_id;  // id de la session suivante (chaîne de continuité)
}
```
TSV = « Track State Vector »/historique de fin de piste envoyé au backend (télémétrie Sonos,
pas Spotify — le `**` séparateur est un format de log local). `next_playback_id` enchaîne les
sessions pour la suite du parcours d'écoute.

### 2.5 Volume

**PREUVES** : « Error encoding volume request! » @0xcb0d74 ; « Sent volume request, volume %u,
ongoing %u, ch %d » @0xcb0df8 ; « Volume cb error %d channel_id %d, ongoing %u » @0xcb0d20 ;
« Pending volume %u, %u/%d ongoing » @0xcb0d50 ; API_RATE_LIMIT @0xcaaf50 ;
« Ignoring volume change (%u) while setting state / delegating. » @0xb97db8 ;
« Sent group volume change %u to eSDK (mute %d) » @0xb957a4.

**[DÉDUCTION]** `SetVolumeCommand` (émis vers `/volume`) : { uint32 volume; int32 channel_id;
(bool mute — via le chemin group volume « (mute %d) ») }. Le rate limiting est côté émetteur
(« rate limited »), cohérent avec API_RATE_LIMIT.

---

## 3. Messages reçus (dispatch « Got %s from hwptp » — PREUVES)

**Dispatch** @0xcafa00 : « Got %s from hwptp » ; fallback « Got unknown command from HWPTP: %s »
@0xcafb3c. Les commandes reçues sont des **strings littérales adjacentes** @0xcafa14–0xcafb24 :

| Offset | Commande | Décodeur / suites |
|---|---|---|
| 0xcafa14 | `replace_state` | « Failed to decode ReplaceStateCommand: %s » @0xcaeddc, assert `tmp_replace_cmd->state_machine.state_machine_id[0] != 0` @0xcaf874 |
| 0xcafa24 | `set_volume` | « Failed to decode SetVolumeCommand: %s » @0xcafa30 |
| 0xcafa74 | `log_out` | (SpConnectionLogout @0xb97164, « Still logged in. Logging out first. » @0xca9120) |
| 0xcafa7c | `observe_state` | `OBSERVE` @0xcafa8c, « Device is the Active device, Accepting Observe Command » @0xcafac8 |
| 0xcafb00 | `stop_and_observe` | `STOP_OBSERVE` @0xcafb14, « stop observe » @0xcafb60 |
| 0xcafb24 | `product_state_change` | (`NEW_PRODUCT_STATE` @0xcaae88) |

Réponses à PUT state : « Failed to decode tp_StateResponse. » @0xcaf938, `STATE_RESP` @0xcaf9f4,
« Failed to decode StateResponse: %s » @0xcaf8fc, « Got state response » @0xcaf8ac,
« eSDK is inactive. Ignoring state response. » @0xcaf8d0, « State cb error » @0xcaf8c0.
Réponses conflict : « Failed to decode StateConflictResponse: %s » @0xcaf828,
« Got state conflict response » @0xcaf80c, « State conflict cb error » @0xcaf7f4.
Autres : « Devices response error » @0xcaf088, « Failed to decode DevicesResponse: %s » @0xcaf0f8,
« Queue reply error » @0xcaf3b4, « Put state error (default cb) » @0xcaf394.

### 3.1 ReplaceStateCommand (poussée par le coordinateur) — layout inféré

**PREUVES de champs** :
- `state_machine.state_machine_id` — nom de champ **verbatim** dans un assert :
  « tmp_replace_cmd->state_machine.state_machine_id[0] != 0 » @0xcaf874 (chaîne obligatoire, non vide)
- « External URL=%s, num_files=%d, state_id=%s » @0xcafc1c et « External URL=%s, num_files=%d »
  @0xcafc9c → external_url (string), files (table, comptage), state_id (string)
- « No next file in supported format » @0xcafc48, « No ingested file in supported format for
  upcoming » @0xcafcbc, « TW_FORMAT_CHANGE fall_back_to_ingested_track » @0xcafc6c,
  « change format » @0xcafb90 → les files portent des fichiers avec formats (media_format/drm_format,
  cf. énum @0xcad368–0xcad3b0 : `ogg/vorbis`, `mp4/aac-lc`, `spac/aac-he-v2`, `video-manifest`,
  `flac/flac-24bit`)
- « Play new state machine position: %lu » @0xcaf7cc ; « Current state_id changed from '%s' to
  '%s'. Restarting track. » @0xcaf74c

**[DÉDUCTION] schéma** :

```
ReplaceStateCommand {
  StateMachine state_machine;   // { string state_machine_id; … }
  string state_id;
  string external_url;          // URI de la source externe (queue coordinateur)
  repeated File files;          // num_files : { id, uri, media_format, drm_format, … }
  uint32/uint64 position;       // « Play new state machine position: %lu »
  bool paused;
}
```
`replace_state` = la commande par laquelle le **coordinateur synchronise un membre** : nouvelle
file (external_url + files[]) + état de lecture. Le membre traite « Restarting track » si le
state_id change (resync §5.2).

### 3.2 Observe (membre passif)

**PREUVES** : « %s: Observe state: %s paused: %d » @0xcaaa0 ; « Null state machine for observe »
@0xcafa94 ; « No current_state » @0xcafab4 ; « Prev state machine: %s state: %s paused: %d »
@0xcaeac4 ; événements `OBSERVE_PLAY` @0xcaa9d0 ; R_SPOT_EVT handlers (BECAME_ACTIVE/INACTIVE,
LOGGED_OUT, PLAYBACK_PLAY/PAUSE/DONE) @0xb97ef8–0xb97ff4 ; « Spotify eSDK source selected,
isDelegating %d, isActive %d » @0xb97a84.

**[DÉDUCTION]** `observe_state` demande à un appareil **inactif** d'observer l'état (membre du
groupe qui n'est pas la source) : il suit l'état sans le publier (« eSDK is inactive. Ignoring
state response »). `stop_and_observe` réactive le contrôle. C'est le mécanisme « become
member/observer » d'un groupe Sonos.

### 3.3 Log out

**PREUVES** : « Got %s from hwptp » → `log_out` @0xcafa74 ; « SpConnectionLogout » @0xb97164 ;
« Track playback logging failed.  Logout forced. » @0xca8da4 ; « Still logged in. Logging out
first. » @0xca9120 ; « Permanent error. Requesting logout. » @0xcaf0d4 ;
LOGGED_OUT @0xcab14c, RELOGIN @0xcab158.

---

## 4. Résolution v2, offline, télémétrie

### 4.1 `hm://hwptp/v2/resolve/%s/%d/%s` (PREUVE @0xca9ea0)

**[DÉDUCTION]** trois paramètres : (uuid?, index, uri?) — résolution d'un item de file pour un
appareil membre : à partir de l'URI `x-rincon-queue:<coord>#<idx>` (REA_FINDINGS §4.2.4), le
membre résout la piste n°idx de la file du coordinateur. Contexte adjacent : `DBG_RESOLVE`
@0xcaad64, `LOCAL_APRESOLVE` @0xcab074, « Could not decode CDN URLs: %s » @0xcb1a44.

### 4.2 Clés et restrictions (PREUVES @0xca9ec0–0xca9f1c)

`%s/content_encryption_key/%s`, `%s/cache_key`, `%s/offline/restrictions` (+ enums
`random`/`encryption`/`checksum`). Contexte : `SpSetDownloadPosition`/offline
(`ACTIVATE_OFFLINE_PLAYER` @0xcab238, `RESOLVE_OFFLINE` @0xcab294, `OFFLINE_RESTRICTIONS`
@0xcaaf0c, « Track key exists in memcache at slot: %zu » @0xcb1500).
**[DÉDUCTION]** : téléchargement de pistes chiffrées pour mode hors-ligne ; `/tsv`-like cache
de clés ; restrictions = ce qui est interdit de mettre en cache (DRM).

### 4.3 hwp-events (télémétrie, PREUVES @0xcb6894–0xcb7000)

« evs_default_cb %s. error %d » @0xcb6894 ; « Error encoding %s » @0xcb68b0 ;
« Error encoding envelope » @0xcb68c4 ; `hm://hwp-events/v1/log_event` @0xcb68dc ;
« Error sending %s » @0xcb68fc ; types : `EsdkPlaybackStats` @0xcb6fac,
`EsdkPlaybackErrors` @0xcb6fc0, `EsdkHttpErrors` @0xcb6fd4, `EsdkDownload` @0xcb6fe4,
`EsdkEvent` @0xcb6ff4, `EsdkCapabilities` @0xcb7000.
**[DÉDUCTION]** envelope = { string type; bytes payload(nanopb) } envoyé en POST à
`hm://hwp-events/v1/log_event`. Champs EsdkDownload (verbatim @0xcb8130) :
`device_id=%s, playback_id=%s, track_uri=%s, source=%s, hostname=%s, url=%s, error_code=%d,
stack_error_message=%s, stack_error_code=%d, response_status_code=%d`.

---

## 5. Machine à états observée

### 5.1 Cycle de vie (eSDK mod_track_playback)

**PREUVES** (chrono reconstituée depuis les chaînes) :
1. **Register** : « Will try again to register in HWPTP in %lu ms » @0xcaef98 → DevicesRequest
   (first_state.state_index) → DevicesResponse (time_to_first_update_requested,
   next_push_ms_played, periodic_update_time_ms) @0xcaf18c.
2. **Refresh périodique** : « state_refresh_timer set to %u (received %u, jitter %u) » @0xcaecd8,
   assert `jitter_ms < timeout_ms` @0xcaec1c ; « State update, position: %lu previous position:
   %lu, empty: %d counter: %lu source: %d » @0xcaed10 ; « Setting next_push_ms_played to
   UINT_MAX - no periodic updates » @0xcaf530.
3. **PUT state** sur `/state` (§2.1) + **PUT correctif** : « Playback started progressing after
   %llums. Send correcting PUT state for state_id %s » @0xcaff2c (variante « Don't send »
   @0xcaff84) ; refus : « Ignore correcting PUT state. Missing current_state » @0xcafe84,
   « Already sent or not required » @0xcafeb8, « state_id mismatch %s vs %s » @0xcafef4.
4. **Commandes** reçues (§3) : replace_state / set_volume / log_out / observe_state /
   stop_and_observe / product_state_change.
5. **TSV** en fin de piste (§2.4), puis EndSong.

### 5.2 Désynchronisation & recovery (PREUVES)

Détection (réponse vs attente) : « expected state_machine_id %s got %s » @0xcaeb24 ;
« expected state_id %s got %s » @0xcaeb48 ; « expected paused %d got %d » @0xcaeb64 ;
« Got previous state reference that doesn't match our current local state reference,
ignoring state response » @0xcaf95c.
Recovery : « Current state_id changed from '%s' to '%s'. Restarting track. » @0xcaf74c ;
« State conflict response changed the state_id. Restarting track. » @0xcaf78c ;
« shifting to paused state state_id=%s » @0xcaf5dc ; « Shifting state, operation: %d,
initial_playback_position: %lu » @0xcaf604 ; « Stale event for ID %d » @0xcad094 ;
« Latency: latencies are set to 0 on track transitions » @0xcb0b64.

### 5.3 Conflict (PREUVES)

« Sending state conflict: machine: %s state: %s paused: %d available: %d position: %u »
@0xcaf280 → StateConflictRequest (`/state_conflict`) → StateConflictResponse ;
« Conflict response pending and %d/%d in buffer. Waiting » @0xcaf35c ;
« Conflict cache full, trying to send again. » @0xcaf330.
**[DÉDUCTION]** StateConflictRequest = même trio StateRequest + available/position (§2.1) :
quand deux machines d'état divergent (deux contrôleurs), l'appareil signale le conflit, la
réponse arbitre et peut changer le state_id → restart (§5.2).

### 5.4 Groupe / délégation (zoneplayer, PREUVES @0xb95xxx–0xba6xxx)

Fenêtre « setting state / delegating » @0xb97968–0xb97ebc :
- « Ignoring audio flush while setting state / delegating. » @0xb97968
- « Ignoring pause while setting state / delegating. isPlaying set to %d » @0xb97d70
- « Ignoring volume change (%u) while setting state / delegating. » @0xb97db8
- « Ignoring seeks (pos %u) while setting state / delegating. » @0xb97e08
- « Ignoring track changed while setting state / delegating. » @0xb97e44
- « Ignoring became inactive while setting state / delegating. » @0xb97e80
- « AudioStreamStart exec outside of eventqueue for delegation » @0xb97ebc

Séamless delegation : « Seeking to %ims in support of seamless delegation » @0xb95440 ;
« Timed out waiting for AudioStart from eSDK during seamless delegation » @0xb95474 ;
« BecomeGroupCoordinator() seamless delegation » @0xba5344 ; « Refreshing expired content
during delegation » @0xba5ba8 ; « Chsnk restart is requested by the new coordinator to avoid
seamless delegation » @0xba45fc ; « HT audio does not support seamless delegation » @0xba45cc.

DelegateGroupCoordinationTo : « will try to delegate to %s » @0xba6874 ; « delegation target %s
not primary » @0xba6850 ; « cannot delegate to oneself » @0xba68b8 ; « UUID %s not part of group »
@0xba6904 ; « failed to copy local GC state to remote GC: %d » @0xba6820 ; « DelegateGroupCoordinationTo
failed %d » @0xba6890.

**[DÉDUCTION]** machine à états groupe (zoneplayer) :
`STANDALONE → (become member) SETTING_STATE → (reçoit replace_state) OBSERVE → (delegate)
DELEGATING → …` ; en SETTING_STATE/DELEGATING tous les événements eSDK locaux sont **masqués**
(§5.4 liste) pour éviter les double-transitions pendant la synchronisation hwptp.

### 5.5 Enums d'événements internes (PREUVES @0xcaa990–0xcab330)

Enum SP_EVENT (module track playback + korn) : `HOSTNAME`, `PLAYBACK_RESUME`, `PLAYBACK_RESUMED`,
`TRACK_RESUME`, `OBSERVE_PLAY`, `SKIP_NEXT`, `SKIP_PREV`, `PLAYBACK_SEEK`, `PLAY_URI`,
`QUEUE_URI`, `QUEUE_FINISHED`, `TRACK_STARTED`, `SET_SHUFFLE`, `SET_REPEAT`, `INTERNAL_SHUFFLE`,
`INTERNAL_REPEAT`, `CONNECT_SET_VOLUME`, `AUDIO_DELIVERY_DONE`, `CONTEXT_FAILED`, `TW_UPDATED`,
`PLAY_FALLBACK_FILE`, `QUEUE_FILE`, `TRACK_FINISHED`, `TRACK_FAILED`, `NOTIFY_TRACK_FAILED`,
`INTERNAL_TRACK_STARTED`, `MEDIA_SEEK`, `PLAYBACK_INITIATED`, `PREVIOUS_POSITION`,
`PLAYBACK_PROGRESS_STARTED`, `SET_DOWNLOAD_POSITION`, `NOTIFY_INTEGRATION_PLAYBACK_STARTED`,
`NOTIFY_INTEGRATION_FINISHED_TRACK`, `NOTIFY_INTEGRATION_HAS_TRACK_LENGTH`, `NOTIFY_TRACK_ERROR`,
`SEEK_COMPLETE`, `EXTERNAL_UNDERRUN_COUNT_POINTER`, `NOTIFY_STREAM_DELIVERED`, `STREAM_START`,
`STREAM_START2`, `STREAM_STOP`, `STREAM_STARTED`, `STREAM_FINISHED`, `STREAM_FAILED`,
`STREAM_CAPPED`, `FILE_SIZE`, `DATA_DOWNLOAD_LATENCY`, `CONNECTIVITY`, `DBG_*`, `HWP_VERSION`,
`ITEM_LIST_CHANGED`, `LOGOUT_REQUESTED`, `METADATA`, `TPAPI_STATE_CHANGE`, `CACHE_ID`, `CACHE_KEY`,
`OFFLINE_RESTRICTIONS`, `CACHE_RESTRICTIONS`, `API_RATE_LIMIT`, `INIT_DONE`,
`UPDATE_PLAYBACK_POS`, `SEEK_COMPLETED`, `MEDIA_SEEK_COMPLETED`, `ENDSONG`, `ENDSONG_FAILED`,
`GROUP_STATE`, `CAN_PLAY`, `PULL_PLAYBACK`, `PULL_PLAYBACK_NO_PLAYBACK_INTERRUPTION`, …
(NB : la tâche parlait « enum de commandes hwptp » @0xcaa9ac ; il s'agit en réalité de l'enum
d'**événements internes ESDK** — les topics hwptp sont des strings séparées, §1.)
Noms de callbacks eSDK (PREUVES @0xb7c… et 0xb95…) : `on_notify`, `on_seek`, `on_apply_volume`,
`on_data`, `on_start`, `on_end`, `on_flush`, `on_pos`, `on_message`, `on_new_credentials`
@0xcb5cdc–0xcb5eb0 ; `RSpotifyPlaybackPlay/Pause/Seek/…` @0xb951ec–0xb952b0.

---

## 6. Transport (PREUVES)

- **nanopb embarqué dans l'eSDK** : @0xcb0e5c–0xcb10c8 — « short read: need 1, have 0 »,
  « too many bits in a varint », « unsupported protobuf type %d », « invalid data size: %d »,
  « expected type %d, got varint instead », « varint out of range: can't fit %lld in %d bits
  (%ssigned) », « a required field not set », « num < 0 », « index doesn't fit ».
  → payloads hwptp = **protobuf binaire (nanopb)**, champs requis possibles.
- **Types** : `%llu` (uint64 : timestamp, ms_played), `%u` (uint32 : position, volume),
  `%d`/`%i` (int32 : reason, channel_id, seek_to, state_index), `%s` (string), booléens (`%d`).
- **HTTP** : erreurs d'envoi « Failed to send … (error %d) » + `async_http_client.cxx`
  (@0xbdf45c, `../anacapa-1.0/oc/zone/common/`) ; header custom `X-Spotify-Connect-Disabled`
  @0xcafd14 sur les requêtes hwptp ; PUT state / DELETE device / GET… ; rate limiting côté
  client (API_RATE_LIMIT @0xcaaf50, « Failed to send volume request (error %d), rate limited »).
- Protobuf est **aussi** utilisé ailleurs dans le binaire (TruePlay node_messages.cpp,
  « tpNodeActionToPBNodeAction » @0xc985b0–0xc988e4, « Protobuf encoding of node request failed ») :
  le préfixe `tp_` de `tp_StateResponse` (@0xcaf938) vient très probablement de là (API TP) —
  **ambiguïté notée en §7**.

---

## 7. Questions ouvertes pour Ghidra (lot de confirmation)

Ancrages = offsets de chaînes (xrefs à résoudre une fois la charge machine disponible) :

1. **Encodeurs/décodeurs hwptp** — croiser les xrefs de : « Error encoding StateRequest! »
   @0xcaebfc (PUT state), « Error encoding ConnectPullPlaybackRequest! » @0xcb0024,
   « Error encoding AddToQueueCommand! » @0xcaeea8, « Failed to decode ReplaceStateCommand: %s »
   @0xcaeddc, « Failed to decode tp_StateResponse. » @0xcaf938, « Failed to decode
   DevicesResponse: %s » @0xcaf0f8 → structurs nanopb réelles (noms de champs + numéros de tag).
2. **`tp_StateResponse` vs StateResponse** — départager si `tp_StateResponse` (@0xcaf938) est un
   type de la famille TruePlay/TPAPI (@0xc985b0 node_messages.cpp) ou du bus hwptp ; chercher
   les descriptors `.pb` compilés (nanopb génère des `_fields[]` avec noms).
3. **`tmp_replace_cmd`** @0xcaf874 — l'assert donne `state_machine.state_machine_id` : lever la
   structure complète ReplaceStateCommand (champs external_url, files[], position…).
4. **tqueue.cxx @0xb7bcd8–0xb7bd18** — résolution `x-rincon-queue:%s#%s` côté coordinateur et le
   remplissage de la file poussée dans `replace_state` (qui écrit `files[]`/`external_url`).
5. **Dispatch SOAP/faultcodes** — « Got unknown command from HWPTP: %s » @0xcafb3c : qui appelle
   le dispatch (le « hm:// » resolver) ; confirmer le mapping topic→commande
   (`%s/devices/%s/queue` → AddToQueueCommand, etc.).
6. **StateRequest `reason`** @0xcaed94 — lever l'enum des raisons de PUT (periodic/correctif/…)
   via les constantes comparées à l'appelant.
7. **`hm://hwptp/v2/resolve/%s/%d/%s`** @0xca9ea0 — sens exact des 3 paramètres (xrefs).
8. **Transport HTTP** — vérifier dans async_http_client.cxx (@0xbdf45c) PUT vs GET, content-type
   des payloads nanopb, et le routeur `hm://` → socket.
9. **DevicesRequest/DevicesResponse** — champs complets de l'enregistrement
   (« first_state.state_index » @0xcaf158) et du delete device (@0xcaffe0).
10. **TSV** — « Error encoding TSV! » @0xcb0234 : confirmer les 4 champs et l'unité de ms_played.

---

## Annexe — limites de la méthode

- Les **numéros de tag nanopb** et l'ordre exact des champs ne sont pas inférables depuis les
  chaînes seuls (seuls les noms cités verbatim dans logs/asserts sont sûrs).
- Les valeurs d'enum (reason, formats, restrictions) sont des chaînes adjacentes ; leur
  appartenance à l'enum hwptp vs à un autre sous-système est déductive.
- Aucune preuve dynamique (oracle/qemu) : tout « schéma » est une hypothèse falsifiable par le
  lot Ghidra §7 ou par une capture hwptp (oracle 2 instances).

---

## Surface d'intégration sonosvm — mapping code (2026-12-22, préparation)

Emplacements exacts où le schéma hwptp (HWPTP_NANOPB.md, agent en cours) sera branché une fois
confirmé — rien d'inventé ici, uniquement le mapping de l'existant :

1. **Nouveau module `src/sonosvm/hwptp.py`** : codec nanopb (d'après HWPTP_NANOPB.md) + client
   de topics (`hm://hwptp/v1/devices/<uuid>/{state,state_conflict,pull_playback,queue,…}` —
   structures déjà documentées dans REA_FINDINGS.md §4.2(i) et le docstring de `follow.py`).
2. **`httpd.py::_route`** : ajouter les endpoints hwptp (méthode/chemins d'après le schéma ;
   le serveur asyncio stdlib actuel ne route que SCPD/SOAP/GENA/statiques — rien hwptp oggi).
   Transport réel = libcurl async (`async_http_client.cxx`) côté firmware ; côté sonosvm,
   l'équivalent = serveur d'topics + client d'abonnement (à confirmer par le schéma : push
   GENA-like vs long-poll vs callback HTTP sortant).
3. **`follow.py::QueueFollower._sync_loop`** : le poll SOAP 2 s (GetTransportInfo/
   GetPositionInfo) devient un **fallback** ; le chemin nominal = réception des topics state
   (state_id, StateRequest/tp_StateResponse) → `dev.member_align(state, pos, track_uri)`
   avec la granularité réelle (pas les secondes de l'horloge UPnP).
4. **`device.py`** : côté coordinateur, publier l'état queue/transport sur les topics dès
   qu'un membre rejoint (`_start_follower` / BCOSG, ~L654-677) ; `member_align` (L679) reçoit
   désormais des messages hwptp ; `ConnectPullPlaybackRequest` sur `/pull_playback` = route
   member-side à servir.
5. **inchangé** : GENA (`events.py`, `http_notify.py`), discovery mDNS, SOAP — hwptp est un bus
   **adjacent**, pas un remplacement (l'horloge reste `libsonos-time-c`/SNTP, hors périmètre
   sonosvm pour l'instant).

Critère d'implémentation : les tests `test_group_two_instances.py` / `test_app_loopback.py`
doivent rester verts (3×0) avec le chemin poll **et** avec le chemin hwptp (les deux cohabitant
via le fallback).

### Implémentation étape 1 — codec `hwptp.py` (2026-12-22, commit `5da435d`) — RÉALISÉ

`src/sonosvm/hwptp.py` (~700 lignes) + `tests/test_hwptp.py` (309 PASS) :

- **Wire (§2.7 résolu)** : tag varint `(fn<<3)|wt`, wt ∈ {0 varint, 2 length-delimited},
  préfixe longueur **varint** (preuve : décodeur déplié 0x10AF8C7C-FC + encodeur
  0x10AF9EC8-DC — voir HWPTP_NANOPB.md §2.7 « Résolution »). `int32` → varint u32
  ≤ 5 octets (pas d'extension de signe — le dépli 5 octets du firmware ne la supporte pas)
  [DÉDUIT wire, capture dynamique attendue]. Encodage déterministe (ordre du schéma).
- **Schéma** : registre `MESSAGES` — 26 entrées (20 messages playback + 6 sous-messages),
  chaque `Field` porte fn/nom/kind/max_size et le statut [CONFIRMÉ]/[DÉDUIT] de §3.
  Non modélisés (ne pas inventer) : StateRequest PUT /state (§5.9 payload inconnu),
  capabilities type 9 (§5.17), content_encryption_key (hors périmètre). Volume =
  `VolumeRequest_e28/e30_CANDIDATE` étiquetés UNRESOLVED (§5.8).
- **Topics (§1.1/§1.3)** : builders (racine devices, tsv, state, state_conflict, volume,
  play, set_shuffle, set_repeat, pull_playback, queue) ; `decode_topic`/`encode_topic`
  avec mapping **documenté uniquement** — `replace_state`/`observe_state`/`stop_and_observe`
  → ReplaceStateCommand, `set_volume` → SetVolumeCommand ; `ping`/`log_out`/
  `product_state_change` non mappés (message non documenté statiquement).
- **Robustesse** : skip des champs inconnus (wt 0/1/2/5), limites (varint ≤10 o, message
  ≤ 1 MiB, profondeur ≤ 32), utf-8 strict, max_size strncpy vérifiés à l'encode.
- **Test** : round-trip encode→decode identité sur les 26 schémas, octets de référence
  protobuf (08 96 01 10 01), int32 négatif 5 octets, erreurs, topics. `run_all.sh` =
  **4 tests** (wire, hwptp, app_loopback, group_two_instances) — le critère d'implémentation
  ci-dessus devient 4×0 verts dans les deux chemins.

**Étapes restantes** : points 2-4 ci-dessus (routes httpd, fallback follow.py, hooks
device.py) — transport à confirmer par capture dynamique (oracle SERVED attendu : le
historique des runs servants = HTTP sans mdnsd). Rien d'intégré aux chemins existants pour
l'instant : `hwptp.py` n'est importé que par son test — les 3 tests historiques sont
inchangés (vérifié : ALL GREEN).
