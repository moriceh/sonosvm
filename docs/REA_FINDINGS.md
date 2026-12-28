# REA_FINDINGS — Analyse Ghidra des binaires firmware Sonos via le CLI `rea` (voie de repli)

Date : 2026-12-22. Contexte : le serveur MCP `rea` ne se connecte pas côté Claude Code
(`CONNECT_TIMEOUT` 30000 ms ; le processus node tourne). Mission : obtenir des résultats
d'analyse Ghidra sur `libhwmessagelib.so.1` et `anacapad.orig` en passant par le CLI `rea`
(voie documentée dans le skill *reverse-engineer-anything*, sections « Continue through an
installed CLI » et « Ghidra startup deadline recovery »).

## 1. Statut net

| Élément | État |
|---|---|
| CLI `rea` (repli) | **Disponible** — `rea-agents@7.2.0`, réutilisé depuis le cache npx de l'enregistrement MCP (`/home/<user>/.npm/_npx/9b9809298fe40d2c/`), aucune nouvelle téléchargement |
| Moteur Ghidra | **Installé et sain** (12.2 PUBLIC, Java 25 supporté, `analyzeHeadless` + décompilateur natif OK) mais **inaccessible via REA** sous la charge machine courante |
| Chemin d'admission REA→Ghidra | **Bloqué** : sonde java à deadline **5 s codée en dur**, non configurable dans 7.2.0 ; échec ETIMEDOUT reproductible (loadavg 38→61 sur 2 cœurs) |
| Résultats d'analyse | **Obtenus hors Ghidra** (strings REA + observations shell étiquetées) : schémas hwptp/hwp et mécanisme de récupération de file côté membre **élucidés au niveau chaînes/symboles/chemins sources** ; pseudocode/adresses de fonctions Ghidra **manquants** |

## 2. Voie de repli CLI `rea` — mise en place

- Enregistrement MCP (`~/.claude.json`, clé `mcpServers.rea`) : commande
  `/home/<user>/.local/share/fnm/node-versions/v24.24.0/installation/bin/node
  /home/<user>/.npm/_npx/9b9809298fe40d2c/node_modules/.bin/rea mcp`, avec
  `GHIDRA_INSTALL_DIR=/home/<user>/ghidra_12.2_PUBLIC/` et
  `JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64`.
- Le cache npx contient `rea-agents@7.2.0` (bin `rea` → `scripts/rea.mjs`) : le CLI a été
  réutilisé tel quel (même version que le serveur MCP), sans `npx -y` ni téléchargement.
  `rea --version` → `7.2.0`. Node v24.24.0 sur le PATH.
- `rea doctor --provider ghidra --json` (11 h 38, loadavg ≈ 38) : node OK, ghidra OK
  (installation, version 12.2, headless, décompilateur natif linux_x86_64),
  **`ghidra-java` en échec** : `runtime_unavailable`, `process_error_code: ETIMEDOUT`,
  détail « Command deadline elapsed ». Le probe java lui-même rend bien sa sortie
  (exit 0, `openjdk version "25.0.5.1"`) — c'est la deadline interne REA qui expire.
- `doctor` confirme par ailleurs : registration `claude_code` **aligned**, identité de
  commande `owned`, skill aligned (v64). Le blocage MCP n'est pas un problème
  d'enregistrement.

## 3. Blocage Ghidra via REA — diagnostic précis

### 3.1 Essais faits (et pourquoi pas de boucle)

1. `rea doctor --provider ghidra --json` — échec `ghidra-java` (ETIMEDOUT), loadavg ≈ 38.
2. `rea decompile-all <libhwmessagelib.so.1> --output … --provider ghidra --json`
   (11 h 47, loadavg ≈ 45, avec `REA_GHIDRA_CHECKPOINT_DIR=/tmp/rea_cli_work/ckpt_small`
   et `REA_GHIDRA_STARTUP_TIMEOUT_MS=900000`) — échec **avant toute analyse** :
   `capability_unavailable` / `unsupported_provider`, `selection_reason: target_unsupported`,
   `operation: open_binary`, avec `java_probe_failure: {code: runtime_unavailable,
   process_error_code: ETIMEDOUT, detail: "…/bin/java: Command deadline elapsed during
   ownership preparation."}`.
3. Pas de nouvelle tentative : même résultat inchangé (échelle de récupération du skill :
   « Do not retry a startup failure that returns the same unchanged result ») et charge
   machine **croissante** depuis (loadavg 61 à 12 h 10).

### 3.2 Cause racine (vérifiée dans le code du paquet 7.2.0)

- La sonde d'admission du provider Ghidra lance `$JAVA_HOME/bin/java` via le wrapper
  « owned command » de REA avec une deadline **codée en dur à 5 s** :
  `dist/cli-runtime/KunaAdmission-*.js` → `timeoutMs: options.timeoutMs ?? 5e3`, et
  l'appelant ne passe aucun `timeoutMs` (seulement `resourceOwner` et `signal`).
