# GHIDRA_ANACAPAD — confirmation Ghidra des mécanismes membre + schéma hwptp (anacapad fw 86)

Date : 2026-12-22. Cible : `donor0_jffs2/app/install/bin/anacapad.orig` (13 716 120 o, ELF 32-bit MSB PowerPC,
ET_EXEC, stripped, sha256 `c146747d24fe802f…`, version embarquée `86.0-67170-dev-secbuild-20250717`).
Suite de HWPTP_SCHEMA.md (§7 = lot de confirmation) et REA_FINDINGS.md §4.2 (mécanisme membre en 4 briques).

**Méthode.** Deux voies complémentaires :
1. **Ghidra 12.2 headless** (`analyzeHeadless`, projet `/home/<user>/ghidra_work/anacapad/proj`, import + analyse
   complète + postScript `hwptp_extract.java` : xrefs + décompilation ciblée + dévers table AVT).
   Contrainte disque : `/tmp` = tmpfs 3,7 G libre < 5 G → projet porté sur `/home/<user>/ghidra_work` (sda2, 33 G),
   symlink `/tmp/ghidra_anacapad`. Heap 3 G.
2. **Pré-scan statique PPC** (scan binaire addis/addi/lis/ori + pointeurs absolus fichier entier,
   `scripts/ppc_xref_pre.py`) : xrefs candidats + tables .rodata déversées, disponibles immédiatement.

Mapping adresses : **vaddr Ghidra = offset fichier + 0x10000000** (vérifié `readelf` : .text off 0x678f4 → va
0x100678f4 ; .rodata off 0xb59e60 → va 0x10b59e60). Toutes les chaînes citées sont verbatim avec offset
(**PREUVE** shell/REA) ; les lectures de code sont marquées **PREUVE Ghidra** (pseudocode) ou **[DÉDUCTION]**.

---

## 0. Statut par cible

| Cible | Question | Statut à ce stade |
|---|---|---|
| a. Encodeurs pull/state | qui envoie, sur quel déclencheur | **RÉPONDU (§1.4/§5.3/§5.4)** : pull_playback = dispatcher opcode 0x7c/0x7d (encode FUN_10af9c24 + envoi type 8) ; state = 4 hôtes via callback buf+0x1F188 (type 7) ; déclencheurs = opcodes 0x13/0x14/0x74 + ESDK |
| b. tqueue.cxx / file coordinateur | résolution file membre (UPnP ? AVT ?) | **CONFIRMÉ (§2.2)** : strings région tqueue mortes (xrefs=0) ; réel = AVT coordinateur + variantes cloudqueue/VLI |
| c. Dispatch SOAP + fault 401 | pourquoi GetCoordinatorSourceInfo → fault 401 | **table d'actions AVT déversée, action absente → 401 Invalide** (§3) ; mécanisme fault = machine à états SAX (§3.3) ; 401 reste DÉDUCTION forte |
| d. Structs nanopb | layout champs | cluster décodeur cartographié, pas de table de noms nanopb (§4) ; encodeur FUN_10af9c24 + descripteurs identifiés (§4.2) |
| e. resolve v2 | sens des 3 paramètres | **RÉPONDU (§5.2)** : sous-système track/stream ('track url'/'track key', table fn 0x10afcef4) ; params DÉDUCTION forte (3e transformé par FUN_10b10a1c) |

---

## 1. Cible (a) — Encodeurs `ConnectPullPlaybackRequest` / `StateRequest` : qui envoie, déclencheur

### 1.1 Xrefs statiques (PREUVE shell — scan PPC)

