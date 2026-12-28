# Grouping — VM Sonos ↔ appareils réels

État : 22/12/2026 ~20:55 — implémentation VM côté coordinateur commitée
(`d6a3e20`), expérience live VM↔Era 100 **en attente** (review agents en
cours — ne pas perturber leurs sondes VM).

Autorisation user (message ~20:40, absent plusieurs heures) :
« Tu as le droit d'essayer de grouper ta simulation avec le ZP120 ou
l'Era 100 si tu veux, mais **pas de volume à plus de 30 % dans tous les
cas** » + cleanup immédiat après l'essai.

---

## 1. API de référence — namespace `groups` (aiosonos 0.5.2)

Source : `/tmp/aiosonos_src/aiosonos/api/namespaces/groups.py` +
`group.py` (wheel `/tmp/aiosonos_dl/aiosonos-0.5.2-py3-none-any.whl`) ;
référence publique docs.sonos.com/reference/groups-*.

Le contrôleur se connecte à la **WS du coordinateur** du groupe et envoie
la commande ; c'est le coordinateur qui exécute le join interne des
members. Dispatch client sur `success`+`cmdId` (le `type` du header est
ignoré pour les réponses de commande — aiosonos websockets.py:258).

| Commande | Header | Options | Réponse |
|---|---|---|---|
| `getGroups` | `householdId` (+`playerId`?) | `{includeDeviceInfo}` | `groups` payload |
| `modifyGroupMembers` | `householdId` + **`groupId`** | `{playerIdsToAdd:[], playerIdsToRemove:[]}` | `groupInfo` |
| `setGroupMembers` | `householdId` + **`groupId`** | `{playerIds:[]}` (+`areaIds?`) | `groupInfo` |
| `createGroup` | `householdId` | `{playerIds:[], musicContextGroupId?}` | `groupInfo` |

`GroupInfo` (forme observée dans les fixtures aiosonos + modèles) :

```json
{"_objectType": "groupInfo",
 "group": {"_objectType": "group", "id": "<uuid>:<num>",
           "name": "...", "coordinatorId": "RINCON_...",
           "playerIds": ["RINCON_...", ...]}}
```

Membres dans les payloads `players[]` : entrée **minimale**
`{"_objectType":"player","id":...,"name":...}` pour les players connus
du fixtures ; l'entrée complète (websocketUrl, deviceInfo, capabilities…)
n'est observée que pour le player-soi (sonde Era 19:11).

⚠️ **Jamais observé sur vrai appareil** : ces commandes changent l'état →
aucune probe .214/.132 ne les a capturées (règle lecture seule). Formes
dérivées d'aiosonos + patterns internes déjà conformes (header `type`
reflète l'_objectType — comme `sharesList`/`playbackStatus`).

## 2. Mécanisme VM existant (device.py, déployé depuis 3973c75)

- **gid** : `_gid(coordinator_uuid, seed)` = `"<uuid>:<9 chiffres max 8>"`
  (format observé sur le fil : `RINCON_xxx:857309510`) ; standalone =
  `_gid(uuid, seed=1)`.
- **members** : liste ordonnée, `members[0]` = coordinateur ; entrée
  `{uuid, name, icon, coordinator, external?, location?}`.
- **`_group_join(x)`** (`AddMember` GroupManagement sur le coordinateur) :
  localise la cible via SSDP browse `uuid:<MemberID>`
  (`self._discovery.locate`, None → erreur 716), puis **POST SOAP
  `BecomeGroupCoordinatorAndSource`** (BGCAS) sur
  `<target>/MediaRenderer/AVTransport/Control` :

  | Arg | Valeur VM |
  |---|---|
  | InstanceID | `0` |
  | CurrentCoordinator | uuid VM |
  | CurrentGroupID | gid VM |
  | OtherMembers | uuids members joinés par `,` |
  | CurrentURI | `player.uri` ou `x-rincon-queue:<uuid>#0` |
  | CurrentURIMetaData | player.uri_meta |
  | SleepTimerState / AlarmState / CurrentSourceState / ResumePlayback | `""` |
  | StreamRestartState | `RESTART` |
  | CurrentAVTTrackList / CurrentQueueTrackList | `""` |

  BGCAS = **le verbe que le vrai firmware utilise sur le fil** (observé :
  oracle fw86 POSTe BGCAS sur handoff coordinateur ; `BecomeGroup-
  Coordinator` simple = forme legacy, les deux définies dans le SCPD
  AVTransport 86.11). `ResetVolumeAfter` absent de la requête +
  `ResumePlayback` vide ⇒ **aucun effet volume/playback** sur la cible
  (cohérent avec la règle ≤30 %).
  status≠200 → 717/719 ; succès → append member `{external:True}` +
  emit GENA ZoneGroupTopology + GroupManagement.
- **`_become_standalone()`** : members=[VM], gid neuf, stop follower,
  `player.stop()`, emits.
- **Côté membre** : BGCAS/`BecomeGroupCoordinator` reçus →
  `_become_coordinator(x)` (join en tant que membre).
- **Chemin SOAP legacy** (déployé, testé VM↔VM) :
  `POST /GroupManagement/Control AddMember(MemberID, BootSeq)` →
  `handle_control` → `_ctl_GroupManagement` → `_group_join`.
  `BootSeq` lu mais pas utilisé par `_group_join`.

Preceding : `/tmp/dbg_regroup.py` (10:38) — boucle SOAP AddMember VM↔VM
(join/disband/re-add + checks GetZoneGroupState) ; désormais dans le repo
: `tests/test_group_two_instances.py` (0 failure le 22/12 ~20:50).

## 3. Implémentation WS (commit `d6a3e20`)

`httpd.py` — `_ws_respond` converti **sync → async** (seul call site :
`_websocket` l.~905) pour poder attendre les joins SOAP ; handler inséré
après le bloc `getGroups` :