- **Aucun moyen de la relever dans 7.2.0** : pas de variable `REA_*JAVA*PROBE*`/deadline ;
  le listing des variables REA ne contient que `REA_GHIDRA_STARTUP_TIMEOUT_MS` (défaut
  330 000 ms), `REA_GHIDRA_DECOMPILE_TIMEOUT_SECONDS`, etc. — toutes **postérieures** à la
  sonde ; les réglages runtime disponibles sont `bridge.max_reply_bytes`,
  `native.matching_representation_bytes`, `regex.matching_deadline_ms`,
  `regex.worker_heap_request_mib` (pas de timeout java probe). `REA_TIMEOUT_S` concerne
  uniquement le « build computer » desktop.
- La JVM elle-même va bien : `java -version` direct ≈ 1,1 s (loadavg 38) / 2,0 s
  (loadavg 59). Ce sont la phase « ownership preparation » du wrapper REA (sweep de
  processus possédés, etc.) + la saturation CPU qui dépassent les 5 s.
- `SUPPORTED_GHIDRA_JAVA_MAJOR = 25` : Java 25 est bien la version supportée — ce n'est
  pas un problème de version JDK. La remediation générique du doctor (« Update JAVA_HOME
  to … JDK 25 or newer ») est **mensongère ici** : le JDK 25 est installé et fonctionnel.
- `REA_GHIDRA_STARTUP_TIMEOUT_MS` (le réglage de deadline de démarrage documenté par le
  skill, 330 s par défaut, exemple 1 800 000 ms) a été identifié et passé, mais **n'est
  jamais atteint** : le blocage se produit à l'admission (sonde java), avant le démarrage
  Ghidra.

### 3.3 Cause environnementale