| Chaîne (offset) | Xrefs code (.text) | Lecture |
|---|---|---|
| `Error encoding ConnectPullPlaybackRequest!` @0xcb0024 | **0x10af0b5c** (hit strict addis+addi) ; 61 hits fenêtre élargie dont faux positifs (ha 0xcb00 partagé par tout 0x10cb00xx) | encodeur pull |
| `Error encoding StateRequest!` @0xcaebfc | **0x10ae55c0** (`addis r8,r0,0x10cb ; addi r8,r8,-0x1404`) | encodeur state |
| `Failed to send pull playback request` @0xcb0050 | 0x10259234, 0x102592b0, 0x1025932c (**cluster 0x10259xxx, hors région eSDK**), 0x10adcc1c, 0x10aef9f4 | 3 sites d'envoi pull distincts |
| `Failed to send put state request` @0xcaed68 | 0x10ae5ccc/d0 (même fonction que l'encodeur state), 0x10aea900/04, 0x10aeafc4, 0x10aeafcc, 0x10aed754/58 | encodeur+envoi state colocalisés ; 4 autres sites d'envoi |
| `Schedule additional PUT state. state_id=%s, timestamp=%llu, reason=%d` @0xcaed94 | (ancre Ghidra sched_putstate) | scheduling PUT reason=enum |
| `Got %s from hwptp` @0xcafa00 / `Got unknown command from HWPTP: %s` @0xcafb3c / `replace_state` @0xcafa14 | dispatch eSDK région **0x10aee64c–0x10aee9ec** |boucle de réception commandes |
| topics `%s/devices/%s/{state,queue,pull_playback}` @0xca9dc8/8c/70 + base `hm://hwptp/v1` @0xca9db8 | cluster dense **0x10ad6d80–0x10ad6ff0** (23 hits base) | 9 trampolines à appel terminal → `__snprintf_chk` (§5.1) ; 14 callsites bl → hôtes (§5.3) |
| `Delayed QueueUri (%d)` @0xcb000c | 0x10af066c/70, 0x10b09bf0, 0x10b0fa50, 0x10b105b8, 0x10b11228/38 | file différée (pull → queue) |
| `Queueing delayed URI (%s)` @0xcaee8c | 0x10ae61a8/ac | idem |

**[DÉDUCTION] architecture d'envoi** : l'eSDK (région 0x10adxxxx–0x10b1xxxx) encode (nanopb) puis envoie via
`sonos::http::Client` (curl) ; le cluster 0x10259xxx (3 refs `Failed to send pull playback request`) suggère un
**second émetteur pull** hors eSDK (à identifier — voir §1bis décompilation). Les déclencheurs attendus :
événements ESDK `PULL_PLAYBACK` / `PULL_PLAYBACK_NO_PLAYBACK_INTERRUPTION` (@0xcab100/0xcab110) et
`QUEUE_URI` (@0xcaaa14).

### 1.2 Nature des sites xrefs — émetteur de trace eSDK (PREUVE shell, affiné 12:45)

Les sites ci-dessus ne sont **pas** les encodeurs eux-mêmes mais des **blocs de trace/telemetry** :

- Mot commun aux deux encodeurs : `addis r9,r0,0x10d2 ; lwz r10,0x42c4(r9) ; addi r3,r9,0x42c4 ;
  cmpldi r10,<const> ; bne+` — lecture du champ descripteur global **[0x10d242c4]** puis test d'égalité
  (constante 1 au site pull 0x10af0b1c, constante 5 au site state/position 0x10aef708).
- **[0x10d242c4] ∈ .sdata** (PROGBITS, init fichier) : valeur initiale **4**, en paire avec le pointeur
  0x10bcd934 = `"esdk"` ; table voisine de paires (int, str) : (4,"download"), (4,"audio"), (4,"esdk"),
  (44100.0, 120.0, "v1alpha2") — table de descripteurs de configuration/service eSDK. Un seul writer
  instructionnel direct trouvé : stw @0x10af6f04 (région eSDK).
- Suite du bloc : `r4=<kind> ; r5=0 ; r6=<buf/arg> ; r7=<taille> ; r8=<chaîne-format>` ; **mot marqueur
  0x4CC63182** (×7428 dans .text, groupe op 19, toujours collé avant un bl) ; `bl 0x10aca150`.
- **0x10aca150 = émetteur de trace central** : 1079 appelants bl (fichier
  out/callers_10aca150_full.txt), 40 clusters couvrant 0x10ac63d0–0x10b1fa0c (région eSDK + mod_track_playback).
  Cadre de pile 0x370, sauve 8 registres flottants. Les r8 observés sont des **chaînes de log/format** :
  `"Error encoding ConnectShuffleRequest!"` (0x10cafd94), `"Error encoding ConnectPullPlaybackRequest!"`
  (0x10cb0024), `"Error encoding StateRequest!"` (0x10caebfc→site 0x10ae55c0), `"pos=%u"` (0x10caebd4,
  format avec GUID Spotify `sp_7375b7a6...`/`sp_52c9d3b3...` en r6 — reporting de position de lecture).
- Donc : les xrefs « Error encoding X! » = **log d'erreur d'encodage sous trace activée**, pas l'appel
  d'encodage lui-même. Le vrai chemin encode→send est dans les fonctions appelées juste après
  (0x10aef698/0x10ae54a8/0x10ae544c — régions eSDK) ; Ghidra les décompilera.

### 1.3 Cluster 0x10259xxx — gestionnaires d'échec d'envoi pull (PREUVE shell)

Fonctions petites (prologue `stwu r1,-0x10` à 0x10259224 / 0x102592a0 / 0x10259320-region), shape identique :
```
r4 = 0x10cb657c "Failed to send pull playback request"
r3 = <arg3> + 0x50
bl 0x108B761C            ; rapport d'erreur/log (msg, objet+0x50)
si résultat != 0 :
    r3 = [r30], r4 = [r30+4], r5 = <arg4> + 0x158
    bl 0x10710A60        ; action secondaire (retry/notif ?)
    return 1 ; sinon return 0
```
→ ce sont des **handlers d'échec d'envoi pull** (pas les senders) dans un sous-système **hors eSDK**
(région 0x101xxxxx–0x109xxxxx, cf. zoneplayer/tqueue). Chemin topic corrigé (§5.1) :
`hm://hwptp/v1/devices/<uuid>/pull_playback` (fmt `%s/devices/%s/pull_playback`, trampoline 0x10ad6e7c) —
son **seul** constructeur = bl @0x10aef96c dans le dispatcher 0x10aef51c (§5.3).

### 1.4 Pseudocode Ghidra (PREUVE Ghidra — extraits significatifs)

**Émetteur PUT state FUN_10ae5a90** (extrait) : trace « State update, position: %lu previous position: %lu,
empty: %d counter: %lu source: %d » → `FUN_10ad6d80(param_1 + 0xcdd8, 0x72, uuid)` (topic state →
buf+0xCDD8, max 114) → **`(**(code**)(param_1 + 0x1f188))(7, param_1+0xcdd8, state_buf, …, 10, cb,
param_1, 0)`** = envoi **type 7** via le callback module (slot posé par l'init = FUN_10b13188) ; erreur <0 →
trace « Failed to send put state request (error %d) » ; succès → compteur [param_1+0x2ac]++.
Scheduling raison (bitmask 0x100c/0x3a0) → « Schedule additional PUT state. state_id=%s, timestamp=%llu,
reason=%d ». Détails complets §5.4.

**Émetteur pull_playback = dispatcher cas 0x7c/0x7d** (extrait) : trampoline 0x10ad6e7c → buf+0xCDD8 ;
encodage **FUN_10af9c24** (descripteurs &UNK_10cad83c/&DAT_10cad680) → échec : « Error encoding
ConnectPullPlaybackRequest! » ; sinon **FUN_10b13188(8, buf+0xcdd8, out, len, 10, &UNK_10ae84f8, 0, 0)** =
envoi **type 8** ; erreur → « Failed to send pull playback request (error %d) ».

**Déclencheurs (opcodes du dispatcher §5.3)** : 0x13/0x14 (« TL Current position ») → FUN_10ae5a90 raison 7 ;
0x74 → raison 10 (callback par défaut FUN_10aede04 « dev_firststate ») ; 0x7c/0x7d → pull_playback ;
0x7e → « Capabilities updated ». Les événements ESDK PULL_PLAYBACK/QUEUE_URI (§1.1) alimentent ces opcodes.

---

## 2. Cible (b) — tqueue.cxx : comment le membre résout la file du coordinateur

### 2.1 Xrefs statiques + tables (PREUVE shell)

- Code tqueue.cxx : région **0x1013402c–0x10141fe4** (26 hits `tqueue` @0xb7bca8 = `__FILE__` asserts) + 0x10393ed0.
- `setting link URL: %s` @0xb7bcb0 → **0x1013405c** (fonction cœur) ; `trackMdCache` @0xb7bcc8 → **0x10134c94** ;
  `x-rincon-queue:` @0xb7bd18 → 0x101362b4, 0x101362e8, 0x10136368, 0x10137010 (tqueue) + **0x103960a8** (hors tqueue).
- Table des 14 prefixes de schémas @0xb7bd2c (dump .rodata complet) : `x-rincon-mp3radio://`, `x-sonosprog-http:`,
  `x-sonos-mms:`, `x-sonosprog-mms:`, `x-sonosapi-rtrecent:`, `x-sonosapi-hls-static:`, `hls-static:`, `https://`,
  `file://`, `mms://`, `hls-aac://`, `hls-radio://`, `x-sonosapi-hls:`, `rtsp://` — **`x-rincon-queue:` n'est PAS
  dans cette table** (celle-ci = prefixes stream/radio). 10 refs code en région tqueue + pointeur registre
  @0xbc4c04 (voisin « trackValid URI detected »).
- Chemin coordinateur : `couldn't determine AVT control URI of coordinator %s` @0xb742f4 → **0x10116700** ;
  `SetAVTransportURI to %s` @0xba5518 → 0x1033db10 ; nom d'action `SetAVTransportURI` @0xba6b74 → 6 refs code
  (0x1034bce4/e8, 0x103f32d0, 0x105283e4/e8, 0x107b4a10) + pointeur table AVT @0xba7f3c ; `GetMediaInfo`
  @0xba7c00 → 0x103a20a8, 0x103a2478, 0x107b6a98 + pointeur @0xba7e58.
- Cloud queue : `activate cloud queue %s` @0xba6278 → 0x103464dc ; `x-rincon-queue:%s#%s` @0xba6290 ;
  `loadCloudQueue stop` @0xba62a8 ; « Full itemWindow from the Cloud Queue API must be passed to
  loadCloudQueueWithWindow » @0xba62bc. VLI autoplay : `using VLI to autoplay Spotify SMAPI URI: %s (%d)`
  @0xba6658 → 0x10349994 ; `x-rincon-queue:%s#%u` @0xba6608.
- `contentDirectory` @0xbfc6c8 → 0x1009440c (1 hit seulement).

**[DÉDUCTION forte, à confirmer §2bis]** le membre ne « browse » pas la file UPnP du coordinateur : il reçoit
`replace_state` (external_url = URI de file + files[]) puis joue via **AVT** (`SetAVTransportURI`/`GetMediaInfo`
vers l'AVT control URI du coordinateur — d'où la chaîne d'erreur « couldn't determine AVT control URI of
coordinator ») ; les variantes `x-rincon-queue:<uuid>#<idx>` couvrent cloud queue (SMAPI itemWindow) et VLI
autoplay. Le chemin `contentDirectory`/Browse n'est référencé qu'une fois (autre usage).

### 2.2 Pseudocode Ghidra (PREUVE Ghidra + correction ancres)

- **Strings de la région tqueue.cxx MORTES dans fw86** : ancres « x-rincon-queue: » @0xb7bd18,
  « trackMdCache » @0xb7bcc8, « tqueue.cxx » @0xb7bd02 → **total_xrefs=0** (out/anchors.txt) ; seule
  « setting link URL: %s » @0xb7bcb0 est référencée (1 xref).
- **FUN_101362ac = prédicat rincon-queue** : `strncmp(uri, "x-rincon-queue:", 0xf) == 0`.
- **FUN_10134020 = set_link_url** : trace catégorie **« tqueue »** (DAT_10b7bca8, niveau 8), flag objet
  +0x415 = (url≠NULL), puis appel vtable `[ **[obj+4]+0x10** ]`(obj, url) — jumptable non récupérable
  @0x101340B8 ; aucun caller direct (dispatch par table).
- **Vrais constructeurs d'URI de file** : `x-rincon-queue:%s#%s` @0xba6290 → **8 xrefs** FUN_103E1ED0
  (cloudqueue, 6) + FUN_1034647C (2) ; `x-rincon-queue:%s#%u` @0xba6608 → **4 xrefs** FUN_10347CE0
  (VLI autoplay) ; appelants décompilés (out/decomp/cloudqueue_uri_caller_*, vli_uri_caller_*).
→ **[DÉDUCTION forte §2.1 CONFIRMÉE]** : le membre résout la file via l'**AVT du coordinateur**
(SetAVTransportURI/GetMediaInfo) + variantes cloudqueue/VLI ; pas de browse UPnP de file.

---

## 3. Cible (c) — Dispatch SOAP et fault 401 de `GetCoordinatorSourceInfo`

### 3.1 Table d'actions AVT déversée (PREUVE shell — dump .rodata @0x10ba7d98)

Table 12 octets/entrée `{char* nom, void* handler, u32 0x10000000}`, **41 actions, ordre alphabétique** :
AddMultipleURIsToQueue, AddURIToQueue, AddURIToSavedQueue, BackupQueue, BecomeCoordinatorOfStandaloneGroup,
BecomeGroupCoordinator, BecomeGroupCoordinatorAndSource, ChangeCoordinator, ChangeTransportSettings,
ConfigureSleepTimer, CreateSavedQueue, DelegateGroupCoordinationTo, EndDirectControlSession, GetCrossfadeMode,
GetCurrentTransportActions, GetDeviceCapabilities, GetMediaInfo, GetPositionInfo,
GetRemainingSleepTimerDuration, GetRunningAlarmProperties, GetTransportInfo, GetTransportSettings, Next,
NotifyDeletedURI, Pause, Play, Previous, RemoveAllTracksFromQueue, RemoveTrackFromQueue,
RemoveTrackRangeFromQueue, ReorderTracksInQueue, ReorderTracksInSavedQueue, RunAlarm, SaveQueue, Seek,
SetAVTransportURI, SetCrossfadeMode, SetNextAVTransportURI, SetPlayMode, SnoozeAlarm, StartAutoplay, Stop.
Handlers en 0x103534f4–0x10357758. **`GetCoordinatorSourceInfo` : 0 occurrence dans tout le binaire**
(confirmé dump 92 722 chaînes + scan) et **absente de la table**.

Table 2 @0xba7fb8 : Set, Stop, Pause, Play, X_DLNA_SeekTime, Next, Previous, X_DLNA_SeekTrackNr
(second service, vraisemblablement RenderingControl/DLNA — à confirmer).

Référence à la table 1 : **1 seul hit code @0x1035861c** (lookup/dispatch) ; aucun pointeur absolu.

### 3.2 Mécanisme fault (PREUVE shell)

- Module fault SOAP : clusters miroirs **0x10569xxx** et **0x1056axxx** — refs vers `detail` @0xbdbb54
  (0x105692b0/0x1056aa98), `faultcode` @0xbdbb5c (0x105692c8/0x1056aa78), `faultstring` @0xbdbb68,
  `urn:...|UPnPError` @0xbdbb28, `env|Body`/`env|Fault`/`Response`, log `%s faultcode: %s, faultstring: %s`
  @0xbdbd24 → 0x1056acac.
- Templates fault **sans aucune référence statique** : `<s:Fault>…<errorCode>` @0xbdbe50 (0 hit),
  `</errorCode></UPnPError></detail></s:Fault>` @0xbdbe18 (0 hit), `ns|errorCode` @0xbdbb00 (0 hit)
  → le fault est **assemblé par un writer XML à partir des noms d'éléments** (0xbdbb00–0xbdbbd8), le code
  d'erreur étant numérique (pas de littéral « 401 » — cohérent avec REA : 0 occurrence).
- Ni constante 401 (`addi 0x191`) ni réf fault-strings dans la région dispatcher (0x103582xx–0x10358cxx)
  → génération du fault déléguée au helper 0x1056axxx.

**Réponse à la question ouverte** : **[DÉDUCTION forte]** `GetCoordinatorSourceInfo` est une action inconnue
d'anacapad fw86 (elle n'existe pas dans la table AVT ni nulle part dans le binaire) ; le dispatcher générique
répond un fault UPnP `s:Client`/`UPnPError` avec code **401 (« Invalid Action », sémantique UPnP Device
Architecture)** — le littéral n'apparaît pas parce que le code est numérique et le XML assemblé dynamiquement.
L'action provient très probablement d'un appelant (controller/app plus récent, ou autre service) ciblant une
capability absente de ce build. À confirmer par la décompilation du dispatcher (§3.3) et du helper fault.

### 3.3 Pseudocode Ghidra (PREUVE Ghidra — out/decomp/fault_log__FUN_1056a794*.c)

**Helper fault 0x1056a794 = machine à états SAX/XML SOAP** (callback d'éléments) : drapeaux d'octet dans la
struct contexte — +0x14 Envelope, +0x15 Body, +0x148 Fault, +0x149 detail, +0x14a UPnPError, +0x14b
errorCode, +0x14c faultcode, +0x14d faultstring, +0x16 Response — chaque strcmp sur nom d'élément
(`http://schemas.xmlsoap.org/soap/envelope/|Fault`, `urn:schemas-upnp-org:control-1-0|errorCode`, …)
incrémente/valide le chemin XML. Sur `<Fault>` : log via wrapper A **catégorie "soap"** (DAT_10bdbc6c)
« %s faultcode: %s, faultstring: %s » ; code erreur lu depuis contexte +0x14E (strtol) → stocké **+0x2CE**
(short) ; **normalisation** : code==0 ou (999<code ∉ {1001, 1028, 1034} et FUN_1057C7AC/FUN_1057C774(code)==0)
→ **code = 1000** (fallback générique). Autre chemin : « Invalid secure param %s » (+0x1C = index param
sécurité). → §3.2 confirmé : fault assemblé par writer XML depuis noms d'éléments + code numérique ;
**"GetCoordinatorSourceInfo" = 0 hit** et aucun littéral « unknown action »/« UnsupportedAction » (recherche
ci) → action inconnue traitée par le chemin générique ; **le 401 reste [DÉDUCTION forte]** (code numérique,
aucun littéral ; sémantique auth/capabilities plausible vu sonos_auth_become_capable §8.1).

---

## 4. Cible (d) — Structs nanopb (StateRequest / ReplaceStateCommand / ConnectPullPlaybackRequest / TSV)

### 4.1 État statique (PREUVE shell)

- Cluster décodeur nanopb @0xcb0e44–0xcb10c8 (dump complet) : wrapper `pb error: #%d: %s` @0xcb0e44 +
  `short read: need 1, have 0`, `too many bits in a varint`, `unsupported protobuf type %d`,
  `invalid data size: %d`, `short read: need %d, have %d`, `no space in "rest"…`,
  `array too big to decode…`, `expected type %d, got varint instead`, `varint out of range…`,
  `unexpected size…`, `num < 0`, `a required field not set`, `index doesn't fit`, `invalid size %d`,
  `sz+bytes doesn't fit…`, `len+string doesn't fit…`, `sz+field doesn't fit…`, `integer %llu doesn't fit…`,
  `can't fit the rest…`.
- **`libprotobuf-nanopb.so.0` est une dépendance dynamique** (readelf -d) → le runtime nanopb est partagé
  système ; en plus, les chaînes d'erreur ci-dessus sont dans le .rodata d'anacapad → **copie nanopb statique
  dans la partie eSDK** (deux runtimes coexistent).
- **Aucune table de noms de champs nanopb** dans le binaire : `state_machine_id`, `first_state.state_index`,
  `play_track`, `ms_played`, `next_playback_id`… n'apparaissent que dans des logs/asserts verbatim → nanopb
  généré **sans field names**. Le layout (noms + tags) ne peut être levé que par la décompilation (offsets
  structs) — §4bis.
- Xrefs décodeurs/encodeurs (scan PPC) : `Failed to decode ReplaceStateCommand` @0xcaeddc → 0x10ae5edc ;
  assert `tmp_replace_cmd->state_machine.state_machine_id[0] != 0` @0xcaf874 → 0x10aef150/54, 0x10aef3dc/e0 ;
  `External URL=%s, num_files=%d, state_id=%s` @0xcafc1c → 0x10af1410 ; TSV fmt @0xcb01dc → 0x10ade90c/10,
  0x10ae04b4 ; `first_state.state_index` @0xcaf158 → 0x10ae81e0, 0x10aee558, 0x10aef2d8, 0x10aef438.

### 4.2 Layout via décompilation (PREUVE Ghidra — partiel)

- **Encodeur ConnectPullPlaybackRequest = FUN_10af9c24** (appelé par le dispatcher cas 0x7c/0x7d) : args
  (header local_870 = flags<<0x18, buffer sortie &local_40, payload via FUN_10af63c8, descripteurs
  **&UNK_10cad83c + &DAT_10cad680** en .rodata) → retourne la longueur encodée (0 = erreur). Pas de noms
  de champs (§4.1) ; layout = déduire des accès structs dans les fonctions décompilées.
- **Envoi : FUN_10b13188(type, topic, payload, len, 10, cb, 0, 0)** — type 8 = pull_playback, 7 = put state (§5.4).
- « Error encoding ConnectPullPlaybackRequest! » et « Failed to send pull playback request (error %d) »
  **sont utilisées** (dispatcher) malgré « total_xrefs=0 » du scan d'ancres — correction §5.3.
- ReplaceStateCommand : décodeur 0x10ae5edc (« Failed to decode ReplaceStateCommand » @0xcaeddc), asserts
  state_machine_id[0] (0x10aef150/54, 0x10aef3dc/e0), « External URL=%s, num_files=%d, state_id=%s »
  (0x10af1410) ; décompilations disponibles : dec_replacestate__FUN_10ae5e14.c,
  dev_firststate__FUN_10aede04.c, dec_devicesresp__FUN_10ae7668.c — offsets de champs lisibles dedans.

---

## 5. Cible (e) — `hm://hwptp/v2/resolve/%s/%d/%s` (@0xca9ea0) + mécanisme topics v1

**RÉFÉRENCÉE — anomalie levée (PREUVE shell : dump octet à octet 0x10ad6d40–0x10ad6f60 + scan de branches
exhaustif pc+LI, sorties out/topic_ctor_dump.txt, out/resolve_v2_xref.txt)**. Le premier scan (« 0 xref »)
était un **bug de fenêtre** : la paire addis/addi est espacée de 6 mots (0x10ad6f08 `addis r7,r0,0x10cb` …
0x10ad6f20 `addi r7,r7,-0x6160` → 0x10ca9ea0), au-delà de la fenêtre de 4 mots du scanner.

### 5.1 Mécanisme — 9 trampolines à appel terminal (PREUVE shell, décodage niveau octet)

Région 0x10ad6d58–0x10ad6f54 = module constructeur d'URIs de topics hwptp (les chaînes voisines sont
datées `src/util.c` @0x10ca9d80 — module utilitaire). Structure d'un site (9 mots, pas de 0x24) :

```
addis r8,r0,0x10cb ; addi r8,r8,…    → r8 = "hm://hwptp/v1"          (arg %s n°1 du fmt)
addis r7,r0,0x10cb ; addi r7,r7,…    → r7 = "%s/devices/%s/<topic>"  (fmt)
addi  r6,r31,-1                      → r6 = −1 (sizelimit)
addi  r5,r0,1                        → r5 = 1 (flag __snprintf_chk)
mot marqueur 0x4CC63182
b     0x10d273c4                     → APPEL TERMINAL __snprintf_chk (bit31=0 → `b` SANS lien)
```

Chaque site contient en plus `or r5,r9,r5` (ext-444 = OR, calibré sur la famille ~190 k occurrences) dont
le résultat est **écrasé** par `li r5,1` — code mort/artefact d'instrumentation. Contrat d'appel :
r3 = buffer dest, r4 = taille max, **r9 = uuid appareil** (arg %s n°2, passé par l'appelant) ; le retour
snprintf remonte au caller d'origine grâce à l'enchaînement terminal. **Aucun pointeur absolu** vers les
trampolines dans tout le fichier (scan complet) → dispatch **uniquement par branches**, pas de table de
pointeurs. **0x10d273c4 = slot PLT `__snprintf_chk`** (PREUVE .rela.plt/.dynsym — slot n°577 ; voisins :
fputs, pthread_self, nanosleep, backtrace_symbols_fd, sonosTimevalToString).

Correspondance site → topic (cible vérifiée par calcul pc+LI ; fmt lu dans .rodata) :

| Site | fmt (@rodata) | Topic construit |
|---|---|---|
| 0x10ad6d80 | `%s/devices/%s/state` @0x10ca9dc8 | `hm://hwptp/v1/devices/<uuid>/state` |
| 0x10ad6da4 | `%s/devices/%s/state_conflict` @0x10ca9ddc | …/state_conflict |
| 0x10ad6dc8 | `%s/devices/%s/volume` @0x10ca9dfc | …/volume |
| 0x10ad6dec | `%s/devices/%s/play` @0x10ca9e14 | …/play |
| 0x10ad6e10 | `%s/devices/%s` @0x10ca9e28 | …/devices/\<uuid\> (générique) |
| 0x10ad6e34 | `%s/devices/%s/set_shuffle` @0x10ca9e38 | …/set_shuffle |
| 0x10ad6e58 | `%s/devices/%s/set_repeat` @0x10ca9e54 | …/set_repeat |
| 0x10ad6e7c | `%s/devices/%s/pull_playback` @0x10ca9e70 | …/pull_playback |
| 0x10ad6ea0 | `%s/devices/%s/queue` @0x10ca9e8c | …/queue |

Getters auxiliaires : 0x10ad6d58 et 0x10ad6d60 → retournent −1 ; 0x10ad6d68 → `hm://hwptp/v1/devices`
(0x10ca9d8c) ; 0x10ad6d74 → `hm://hwptp/v1/tsv` (0x10ca9da4). Census étendu du cluster
(0x10ca9d80–0x10ca9f28) : `%s/content_encryption_key/%s` (0x10ca9ec0), `%s/cache_key` (0x10ca9ee0),
`%s/offline/restrictions` (0x10ca9ef0).

**Confirmation Ghidra (PREUVE Ghidra — out/decomp/base_v1__FUN_10ad6*.c, 9 fichiers + FUN_10ad6f60)** :
chaque trampoline décompile en un appel terminal unique, structure confirmée mot à mot — ex.
`FUN_10ad6d80` : `__snprintf_chk(p1, p2, 1, 0xffffffff, "%s/devices/%s/state", &DAT_10ca9db8, p3)`
(flag 1, sizelimit −1, base `hm://hwptp/v1` @0x10ca9db8). **10e site : `FUN_10ad6f60`** = constructeur
`%s/content_encryption_key/%s` qui appelle d'abord **`FUN_10b10a1c(buf_stack, p3)`** — helper de
transformation d'argument avant composition d'URI ; c'est très probablement le même helper appelé par la
fonction resolve v2 0x10ad6ec4 (§5.2), donc le 3e paramètre `%s` de resolve est une valeur **transformée**
(hash/clé dérivée), pas la chaîne brute.

### 5.2 resolve v2 — fonction 0x10ad6ec4 (PREUVE shell, décodage partiel)

Prologue `stwu r1,-0x50` ; sauve r28/r29/r30/r31/LR ; test conditionnel sur le 3e argument r7
(0x10ad6ecc = 0x2f870000 ; bc @0x10ad6ef0 — prédicat exact en attente Ghidra) → si pris :
r31 = 0x10b60af0 = **`"http"`** (scheme alternatif), buf = r1+8, `bl 0x10b10a1c` (helper à identifier) ;
ensuite permutation de registres (or ext-444 : r31|=r10, r28|=r9, r29|=r4, r30|=r3 — séquence opaque,
piste artefact d'instrumentation), puis snprintf : r7 = `hm://hwptp/v2/resolve/%s/%d/%s` (0x10ca9ea0),
r6=−1, r5=1, **`bl` 0x10d273c4** (__snprintf_chk, avec lien — contrairement aux trampolines), épilogue
standard 0x10ad6f34–f50. **Caller unique** : `bl 0x10ad6ec4` @0x10afcadc, dans la fonction **0x10afca9c**
(région eSDK).

**Réponse aux 3 paramètres** : **[DÉDUCTION forte]** d'après le site 0x10ad6f20 : le format
`resolve/%s/%d/%s` prend (scope/uuid appareil, **id numérique**, nom/uri transformé par le helper
`FUN_10b10a1c` — cf. §5.1, 10e site) — cohérent avec les topics v1 `%s/devices/%s/<topic>` (2 chaînes) plus
un identifiant numérique ; le branchement `"http"` suggère une construction d'URI double (hm:// ou http://)
selon le mode (r7 arg3).

**Identité du sous-système (PREUVE Ghidra/statique, 13:00)** : l'hôte 0x10afca9c (caller unique du
trampoline resolve) est référencé par la fonction **0x10afcef4** qui construit une table
**(nom → handler)** : `'track url'` (0x10cb1a98) → **0x10afca9c** (resolve v2) et `'track key'`
(0x10cb1aa4) → 0x10afc6ec, avec la chaîne métrique voisine `'stream_error:%d, key_error:%d, success:%d'`
(0x10cb1ab0). → **resolve v2 sert à la résolution d'URL/clés de tracks** (mapping track ↔ URI hm://hwptp),
pas à un usage générique. La décompilation de 0x10afcef4 (out/decomp, en partie lue : validation d'args
r3–r9, struct sur pile r31+8/r31+72, bl 0x10afd94c ×2) confirme le rôle « commande de résolution ».

### 5.3 « Qui envoie pull/state » — 14 callsites bl → fonctions hôtes (PREUVE shell, corrigé 12:45)

Tous les sites sont entrés par **`bl`** (lié) depuis des fonctions eSDK ; les trampolines terminent par
`b __snprintf_chk`. Table corrigée (la première passe avait un décalage site↔topic ; cibles exactes
recalculées pc+LI sur tout .text) :

| Callsite bl | Cible | Hôte (cadre stwu r1) | Topic |
|---|---|---|---|
| 0x10ae5bf8 | 0x10ad6d80 | 0x10ae5a90 (−0x50) | state |
| 0x10aea848 | 0x10ad6d80 | 0x10aea684 (−0x40) | state |
| 0x10aeac78 | 0x10ad6d80 | 0x10aea930 (−0x50) | state |
| 0x10aed62c | 0x10ad6d80 | 0x10aed464 (−0x40) | state |
| 0x10ae8b48 | 0x10ad6da4 | 0x10ae8a14 (−0x50) | state_conflict |
| 0x10af7af8 | 0x10ad6dc8 | 0x10af798c (−0x60) | volume |
| 0x10af7e7c | 0x10ad6dc8 | 0x10af7d20 (−0x60) | volume |
| 0x10aef600 | 0x10ad6e10 | **0x10aef51c (−0x880)** | devices |
| 0x10aefd8c | 0x10ad6dec | **0x10aef51c** | play |
| 0x10aef96c | 0x10ad6e7c | **0x10aef51c** | **pull_playback** |
| 0x10af0508 | 0x10ad6e58 | **0x10aef51c** | set_repeat |
| 0x10af05d4 | 0x10ad6e34 | **0x10aef51c** | set_shuffle |
| 0x10ae6118 | 0x10ad6ea0 | 0x10ae609c (−0x20) | queue |
| 0x10afcadc | 0x10ad6ec4 | 0x10afca9c | resolve v2 |

**0x10aef51c = dispatcher multi-topics** : cadre −0x880 (2176 octets de pile), 5 bl vers 5 trampolines
distincts — fonction de routage de commande unique (chemin d'envoi hwptp des commandes appareil).
→ Cible (a) : le topic **pull_playback** n'est construit que depuis 0x10aef51c (@0x10aef96c) ; les 4 émetteurs
**state** sont 4 fonctions distinctes (0x10ae5a90 / 0x10aea684 / 0x10aea930 / 0x10aed464, régions
mod_track_playback/socketio) ; state_conflict ×1, volume ×2, queue ×1.

**Confirmation Ghidra (PREUVE Ghidra — out/decomp/send_putstate_caller_FUN_10aef51c*.c, 33 Ko)** : le
dispatcher est un **switch(\*param_2) sur un opcode** (param_2 = commande ; param_1+4 = buffer module
0x1F198 o). Opcodes observés : 0x13/0x14 (« TL Current position » → PUT state raison 7 via 0x10ae5a90),
0x18–0x1c, 0x21–0x24, 0x2a/0x2b, 0x2d, 0x30/0x31, 0x40, 0x50, 0x54, 0x67, 0x6b–0x70, 0x73, **0x74**
(state, raison 10, callback par défaut FUN_10aede04 « dev_firststate »), **0x7c/0x7d** (pull_playback,
chemin complet ci-dessous), **0x7e** (« Capabilities updated » — memcpy 0x88 o vers buf+0x220, puis
« change format »/zones stride 0x500), 0x80/0x81, 0x83–0x87. Trace : émetteur central **FUN_10aca150**
(id source GUID `sp_<32 hex>` + n° de ligne, ex. 0xd2f=3375 pour l'erreur d'encodage pull).
**Correction** : le scan d'ancres Ghidra rapportait « total_xrefs=0 » pour `Error encoding
ConnectPullPlaybackRequest!` / `Failed to send pull playback request` — **faux** : la décompilation montre
les deux chaînes utilisées dans le dispatcher (cas 0x7c/0x7d) ; le scan d'ancres est incomplet sur ces
strings, les xrefs statiques §1.1 (0x10af0b5c) étaient bons.

### 5.4 Mécanisme complet — init module, envoi, enregistrement (PREUVE Ghidra 13:00 + statique shell)

**Init module = FUN_10af1c28** (out/decomp/send_play_caller_FUN_10af1c28*.c) : param_1 = struct module ;
`*(param_1+8) = 0x1F198` (**127 384 o** de buffer) ; `FUN_10ad9174(0x1f198, param_1+4)` = allocation
(≠0 → return −2) ; `memset(buf,0,0x1f198)`. Cablage :
- **`*(code**)(param_1+0x10) = FUN_10aef51c`** → struct+16 = **dispatcher** (§5.3) ;
- **`*(code**)(param_1+0xc) = FUN_10ae9eac`** → struct+12 = second émetteur (appelant de state host A) ;
- **`buf[0x1F188] = FUN_10b13188`** → **slot callback d'envoi** (voir ci-dessous) ; flags 3 à buf+0xBE0/BF0/C00 ;
  `FUN_10af80a4(buf+0x2B0, buf+0xF0, FUN_10b13188, buf+0xCDD8)` ; trace `raise %s` (FUN_10aca150, évt 0x5C=92) ;
- **`FUN_10b13f40("hm://hwptp/v1/" (0x10cb0080), FUN_10aee5e8, module)`** = enregistrement handler sous ce nom.

**FUN_10b13188 = fonction d'ENVOI hwptp** (cadre −64, teste r7 vs 0xFF) — signature observée
`(type, topic_buf, payload, len, 10, callback, module, 0)` : **type 7 = PUT state**, **type 8 = pull_playback
request**. C'est elle que le dispatcher et les hôtes state appelnent via le slot buf+0x1F188.

**Chemin PUT state complet — FUN_10ae5a90 (PREUVE Ghidra)** : trace « State update, position: %lu previous
position: %lu, empty: %d counter: %lu source: %d » (niveaux pilotés par le global debug **[0x10d242c4]**,
valeur initiale 4 — §1.2) ; gates [param_1+0xc] + FUN_10af77f8([param_1+0x2a8]) ; **trampoline 0x10ad6d80**
→ topic dans **buf+0xCDD8** (maxlen 0x72=114) ; sérialisation d'état FUN_10ae52fc ;
**envoi `(**(code**)(param_1+0x1f188))(7, buf+0xCDD8, …, 10, cb, module, 0)`** ; erreur <0 → trace
« Failed to send put state request (error %d) » (ligne 0x87d) ; succès → compteur [param_1+0x2ac]++.
**Scheduling** (raison = bitmask param_7) : masques **0x100c / 0x3a0** → si [param_1+0x2d8]≠NULL et flags
+0xBDD/+0xBDE : state_id memcpy 0x21 → buf+0x4E0, timestamp FUN_10ad9274 → +0x508/+0x50C, trace
« Schedule additional PUT state. state_id=%s, timestamp=%llu, reason=%d » ; sinon memset 0x30.
En fin : **FUN_10ae55f4(param_1)** (ré-enregistre state host B 0x10aea684 via 0x10ada884) + libération.

**Chemin pull_playback — dispatcher cas 0x7c/0x7d (PREUVE Ghidra)** : trampoline 0x10ad6e7c → buf+0xCDD8 ;
commande sauvée buf+0x1F194, timestamp +0x1F190 ; assemblage requête (flags local_870<<0x18, payload
FUN_10af63c8) ; **encodage nanopb FUN_10af9c24** (descripteurs **&UNK_10cad83c / &DAT_10cad680**) →
échec : « Error encoding ConnectPullPlaybackRequest! » (ligne 0xd2f) ; succès :
**FUN_10b13188(8, buf+0xCDD8, out, len, 10, &UNK_10ae84f8, 0, 0)** → erreur envoi :
« Failed to send pull playback request (error %d) » (ligne 0xd37).

**Fonction d'enregistrement 0x10ada884** (statique shell + décodage) : test NULL r3 (callback), charge le
singleton global **[0x10D5BDBC]**, **appel indirect via [singleton+0x2054] (mtctr r10)** — c'est pourquoi
4 hôtes n'ont AUCUN caller bl direct (state B 0x10aea684, dispatcher 0x10aef51c, volume A 0x10af798c,
hôte resolve v2 0x10afca9c) : **enregistrés comme callbacks, dispatchés indirectement**. Census complet
(out/reg_census.txt) : 16 sites bl → enregistre **0x10ae0614 ×5** (soi ×1, 0x10ae1448, 0x10ae1dc8 ×2,
0x10ae2f94), 0x10adf304 ×1 (0x10ae0870), **0x10aea684 ×2** (0x10ae55f4 + soi), 0x10aeb060 ×1 (0x10ae6d84),
0x10af1d9c ×3 (0x10af1e5c ×2, 0x10af20e4), **0x10af798c ×4** (volume A soi ×2 + volume B 0x10af7d20 ×2).
Args r5=500/3600, r9=1 ; handle retour stocké au cadre (+3072). Auxiliaires : 0x10ad9174 (alloc/init,
15 sites/13 fns), 0x10afd94c (8 sites/4 fns, cluster track).

---

## 6. Transport hwptp (Q8) — PREUVE shell

- `async_http_client.cxx` (@0xbdf45c, `../anacapa-1.0/oc/zone/common/`) = client **libcurl** asynchrone :
  `sonos::http::Client`, `CURLOPT_URL`, `CURLOPT_HTTPHEADER`, `CURLOPT_COPYPOSTFIELDS` (corpos),
  `CURLOPT_CUSTOMREQUEST` (**méthode HTTP paramétrable — PUT possible**), `CURLOPT_TIMEOUT_MS`, SSL verify,
  HEADER/WRITE callbacks, thread pool (« No active thread pool available. Cancelling. »),
  « %s returned an unexpected result. Curl error (%d): %s », « Request timed out. ».
  → les erreurs « Failed to send X (error %d) » de l'eSDK wrappent ce client.
- Méthodes : littéraux `POST %s HTTP/1.1` (0xb81a94 près de `SOAPACTION: %s` @0xb81b14 — module SOAP client
  zoneplayer ; aussi 0xbb6208/e4, 0xbd53a4, 0xbf37f4/dc). Pas de littéral « PUT %s HTTP/1.1 » → PUT state passe
  par CUSTOMREQUEST (à confirmer Ghidra).
- **hm:// n'est PAS résolu par libhwmessagelib** (celle-ci = bus hwevtq netlink multicast, REA_FINDINGS §4.1 ;
  symboles `hwmessagelib_connection_*` @0x1dbb7–0x1dd81) ni par un routeur interne visible : la couche eSDK
  envoie directement en HTTP (curl) — le mapping urn→URL se fait appelant par appelant (fonctions topics
  @0x10ad6d80–0x10ad6ff0) ou par un démon local (non visible statiquement dans anacapad).
- `http://localhost:%d/raw/%s` @0xb82e38 = contexte **diagnostic** (DropoutTriggeredDump…), pas le pont hm://.
- Symboles exportés par anacapad : `kDefaultBaseHttpPort`, `kHttpsPortDeltaFromBase`,
  `kSecureHHHttpsPortDeltaFromBase` (port HTTP de base partagé avec les autres composants).
- Header custom hwptp : `X-Spotify-Connect-Disabled` @0xcafd14 (ancre Ghidra send_play).

---

## 7. Questions ouvertes HWPTP_SCHEMA §7 — statut

| Q | Sujet | Statut |
|---|---|---|
| 1 | Encodeurs/décodeurs hwptp | **RÉPONDU (§1.4/§5.4)** : émetteurs topics + opcodes dispatcher (pull 0x7c/0x7d, state 0x13/0x14/0x74) ; structs partielles (§4.2) |
| 2 | tp_StateResponse vs StateResponse | ancre Ghidra dec_tpstateresp @0xcaf938 → décompilé (out/decomp/) |
| 3 | ReplaceStateCommand complet | xrefs assert/external_url localisés (§4.1) ; décodeur 0x10ae5edc décompilé (§4.2) |
| 4 | tqueue résolution file | **CONFIRMÉ (§2.2)** : strings mortes ; réel = AVT + cloudqueue (FUN_103E1ED0) / VLI (FUN_10347CE0) |
| 5 | Dispatch SOAP/faultcodes | **table AVT déversée, action absente → 401** (§3) ; mécanisme fault = machine SAX (§3.3) ; 401 = DÉDUCTION forte |
| 6 | reason PUT state | **RÉPONDU (§5.4)** : reasons = bitmask scheduling 0x100c/0x3a0 ; raison 7 = TL position, 10 = callback défaut (0x74) ; trace « Schedule additional PUT state… » |
| 7 | resolve v2 | **RÉSOLU (§5.2)** : sous-système track/stream ('track url'/'track key') ; 3 params = DÉDUCTION forte (3e transformé par FUN_10b10a1c) |
| 8 | Transport HTTP | curl/CUSTOMREQUEST identifié (§6) ; envoi hwptp = callback module buf+0x1F188 types 7/8 (§5.4) |
| 9 | DevicesRequest/Response | ancres dev_firststate/dev_timing/send_register → décompilées (§5.4/§4.2) |
| 10 | TSV | ancre tsv_fmt/send_tsv → décompilées (out/decomp/) |

---

## 8. Crash anacapad 0x109b8824 — chaîne SEGV@0xd0 (demande main session, 2026-12-22)

Chaîne fournie par le diagnostic statique de la main session (PREUVE shell, décodage PPC manuel) :
trampoline `0x10068470` → `0x1009CB08` → `0x100A0ACC` → fn `0x10B1Fxxx` (bl 0x10B20934 @0x10B1FDA0) →
fn `0x10B20934` (`lwz r3,-32760(r30)` @0x10B20A84 ; bl 0x109B506C @0x10B20A8C) → wrapper A `0x109B5068`
(`mr r29,r3` ; `bctrl [obj+4]` @0x109B509C, retour 0x109B50A0) → méthode `0x109B881C` (`addi r4,r1,12` ;
bl 0x10D26D48 @0x109B8820, retour 0x109B8824) → deref [NULL+0xD0].

### 8.1 Q1 — Identité des imports PLT (PREUVE shell — parse .rela.plt/.dynsym)

**Formule vérifiée (CORRIGÉE 12:50)** : la cible d'un `bl` vers la région .plt = **r_off de la reloc
JUMP_SLOT directement (+0)**, grille de 8 octets à partir de 0x10D261BC ; 767 relocs R_PPC_JMP_SLOT
(type 21) ; .rela.plt off 0x654b4, .dynsym off 0x7d04, .dynstr off 0x1d914. La règle « +4 » de la passe
précédente était un artefact — trois cas indépendants valident +0 : `bl`@0x109B8820 (mot 0x4836E525) →
0x10D26D44 = reloc strHash ; `bl`@0x10068458 (0x48CBDDF5) → 0x10D2624C = reloc sonos_auth_become_capable ;
trampolines topics (§5.1) → 0x10D273C4 = reloc __snprintf_chk.

| bl réel (vérifié octet à octet) | r_off reloc | import résolu |
|---|---|---|
| 0x10D26D44 (la chaîne disait 0x10D26D48) | 0x10D26D44 | **sonos_fnv1a_32_strHash** (sym#365, fourni par libsonosminiutils.so.1) |
| 0x10D274C4 (chaîne : 0x10D274C8) | 0x10D274C4 | **pthread_once** (sym#600) |
| 0x10D2794C (chaîne : 0x10D27950) | 0x10D2794C | **eventfd** (sym#738) |
| 0x10D26484 (chaîne : 0x10D26488) | 0x10D26484 | **exit** (sym#92, @GLIBC_2.0) |

Identités inchangées (seule la colonne « cible » de la chaîne était décalée de +4).

Voisins de slot (hors-by-one éventuel) : 0x10D26D40 = sonosBase64EncIsValid, 0x10D26D50 = __iswctype_l,
0x10D26D58 = isalpha — aucun ne colle mieux à un deref [obj+0xD0].

**Mécanisme stub/résolveur** : `.plt` est **NOBITS** (va 0x10D26174, taille 0x243c) et se situe dans le
2e segment LOAD **RWE** (bss 0x10d184e8–0x10d4fc70, memsz 0x37788) → les stubs n'existent pas dans l'image
fichier ; ils sont synthétisés/patchés au chargement par le résolveur (zone exécutable-écriture). Conséquence
Ghidra : la région .plt y apparaît comme données non initialisées (pas de pseudocode) — l'identité des imports
se lit uniquement via .rela.plt/.dynsym (tableau ci-dessus).

**Incohérence sémantique — affinage (PREUVE shell, 12:50)** : `sonos_fnv1a_32_strHash` fait **108 octets**
de code (readelf libsonosminiutils.so.1, FUNC 0x68b8 taille 0x6c ; variantes knownLen 76 o, Ex 92 o) — un
hash FNV-1a ne deref pas [r3+0xD0]. Surtout, l'instruction au site de retour **0x109B8824 = `lwz r9,0xC(r1)`**
(mot 0x8121000C) — chargement de pile inoffensif : pour y faulter à l'adresse 0xD0 il faudrait **r1 = 0xC4**
(frame pointer corrompu/quasi-NULL), pas un champ de struct à +0xD0. **[DÉDUCTION]** le fault SEGV@0xD0
n'est donc pas expliqué par l'instruction statique de 0x109B8824 ; deux hypothèses : (i) fault dans le
stub runtime (région .plt NOBITS) si le slot n'était pas résolu au moment de l'appel ; (ii) fault sur un
deref [NULL+0xD0] réel dans du code appelé/ultérieur (le PC « 0x109B8824 » de l'oracle étant alors le
retour, pas le fault). À trancher par l'oracle nop_loop (PC + adresse exacts du fault) + décompilation
Ghidra (ancres crash_methode / crash_fault_site).

Complément (PREUVE shell, corrigé 12:50) : le « trampoline » 0x10068470 n'est qu'un `bl 0x1009e628` au
milieu d'une séquence d'init : **`bl 0x10d2624c` = reloc JUMP_SLOT `sonos_auth_become_capable` (sym#22)**
@0x10068458 — la mention « sans reloc à 0x10d26248, stub GOT probable » de la passe précédente provenait
de la règle +4 erronée (la reloc est bien à 0x10d2624c, cible directe). Séquence complète : tests r30/r24,
`bl sonos_auth_become_capable`, `bl 0x1009e510`, `bl 0x1009c8b4`, **`bl 0x1009e628` @0x10068470**,
`bl 0x100993bc` ×2, puis `li r3,0 ; bl 0x10d26484` = **PLT exit(0)** — séquence d'init se terminant par
exit propre (chemin fatal/teardown ou init-fork). **Indice sous-système : auth/capabilities**
(`sonos_auth_become_capable`) à corréler avec §8.2. Slots re-vérifiés via .rela.plt (r_off = vaddr
directe, règle +0) : 0x10d26484=exit ✓, 0x10d26d44=strHash ✓, 0x10d274c4=pthread_once ✓,
0x10d2794c=eventfd ✓, 0x10d2624c=sonos_auth_become_capable ✓, 0x10d273c4=__snprintf_chk ✓,
0x10d26dfc=memset (idx 0x188 = 392) ✓. **[Ghidra]** §8.2 tranche vers l'hypothèse (ii) : la chaîne est du
**logger**, et le deref fautif est [table+0xD8]/[table+0xDC] de la table de catégories logger — NULL pendant
le logging d'init pré-table (§8.2/§8.3).

### 8.2 Q2 — Nommage des fonctions de la chaîne

Indices statiques (PREUVE shell) : wrapper A `0x109B5068` sauvegarde r30 (`stwu r30,0x18(r1)` @0x109B5084)
→ r30 est une valeur vivante traversant l'appel virtuel `bctrl [obj+4]` (vtable à +4 — convention C++ non
standard, vtable décalée). Fn `0x10B20934` : `stwu r30,0x28(r1)` ; **`mr r30, r8`** @0x10B20944 (r30 ← 9e
registre argument) ; `lwz r0,-16(r30)` @0x10B2094C ; `mr r30, r0` @0x10B20958 (chaînage par offset −16) ;
lectures [r30+4], [r30+8], [r30+0x10], [r30−0x7FF8]. Les fonctions init `0x10068470`/`0x1009CB08`/`0x100A0ACC`
testent/posent r30 (boucle init pré-.text principal ; pas de .init_array — seulement .init 0x100678a8 0x4c o
et .fini). Correction chaîne (PREUVE shell 12:50) : le `bl` @0x10B20A8C (mot 0x4BE945DD) cible **0x109B5068**
= entrée wrapper A (la chaîne disait 0x109B506C = mflr, +4) ; le `bl` @0x109B8820 cible 0x10D26D44 (§8.1).
Nouveau indice : la « méthode 0x109B881C » lit elle aussi le global [r30−0x7FF8] — `lwz r23,-32760(r30)`
@0x109B8838 (mot 0x82FE8008) — donc deux fonctions de la chaîne partagent la même base r30/offset.
**Identification du sous-système — RÉPONDU (PREUVE Ghidra 13:00, out/decomp/crash_*.c)** : la chaîne
appartient au **logger** (catégories observées : "main", "soap", "tqueue", "watchdog" + ids de trace
`sp_<32 hex>`) :
- **wrapper A `FUN_109b5068` = getter de catégorie log** : `iVar1 = FUN_109b4f78(); piVar2 =
  (**(code**)(iVar1+4))(param_1, *(iVar1+0x24))` — objet singleton via FUN_109b4f78, appel vtable **+4**
  (nom catégorie, niveau) ; contrôle de plage → NULL si catégorie invalide. Utilisé partout comme
  `FUN_109b5068(&DAT_cat, level)`.
- **`FUN_109b531c` = émission log** (cat, level, fmt, ...) — toute trace passe par elle.
- **méthode `FUN_109b8788` = validation + lookup du nom de catégorie** (entrée Ghidra **0x109b8788**, pas
  0x109b881C = prologue interne) : chaînes **« logger »** et **« Invalid log category name (%s), length: %zu,
  range [%d, %d] »** ; hash FNV-1a (sonos_fnv1a_32_strHash ✓ §8.1) → table de buckets : comptes **+0xD8/+0xDC**,
  têtes de buckets **+0xE0**, entrées **0xB0 octets** (+0x84 nom strncmp 0x21, +0xA8 hash, +0xAC next) ;
  table globale via DAT_109b8784 / [r30−0x7FF8].
- **Site du crash** : 0x109B8824 = `lwz r9,0xC(r1)` inoffensif ✓ — mais la fonction **deref [table+0xD8] /
  [table+0xDC]** (compte de buckets, modulo) : si la table globale logger = NULL → **fault [NULL+0xD0..0xDC]
  cohérent** → hypothèse (ii) de §8.1 **fortement étayée** : SEGV@0xD0 = deref NULL de la table de
  catégories lors du logging pré-init (avant remplissage du global logger).
- **Chaîne d'init (PREUVE Ghidra)** : `FUN_1006832c` = **main/args** — bannière **« Anacapa Middleware Server
  1.02 (C) Rincon Networks Inc. 2003 »**, usage `[-h] [-c configuration file] [-u username] [-C caps]` ;
  **sonos_auth_become_capable(user, caps)** = étape de privilèges au démarrage (§8.1 ✓ confirmé) ; recherche
  config /opt/conf/anacapa.conf → /jffs/conf/anacapa.conf → cwd/../conf/anacapa.conf (« Cant Find
  Configuration file: %s ») ; log **/opt/log/anacapa.log**, webroot /opt/htdocs ; zones
  sonos_get_num_supported_zones ; statut « Running » ; `FUN_1009c8b4` = **init config+serveur** (appelle
  wrapper A("main",3) tôt — contexte du crash) ; **`FUN_10b1fb74` = création watchdog** (« Creating watchdog »
  / « Watchdog already created », std::string C++, operator_new(0x1a0) → ctor `FUN_10b20930`, singleton global).

### 8.3 Q3 — Le global [r30−0x7FF8]

- Instruction @0x10B20A84 décodée : `0x807E8008` = `lwz r3, -32760(r30)` — −32760 = −0x7FF8 ✓ (même offset,
  lecture signé vs non signé).
- **Origine de r30** (PREUVE shell) : dans 0x10B20934, r30 ← **r8** (argument d'entrée) puis r30 ← [r30−16]
  (chaînage) ; dans init3 (0x100A0AE4-AEC) : `stwu r30` ; `addi r30,r31,0x98` ; puis `mr r30,r3` (écrasé).
  r30 n'est pas un registre TOC dédié global (13 066 addi + 4 497 addis avec rd=30 dans tout .text — registre
  gp généraliste) ; il plays un rôle de base de contexte **par fonction**.
- **Initialisation** : 278 lecteurs lwz / 0 écrivain stw(r30) (main session) → le champ à −0x7FF8 est écrit
  **hors .text** : soit zero-init bss + remplissage par le chargeur/résolveur (cohérent avec un slot GOT/TOC :
  le dynamic linker écrit la GOT, aucun stw instructionnel), soit un constructeur via une autre base (r31 ?).
  La valeur de base de r30 au moment du fault dépend de l'appelant (r8) — pas de constante statique.
  **[DÉDUCTION]** profil « GOT/TOC lu seulement » : si [r30−0x7FF8] est un slot GOT, le NULL observé =
  import non résolu ou contexte non initialisé au moment de l'appel. Décompilation Ghidra (crash_caller +
  crash_wrapperA) + xrefs de l'adresse résolue par Ghidra donneront la réponse ferme.
- Complément (PREUVE shell 12:50) : même lecture `lwz rX,-32760(r30)` dans la méthode de la chaîne
  (@0x109B8838, r23) et ailleurs (278 lecteurs) — offset constant −0x7FF8, base r30 partout : profil
  **TOC/GOT par fonction** renforcé (chaque fonction charge sa base TOC dans r30 ou un voisin).

**Confirmation Ghidra (13:00)** : la méthode FUN_109b8788 lit la table globale logger via DAT_109b8784
(slot GOT en .text juste avant l'entrée) + accès champs +0xD8/+0xDC/+0xE0 ; r30 reste une base **par
fonction** (contexte) — le profil « [r30−0x7FF8] lu seulement » (278 lecteurs, 0 stw dans .text) est
cohérent avec un **global logger/catégories** rempli par le chargeur/ctor hors .text. **Q3 : réponse
[DÉDUCTION forte]** — global = table logger (hash de catégories), lecture via GOT/r30 ; le NULL au fault =
global pas encore initialisé quand wrapper A/méthode sont appelés en tout début d'init (§8.2).

### 8.4 Réconciliation main session (2026-12-22 — PREUVE shell readelf + décodage PPC)

Trois corrections à §8.1–8.3. L'identification du sous-système (**logger**) et le nommage des
fonctions (§8.2) restent **valides et confirmés** ; seules la règle PLT et le mécanisme exact du fault
sont corrigés.

**(a) Règle PLT = +4, pas +0** (artefact de décodage de §8.1). readelf .rela.plt confirme
r_off(sonos_fnv1a_32_strHash) = **0x10d26d44** et r_off(sonos_auth_become_capable) = **0x10d2624c**
(sym#22 ✓). Le décodage PPC standard d'un `bl` — cible = addr + 4 + sign_extend(imm24 << 2) — donne :
- `bl`@0x109B8820 (mot 0x4836E525) → 0x109B8820 + 4 + 0x36E524 = **0x10D26D48 = r_off + 4** ;
- `bl`@0x10068458 (mot 0x48CBDDF5) → 0x10068458 + 4 + 0x00CBDDF4 = **0x10D26250 = r_off + 4**.

La règle « +0 » provenait d'un calcul de cible en `addr + imm` (le +4 oublié), qui tombe pile sur r_off.
La passe précédente (scan complet : 27 826 `bl`, tous à slot+4, zéro anomalie) était donc correcte.
**Identités d'imports inchangées** — la table §8.1 est bonne ; seul l'écart d'adressage +0/+4 est un
artefact de décodage, sans conséquence sur les noms résolus.

**(b) Le fault est dans fnv1a, pas un deref [table+0xD8].** strace : si_addr = **0xd0 exact**. Le BT
oracle donne 0x109B8824 comme adresse de *retour* (frame 2, première réelle) = l'instruction juste
après `bl fnv1a` ⇒ **fnv1a est encore à l'œuvre** (son PC, dans libsonosminiutils.so.1, n'est pas
déballé par l'unwinder — frames 0-1 = bruit). Or fnv1a(str) lit **[str+0]** (hash FNV-1a octet par
octet, 108 o de code §8.1), avec str = r3 = `this` = [r30−0x7FF8] (chargé par F4
`lwz r3,-32760(r30)` @0x10B20A84, transmis via le `bctrl` du wrapper A). Donc **[r30−0x7FF8] = 0xd0**
au fault (slot de contexte logger non initialisé — logging pré-table) et fnv1a faute en lisant [0xd0] :
**cohérent avec si_addr=0xd0 exact**. L'hypothèse §8.2 « table NULL → deref [table+0xD8]/[table+0xDC] »
donnerait si_addr = 0xD8/0xDC (≠ 0xd0) et supposerait fnv1a *déjà retourné* — ce que contredit le BT.
La confusion : [r30−0x7FF8] est le **slot nom-de-catégorie** (l'argument de fnv1a), pas la table de
buckets (lue via DAT_109b8784 *après* fnv1a ; champs +0xD8/+0xDC/+0xE0). Corroboratif : le « Opid: 208 »
du fichier backtrace = 0xd0, même valeur orpheline lue par le handler diag.

**(c) r30 = base par fonction, pas un global unique.** Dans F4 (0x10B20934), r30 ← r8 (9e arg) puis
r30 ← [r30−16] (chaînage) ; la méthode FUN_109b8788 a sa propre base r30. Un offset −0x7FF8 identique
ne signifie pas le même global (§8.3 : 13 066 addi + 4 497 addis avec rd=30 → registre gp généraliste
servant de base de contexte *par fonction*). Dans F4, [r30−0x7FF8] = l'argument catégorie passé à
fnv1a (valeur 0xd0 au fault) ; la seconde lecture [r30−0x7FF8] de la méthode (@0x109B8838, r23) utilise
une autre base r30 — ce ne sont pas nécessairement le même emplacement.

**Verdict** : sous-système **logger** + nommage §8.2 **confirmés** ; le fault concret est `fnv1a(0xd0)`
en lecture [0xd0] (slot catégorie non initialisé au logging pré-init), pas un deref de table de buckets.
Confirmation dynamique attendue de nop_loop (PC + adresse exactes du fault) — boucle relancée depuis
l'image pristine, en cours de convergence (log /tmp/noploop_run.log).

**Post-scriptum oracle (2026-12-22 13:30)** : le site `bl fnv1a` @0x109B8820 est **toxique à NOPper** —
test 34-NOP (= 33-NOP + ce site) + dummy dnssd → SIGSEGV **sans BT** (0 octet, handler tué) : NOPper
l'appel laisse r3 = poubelle qui sera déréférencé après. La correction du crash fnv1a exige une
**donnée valide** (slot catégorie initialisé avant le logging pré-init), pas l'absence de l'appel →
**0x109B8820 = site interdit** pour la convergence. Le 33-NOP reste mort dans les deux flux (dummy et
sans). Voie actuelle : record 3 du nop_loop en mode `SKIP_DUMMY=1` (dnssd ENOENT rapide = flux
historique) depuis 13-NOP (`f46f7933`), zone chaude 0x439bxx — voir PROTOCOL.md « après-midi (3) ».

---

## Annexe A — Emplacements

- Projet Ghidra : `/home/<user>/ghidra_work/anacapad/proj` ; log : `…/out/headless.log`.
- PostScript : `/home/<user>/ghidra_work/anacapad/scripts/hwptp_extract.java` (compile OK jars Ghidra 12.2 ;
  API Ghidra 12 : `Data` → `ghidra.program.model.listing`, `getBlocks()` → tableau, `getDecompiledFunction()`).
- Pré-scan statique : `…/scripts/ppc_xref_pre.py`, sorties consolidées `…/out/static_findings.md`,
  `…/out/ppc_xref_pre.txt`. Décompilations Ghidra : `…/out/decomp/*.c`, xrefs : `…/out/anchors.txt`,
  table AVT : `…/out/avt_table.txt`, recherches chaînes : `…/out/strings_search.txt`.
- Admission REA 7.2.0 : `rea doctor --provider ghidra` **passe** (ghidra-java OK, charge basse) — voie REA
  disponible mais voie directe `analyzeHeadless` choisie (maîtrise totale du postScript, timebox).

## Annexe B — Limites

- Le pré-scan statique PPC ne voit pas les références via base-registre dynamiques (cf. §5).
- Les layouts nanopb réels (tags, ordre) restent inférables sans décompilation ; les noms cités verbatim
  dans logs/asserts sont les seuls sûrs (HWPTP_SCHEMA annexe).
- Aucune preuve dynamique (oracle) : tout reste falsifiable par capture hwptp 2 instances.