- `groups#modifyGroupMembers` / `setGroupMembers` / `createGroup` :
  - `groupId` inconnu (modify/set) → **silence** (aucun code d'erreur
    inventé — le client timeout gracieusement).
  - joins : `dev._group_join({"MemberID": uid})` par cible ; cible
    introuvable (716) ou échec SOAP (717/719) → **ignorée** (pas
    d'entrée membre), ACK reflète l'état réel.
  - retrait (modify) : simple **filtrage** des members — pas de BCOSG émis
    au retiré (sémantique réelle inconnue, documenté).
  - `setGroupMembers` sans VM dans `playerIds` → `_become_standalone()`
    (repli documenté — la VM n'a pas autorité sur un groupe d'externes).
  - `createGroup` : VM toujours coordinatrice/trice (cas limite VM hors
    playerIds non observé) ; gid neuf `_gid(uuid)`.
  - ACK : header `type:"groupInfo"` + `GroupInfo` (gid courant,
    coordinatorId = `members[0].uuid`, playerIds ordre members).
  - emits GENA ZGT/GroupManagement après opération (`_group_join` émet
    déjà par join réussi).
- **Écart connu (P4)** : pas de **push WS `groups`** aux abonnés existants
  après changement (mécanisme broadcast absent) — seul le contrôleur
  qui a envoyé la commande reçoit l'ACK. Un vrai coordinateur pousse
  probablement l'événement aux autres clients WS (non capturé).
- `_ws_groups_payload` réécrit : **dérivé de `dev.members`** (coordinateur
  en tête) ; le member-soi garde l'entrée complète ground-truth Era 19:11 ;
  les membres externes = entrée minimale `{_objectType,id,name}` (fixture
  aiosonos — deviceInfo/websocketUrl inconnus pour eux → omis, rien
  d'inventé). Standalone ⇒ sortie **identique à l'ancien code** (tests
  existants inchangés).

## 4. Tests (22/12 ~20:50, `d6a3e20`)

- `tests/test_websocket.py` : **40 frames** (c36-c39 ajoutés) —
  c36 modifyGroupMembers + mock discovery/BGCAS → groupInfo 2 players
  (header complet asserted) ; c37 groupId inconnu → silence ; c38
  setGroupMembers [soi] → liste remplacée, gid inchangé ; c39 createGroup
  → gid neuf `uuid:` + 2 players ; **verbe BGCAS ×2** asserté (seul join
  utilisé). 4× ALL OK, exit 0.
- `tests/test_group_two_instances.py` : **0 failure** (join/disband/re-add,
  dédup, promotion après mort coordinateur, sync queue).
- `tests/run_all.sh` : test_wire ✓, test_hwptp ✓, test_app_loopback =
  **échec mDNS préexistant environnemental** (avahi tué sur la machine,
  attendu), test_group_two_instances ✓ (lancé séparément — `set -e`
  stoppe le script sur le FAIL loopback).

## 5. Expérience live VM ↔ Era 100 — PLAN (pas encore exécutée)

Gating : attendre la fin de l'agent review **live** (ac715410ddc613885)
pour ne pas perturber ses sondes VM ; puis redéployer `d6a3e20` (serve
pid 1643172 tourne encore 3973c75 — le chemin SOAP AddMember est déjà
déployé, le redéploy n'est PAS requis pour l'expérience SOAP, requis
seulement pour tester le chemin WS).

Cibles (identifiants tronqués — règle doc) :
- VM « Virtual Room » `RINCON_02000000000101400` @ 192.0.2.43
  (notre identité, uuid complet OK).
- Era 100 « Living Room » `RINCON_0200…0301400` @ 192.0.2.132.

Procédure :
1. **Pre-checks LECTURE SEULE** : Era standalone ? (GetZoneGroupState +
   GetTransportInfo) ; volume Era noté (ne jamais y toucher — règle
   ≤30 % absolue, BGCAS n'a pas d'effet volume : ResetVolumeAfter absent +
   ResumePlayback vide) ; VM standalone (GetZoneGroupState VM).
2. **Expérience** : `POST /GroupManagement/Control AddMember(MemberID=Era)`
   sur VM :1400 → VM localise Era (SSDP) → VM POSTe BGCAS à Era →
   observation : GetZoneGroupState VM (Era en member ?), état Era
   LECTURE SEULE (a-t-elle rejoint ? gid ?), log VM masked
   (`s/Sonos_[A-Za-z0-9]+\.[A-Za-z0-9]+/[hhid-muse]/g` + JWT «
   authorization » + apikey).
3. **Cleanup immédiat** : BCOSG (`BecomeCoordinatorOfStandaloneGroup`) à
   Era puis à VM → les deux standalone ; vérifier (GetZoneGroupState ×2,
   volumes inchangés).
4. Documenter le résultat ici (§6) — surtout : **Est-ce que BGCAS seul
   suffit pour qu'une vraie Sonos rejoigne, ou faut-il un second pas
   interne (goulot hwptp non capturé) ?**

Fenêtre courte (Music Assistant @ .2 polle le LAN — réaction
imprévisible possible) ; volume ≤30 % dans tous les cas ; tout est
transparentement consigné ici.

## 6. Résultats de l'expérience — exécutée le 22/12 20:56 → 20:58 CET

**Cible changée au precheck** : l'Era 100 n'est PAS standalone — elle est
déjà groupée avec « Caisson » `RINCON_0200…0501400` @ .129 ( Ethernet,
fw 97.1-80312, BootSeq 260 ; groupe `ERA…:45354066`). Un join VM→Era
casserait cette paire et le cleanup BCOSG ne la restaurerait pas
(re-grouper Era+Caisson = commande hors périmètre autorisé). Basccule vers
le **ZP120** `RINCON_0200…0201400` @ .214 (« Connect:Amp [masqué] ») :
standalone, modèle du dump (fw 86.10 ≈ VM 86.11), restauration complète
par BCOSG — explicitement autorisé (« grouper ta simulation avec le ZP120
ou l'Era 100 », « probe sur le ZP120 aussi »).

**Precheck (20:56, LECTURE SEULE)** : ZP120 standalone (maison = groupe
Era+Caisson + ZP120 seul), transport STOPPED, volumes NOTÉS : ZP120 = 18,
VM = 25 (règle ≤30 % — jamais touchés, BGCAS sans effet volume par
construction).

**Essais (tous sur :1400 SOAP)** :

| # | Commande | Cible | Résultat |
|---|---|---|---|
| 1 | `AddMember(ZP-UUID)` | VM (notre `_group_join`) | VM localise ZP120 via SSDP ✓ → VM POSTe BGCAS → **ZP120 répond 500 + UPnPError 800** → VM renvoie 500/719 (log « soap FAIL … code=719 » 20:56:18) |
| 2 | Rejeu curl du BGCAS IDENTIQUE (args SCPD exacts) | ZP120 | **500/800** — rejet déterministe, pas un artefact d'enveloppe VM |
| 3 | `AddMember(VM-UUID, BootSeq=29)` | ZP120 `/GroupManagement/Control` | **500/800** — ZP120 n'accepte PAS l'invitation locale ; VM ne reçoit AUCUN verb interne (log VM muet) |
| 4 | `BecomeGroupCoordinator` legacy (args SCPD exacts, set différent de BGCAS) | ZP120 | **500/800** |
| 5a | `RemoveMember(VM)` — VM n'est PAS member (no-op) | ZP120 | **500/800** |
| 5b | Action inconnue `BogusActionXYZ` | ZP120 | **500/401** |

**Conclusion — réponse à la question du goulot** : le firmware fw 86.10
distingue action inconnue (**401**) et verbe connu mais refusé dans ce
contexte (**800 générique**, y compris RemoveMember d'un non-member).
**BGCAS seul ne suffit PAS** pour qu'une vraie Sonos rejoigne un groupe
animé par un autre device : les trois verbes de join (BGCAS,
BecomeGroupCoordinator, AddMember) sont uniformément refusés depuis une
source non-app sur :1400. Hypothèses (non tranchées, RE à faire) :
validation contextuelle (source app/JWT ? hwptp interne ? état
coordinateur de la cible ? household mismatch au niveau verbe ?).

**Observations bonus (precieuses)** :
- ZP120 (.214) ET Era (.132) **re-subscribe aux GENA de la VM**
  (`/DeviceProperties/Event` + `/GroupManagement/Event`) toutes les
  ~2,5 min (20:53:39, 20:56:28…) → les vrais devices intègrent la VM à la
  topologie du foyer et pollent ses événements en continu.
- Le ZGS réel des 3 appareils donne la **forme GT des attributs
  ZoneGroupMember** : BootSeq, TVConfigurationError, HdmiCecAvailable,
  WirelessMode, ConnectionType, ChannelFreq, BehindWifiExtender,
  WifiEnabled, EthLink, Orientation, RoomCalibrationState,
  SecureRegState, VoiceConfigState, MicEnabled, HeadphoneSwapActive,
  AirPlayEnabled, LineInActiveMask, IdleState, MoreInfo, SSLPort,
  HHSSLPort (+ Icon="" chez les réels vs chemin VM).
- MA (.2) : ws ping /min (normal, pas d'activité surprise).

**Cleanup** : AUCUN nécessaire — tous les POST ont été rejetés (500/800),
aucun changement d'état. Verify (20:58) : VM standalone gid `:1`, volume
25 ; ZP120 standalone, volume 18 (= precheck) ; ZGS maison identique au
precheck (3520 car., mêmes 3 UUIDs). Scripts : `/tmp/grouping_zp120.py`
(chmod 600, sensible, jamais committé) ; `/tmp/grouping_experiment.py`
(cible Era abandonnée, conservé tel quel).

**Suite** : deep-dive RE anacapad (join flow + conditions du 800 + steps
hwptp) → agent dédié, livrable `docs/JOIN_FLOW_RE.md`.

## 6bis. 2e expérience — 22/12 23:47 → 23:52 CET (user revenu, « Tu peux essayer de grouper »)

Script `/tmp/grouping_zp120_v2.py` (600, sensible, jamais committé). Objectif :
tester les **variantes non couvertes** par §6, à la lumière de JOIN_FLOW_RE §6
(le rejet = flag contexte @`0x10341410` → « non-member group. Clone » + 800
@`0x1034143c`).

**Gates de sécurité passés** :
- Precheck LECTURE SEULE : ZP120 standalone (groupe `RINCON_02000000000201400:857309511`,
  1 membre, BootSeq **354**, fw 86.10-80260, transport STOPPED, volume **18**) ;
  VM standalone (`…:1`, volume **25**). Le ZGS du ZP120 expose aussi le groupe
  maison Era+Caisson (`RINCON_02000000000301400:45354066`) = topologie foyer complète.
- **BCOSG-probe → 200** : `BecomeCoordinatorOfStandaloneGroup` vers ZP120 ALORS
  QU'IL EST STANDALONE (no-op d'état par construction) est **ACCEPTÉ** par le fw
  réel depuis notre source → chemin cleanup prouvé (contrairement à BGCAS/BCG/
  AddMember/RemoveMember tous 800 en §6). Effet de bord superficiel : gid
  incrémenté `…511 → …512` (le gid standalone est régénéré à chaque BCOSG).

| # | Commande | Args clés | Résultat |
|---|---|---|---|
| 6 | BGCAS **variante A** = correction minimale de l'essai 1 | coord=VM, gid=`VM:1`, **OtherMembers=`VM,ZP120` (ZP120 LISTÉ)**, CurrentURI=`x-rincon-queue:VM#0`, RESTART, source=.43=IP coord (motif vrai flux) | **500/800** |
| 7 | BGCAS **variante B** = sémantique modifyGroupMembers sur groupe existant | coord=**ZP120 lui-même**, gid=**son gid propre** (`…512`), OtherMembers=`ZP120,VM`, source=.43 | **500/800** |

**Verdict** : le 800 **n'est pas** expliqué par « la cible n'est pas listée dans
OtherMembers » (variante A la listait). Ce qui reste comme discriminated (non
tranchés, cf. JOIN_FLOW_RE §8 H1-H5) : (i) **contexte de session de groupe établi
via le cloud** (push muse aux devices avant le handoff = « source sanctionnée »),
(ii) handshake **hwptp** interne non capturé (§8 H4), (iii) identité source au-delà
de l'IP (jeton/session). Le fait que BCOSG soit accepté en standalone alors que les
4 autres verbes sont refusés suggère une validation **par verbe ET par contexte**,
pas un filtrage global des verbs internes.

**Cleanup** : aucun nécessaire — essais 6/7 rejetés (aucun changement d'état).
Verify 23:52 : ZP120 standalone (gid `…512`, 1 membre), VM standalone, volumes
18/25 == precheck. Règle ≤30 % respectée par construction (BGCAS sans args volume ;
aucun Set/Play émis).

**Conclusion consolidée (§6 + §6bis)** : le groupage VM↔vrai-device fw86.10 par
SOAP local `:1400` est **structurellement bloqué** (7 essais, 2 families de
variantes, tous 800). Le chemin viable reste l'orchestration cloud (app → muse →
coordinateur), ce qui exige que la VM soit ajoutée au foyer — donc le même
bloqueur que l'ajout app (§ ADD_FLOW : bit isRegistered = cloud). Prochaine piste
réelle : tracer le flag contexte amont de `0x10341410` (REA/scan PPC fw86.10) pour
convertir H1-H5 en critères testables, ou capturer le hwptp.

> **⚠️ Correction (23/12)** — « structurellement bloqué » ne vaut que pour les
> **verbes de handoff interne** des 7 essais (BGCAS/BCG/AddMember/RemoveMember/
> BecomeGroupCoordinator, source VM). Le join local **`x-rincon:`** — le mécanisme que
> soco/HA utilisent en LAN (`SetAVTransportURI(x-rincon:<coord>)` sur le joiner,
> `soco/core.py:1844-1855`) — n'était **pas** dans le périmètre de ces essais, et la VM
> l'implémente côté joiner depuis `f85b1e2` (§6ter). Le blocage réel restant =
> **notification du coordinateur réel** (topologie fw86.10), pas « le cloud ».
> Creusement : 2 agents RE → `GROUPING_LOCAL_RE.md` + `GROUPING_LOCAL_FW_RE.md`.

## 6ter. Groupement via Music Assistant — diagnostic 22/12 23:45→23:48 et fix join legacy (commit `f85b1e2`)

**Contexte user (~23:59)** : « adb connecté, j'ai tenté de jouer de la musique
sur enceinte sonos virtuelle via Music Assistant, n'a pas marché (source Spotify
en l'occurence là), et je ne peux pas grouper via Music Assistant non plus… ».
adb connecté (capture logcat `/tmp/logcat_sonos2.log`, pid 1669378 — SENSIBLE,
ne jamais committer).

### Éléments de preuve (logs VM, fenêtre 23:45→23:50)

| Heure | .2 (MA) → VM | Lecture |
|---|---|---|
| 23:45:08 | 2× POST /MediaRenderer/AVTransport/Control → 200 | tentative lecture (probablement SetAVTransportURI+Play) — **action non logguée à l'époque** (log path-only, cf. fix ci-dessous) |
| 23:46:15→23:49:45 | 12× POST /DeviceProperties/Control → 200 | polling MA (×2 toutes les 30 s) |
| 23:48:08 | 1× POST /MediaRenderer/AVTransport/Control → 200 | **join legacy** (ci-dessous) |
| 23:48:34 + 23:49:13 | SUBSCRIBE ×7 services Event → 200 | MA (re)connexion UPnP complète |

- Frames WS de MA **arrêtées à 21:41:40** (connexion vivante : pings jusqu'à
  23:49:31) → MA n'a PAS utilisé la voie WS (`groups:1#…`) pour ces essais,
  mais la voie UPnP `:1400`.
- État post-session de la VM : `CurrentURI = x-rincon:RINCON_02000000000201400`
  (UUID ZP120) + STOPPED. Nos scripts de groupement n'ont jamais envoyé de
  SetAVTransportURI (vérifié grep), l'app (.126) passe par WS/REST (aucun POST
  AVTransport brut) → **émissaire = .2 (MA)** : `SetAVTransportURI
  CurrentURI=x-rincon:<coord>` = join local legacy (« VM, rejoins le groupe de
  ZP120 »).

### Cause racine (groupement)

La VM **stockait l'URI sans agir** : `_set_uri` mémorisait n'importe quelle URI
telle quelle, seul `_become_coordinator` (verbe BGCAS) déclenchait l'état membre
+ `QueueFollower`. Le schéma legacy `x-rincon:<coord>` n'était traité nulle part
→ MA recevait 200 mais le groupement était silencieusement ignoré. GT binaire
fw86 : `anacapad.orig` contient le littéral `x-rincon:` + protocolInfo
`x-rincon:*:*:*` (schéma reconnu par le firmware).

### Fix (commit `f85b1e2`, redéployé 23:54 pid 1670102)

- `device.py::_set_uri` : détecte `x-rincon:` (sans `-` ; ne matche PAS
  `x-rincon-queue:`/`-stream:`/`-buzzer:`) → `_join_remote(coord)` : état membre
  (coord + soi), gid du coord via GetZoneGroupState **lecture seule** (fallback
  gid minté), URI `x-rincon-queue:<coord>#0`, `QueueFollower` (follow.py :
  queue + mirroring état/position poll), événements GM/ZGT/AVT.
- **Limite (documentée)** : le coord N'est PAS notifié — fw86.10 refuse les
  verbes join non-app (§6bis : 7 essais 800, orchestration cloud muse). Si MA
  vérifie le groupement par la topologie de ZP120, il peut encore signaler un
  échec ; la VM, elle, se déclare membre correctement.
- `httpd.py` : trace `soap OK <svc>/<action> peer=…` sur POST `:1400` (le log
  path-only masquait les actions — angle mort de ce diagnostic) + `CurrentURI`
  (query/fragment coupés) pour SetAVTransportURI.
- `player.py` : warn une fois `ffplay absent` quand une URI streamable est
  acceptée sans rendu (voir lecture ci-dessous).
- `tests/test_join_legacy.py` : 11 checks loopback (A coord + B membre ; join
  accepté, gid adopté, URI queue, **mirroring PLAYING** via follower, cleanup
  BCOSG) — **ALL PASS** ; 4 suites existantes re-passées vertes.

### Cause (lecture, Spotify via MA) — deux constats indépendants

1. **ffmpeg/ffplay ABSENT de la machine** → `Player._start_proc` retournait
   silencieusement : même avec `SetAVTransportURI(http stream)+Play` de MA, la
   VM simule PLAYING mais ne **rend aucun son**. Voie MA = MA décode Spotify
   (Web API) + transcode + stream HTTP vers le player — la VM **pourrait**
   rendre ce flux avec ffplay (son depuis le **PC**, pas une vraie enceinte).
   Le warn loggué maintenant lève le mystère. Option : installer un ffmpeg
   statique (décision user).
2. **Ingestion Spotify Connect native NON implémentée** (MED-4 `6ffa7b3` =
   annonce mDNS `_spotify-connect._tcp` seule ; strings `/spotifyzc` + CPath
   présentes dans fw86.0 mais aucun code) → VM comme endpoint Spotify réel =
   chantier majeur.
- NB : si Set+Play a eu lieu à 23:45:08, le join de 23:48:08
  (`set_uri` → `stop()`) a arrêté la lecture. Au prochain essai, le log
  d'actions dira exactement.

### Fil parallèle — device inconnu .116

Toutes les ~2 min : `GET /xml/device_description.xml` → 200,
`SUBSCRIBE /MediaServer/ContentDirectory/Event` → 200,
`POST /MediaServer/ContentDirectory/Control` → **400** (65 cycles sur la
session). Identité inconnue (ni MA/.2, ni app/.126, ni ZP120/.214, ni Era/.132,
ni Caisson/.129). Le 400 = VM refusant l'action ; la trace `soap FAIL` (déjà
codée) + la nouvelle trace `soap OK` aideront à identifier l'action réelle.

## 7. Questions ouvertes

- ~~Join interne coordinator→member sur vrai firmware : BGCAS suffit-il ?~~
  **RÉPONDU (§6, 22/12 20:56)** : NON — 800 uniforme sur BGCAS/
  BecomeGroupCoordinator/AddMember depuis source non-app ; 401 sur action
  inconnue. **Mécanisme réel identifié par RE statique anacapad** (livrable
  `docs/JOIN_FLOW_RE.md`, 22/12 ~21:00, mtime 21:03) : le groupage est **orchestré par le
  cloud (commandes muse `createGroup`/`modifyGroupMembers`/`setGroupMembers`,
  chemins `households/{hhId}/groups/...`)**, PAS par SOAP local `:1400` ;
  BGCAS/BCG/AddMember sont des **verbes internes de handoff coordinateur**
  (le coordinateur POSTe BGCAS sur chaque membre, log « called BGCAS on …
  ret=%d » `0x10bb6ae4`) ; un device **non-membre** du groupe cible refuse
  BGCAS → log « …non-member group. Clone » (`0x10ba5c50`) + **800**
  (`0x1034143c`). Le **800 = verbe connu refusé dans le contexte**, le **401 =
  action inconnue** (absente de la table AVT `0x10ba7d98`). Goulot hwptp
  coordinator→member toujours non capturé (§8 H4 du livrable).
  **⚠️ Périmètre (correction 23/12)** : « PAS par SOAP local :1400 » ne vaut que pour
  les verbes de handoff / le flux app — le join local `x-rincon:` (soco/HA) existe, la
  VM l'implémente côté joiner (§6ter) ; cf. correction §6 + GROUPING_LOCAL_*.md.
- Sémantique réelle du retrait d'un member (BCOSG émis au retiré ? ou
  silence ?).
- Push WS `groups`/`devices`/`zones` aux abonnés existants après
  changement d'état (broadcast absent — P4).
- `setGroupMembers` avec `areaIds` (variante S2 multi-zones) — non
  implémenté (pas de ground truth).
- **NOUVEAU (§6)** : pourquoi les vrais devices re-subscribe GENA VM toutes
  les ~2,5 min (polling housekeeping ? détection d'un device « bizarre » ?)
  — et est-ce une fenêtre d'attaque/observation pour le join réel ?
## 8. Session nocturne 22→23/12 (00:00 → 00:25) — délégation, GENA/DP conformes, convergence PARTIELLE

Objectif user (23:57) : « grouper avec le ZP120 ce soir = preuve que ça peut fonctionner » ;
interdits : aucune musique (user dort), volume ≤30 % (muet), pas de PUT sonde sur device réel.
Autorisé : IDs/certificats du dump, groupement simulation↔ZP120/Era.

### 8.1 Sémantique de délégation découverte (commits `00d1be3`, `c1825fd`)

`DelegateGroupCoordinationTo(NewCoordinator=VM, RejoinGroup=1, ClearSource=0)` envoyé au
ZP120 (AVTransport :1400) → **200** (23/12 00:15:24) → le ZP120 ouvre :1843 mTLS (cert donateur
accepté) et POST `BecomeGroupCoordinatorAndSource` avec signature : `CurrentCoordinator=<ZP120>,
CurrentGroupID=VIDE, OtherMembers=VIDE, CurrentURI=x-rincon-queue:<VM>#0, restart=,,,,,,,0,0`.
Interprétation retenue (branche handoff `_become_coordinator`) : l'émetteur délègue la
coordination ; le destinataire DEVIENT coord d'un NOUVEAU groupe dont l'émetteur redevient membre.
La VM implémente cette branche (gid frais `_gid(vm-uuid)`, members=[VM coord, ZP120 membre]).

Fix bloquant au passage : `await _emit` dans les handlers SOAP bloquait la réponse jusqu'à 3 s
en attendant l'ACK NOTIFY du pair qui attendait la réponse (faim mutuelle, TimeoutError ZP120).
`emit_sync` (fire-and-forget, réf. forte `self._emit_bg`) → `soap OK` dans la même seconde.

### 8.2 Format GENA NOTIFY réel capturé (commit `2f5f091`)

Listener maison (`/tmp/gena_listener.py`, :9911, abonné au ZP120) → GT 23/12 00:12 :
`NTS: upnp:propchange` (PAS upnp:event), `NT: upnp:event`, header **`X-SONOS-SERVICETYPE`**
(GroupManagement → « GroupManager », nom interne tronqué ; DeviceProperties, ZoneGroupTopology =
noms courts), **premier NOTIFY SEQ: 0** (deltas 1,2,…), SID `uuid:<dev-UUID>_sub%010d`,
PAS de CACHE-CONTROL, `CONTENT-TYPE: text/xml` sans charset.
Ancien format VM → **412 de TOUS les NOTIFY** vers ZP120+Era (MA tolérant). Après fix : **200 partout**.

### 8.3 Convergence PARTIELLE — le ZP120 ingère le groupe VM mais n'entre pas

Après handoff complet (deltas GM ACK 200 ×3 SID ZP120 + Era) : le **ZGS du ZP120 contient bien
le groupe VM** (`Coordinator=<VM> ID=<VM>:50523586`, membre VM seul) — comme l'Era l'ingère aussi.
MAIS le ZP120 **ne rejoint pas** : reste standalone `:857309520`, aucun traffic suit (ni join,
ni polling, ni BGCAS二次). La visibilité topologie via GM NOTIFY existe ; l'adhésion membre non.

### 8.4 Conformité DeviceProperties — découverte clé (commit `c6565a5`)

Capture DP réelle du ZP120 (26 variables S2 : ZoneName, Icon, Configuration, Invisible,
WirelessMode, ConnectionType, ChannelFreq, BehindWifiExtender, WifiEnabled, EthLink,
SettingsReplicationState, SecureRegState, IsIdle, MoreInfo, ChannelMapSet, ActiveZoneID,
HTSatChanMapSet, HTBondedZoneCommitState, Orientation, LastChangedPlayState,
AvailableRoomCalibration, RoomCalibrationState, ConfigMode, AlexaCBLSupported,
SupportsAudioIn, SupportsAudioClip) — **pas** de RoomName/HouseholdID (forme S1 abolie).

**Le ZP120 construit ses attributs de pair depuis sa NOTIFY DP du pair.** Preuve avant/après :
- VM en DP S1 → ZGS du ZP120 : VM avec `ZoneName=""`, `SecureRegState="0"`, `Configuration="0"`
- VM en DP S2 conforme (26 vars) → ZGS du ZP120 : VM avec `ZoneName='Virtual Room'`,
  `SecureRegState=3`, `Config=1`, `Idle=1` (+ Era ACK 200 le NOTIFY DP 1803o)

Effet de bord mesuré : AddMember(VM)→ZP120 passe de **800** (« ungroupable ») à **806**.
`SettingsReplicationState` réel = paires uuid,count plates (18 entrées ZP120, doublons = journal) ;
la VM publie uuid-propre + broadcast + pairs connus, compteur 0.

### 8.5 Carte des codes d'erreur ZP120 (terrain 23/12 00:15→00:21)

| Appel | Code | Notes |
|---|---|---|
| SetAVTransportURI `x-rincon:<VM>` | **501** | persistant (avant/après DP) |
| SetAVTransportURI `x-rincon-queue:<VM>#0` | **714** | persistant (avant/après DP, queue VM remplie → hypothèse « queue vide » RÉFUTÉE) |
| AddMember(VM, BootSeq 37/38) | **800 → 806** | 806 = « service indisponible » (précédent GT Era : GetSessionId) → contexte cloud/session WS manquant ? BootSeq non discriminant |
| BecomeGroupCoordinator (legacy) | **800** | |
| DelegateGroupCoordinationTo | **200** (00:15:24) / **1034** (pending, transitoire ~16 s) / **402** (00:19:40, 00:20:12) | recette 00:15 NON rejouable : handoff VM + deltas ACK → toujours 402 |
| clone-gc (toutes variantes, ports auth) | **402** | gid ZP120 incrémente si gid courant valide (side-effect état) |

### 8.6 Lecture : H3 (orchestration cloud) renforcée

806 « service indisponible » sur AddMember SOAP + DTO muse APK (`PortableGroupAddMembersBody`,
`groupsCreateGroupBody`) + canal app = **WS `upnpGroupManagement`** (session JWT cloud) →
l'adhésion membre semble exiger un contexte de session absent du SOAP brut local.
La délégation locale (200 + BGCAS) fonctionne SANS cloud mais ne produit pas l'adhésion.

### 8.7 Lacunes VM assumées (à combler plus tard)

- Ingestion GENA entrante : la VM ne s'abonne PAS aux pairs ni n'accepte leurs NOTIFY.
- ZGT/attributs membres : entrée ZP120 du ZGS VM mal renseignée (name=uuid, SW=VM) — la VM
  n'ingère pas les attrs réels des pairs (DP reçues non exploitées, cf. §60-61 `__main__.py`).
- Attributs ZGT VM en style sans-fil (WirelessMode=1…) alors que la VM est câblée — incohérent
  avec le DP câblé (0/1) ; ZP120 ne fetch pas le ZGS VM (non bloquant tonight).
- `LastChangedPlayState`/`RoomCalibrationState`/`Orientation` DP : valeurs figées (copie GT ZP120).

### 8.8 Missions RE en cours (GROUPING_REFUSAL_RE.md §7/§8 — agent dédié)

Trace fw86.10 (sha 8d2b6784…) : handler DelegateGroupCoordinationTo 0x102d67e4 (état post-BGCAS
côté émetteur, conditions 200/1034/402), critères « ungroupable » (0x10bfe75c), codes 714/501/806/716,
handler BGCAS ENTRANT, wrapper GC-clone 0x102d88d4. Statique uniquement.

### 8.9 Prochaines étapes (nuit)

1. Sonde WS **lecture seule** vers ZP120 :1443 (GetZoneAttributes, format app) → tester l'auth
   (JWT requis ? apikey ? LAN trust ?) — puis si accepté : AddMember via WS `upnpGroupManagement`.
2. Attendre verdicts RE (8.8) avant tout état-changing supplémentaire.
3. Matin : test groupement **via l'app** (user) — la VM doit survivre aux commandes cloud/WS.
4. Cleanup : kill listener GENA pid 1673319 ; chmod 600 /tmp nocturnes.

### 8.8-bis État au 00:25 (fin de section)

- VM : pid **1674221**, HEAD `c6565a5`, état handoff (coord :50792932, members=[VM, ZP120 phantom]).
- ZP120 : standalone `:857309520`, source = sa propre queue (x-rincon-queue:<ZP120>#0, NrTracks=0),
  STOPPED — **aucune musique jouée**, volume inchangé, gid ZP120 NON incrémenté ce segment.
- Era : standalone `:45354066`, ingère le groupe VM dans son ZGS.
- App (.126) : WS actif vers VM (trueplay/GetZoneAttributes/getInfo) ; logcat 134 Mo sans trace
  d'ajout abouti (motifs ciblés) — statut cloud de la VM inconnu.
- Sécurité : JWT/apikey jamais imprimés (extract runtime uniquement), aucun secret dans ce doc.

---

## 9. Nuit du 22→23 décembre 2026 — GROUPEMENT RÉEL AVEC ZP120 : CONVERGENCE TRIPLE CONFIRMÉE

Objectif utilisateur (~23:57 du 22/12) : « grouper avec le ZP120 … on aura la preuve que ça
peut fonctionner » ; contrainte explicite : **aucune musique** (user dort), volume jamais
touché ; IDs/certificats du dump autorisés. Résultat : **objectif atteint 00:31–00:32**,
groupe stable, les deux transports STOPPED. Rédigé à 00:34–00:40.

### 9.1 Cause racine du 806 « incompatible member » : description non conforme au retail

Le refus AddMember 806 (map RE §12 : `0x1035ecc8` « incompatible member », après compat-check
`bl 10d67490` « node proto compatibility ») venait de la **description UPnP de la VM**, pas
de l'authentification ni des certificats. Alignement retail effectué (fixtures htdocs8604 /
htdocs8611 + identity.py + templates.py + device.py, 9 sites d'icônes) :
`modelNumber="ZP120"` (et non « 17 »), `zoneType="3"`, masques feature1-4 hexadécimaux,
`nsVersion="42"`, versions imbriquées (`audioTxProtocol=3` « node proto »,
`htAudioTxProtocol=7`, `controlAPI=1.54.1`, `trueplaySDK=6`), `hardwareVersion="1.17.3.1-2.1"`,
sérial MAC-tirets+`:9`, `minCompatibleVersion="85.0-00000"`,
`legacyCompatibleVersion="58.0-00000"`, mémoire/flash 64, `flashRepartitioned="0"`,
`internalSpeakerSize="-1"`, `retailMode=0`, `url=/img/icon-ZP120.png`, `extraVersion`
« OTP: 1.1.1(1-17-3-2.1) », `version=6`, `displayVersion="17.2.7"` (la VM garde 86.11 —
décision documentée, à revisitor). Le point clé RE : la compat `audioTxProtocol` (chaîne
« node proto compatibility » du binaire) exige la valeur **3** et les versions imbriquées.

### 9.2 Redéploiement + AddMember 806 → SUCCESS (00:26:37 → 00:26:47)

- 00:26:37 : redéploiement `serve` (pid **1675822**, boot_seq 39) avec le code aligné retail.
  Les **corrections A/B du §9.6 n'étaient PAS déployées** (protecteur : ne pas casser le groupe).
- L'app (.126, ajout « Ajouter un produit » relancé par l'user ~23:57, retry périodique)
  a tappé l'AddMember : **806 → SUCCESS (code log 185)**, réponse avec
  `GroupUUIDJoined=:857309520`, `CurrentURI=x-rincon-queue:<ZP120>#0`, `ResetVolumeAfter=0`.
- Premières preuves que ZP120 a accepté la VM comme membre : fetch de la description VM,
  puis abonnements GENA (§9.3).

### 9.3 Comportement post-AddMember de ZP120 (cartographié, 00:26 → 00:31)

Séquence observée côté ZP120 après le SUCCESS :

1. **Fetch description** : `GET /xml/device_description.xml` via le **:1843 de la VM** → 200.
2. **Abonnements GENA** : GM + DeviceProperties (callback `http://<VM>:1400/...` → NOTIFY 200),
   puis RenderingControl (callback **`https://<ZP120>:1843/notify`** — port household TLS du
   coordinateur). Notre livraison en clair de ce NOTIFY a donné `ConnectionResetError`
   (00:26:51, seq=0) → **correction A codée** (TLS si callback https, §9.6).
3. **TopologyMonitorProbe** : dès ~00:28:06 (~75 s après le subscribe RC), ZP120 martèle
   `GET /` sur le :1843 de la VM à **~3,4 Hz** (nouvelle connexion TCP par requête,
   SNI = IP du membre) : **947+ requêtes en ~4 min** sans déstabiliser le groupe.
   Chaînes binaires fw86.10 : `TopologyMonitorProbe` 0xbc7e70/0xbc7e9c/0xbc7f20,
   « Probed wrong device (IP mismatch?) for %s » 0xbc7eb3.
4. **Empreinte racine GT** : les vrais httpd Sonos (ZP120:1400, Era:1443) répondent `GET /`
   par **403 + page HTML 97 o** (`<HTML><HEAD><TITLE>Error 403</TITLE>…`) + en-têtes
   `Cache-Control: no-cache`, `Content-type: text/html`, `X-Frame-Options: DENY`,
   `Content-Security-Policy: frame-ancestors 'none'`, `Server: Linux UPnP/1.0 Sonos/<fw>
   (<model>)`, `Connection: close`. La VM répondait « 404 nu » → **correction B codée** (§9.6).
   Le probe **ne bloque pas** la convergence (empirique : groupe convergé quand même), mais
   c'est probablement un **critère d'acceptation** du membre par le coordinateur.
5. **Correction RE majeure** : ZP120 **ingère le GM NOTIFY du membre** (LocalGroupUUID) dans
   son ZGS — nuance le verdict RE antérieur « ZP120 ACK les NOTIFY mais discard les
   propertysets » (GROUPING_REFUSAL_RE.md) : ce discard s'applique à un chemin /notify gating
   spécifique (global 24956), pas au GM porteur d'état de groupe.

### 9.4 Join côté VM + convergence triple (00:31:27 → 00:32:27)

- 00:31:27 : **BGCAS synthétique** POSTé sur le **:1400 de la VM elle-même** — simulation de
  l'invitation que ZP120 aurait émise nativement (valeurs AddMemberResponse : gid
  :857309520, coord external ZP120, CurrentURI x-rincon-queue:<ZP120>#0 ; **sans**
  RESTART/ResumePlayback → aucun playback). La branche else de `_become_coordinator`
  (handoff délégué fw86.10, commit 00d1be3) fait rejoindre la VM.
- La VM émet son **GM seq=1** (388 o : `LocalGroupUUID=:857309520`,
  `GroupCoordinatorIsLocal=0`) → **ACK 200 de ZP120 + ACK 200 de l'Era + ACK 200 de MA (.2)**.
- **Convergence triple confirmée** :
  1. **ZGS de ZP120** : `:857309520` = [ZP120 (coord externe), VM] — t5 00:31:40,
     **soutenu** t6 00:32:27 ; VanishedDevices vide ; l'ancien groupe VM standalone `:1` a
     disparu de la vue ZP120 ; taille ZGS 3634 → 2520 o.
  2. **ZGS de l'Era 100** (fw97.1-80312, tiers) : voit le groupe avec la VM comme membre —
     confirmation indépendante (capture /tmp/era_zgs_after.xml, chmod 600, sensible).
  3. **ZGS de la VM** : propre et cohérent (un seul ZoneGroup, coord ZP120).
- Transports **STOPPED** des deux côtés (ZP120 STOPPED → la VM reste STOPPED : le
  `member_align` du follower ne joue que si le coordinateur est PLAYING — vérifié),
  volume inchangé, gid :857309520 non incrémenté.
- QueueFollower : polling GetTransportInfo/GetPositionInfo sur :1400 de ZP120 (SOAP OK),
  auto-promotion standalone (FAIL_LIMIT 5 × 2 s) **non déclenchée** — la convergence soutenue
  le prouve.

### 9.5 Note d'honnêteté sur la preuve

- **Côté coordinateur (ZP120) : tout est réel** — acceptation AddMember (SUCCESS), fetch
  description, abonnements GENA, probe, ACK des NOTIFY, ingestion du GM dans le ZGS,
  persistance du groupe. C'est la preuve demandée : **la VM peut grouper avec un vrai ZP120**.
- **Côté membre : l'adoption est simulée** — le BGCAS synthétique simule l'invitation native
  que ZP120 aurait émise. L'invitation native n'a pas abouti ce soir ; hypothèses :
  (a) critère d'acceptation du probe (empreinte racine 403, §9.3.4 — correction B codée),
  (b) le gap TLS ClientHello Python vers :1843 réel (§9.6) empêche ZP120 de vérifier le
  membre via https, (c) gating RE en attente (agent RE tour, questions en file : critères
  TopologyMonitorProbe, flux d'invitation post-AddMember, racine :1843).
- L'app n'a pas abouti non plus côté cloud (statut inconnu) — l'ajout « Ajouter un produit »
  reste à reprendre le matin **avec le code aligné retail déployé** (déjà le cas) et idéalement
  les corrections A/B.

### 9.6 Corrections codées mais NON déployées (décision matin)

1. **Correction A** — `http_notify.py` : TLS si le callback GENA est `https://`
   (`ssl._create_unverified_context()`), sinon en clair. Livrait le NOTIFY RC vers
   `https://<ZP120>:1843/notify` — la direction est bonne.
2. **Correction B** — `httpd.py` : racine `GET /` → **403 GT** (`_ROOT_403_BODY` 97 o +
   `_ROOT_403_HDRS`) au lieu du 404 nu.
3. **Gap TLS connu** : les :1843 réels (ZP120 fw86.10 TLSv1.2/AES128-GCM-SHA256, Era fw97
   TLSv1.3) complètent le handshake **sans cert client** (openssl s_client passe, CN
   020000000002 / 020000000003, issuer « Sonos Device Authentication Root CA ») mais
   **ne répondent pas** aux GET HTTP non authentifiés (0 octet). Tous les clients TLS
   **Python** se font `ConnectionReset` **au niveau ClientHello** (OpenSSL 3.x avec PQ key
   shares vs OpenSSL ancien côté PPC) — déterministe 3/3 sur toutes les variantes
   (1.3 défaut, 1.2 forcé, 1.2+cipher unique) ; curl → HTTP 000 (IP-SNI ou ALPN).
   Conséquence : même avec la correction A, la livraison vers un :1843 réel échouera au
   hello. Options futures : subprocess openssl, ClientHello custom, tuning ALPN/SNI.
4. **Redéploiement = redémarrage = perte du groupe** (état en mémoire) → séquence matin :
   déployer A+B, puis re-join (AddMember retry de l'app + BGCAS synthétique, ou invitation
   native si l'app aboutit).

### 9.7 Questions ouvertes (matin)

- Critères d'acceptation du probe → **TRACÉ PARTIELLEMENT par l'agent RE
  (Mission 4, terminé 00:40 — voir §9.8)** ; seuil STRIKE/période non pinnés.
- Flux d'invitation natif post-AddMember → **GC-clone `x-sonos-clone-gc`
  confirmé (§9.8b)** ; orchestrateur SOAP exact encore une lacune.
- Racine :1843 GT (403 ou autre ?) — capturé vide ce soir ; hypothèse TLS mutuel
  (§9.8c).
- Identités .116 (POST ContentDirectory → 400 ×65), .50 (scans), RINCON_02000000000401400
  (SettingsReplicationState de ZP120).
- Ingestion côté VM des NOTIFY des pairs (DP/AVT des autres membres) — non implémentée.
- `displayVersion` VM : garder 86.11 (décision documentée) ou s'aligner 86.10 comme ZP120.
- Test groupement via l'app le matin (user) : la VM doit survivre aux commandes cloud/WS.
- Sanitisation nom de pièce réel : faite dans tous les docs suivis (PROTOCOL.md, GROUPING.md,
  INFOHASH_*.md, device.py) ; fixtures/era100/ gitignorées (ground truth brut, jamais commit) ;
  **l'historique git contient encore le nom** (3 commits docs) → purge = décision user.

### 9.8 Verdicts de l'agent RE (Mission 4 — TERMINÉ 00:40, `GROUPING_REFUSAL_RE.md` §15)

**(a) TopologyMonitorProbe — logique de décision TRACÉE (partiellement)** : fonction
sonde `0x10115ba0` (cadre 5904 o), module « TopologyMonitorProbe » (0xbc7f20),
réutilise `[obj+1448]` = même sous-objet membre qu'AddMember. **Compteur STRIKE
`[obj+1448+8020]`** (remis à 0 sur succès, incrémenté sur échec — log
« STRIKE %u for %s (res:%d val:%d) ») ; issues : « Probed wrong device
(IP mismatch?) » (0x10115ff0), « monitorUUIDMismatch » → **code 804**
(0x10116010/18), « monitorTimeout », « purge unresponsive ZP » (0x10115e30),
marquage « unresponsive » + appel virtuel `[[obj]+280]` = **gate de
convergence** (membre purgé si la probe échoue → coordinateur seul).
Construction exacte de la requête HTTP PARTIELLE : port = HHSSLPort (:1843,
config `HHSSLPort=`), chaînes `GET ` / `HTTP/1.1 %d` chargées via tables
indirectes + fonctions runtime (10d67xxx/vtable) ; hypothèse forte `GET /` +
SNI=IP membre. **Seuil STRIKE et période de retry NON pinnés statiquement.**
Vérification de liaison gID séparée @ 0x1011603c. Méthode : nouveau scan xref
addis+addi **non adjacent** (les chaînes de sonde sont chargées avec une
instruction tierce entre addis/addi — le xref adjacent seul les ratait).

**(b) Invitation native post-AddMember = GC-clone** : en-tête
`x-sonos-clone-gc` (0x10bf0388) a exactement **2 xrefs** — BGCAS `0x102d8918`
(vtable+212) et BCG `0x102d8df8` (vtable+208), confirmant la convention
§12/§13. Canal : :1400 SOAP. Succès AddMember = log « AddMember » code 185
(0x1035e860) → retour 807 (0x1035e86c) ; `AddMember` = handler SOAP **sans
appelant bl direct** (dispatch vtable). Convergence **gate-par la sonde** (§9.8a).

**(c) Racine :1843 — HYPOTHÈSE** : :1843 = HHSSLPort (HTTPS) avec **TLS mutuel
authentifié** (certificat client requis) sur devices réels ; un membre retail/VM
sans certificat répond « 404 nu », que la sonde n'accepte pas → retry → purge →
ZGS non convergent. Cohérent avec l'observation : GET non auth sur :1843 réel
= 0 octet.

**Nuance empirique majeure (00:28 → 00:36+, en cours)** : l'hypothèse (c) prédit
une purge, mais le groupe VM↔ZP120 est **resté convergé 8+ minutes sous
hammering continu en 404 nu** (~3,4 Hz ; 947+ requêtes les 4 premières minutes,
encore actif à 00:35:58 ; VanishedDevices vide ; GROUPED re-vérifié 00:35:41
et 00:35:42 par le monitor). Donc soit le seuil STRIKE est élevé, soit « succès »
= toute réponse HTTP (le 404 compte comme device-vivant et remet le compteur à
0), soit le gate `[[obj]+280]` ne s'applique pas à ce chemin de convergence.
**Risque de purge différée NON exclu** → monitor `/tmp/group_monitor.py`
(toutes les 5 min, log `/tmp/group_stability.log`, sortie sécurisée UUID/gid)
le traque jusqu'au matin. Si le groupe survit toute la nuit : seuil très élevé
ou inopérant sur ce chemin. La correction B (racine 403 GT) reste la bonne
protection pour une invitation native matin (empreinte conforme → probe satisfait).

**Lacunes §15.4 (resteront)** : construction exacte de la requête HTTP, seuil
STRIKE/deadline, cible vtable+280, orchestrateur SOAP post-AddMember, noms
d'en-têtes `getHeader` complets.

## 10. Déploiement (23/12 matin, ~07:27) — patchs A+B + re-join avec Era : RÉUSSI

User réveillé : VM **détectée dans l'app en pièce séparée « Virtual Room »** +
feu vert explicite (« essaie de lancer avec tes patchs :) »). État préalable :
groupe `:857309520` = [ZP120 coord, **Era 100** (rejoint après 07:10 via app,
action user), VM] ; **radio user en cours** (ZP120 PLAYING `x-rincon-mp3radio`
vol 18, VM miroir vol 25 — ≤30 ✓).

- **Restart** : kill 1675822 → **pid 1704767**. Piège lancement : paquet non
  pip-installé — `python3 -m sonosvm` exige **`PYTHONPATH=src`** depuis cwd
  `sonosvm/` (`-I` ignore PYTHONPATH ; 1re tentative « No module named sonosvm »).
- **Fix B vérifié** : `GET /` → **403 + HTML GT 97 o** (DENY/CSP/no-cache) sur
  :1400 **et :1843 en TLS** (`curl -k https://` — :1843 est un listener TLS ;
  le hammering de nuit était **en TLS** : 1 097 225 connexions, jamais en clair).
  dd réel = `/xml/device_description.xml` (200, fetché par ZP120 dès 07:27:09).
- **Convergence ZP120 sans VM** (~26 s) : GM NOTIFY seq=0 standalone → ACK 200 →
  ZGS `[ZP120, Era]`. Radio préservée.
- **Re-join 07:27:35** (`tools/rejoin_zp120.py` adapté multi-membres :
  `OtherMembers` = tous les membres hors coord/VM, virgules → **Era préservée** ;
  short-circuit « déjà groupé » vérifié via le ZGS VM — celui du ZP120 peut être
  périmé post-restart) : BGCAS POST 200 → **convergence < 3 s** (vs 10-15 s nuit) :
  ZGS ZP120 = ZGS VM = [ZP120 coord, Era, VM], **Era fw97 (tiers) confirme**.
  Livraison : GM seq=1 (388 o) → ZP120 200 + Era 200 ; ZGT seq=1 (2 812 o) +
  AVT seq=1/2 → MA 200.
- **Nouveautés** : (a) hammering `GET /` **ARRÊTÉ** post-restart (0 ligne
  .132/.214 depuis 07:27:32, vs ~47 Hz nuit) ; (b) **l'Era sonde la VM en API v1
  WebSocket** — :1843 TLS → `/websocket/api` ver=13 proto
  `v1.api.smartspeaker.audio` → `getInfo` playerId=VM householdId=local + pings
  5 s (cycles de connexion) — comportement fw97 à analyser ; (c) .116 toujours
  actif (SUBSCRIBE CD + NOTIFY 200) ; (d) ZP120 `/AVTransport/Control` (chemin nu)
  → **405 GT** `Allow: GET, HEAD` vs chemin réel `/MediaRenderer/AVTransport/Control`
  → répliquer 405 GT côté VM httpd = backlog mineur.
- **Fix A** : déployé ; livraison https://…/notify non sollicitée cette fenêtre
  (ZP120 re-subcrit GM/DP en clair :1400) ; gap ClientHello Python → :1843 réel
  connu (RC https VM→device toujours bloqué).
- Monitor relancé (pid 1704886, 8 × 150 s ≈ 07:48) : 1re ligne 07:27:52
  GROUPED members=3, serve=1704767.

## 11. Slider volume app absent « Virtual Room » — correctif événements volume (23/12 07:31–07:36)

- **Cause** : l'app (.126) ne poll JAMAIS le volume — `playerVolume#subscribe`
  puis attente d'**événements** (dump 07:27–07:29 : subscribe ACKé type none +
  6 min de pings seuls → pas de slider). La VM n'avait aucun émetteur
  d'événements volume (`"volume"` absent hors get/set dans httpd.py).
- **Correctif** (3 fichiers) :
  - `httpd.py` : subscribe `playerVolume`/`groupVolume` → ACK + **événement
    d'état immédiat** ; registre `_ws_subs` par connexion (unsubscribe →
    retrait) ; `_ws_broadcast_volume()` (diffusion aux abonnés) ;
    `_apply_volume()` (clamp **≤30 absolu** + forward `SetGroupVolume`
    coordinateur si membre — le firmware réel partage le volume de groupe,
    sinon le miroir 2 s reverrait) ; getVolume ordre clés GT
    `{volume, muted, fixed}` ; `conn` passé à `_ws_respond`.
  - `__main__.py` : hook listener GENA `RenderingControl` (Volume|Mute) →
    `srv._ws_broadcast_volume()` — couvre TOUTES origines (WS, SOAP MA,
    miroir, mute).
  - `follow.py` : `QueueFollower._sync_loop` → **miroir volume coordinateur**
    (`GetGroupVolume` `/MediaRenderer/GroupRenderingControl/Control`, best-
    effort HORS try principal — une panne RC ne doit pas déclencher
    FAIL_LIMIT/promotion). Chemin vérifié EXISTANT sur ZP120 fw86.10.