Machine à **2 cœurs**, loadavg monté de 38 à 61 pendant la session, dû à des charges
parallèles qu'il était interdit de toucher : la boucle oracle `qemu-ppc-static` (sysroot
`/tmp/...`, ne pas toucher) **et** une session Ghidra `analyzeHeadless` distincte
(`/tmp/decrypt_work/ghidra_proj`, projet `fw86up`, import de `rootfs86/bin/upgrade`,
java à ~10 % CPU, > 12 min d'exécution continue). Cette session parallèle prouve que le
moteur Ghidra **fonctionne** sur la machine : le blocage est la porte d'admission REA
(sonde 5 s), pas Ghidra.

Même cause probable pour le `CONNECT_TIMEOUT` MCP de 30 s : sous cette charge, le
démarrage du serveur node `rea mcp` + handshakes dépassent la deadline client. L'enregistrement
étant aligned, l'action côté utilisateur est un **redémarrage/reconnect du client MCP**
(§5), idéalement quand la charge est redescendue.

## 4. Résultats d'analyse obtenus

Légende : **[REA]** = sortie REA (Evidence) ; **[shell]** = observation d'outils shell
(python3 -I, readelf) étiquetée comme telle ; **[hyp]** = hypothèse d'interprétation.

### 4.1 Cible petite — `extract/rootfs86/lib/libhwmessagelib.so.1`

Identité **[REA]** : ELF 32-bit MSB PowerPC, shared object, stripped, 67 008 octets,
sha256 `1faeda5de8af73ca64b86c41965a6dd39ed9f0d468f861753422f658b2a90c99`,
BuildID sha1 `cf4ef6fab8338c30a387d23b7431ed78c5dedbbd`.
Evidence REA `inspect-file-strings` : 427 chaînes, fenêtre 0–67008, min_length 4,
utf-8+utf-16 ; vue `ev_d5ab57ac1d890879ed2e1b34eb3ee7064593b6db50ef39a1d54ee21f2bc34f9a`
(parent `ev_4e78bfe59ac718139f9fe0e469b1052cd54b3cde2c9255cd60643384cff8251f`).

**Rôle** : client userspace de la file d'événements matériel du noyau — **generic netlink**,
famille `HW_EVQ` (chaîne @0x48e8), via libnl-3/libnl-genl-3. Ce n'est **pas** le bus
hwptp/hwp : les mots-clés cibles (AudioStreamStart, GetCoordinatorSourceInfo, sonosClock,
hwptp, hwp, x-rincon-queue) y sont **absents** **[REA/shell]**.

API exposée (30 symboles dynamiques définis) **[shell, readelf --dyn-syms]** :
- cycle de connexion : `hwmessagelib_connection_init / _destroy / _forceUninitializedState /
  _getReadFD / _readNextMsg / _sendMsgToKernel` ;
- `hwmessagelib_parseRawNetlinkMessage`, `hwmessagelib_hwevtq_policy_get` ;
- groupes multicast : `hwmessagelib_multicast_group_{AUDIO,BATTERY,BUTTON,BUTTON_POWER,
  CAPZONE,HT,LED,SENSOR,SWITCH,TEMP,WAKEUP}`, `hwevtq_mcgrp_names` ;
- tables enum : `enumStr_{,Fxd_}{HWEVTQ_EventInfo,HWEVTQ_EventSource,hwmessage_messageType,
  hwmessage_multicastGroupAddFailure}` (variante `Fxd_` = valeurs tronquées à 6 caractères,
  ex. `NO_EVT`, `PRESSD`, `SW_ON_` — pour tampons noyau à taille fixe).

Importations (37) **[shell]** : libnl_3 (`nl_socket_alloc/free/get_fd/add_membership/
get_msg_buf_size/disable_seq_check/disable_auto_ack`, `nlmsg_alloc/free/ok/data/len/
valid_hdr`, `nl_send_auto`), libnl-genl-3 (`genl_connect`, `genl_ctrl_resolve[_grp]`,
`genlmsg_put/hdr/len/data/valid_hdr`, `nla_parse/get_u16/get_u64/put_string`), GLIBC
(`recvmsg`, `clock_gettime`, `usleep`, `__*printf_chk`). Rpath `$ORIGIN/../../sonos-utils`
(@0xd88).

Schéma de messages **[REA/shell]** :
- réception : `RCV len:%d type:0x%04X flags:0x%04X seq:%d pid:%d` (@0x4bfc) — en-tête
  netlink générique ; rejette NLM_F_ACK (@0x473c), NLM_F_MULTI (@0x4c30), NLMSG_DONE
  (@0x4c70) ; traite NLMSG_NOOP/OVERRUN/ERROR en avertissements (@0x4cac-0x4d10) ;
  « WARNING: unexpected non-Sonos generic netlink message [%d] » (@0x4ad0) ;
- horodatage événement : `TIMESTAMP final:[e:%llu n:%llu d:%lli] sec:[e:%llu n:%llu d:%lli]
  usec:[e:%llu n:%llu d:%lli]` (@0x4b68) — triplets epoch/sec/usec ;
  garde `IS_VALID_HWEVENT()` (@0x4bc8) ;
- erreurs taille : « Received message bigger than expected mL:%zd ioL:%zd » (@0x4634),
  « too big msg » (@0x4670), « No netlink address !?! (NLE_NOADDR) » (@0x46cc) ;
- envoi (`sendMsgToKernel`) : `genlmsg_put` + `nla_put_string`, attribut `reserved`
  (@0x4dd4) **[hyp]** — cohérent avec le plan oracle « shim sendMsgToKernel qui logge
  l'hexdump » de PROTOCOL.md ;
- groupes netlink : `hwevtq_{audio,battery,button,btnpwr,capzone,ht,led,sensor,temp,
  wakeup,switch}` (@0x4768–0x47fc) ; échec d'adhésion : `SUCCESS/EARLY_FAILURE/
  FAILED_TO_RESOLVE/ADD_MEMBERSHIP_FAILURE` (@0x480c–0x4838) ;
- log : préfixe `hwMsgLib[%u] ` (@0x45df), « recvmsg BEG/END - %d mL:%zd » (@0x45f0-0x45fc).

Enums (valeurs complètes, @0x515f–0x5804) **[REA]** :
- `HWEVTQ_EventInfo` : hNO_EVENT, PRESSED, RELEASED, REPEATED, CONNECTED, DISCONNECTED,
  SWIPED, HORIZONTAL, TABLE, VERTICAL(_LEFT/_RIGHT), WALL_ABOVE/BELOW, HORIZONTAL_WALL,
  HORIZONTAL_LEFT/RIGHT, VERTICAL_WALL, VERTICAL_LEFT/RIGHT_WALL, FACEDOWN, INVERTED,
  INVALID, QUEUE_OVERRUN, TIMEOUT, HW_ERROR, HW_OK, TEMP_WARNING/FAULT/OK, AMP_HI_RAIL,
  AMP_LO_RAIL, AMP_OFF, UPDATE, MOTION_DETECTED, MOTION_SETTLED, HW_FAULT, WAKEUP,
  ON_BATTERY, ON_CHARGER, LOW_BATTERY, CRIT_BATTERY, ALARM, INVALID_CHARGER, SWITCH_ON,
  SWITCH_OFF, MOVE_LEFT, MOVE_RIGHT ;
- `HWEVTQ_EventSource` : NO_SOURCE, HEADPHONE, SUBWOOFER, ORIENTATION,
  BUTTON_PLAYPAUSE/VOL_UP/VOL_DN/JOIN/MODE/POWER/MICMUTE/PAIRING, CAPZONEA/B/C/M/CAT,
  LINEIN, SONGLE, POWER, AVTRIGGER, LIGHT_SENSOR, LINEOUT, SPDIF_OUT, BANANA_PLUG,
  MOTION_DETECTOR, FUEL_GAUGE, MICMUTE_SWITCH, LEAN_UI_JOIN/OPENAP_DIAG/PREV/NEXT/SLIDER,
  SCI_BOARD, MCU1_AMP_L/R … MCU4_AMP_L/R.

Conclusion 4.1 : la couche « hwevtq » documentée dans PROTOCOL.md (bus inter-processus
local) est bien du **netlink générique noyau** avec ces 11 groupes multicast et ces deux
enums d'événements ; les topics `hm://…` du bus hwptp/hwp ne transitent pas par cette
bibliothèque (ils sont dans anacapad — §4.2).

### 4.2 Cible grosse — `donor0_jffs2/app/install/bin/anacapad.orig`

Identité **[shell]** : ELF 32-bit MSB PowerPC, ET_EXEC, stripped, 13 716 120 octets,
sha256 `c146747d24fe802f769081fca6709c1df40957b6dc80424cdca8402136e9bdc9`,
CRC32 `471fa9d3`, `.gnu_debuglink` → fichier `anacapad` CRC `ab085c51` — **fichier de
debug absent** de l'arborescence projet et de `/tmp/v8611` (recherche CRC effectuée) :
raccourci de symboles impossible.
Version embarquée **[shell]** : `//VERSION` = `86.0-67170-dev-secbuild-20250717`
(@0xbdda6c), `MINCOMPATVER` = `85.0-00000` (@0xbddacc), `LEGACYCOMPATVER` = `58.0-00000`
(@0xbdaec). Le binaire est donc un build **86.0-67170** (labellisation « 86.11 » de la
tâche et « 85.0 » de PROTOCOL.md approximatifs : 85.0 est la version de compatibilité
minimale). À noter : `anacapad` (même répertoire, sha256 `0b8ad29b…`, modifié le
22/12 09:46) est une copie patchée ; `donor_jffs2/app/install/bin/anacapad` est identique
à `.orig` (CRC `471fa9d3`).

REA `inspect-file-strings` sur l'intégralité : d'abord refusé en fenêtre unique
(`resource_constraint` : > 32 768 chaînes/fenêtre, `retry_class: change_first`,
`--length` max 3 139 139 o), puis **pagination formelle complétée en 5 fenêtres
consécutives couvrant tout le fichier** (0–3 139 139, 3 139 139–6 278 278,
6 278 278–9 417 417, 9 417 417–12 092 772 [longueur maximale « qui rentre » fixée par
REA à 2 675 355 o], 12 092 772–13 716 120 = EOF) : **148 342 chaînes** au total
(min_length 4, utf-8+utf-16le), IDs d'evidence en annexe. Les deux fenêtres à exactement
32 768 chaînes sont complètes (aucun flag de troncature dans `limitations` ; dernier
offset de chaîne en bord de fenêtre). Les offsets clés cités plus bas (cluster hwptp
~0xca9d8c, `x-rincon-queue`, `86.0-67170`, `AudioStreamStart`,
`ConnectPullPlaybackRequest`) sont **tous présents dans l'evidence REA formelle**
(vérifiés par grep dans les bundles) ; `GetCoordinatorSourceInfo` y est absent, comme
dans l'extraction shell. Extraction complémentaire hors REA **[shell]** : 92 722
chaînes ≥ 5 caractères (`/tmp/rea_cli_work/out/mystrings_big.txt`). Exports : 4 792 symboles dynamiques définis
(41 C nus : `g_pszJFFSRoot`, `kDefaultBaseHttpPort`, `kHttpsPortDeltaFromBase`,
`kSecureHHHttpsPortDeltaFromBase`, `timevalInf`, `modff` + runtime C++ ; 4 751
instantiations libstdc++) — **aucune classe interne C++ exportée** par nom.

Cartographie des chemins sources embarqués (assert/log) **[REA/shell]** :
`../anacapa-1.0/oc/zone/zoneplayer/` (59 fichiers : `tqueue.cxx`, `topology.cxx`,
`topology_events_report.cxx`, `zones_mgr.cxx`, `zones_storage.cxx`, `gm_impl.cxx`,
`avt_impl.cxx`, `rc_impl.cxx`, `rc_impl_stp.cxx`, `ai_impl*.cxx`, `dp_zpimpl*.cxx`,
`grc_zpimpl.cxx`, `media_player_mgr.cxx`, `media_player_autoplay.cxx`,
`media_player_vli_ctrl.cxx`, `play_state_mgr.cxx`, `sntppoll.cxx`, `sntpsrv.cxx`,
`trackplaymonitor.cxx`, `trackplayrecorder.cxx`, `mntmgr.cxx`, `async_buffered_stream.cxx`,
`async_streamio_mgr.cxx`, `chsnk.cxx`, `chsrc.cxx`, `extaudiosrc.cxx`, `duck.cxx`,
`spotify/spotify_queue.cxx`, `spotify/spotify_media.cxx`, …), `oc/zone/common/` (41),
`oc/common/src/` (4, dont `usagedatasharing.cxx`), `oc/protocol/client/src/` (3),
`oc/zone/audio/{playback,dsplib/audio,dsplib/audio/control,utils,devices}`, `oc/zone/muse/` (3).

#### (i) Récupération de file côté MEMBRE d'un groupe

Mécanisme reconstitué au niveau chaînes **[REA/shell]**, en quatre briques :

1. **Topics hwptp par appareil** (cluster @0xca9d8c–0xca9f1c ; `%s` = base
   `hm://hwptp/v1`, second `%s` = uuid appareil) :
   `%s/devices/%s/state`, `%s/devices/%s/state_conflict`, `%s/devices/%s/volume`,
   `%s/devices/%s/play`, `%s/devices/%s/set_shuffle`, `%s/devices/%s/set_repeat`,
   `%s/devices/%s/pull_playback`, `%s/devices/%s/queue`.
2. **Machine à états coordinator↔member** : `StateRequest` (« Error encoding StateRequest! »
   @0xcaebfc) ; PUT state avec `state_id`, `timestamp`, `reason` (« Schedule additional PUT
   state. state_id=%s, timestamp=%llu, reason=%d » @0xcaed94, « Failed to send put state
   request (error %d) » @0xcaed68) ; réponses `tp_StateResponse` (« Failed to decode
   tp_StateResponse. » @0xcaf938, `STATE_RESP` @0xcaf9f4) ; détection de désynchronisation
   (« expected state_machine_id %s got %s » @0xcaeb24, « expected state_id %s got %s »
   @0xcaeb48, « expected paused %d got %d » @0xcaeb64, « Got previous state reference that
   doesn't match our current local state reference, ignoring state response » @0xcaf95c) ;
   resynchronisation (« Current state_id changed from '%s' to '%s'. Restarting track. »
   @0xcaf74c, « State conflict response changed the state_id. Restarting track. » @0xcaf78c,
   « shifting to paused state state_id=%s » @0xcaf5dc) ; PUT correctifs (« Ignore
   correcting PUT state. Missing current_state / Already sent or not required / state_id
   mismatch %s vs %s » @0xcafe84–0xcafEF4, « Playback started progressing after %llums.
   Send correcting PUT state for state_id %s » @0xcaff2c + variante « Don't send »
   @0xcaff84) ; suivi de position (« pos=%u » @0xcaebd4, « current_pos=%u, previous_pos=%u »
   @0xcaebdc, « Ignoring seeks (pos %u) while setting state / delegating. » @0xb97e08).
3. **Pull de lecture / file** : `ConnectPullPlaybackRequest` (« Error encoding
   ConnectPullPlaybackRequest! » @0xcb0024, « Failed to send pull playback request (error
   %d) » @0xcb0050), topic `%s/devices/%s/pull_playback`, événements ESDK `PULL_PLAYBACK`
   et `PULL_PLAYBACK_NO_PLAYBACK_INTERRUPTION` (@0xcab100/0xcab110), « Delayed QueueUri
   (%d) » @0xcb000c, événement `QUEUE_URI` (@0xcaaa14) dans l'enum de commandes
   (`PLAY_URI, QUEUE_URI, QUEUE_FINISHED, TRACK_STARTED, TRACK_RESUME, PLAYBACK_RESUMED,
   PLAYBACK_SEEK, SKIP_NEXT, SKIP_PREV, OBSERVE_PLAY, SET_SHUFFLE, SET_REPEAT,
   INTERNAL_SHUFFLE, INTERNAL_REPEAT, CONNECT_SET_VOLUME` @0xcaa9ac–0xcaaac) ; TSV
   (topic `hm://hwptp/v1/tsv`) avec enregistrement « TSV: play_track: %s ** ms_played:
   %llu ** playback_id_v3: %s ** next_playback_id: %s » @0xcb01dc (« Storage full, TSV
   lost! » @0xcb01c4, « tsv response error %d » @0xcb01a8, `tsv_lost` @0xca90f4).
4. **URI `x-rincon-queue:`** (résolution de la file depuis le coordinateur) :
   - `x-rincon-queue:` (@0xb7bd18) dans le contexte `tqueue.cxx` (@0xb7bcd8) avec
     `trackMdCache` (@0xb7bcc8), « setting link URL: %s » (@0xb7bcb0) et la table des
     prefixes de schémas (`x-rincon-mp3radio://`, `x-sonosprog-http:`, `x-sonos-mms:`,
     `x-sonosprog-mms:`, `x-sonosapi-rtrecent:`, `x-sonosapi-hls-static:`, `hls-static:`,
     `https://` @0xb7bd2c–0xb7bdb8) — module file de piste du zoneplayer ;
   - `x-rincon-queue:%s#%s` (@0xba6290) = **cloud queue** (« activate cloud queue %s »
     @0xba6278, « loadCloudQueue stop » @0xba62a8, « Full itemWindow from the Cloud Queue
     API must be passed to loadCloudQueueWithWindow » @0xba62bc, « suspending cloud queue
     [during snooze/alarm] » @0xba61d4–0xba6214) ;
   - `x-rincon-queue:%s#%u` (@0xba6608) = **VLI autoplay** (« using VLI to autoplay Spotify
     SMAPI URI: %s (%d) » @0xba6658, « autoplay Spotify using VLI » @0xba668c,
     « set AVT transport failed » @0xba6620) ;
   - `x-rincon-queue:%s#0` (@0xba67e8) = repli autoplay (« Failure loading autoplay %s
     (alarm: %d, buzzer fallback: %d)... not playing. » @0xba6798) ;
   - DIDL-Lite : `<res protocolInfo="x-rincon-queue:*:*:*">` (@0xbaf1d4) + listes
     protocolInfo complètes (@0xbac29e, @0xbac334).
   Forme déduite **[hyp]** : `x-rincon-queue:<uuid-coordinateur>#<index-piste>` (les trois
   variantes couvrent index chaîne/numéro/0).
5. **Référence au coordinateur** : « couldn't determine AVT control URI of coordinator %s »
   (@0xb742f4, contexte topology/bonded zones : `R_ShowRhapUPnP`, `R_ShowNSSServers`,
   « lookup of %s URIs for %s failed », « Error (%d) GetMediaInfo for %s failed »),
   « Can't get AVT URI for coordinator ZP %s » (@0xba0284, contexte alarmes), « Can't get
   AVT URI for designated alarm ZP %s » (@0xba0220), « Error (%d) getting coordinator
   transport state » (@0xb81ff4), « change coordinator: old = %s, new = %s, ts = %s, uri =
   %s » (@0xba448c), « could not properly parse group coordinator uuid from Rincon Group
   URI » (@0xba43e8).
6. **Délégation (groupe)** : `DelegateGroupCoordinationTo` (« DelegateGroupCoordinationTo
   failed %d » @0xba6890, « will try to delegate to %s » @0xba6874, « delegation target %s
   not primary » @0xba6850, « cannot delegate to oneself » @0xba68b8, « UUID %s not part
   of group » @0xba6904, « failed to copy local GC state to remote GC: %d » @0xba6820) ;
   délégation seamless Spotify (« Seeking to %ims in support of seamless delegation »
   @0xb95440, « Timed out waiting for AudioStart from eSDK during seamless delegation »
   @0xb95474).

**Lecture d'ensemble [hyp]** : le membre ne récupère PAS sa file par Browse UPnP (ce
mécanisme, déjà écarté dans PROTOCOL.md, reste écarté). Il (1) suit l'état du coordinateur
via les topics `/state` + `/state_conflict` (machine à états `state_machine_id`/`state_id`,
PUT/StateResponse), (2) émet une `ConnectPullPlaybackRequest` sur `/pull_playback` pour
récupérer la lecture en cours, (3) reçoit l'événement `QUEUE_URI` (`x-rincon-queue:<uuid>#<n>`)
et résout l'AVT du coordinateur (« AVT control URI of coordinator ») pour la file,
(4) persiste l'historique via TSV (`play_track`, `ms_played`, `playback_id_v3`,
`next_playback_id`). La délégation (`DelegateGroupCoordinationTo`) est le chemin « seamless ».
**À confirmer par Ghidra** : callers des encodeurs `ConnectPullPlaybackRequest`/`StateRequest`
et les fonctions de `tqueue.cxx` (chemins sources ci-dessus pour orienter la recherche).

#### (ii) Schémas de messages hwptp / hwp

Topics et messages observés dans anacapad.orig **[REA/shell]** :
- base et resolution : `hm://hwptp/v1` (@0xca9db8), `hm://hwptp/v1/` (@0xcb0080),
  `hm://hwptp/v1/devices` (@0xca9d8c), `hm://hwptp/v1/tsv` (@0xca9da4),
  `hm://hwptp/v2/resolve/%s/%d/%s` (@0xca9ea0) ;
- contenu/chiffre : `%s/content_encryption_key/%s` (@0xca9ec0), `%s/cache_key` (@0xca9ee0),
  `%s/offline/restrictions` (@0xca9ef0), enums adjacents `random`, `encryption`, `checksum`
  (@0xca9f08–0xca9f1c) — cohérent avec la note PROTOCOL.md « clé de contenu audio via bus
  hwptp » ;
- événements : `hm://hwp-events/v1/log_event` (@0xcb68dc) avec « Error encoding %s »
  (@0xcb68b0), « Error encoding envelope » (@0xcb68c4), « evs_default_cb %s. error %d »
  (@0xcb6894), « Error sending %s » (@0xcb68fc) et catégories `EsdkPlaybackStats`,
  `EsdkPlaybackErrors`, `EsdkHttpErrors`, `EsdkDownload`, `EsdkEvent` (@0xcb6fac–0xcb6ff4)
  — envelope nanopb (PROTOCOL.md : libhwmessagelib + protobuf-nanopb) ;