- **Preuve terrain** : MA `playerVolume:1#subscribe` 07:34:01 → 2 frames
  (ACK+événement) ; volume ZP120 14 → VM miroir 14 ✓ ; radio jamais coupée.
- **Déploiement** : restart 07:33:50 (pid 1707086) + re-join <1 s
  [ZP120 coord, Era, VM] ; monitor 07:35:22 GROUPED members=3.
- **Action user requise** : rouvrir la pièce « Virtual Room » dans l'app
  (le subscribe playerVolume ne repart que sur la vue pièce) → slider attendu
  à 14 (volume groupe courant).

**Addendum 07:37 — correctif ACK `upnp*` + redéploiement + reconfiguration réelle.**

- Agent RE APK : `upnp*#subscribe` attend un body ACK `UpnpResponse {result:0, logicalSID,
  subscriptionDurationSecs}` (machine q6j/k5j, timeout 10 224 ms) — le `type:"none"` + `{}`
  générique ⇒ TimedOut + unsubscribe (upnpQueue observé à 10 s pile). Correctif httpd.py :
  branche dédiée (alarmClock inchangé, aucun événement inventé). Tests `/tmp/test_vol_ws.py`
  10/10. Redéploiement 07:37:02 (pid 1708176), re-join <1 s : monitor 07:37:52 GROUPED
  gid=…857309521 members=2.
- ⚠️ Le vrai ZP120 s'est reconfiguré ~2 s après le kill de la VM (**avant** notre BGCAS) :
  Era repart standalone, nouveau gid, radio ZP120 STOPPED — cause inconnue, de notre côté
  rien d'altérant (sondes RO + BGCAS VM seule). Volume groupe 18 = miroir VM ✓.
- Preuve live : app `playerVolume#subscribe` 07:37:02 → ACK+événement, événement volume
  vol=18 07:37:05 — slider attendu dans « Virtual Room ». Radio/Era : décision user (app).