- réception hwptp : « Got %s from hwptp » (@0xcafa00) où `%s` ∈ {`replace_state`
  (@0xcafa14), `set_volume` (@0xcafa24, avec « Failed to decode SetVolumeCommand: %s »
  @0xcafa30), `log_out` (@0xcafa74), `observe_state` (@0xcafa7c)} — noms de messages
  nanopb recevable sur le bus ;
- préfixes `tp_` : `tp_StateResponse`, `tp_client`, `tp_srv`, `tp_node` — espace de noms
  de messages **[hyp]** « time protocol »/transport nanopb ;
- **absents de ce binaire** : les topics `hm://hwp/v1/{notify,resolve,settings,state}` de
  PROTOCOL.md (grep « hwp » : uniquement hwptp/hwp-events) → ils appartiennent à un autre
  composant (noyau ? netstartd ? sddpd ?) **[hyp]**.

`AudioStreamStart` (2 occurrences) **[REA/shell]** :
- @0xb97ebc « AudioStreamStart exec outside of eventqueue for delegation » +
  `audioStreamStart` (@0xb981b8) — contexte délégation Spotify : « Ignoring pause/volume
  change/seeks/track changed/became inactive while setting state / delegating »
  (@0xb97d70–0xb97e80), handlers `R_SPOT_EVT_BECAME_ACTIVE/BECAME_INACTIVE/LOGGED_OUT/
  PLAYBACK_PLAY/PLAYBACK_PAUSE/PLAYBACK_DONE` (@0xb97ef8–0xb97ff4) ;
- @0xbcdd4c « Media delivery onAudioStreamStart (id: %u, type: %d, size: %u, gain: %d) »
  dans le module `spotifyMediaDelivery` (@0xbcdd34) avec `onAudioStreamEnd (id: %u)`
  (@0xbcdd98), `onFlush` (@0xbcddc4), `onSeekToByteOffset (offset: %u)` (@0xbcdddc),
  `onTrackLength (len: %u)` (@0xbcde48), `onPlaybackStarted` (@0xbcde70) ; enregistrement
  de flux « [%s]: id:%u, st:%d, len:%u %s size:%u seek:%u flush:%d, start:%d, fin: %d,
  setdlpos: %d, last: %u » (@0xbcdcd0) — schéma du stream (id, état, longueur, gain, seek,
  flush, position, dernier) ; contexte : `spotdns` (@0xbcdcc8), TLS mbedtls
  (@0xbcdc54–0xbcdca0) ; symboles associés `DSPSystemAudioStream` (@0xcba938),
  `AudioStreamGains` (@0xcbd664). Cela confirme et étend la note PROTOCOL.md
  (`onAudioStreamStart` @0xbcdd5d — la chaîne est @0xbcdd4c, fonction immédiatement après).

`sonosClock` (1 occurrence) **[REA/shell]** : `sonosClockGetTime` @0x1ecd1 — dans `.dynstr`,
en tant qu'**import** (UND) : la fonction vient de `libsonos-time-c.so.1`
(`extract/rootfs86/lib/`, 67 052 o) qui exporte l'API horloge complète :
`sonosClockGetTime`, `sonosConvertMonotonicTimeToBootTime`, `sonosGetSuspendedTime`,
`sonosStringToTimeval`, `sonosTimeTToString`, `sonosTimevalToString`,
`timevalDurationToString`, `timeval{Add,AddMs,Addus,Diff,Diffus,Geq,Gt,Inf,IsEqual,IsInf,
IsZero,Max,Minimize,Subtract,SubtractMs,ToMillis,Zero}`. Modules SNTP embarqués :
`sntppoll.cxx`, `sntpsrv.cxx`. Cohérent avec PROTOCOL.md : alignement = `sonosClockGetTime`
+ topic `hm://hwptp/v1/tsv`.

#### `GetCoordinatorSourceInfo` — absence notable

**0 occurrence** dans `anacapad.orig`, 0 dans tout `donor0_jffs2/` (y compris la copie
patchée et `donor_jffs2/`), et aucun fragment `SourceInfo` **[shell]**. L'action UPnP du
fixture `sonosvm/fixtures/oracle_fw86/csi.xml` (fault 401) n'est donc **pas un littéral de
ce binaire**. Hypothèses **[hyp]** : (a) le fault 401 est une réponse générique
d'action-inconnue du routeur SOAP, qui renvoie le nom demandé sans le contenir en clair ;
(b) l'action vit dans un autre composant/version (le fixture vient de l'oracle fw86).
À trancher avec Ghidra : recherche du dispatch SOAP (table d'actions) et des faultcodes.

## 5. Ce qui manque et actions exactes pour l'utilisateur

### Manquant
1. **Pseudocode Ghidra / callers / xrefs** des deux cibles (bloque : §3).
2. **Inventaire de chaînes Ghidra** (`search_strings` provider) — même blocage.
3. **Evidence REA formelle** des chaînes d'anacapad.orig : **acquise en fin de session** —
   pagination complète en 5 fenêtres consécutives (148 342 chaînes, couverture intégrale
   du fichier 0–13 716 120), bundles `/tmp/rea_cli_work/out/bundle_big_*.json`, IDs en
   annexe. Seule la fenêtre unique (non paginée) restait refusée ; ce l'est par design.

### Actions utilisateur
1. **Serveur MCP `rea`** : l'enregistrement est aligned et le serveur node tourne ; le
   `CONNECT_TIMEOUT` de 30 s est environnemental (démarrage node sous loadavg 38–61 sur 2
   cœurs). Action : **redémarrer/reconnecter le client MCP `rea` dans Claude Code**
   (`/mcp` → reconnect, ou relancer la session), idéalement quand la charge est redescendue
   (fin de la boucle oracle qemu / de la session Ghidra `fw86up` parallèle). Si le timeout
   persiste hors charge, relever la deadline de connexion MCP côté client.
2. **Ghidra via CLI REA** (quand la charge baisse) — commandes exactes, avec le même
   environnement que l'enregistrement MCP :
   ```sh
   export GHIDRA_INSTALL_DIR=/home/<user>/ghidra_12.2_PUBLIC/
   export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
   REA=/home/<user>/.npm/_npx/9b9809298fe40d2c/node_modules/.bin/rea
   # petite cible (doit être rapide) : pseudocode de toutes les fonctions + checkpoint
   GHIDRA_INSTALL_DIR=$GHIDRA_INSTALL_DIR JAVA_HOME=$JAVA_HOME \
   REA_GHIDRA_CHECKPOINT_DIR=/tmp/rea_cli_work/ckpt_small REA_GHIDRA_STARTUP_TIMEOUT_MS=900000 \
   $REA decompile-all "<repo>/extract/rootfs86/lib/libhwmessagelib.so.1" \
     --output /tmp/rea_cli_work/pseudo_small --provider ghidra --json
   # puis, dans le même répertoire de checkpoint : list-strings, search-strings --pattern,
   # procedure-callers --procedure <addr>, xrefs --address <addr>, decompile --procedure <addr>
   # grosse cible : deadline de démarrage relevée (exemple doc : 1 800 000 ms) + checkpoint
   REA_GHIDRA_STARTUP_TIMEOUT_MS=1800000 REA_GHIDRA_CHECKPOINT_DIR=/tmp/rea_cli_work/ckpt_big \
   $REA list-strings "<repo>/donor0_jffs2/app/install/bin/anacapad.orig" \
     --provider ghidra --json
   ```
   Vérification préalable : `rea doctor --provider ghidra --json` doit montrer
   `ghidra-java` OK. **Si la sonde java échoue encore hors charge**, c'est un défaut REA
   7.2.0 à signaler en amont (deadline 5 s non configurable, `KunaAdmission`/`OwnedCommand`).
3. **Alternative hors voie REA** (au choix de l'utilisateur, hors périmètre skill) :
   `analyzeHeadless` direct comme la session `fw86up` parallèle — contention CPU à
   considérer sur cette machine à 2 cœurs.
4. **Après Ghidra**, priorités d'analyse suggérées par §4 : callers des encodeurs
   `ConnectPullPlaybackRequest`/`StateRequest` (@0xcb0024/@0xcaebfc), fonctions de
   `tqueue.cxx` (strings @0xb7bcd8), dispatch SOAP (fault `GetCoordinatorSourceInfo`),
   décompilation du handler `onAudioStreamStart` (@0xbcdd5d d'après PROTOCOL.md).

## 6. Annexe — artefacts et provenance

- Scripts/outputs intermédiaires : `/tmp/rea_cli_work/` (`extract_strings.py`,
  `out/mystrings_small.txt`, `out/mystrings_big.txt`, `out/dynsym_local.txt`,
  `out/anacapad_exports.txt`, `out/anacapad_exports_demangled.txt`,
  `out/strings_small.json`, `out/strings_big.json`, `out/decompile_all_small.json`).
- Bundles REA formels `inspect-file-strings` (`/tmp/rea_cli_work/out/`) :
  - `bundle_small.json` — evidence `ev_4e78bfe59ac718139f9fe0e469b1052cd54b3cde2c9255cd60643384cff8251f` — fenêtre offset 0, length 67008 — 427 chaînes ;
  - `bundle_big_0.json` — evidence `ev_f3048c1aec3aa1fd2a4f76ef657b7c61ef91c467441439ec592c54717f341d60` — fenêtre offset 0, length 3139139 — 32768 chaînes ;
  - `bundle_big_12092772.json` — evidence `ev_bb0c75790782ab50117ec1621c5b67acd0f0aea4bd4e7091119ca8491028d46f` — fenêtre offset 12092772, length 1623348 — 22659 chaînes ;
  - `bundle_big_3139139.json` — evidence `ev_7f968a4ec5af7075ec7ab71de2c7f08c9b1ff87283d3151a31fc8a58a6732eb6` — fenêtre offset 3139139, length 3139139 — 30038 chaînes ;
  - `bundle_big_6278278.json` — evidence `ev_9504e1e1fd703f88203cdebe36310f0d82f3cbd332e76605693319f20edbea54` — fenêtre offset 6278278, length 3139139 — 30109 chaînes ;
  - `bundle_big_9417417.json` — evidence `ev_be3d678cb2a396bac6b0f4a8d8ad80574c53ded1cfd7b048863a292185dd5409` — fenêtre offset 9417417, length 2675355 — 32768 chaînes ;
- Couverture REA formelle : petite cible 100 % (1 fenêtre, 427 chaînes) ; grosse cible
  100 % (5 fenêtres consécutives, 148 342 chaînes, dernière fenêtre finissant exactement
  à l'EOF 13 716 120). Paramètres : `min_length 4`, encodages `utf-8`+`utf-16le`.
- Offsets cités = offsets de fichier (extraction python/readelf), pas des adresses
  d'analyse Ghidra ; les adresses de fonctions Ghidra resteront à confirmer une fois le
  moteur accessible.
- SHA256 : libhwmessagelib `1faeda5d…90c99` [REA] ; anacapad.orig `c146747d…e9bdc9` ;
  anacapad (patchée) `0b8ad29b…c571a`.
- Skill suivi : `connection-and-recovery.md` (« Choose the remedy from the observed
  failure », « Distinguish client and server deadlines », « Continue through an installed
  CLI », échelle de récupération) et `native-and-artifacts.md` (« Ghidra startup deadline
  recovery », `REA_GHIDRA_STARTUP_TIMEOUT_MS`, `REA_GHIDRA_CHECKPOINT_DIR`).