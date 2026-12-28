# GROUPING_LOCAL_FW_RE.md — Le groupement LOCAL sur fw86.10 : mécanisme `x-rincon:`, propagation coordinateur, relecture du 800, voies VM-coordinateur

**Date** : 2026-12-23 · **Méthode** : reverse-engineering **statique** (désassemblage PPC32 BE maison + `grep -a`), **aucune exécution** de binaire, **aucune sonde LAN**, **aucun appel cloud**.
**Cible** : `<repo>/upd_re/work_8610_m17/extracted/bin/anacapad` (fw86.10), sha256 `8d2b6784aa54654d41ad3af0c14b4b012616d44ffb120365fb9db8c01b4c4cce`, 13 979 472 octets. ELF 32-bit MSB PowerPC, stripped. **`vaddr = offset_fichier + 0x10000000`** (vérifié).
**Identité binaire** : ce sha256 **correspond exactement** au binaire tracé dans `GROUPING_REFUSAL_RE.md` §11.A → **les offsets §12–15 de ce doc sont valides pour ma cible**. À l'inverse, `JOIN_FLOW_RE.md` a tracé le **donor** `anacapad.orig` (13 716 120 o, sha `c146747d…`) → **ses offsets (0x10341410, 0x103e4080, 0x10ba5c50…) sont INVALIDES ici** ; je ne les cite jamais comme miens, je les marque « donor ».
**Légende** : **[OBS]** = preuve terrain (logs/pcap, docs GROUPING.md) · **[DÉR]** = dérivé du désassemblage (offsets vérifiés sur MON binaire) · **[INF]** = inférence honnête · **[GAP]** = lacune assumée.

---

## 0. Résumé exécutif (les 4 questions tranchées)

1. **`x-rincon:` join handler** — **[DÉR+OBS]** Le schéma `x-rincon:` est un **mécanisme de premier plan** de fw86.10, pas un vestige : il est **advertissé** dans les listes Source/SinkProtocolInfo (`x-rincon:*:*:*`), **constructible** à 4 sites, **comparé** à 6 sites, et surtout **validé à la réception** par une chaîne `avt_impl` qui extrait l'UUID coordinateur (URI+9), vérifie l'appartenance au groupe via un registre GC `[obj+988]`, puis **dispatche l'action de join asynchrone** (`106a2434`). Le joiner **accepte le join localement**. Le verdict « cloud-only » des docs était une **sur-généralisation** : le join `x-rincon:` de soco/HA (`SetAVTransportURI(x-rincon:<coord>)` sur le joiner, `core.py:1844-1855`) a son équivalent firmware local. **Correction déjà posée par le parent** dans `JOIN_FLOW_RE.md` (note « ⚠️ Correction (23/12) » après §0) et `GROUPING.md` (note après §6 + périmètre §7) — **je ne modifie pas ces deux fichiers**, je m'y référence.

2. **Propagation coordinateur** — **[DÉR+OBS]** Le coordinateur apprend le join **par le maillage GENA**, pas par un push SOAP dédié : quand l'état de groupe d'un device change, le **builder d'état GM** (~`0x10359060`) sérialise `{GroupCoordinatorIsLocal, LocalGroupUUID, VirtualLineInGroupID, SourceAreaIds, …}` en XML ZoneGroupTopology, publié en **GENA NOTIFY** vers tous les abonnés. Le coordinateur **maintient un abonnement GENA vers ses membres** **[OBS : ZP120 s'abonne au GENA de la VM `http://VM:1400/notify` (GM+DP) après groupement]** et **ingère le GM NOTIFY du membre** (LocalGroupUUID) dans son ZGS. Le handoff de **coordonnation** (BGCAS) ajoute une copie d'état GC (`x-sonos-clone-gc`, « failed to copy local GC state to remote GC », snapshot VLI / installClock). **VLI = Virtual Line In** (résolu : champ `VirtualLineInGroupID` @`0x10bfe544`).

3. **Logique 800 relue** — **[DÉR+OBS]** Le 800 **n'est pas** un « gate cloud-only ». Deux familles distinctes :
   - **BGCAS/BCG 800** = « *asked to become coordinator of **non-member group**. Clone (%d)* » — le **destinataire n'est pas membre** du groupe cible. Gate par un **flag de contexte** (`[r1+0x20000-23396]` BCG, `[r1+0x20000-24352]` BGCAS) ; code interne 718 ; la « clone path » écrit 800 dans un slot de contexte puis appelle `10291a90` → **402** en cas d'échec. **[OBS : clone-gc → 402 terrain]**
   - **AddMember 800/806/807** = **compatibilité membre** : 800 = échec node-proto/invisibilité (lookup `10d67490` sur GC `[obj+528]` + memberID `[obj+288]`), 806 = membre incompatible (`local10==0`), 807 = succès (log code 185). **[OBS : AddMember 806→SUCCESS après alignement description retail §9]**
   - **Verbes sanctionnés qui passent en LOCAL** : BCOSG (`0x102d5150`)→200, DelegateGroupCoordinationTo (`0x102d67e4`)→200 **[OBS §8.1]**, et le join `x-rincon:` joiner. **L'erreur de la VM (7×800)** = envoyer des **verbes de handoff interne** (BGCAS/BCG/AddMember/RemoveMember) **sans contexte de membre/sanction valide** — elle n'était pas membre du groupe cible et/ou sa description était non conforme.

4. **Voie VM-coordinateur local** — **[DÉR+OBS+INF, avec GAP]** La VM **peut** être un coordinateur local valide, **sans app/cloud**, **mais** seulement une fois son **contexte household établi** : description conforme (modelNumber/zoneType/audioTxProtocol — **prouvé** par le succès AddMember §9 après alignement), publication GM/ZGS GENA correcte, réponse au **TopologyMonitorProbe** sur :1843 (mTLS), contexte enrolment/PSK. Preuves : DelegateGC→200 + ZP120 POST BGCAS en mTLS vers la VM (§8.1) = le **handoff sanctionné marche en local** ; AddMember + convergence GM/ZGS (§9) = le **joiner VM marche en local** après conformité. **Pourquoi ça a échoué à 00:15** (501/714, ZP120 jamais rejoint §8.3) = **description VM non conforme à ce moment-là** + réponse :1843 incomplète (gap TLS ClientHello / 404-probe), **pas** parce que `x-rincon:` exigerait le cloud. **GAP** : je n'ai pas pu prouver qu'un vrai device accepterait `x-rincon:<VM>` quand la VM est pleinement enrolée (test terrain non rejouable dans les contraintes).

---

## 1. Périmètre et corrections préalable

- Le parent a **déjà** corrigé la sur-généralisation « cloud » dans `JOIN_FLOW_RE.md` (note après le tableau §0) et `GROUPING.md` (note après « Conclusion consolidée §6 » + périmètre dans la puce §7). **Consigne : NE PAS modifier ces deux fichiers** (risque de conflit/doublon). Je m'y **référence** uniquement.
- Doc compagnon attendu : `GROUPING_LOCAL_RE.md` (agent soco) — **n'existait pas** au moment de ma rédaction ; je le cite comme compagnon expected pour le mécanisme soco côté bibliothèque (`core.py:1844-1855` join, `:1867` BCOSG unjoin).
- Fond repris du parent : soco join local `x-rincon` marche sur vrai matériel ; VM côté **joiner** déjà implémentée (`f85b1e2`, `device.py::_set_uri` → `_join_remote`) ; les **7×800** = verbes de handoff interne uniquement (BGCAS/BCG/AddMember/RemoveMember) ; gap restant = comment fw86 notifie le coordinateur réel d'un join + quel contexte valide ces verbes. **Ces deux points sont tranchés ci-dessous (§2–§4).**

---

## 2. Q1 — Le handler `x-rincon:` sur fw86.10 (côté joiner)

### 2.1 Le schéma est advertiseé de façon native **[DÉR]**

Liste `SourceProtocolInfo` (string @`0x10bf565c`) contenant **`x-rincon:*:*:*`** dans la liste1 @**`0x10bf4e88`** :
```
file:*:audio/mpegurl:*, x-file-cifs:*:*:*, x-rincon:*:*:*, x-rincon-mp3radio:*:*:*,
x-rincon-playlist:*:*:*, x-rincon-queue:*:*:*, x-rincon-stream:*:*:*
```
(xref unique de cette liste @`0x10301f44`). Une liste2 (~`0x10bf5301`, len 858) ajoute les variantes sonosapi/hls/spotify/cpcontainer. `SinkProtocolInfo` @`0x10bf5670`.
→ **Dérivé** : fw86.10 traite `x-rincon:` comme un **schéma de première classe** dans sa négociation de protocole UPnP, au même titre que `x-rincon-queue:` (`0x10bcf83c`, len 15, helper `0x1012b728`) et `x-rincon-cpcontainer:` (`0x10bb41c0`, len 21, helper `0x1012bb44`). Ce n'est pas un chemin mort.

### 2.2 Le joiner construit `x-rincon:<coord>` à 4 sites **[DÉR]**

Format string **`x-rincon:%s`** @**`0x10bd5b98`**. Pattern commun aux 4 sites : `lwz r8,<off>(obj)` (UUID coord) ; r7=fmt ; r6=1025 (CurrentURI max) ; `4cc63182` (classe inconnue, voir §6) ; **`bl 10d67b40`** (formateur URI, runtime overlay) :

| Site | Source UUID | Contexte |
|---|---|---|
| `0x102ceb9c` | `[r31+988]` | région AVT ; proche string `0x10bfe634` « failed notifying %s of changed transport » (xref `0x1035a724`, région GM) |
| `0x103247b8` | `[r29+604]` | région GM/délégation ; près du site 1034 (`0x10324780 addi r9,r0,1034`) ; queue `b 103244ec` |
| `0x1035b310` | `[r30+528]` (= objet GC/node, cf. AddMember §12.4) | précédé de copies `10d671f0` (GC uuid 36 o, memberID 25 o → r3+288) ; suivi de **`bl 10643874`** (r5=uri_buf, r6=route `0x10bbd650`) + log `0x10bfe6c0` « SetAVTransportURI for %s (%s) failed %d » → **c'est un APPELANT SetAVTransportURI(x-rincon:<coord>)** |
| `0x1017f0cc` | r8=r1+7108 (buffer coord-uuid) | **dans F_group** (voir §2.3) |

→ **Dérivé** : le firmware lui-même **invoque** `SetAVTransportURI(x-rincon:<coord>)` comme mécanisme de join. Le site `0x1035b310` est la preuve la plus forte : un chemin firmware construit l'URI puis l'envoie via le helper requête `10643874`, avec un log d'échec explicite « SetAVTransportURI for %s (%s) failed %d ».

### 2.3 F_group : le join local par appui-bouton (« longpress ») **[DÉR]**

Fonction ~`0x1017ecxx`–`0x1017f4xx`, module log **`longpress`**, frame ~7200 (offsets r1+7108/r1+7133). Séquence :
1. attente (`bl 10655748`, 30000/2000) → checks de champs via `10d67490` ;
2. compare l'état transport à « STOPPED »/« PAUSED_PLAYBACK »/« PLAYING » (`[r1+7133]`) ;
3. log **`0x10bd5b78` « Attempting to group to [%s:%s] »** (r7=r1+7108 coord, r8=state) ;
4. construit `x-rincon:<coord>` @`0x1017f0cc` ;
5. `bl 106a2434` (**dispatcheur d'action asynchrone**, voir §3.1) ;
6. **pull d'état AVT du coordinateur** : `bl 10643874` (route `0x10bbd650`) + log `0x10bd5b1c` « Could not get AVT control URI for remote GC %s » ;
7. log `0x10bd5af0` « Attempting to steal AVT state from [%s:%s] » (xref `0x1017f228`) ;
8. `bl 1064419c` + log `0x10bd5b4c` « Failed to fetch AVT state from GC %s - %d » ;
9. chemins de repli : `0x10bd5a9c` « Unable to play or steal from [%s:%s]. Falling back to playing local », `0x10bd5bac` « Becoming standalone due to button press ».

→ **Dérivé** : le join **par bouton** (bond local) est un chemin firmware de premier plan. Il construit `x-rincon:<coord>`, le dispatche, puis **récupère (pull) l'état AVT du coordinateur** — donc le joiner devient **membre** et s'aligne sur le coordinateur. **[GAP]** : je n'ai pas retrouvé le **prologue** de F_group (pas de `stwu r1,-7200` dans les ~1400 instructions précédant `0x1017ec00`, frame probablement configurée autrement) ni ses **callers** — borne honnête du traçage.

### 2.4 La réception `x-rincon:` est validée puis dispatchée **[DÉR]**

Deux fonctions adjacentes en région `avt_impl` (module log `0x10beccc4`) :

**(a) Fonction @`0x102cb110` (frame 2752)** — traitement du URI courant :
- lit `[obj+988]` (objet GC/node) @`0x102cb148` ;
- **compare le préfixe** du buffer URI `[obj+1484]` (r28) au littéral **nu `x-rincon:`** (`0x10be8dfc`, **len 9**) via **`bl 10d67fe8`** (helper strncmp-like runtime) @`0x102cb1c0` ; `bc BO=4 → 0x102cb264` si préfixe absent ;
- **extrait l'UUID coord** à `obj+1493` (= URI+9, donc l'octet après « x-rincon: ») @`0x102cb1d0`, check d'état via `10d67490` @`0x102cb1d8` ;
- copie le URI (len 1025) vers r1+1036 via `10d671f0` @`0x102cb1f0` ;
- **dispatche** via **`bl 106a2434`** @`0x102cb214` avec struct contexte {ptr string, obj+1112, 1, flag} + `[*r31+1100]`, `[*r31+988]`.

**(b) Fonction @`0x102cba00` (frame 1728, module `avt_impl`)** — validation d'appartenance :
- récupère l'UUID de `[obj+1100]` dans buffer r1+1656 via `106a43e4` @`0x102cbb3c` ;
- check du buffer URI `[obj+1484]` via `102798d0` @`0x102cbb50` ;
- `bl 102bf3d4(obj,1,0,-1,-1)` @`0x102cbb70` (setter d'état/transport) ;
- **check d'appartenance** `bl 102cb93c(obj, uuid, 1, 0)` @`0x102cbb84`.

**`102cb93c`** (le check lui-même) : `lwz r4,988(r3)` (registre GC) ; `bl 10d67490(uuid, GC)` @`0x102cb96c` ; si **trouvé** (r3≠0) → **tail-call `102cb574`** (poursuite du join) ; si **absent** → log **`0x10beeee8` « cannot delegate to oneself »** (@`0x102cb994`) puis **retourne 402** (`addi r3,r0,402` @`0x102cb9b0`).

Et dans la fonction (b), le log **`0x10beef34` « UUID %s not part of group »** (xref `0x102cbaa0`) → **retourne 402** (`addi r30,r0,402` @`0x102cbac4`). Juste après la comparaison `x-rincon:` nu de (b) @`0x102cbb9c`, le log **`0x10beef7c` « unexpected URI %s »** (xref `0x102cbbd4`) marque l'échec de schéma. Et **`0x10beefb4` « failed to set %s on %s %d »** (xref `0x102cbe4c`) = quand un device **pose un URI sur un autre device** (orchestration côté coordinateur / forwarding).

→ **Dérivé** : la chaîne de validation du join entrant est **`avt_impl`** : préfixe `x-rincon:` (len 9) → extraction UUID coord (URI+9) → **appartenance au groupe via registre GC `[obj+988]`** → en cas d'échec **« UUID not part of group » / « cannot delegate to oneself » → 402** ; en cas de succès → **dispatch asynchrone** (`106a2434`). Le joiner **accepte le join localement** ; il n'y a **aucun gate cloud** dans cette chaîne.

### 2.5 Origine des codes 501 / 714 du terrain **[DÉR+INF]**

- **501** (`x-rincon:<VM>`→501 **[OBS §8.5]**, persistant) : **74 sites `addi rX,r0,501`** répartis dans tout `.text` (premiers : `0x100d1a44`, `0x100d1a74`, `0x100d2fd4`…) → **couche de mapping de fault SOAP/HTTP générique**, **pas** un check spécifique au join. La chaîne `avt_impl` (§2.4)返回 **402**, pas 501. **[INF]** Le 501 de la VM vient de ce que **ZP120 n'a pas pu valider la VM comme coord** (VM hors topologie household de ZP120 à 00:15, description non conforme) → lookup raté → fault générique 501. **[GAP]** : je n'ai pas isolé le site 501 exact déclenché par ce cas.
- **714** (`x-rincon-queue:<VM>#0`→714 **[OBS §8.5]**, persistant, hypothèse « queue vide » RÉFUTÉE) : sites 714 @`0x10298080` (fonction validation `0x1029800c`) + `0x102be3f8` (fonction parse `0x102bd6d8`, frame 31920) — cf. `GROUPING_REFUSAL_RE.md` §13.1 (valide, même binaire). `x-rincon-queue:` helper `0x1012b728`. **[INF]** 714 = validation de **queue** échouée (le queue `#0` de la VM n'est pas une queue owner valide depuis ZP120) — même racine contexte, pas « queue vide ».

---

## 3. Q2 — Comment le coordinateur apprend le join

### 3.1 Le dispatcheur d'action `106a2434` **[DÉR]**

Appelé à la fois par F_group (après construction `x-rincon:`, §2.3) et par le handler réception (§2.4a @`0x102cb214`). Structure : `lwz r30,8(r4)` ; boucle **atomique `lwarx`/`stwcx`** (incrément refcount @`0x1024c80`–`4bc`) ; puis `bl 10d67510(r29,0,652)` + `bl 104c4fb8(r29)` ; `stw r9,648(r29)`.
→ **Dérivé** : c'est un **dispatcheur/posteur d'action asynchrone** (refcount atomique + soumission à une file). Le joiner y **poste l'action de join** ; l'effet visible (mise à jour d'état de groupe → NOTIFY) découle de cette file. **[GAP]** : la file consumeuse exacte n'est pas tracée.

### 3.2 Le builder d'état GM : le XML que publish le device **[DÉR]**

Builder ~**`0x10359060`** (région GM/topology). Charge les champs via `addis`+`addi` et les ajoute au XML via helpers `105db754`/`105db78c`/`105dba3c`/`105dba78`/`105db83c` :

| Offset champ | String | Valeur source |
|---|---|---|
| `0x103590dc` | **`GroupCoordinatorIsLocal`** (`0x10bfe51c`, len 23) | dérivé d'un lookup `10d67490` sur GC `[obj+528]` + memberID `[obj+288]` (mêmes offsets que l'handler AddMember §12.4) |
| `0x10359104` | **`LocalGroupUUID`** (`0x10bfe534`, len 14) | buffer `[obj+313]` |
| `0x10359138` | **`VirtualLineInGroupID`** (`0x10bfe544`) | — |
| `0x1035916c` | **`SourceAreaIds`** (`0x10bfe55c`) | — |

Gaté par `lbz r9,356(r30)` (flag byte) + `lwz r3,544(r3)`/`bl 10298bd8` (guard). Log voisin **`0x10bfe634` « failed notifying %s of changed transport »** (xref `0x1035a724`, même région).

→ **Dérivé** : quand l'état de groupe d'un device change (join/leave/chgmt), ce builder **sérialise l'état GM** (`LocalGroupUUID` = l'UUID du groupe auquel le device appartient, `GroupCoordinatorIsLocal`, etc.) en XML ZoneGroupTopology. C'est le **payload de l'événement GENA**.

### 3.3 Le maillage GENA : qui notifie qui **[DÉR+OBS]**

Chaîne de responsabilité dérivée du binaire + corroborée terrain :
1. Le **joiner** reçoit `SetAVTransportURI(x-rincon:<coord>)`, valide (§2.4), **devient membre** (état local mis à jour), et **poste l'action** via `106a2434` (§3.1) ;
2. L'état de groupe change → le **builder GM** (§3.2) régénère le XML avec le **`LocalGroupUUID` du coordinateur** ;
3. Le device publie un **GENA NOTIFY** (`nts: upnp`/propchange, cf. `2f5f091`/`c1825fd` du historique VM) sur son canal `/ZoneGroupTopology/Event` vers **tous les abonnés** ;
4. Le **coordinateur** — qui a un abonnement GENA vers le joiner — **reçoit ce NOTIFY et ingère le `LocalGroupUUID`** dans son ZoneGroupState.

**[OBS §9]** Corroboration terrain directe : après le join, **ZP120 (coordinateur) fetch la description VM via :1843, s'abonne au GENA de la VM (`GM+DP cb http://VM:1400/notify`), martèle `TopologyMonitorProbe GET /` à ~3.4 Hz sur :1843 (TLS), et ingère le GM NOTIFY du membre (LocalGroupUUID) dans son ZGS**.
→ **Dérivé** : le coordinateur apprend le join **par ingestion GENA du NOTIFY GM du membre**, **pas** par un push SOAP dedicate du joiner. Le maillage GENA est construit par découverte SSDP household (chaque device s'abonne aux pairs) ; le coordinateur **souscrit aussi au GENA de chaque membre** après groupement **[OBS]**.
**[INF/GAP]** : l'ordre exact (abonnement pré-existant du maillage vs souscription post-join au membre) n'est pas prouvé par le binaire seul ; le terrain montre la souscription **après** le join. Le **délègue** `10291a90`/`102cb574` (poursuite) n'est pas tracé en profondeur.

### 3.4 VLI = Virtual Line In + handoff GC (BGCAS) **[DÉR+OBS]**

Le champ **`VirtualLineInGroupID`** (§3.2) résout le mystère « VLI » des strings BGCAS :
- `0x10bef06c` « BecomeGroupCoordinator() using **local VLI txs** », `0x10bef09c` « using **VLI State Snapshot** », `0x10bef0d0` « cannot use **VLISS** for VLI type [%u] », `0x10bef10c` « converted remote time origin, to local time », `0x10bef188` « installClock », `0x10bef1ac` « failed to set the vli source », `0x10bef1e4` « player does not support VLI », `0x10bef21c` « **BGC line-in**: could not resolve source UUID from txs or uri %s », `0x10bef25c` « source %s would not start xmission ».
→ **Dérivé** : **VLI = Virtual Line In** (partage audio line-in). Les strings VLI/VLISS concernent la **synchro d'état** (clock, time origin) pendant un BecomeGroupCoordinator, et le cas particulier line-in.

Le **handoff de coordonnation** (BGCAS) copie l'état GC du coordinateur sortant vers l'entrant :
- headers **`x-sonos-clone-gc`** (`0x10bf0388`) / **`x-sonos-gc-cleared-content`** (`0x10bf039c`) → vtable+212 (`0x102d896c`) / vtable+208 (`0x102d8e20`) ;
- log `0x10bef2f0` « BecomeGroupCoordinatorAndSource,**bCloningGCState**: %d, **bSourceGCClearedContent**: %d. » (borne les deux headers) ;
- `0x10beee50` « **failed to copy local GC state to remote GC**: %d », `0x10beee80` « delegation target %s not primary », `0x10beeea4` « will try to delegate to %s », `0x10beeec0` « DelegateGroupCoordinationTo failed %d », `0x10beeee8` « cannot delegate to oneself », `0x10beef34` « UUID %s not part of group », `0x10beee28/40` « unlink from gc (sec) » / « unlink from gc » ;
- succés : `0x10bef280` « Became Group Coordinator » (xref `0x102ccd14`), `0x10bef428` « Became Group Coordinator and Source » (xref `0x102cda0c`) ; échec `0x10bef4ac` « BecomeGroupCoordinatorAndSource failed (%d), now becoming standalone ».
→ **Dérivé** : BGCAS = «BecomeGroupCoordinator**AndSource**» prend en charge la **source** (GC state clone + VLI snapshot + clock). C'est le **handoff complet** coord→coord, distinct du simple join membre.

### 3.5 TopologyMonitorProbe : le filet de cohérence **[DÉR+OBS]**

Fonction `0x10115ba0` (cf. `GROUPING_REFUSAL_RE.md` §15, valide). STRIKE counter `[obj+1448+8020]`, purge gate `[[obj]+280]`. **[OBS §9]** ZP120 martèle `TopologyMonitorProbe GET /` à ~3.4 Hz sur :1843 (TLS) vers la VM après groupement.
→ **Dérivé** : au-delà du GENA push, le coordinateur **sonde périodiquement** ses membres (probe) pour maintenir la cohérence ZGS. C'est le mécanisme qui a révélé l'incomplétude du :1843 de la VM (gap TLS ClientHello / réponses 404/403).

---

## 4. Q3 — Le 800 relue : contexte valide vs refusé

### 4.1 BGCAS/BCG 800 = « non-member group. Clone » (refus de contexte, PAS de cloud) **[DÉR+OBS]**

Ré-dérivé sur MON binaire (le mécanisme donor §6, offsets donor invalides, recréés ici) :

**BCG — bloc refus @`0x102cc718`–`0x102cc764` :**
```
102cc718  addis r20,r1,2            ; r20 = r1+0x20000 (base frame)
102cc71c  lwz  r9,-23396(r20)       ; flag de contexte  [r1+0x20000-23396]
102cc720  cmpwi r9,0
102cc724  bc BO=12 → 102cc76c       ; flag==0 → clone path
102cc728  addi r25,r0,718           ; code interne 718
102cc72c  b 102cc69c                ; retour
102cc730  (log get, module, code 3)
102cc73c  addi r25,r0,800           ; ★ 800
102cc748  r6 = 0x10bef29c           ; "BecomeGroupCoordinator asked to become
                                   ;  coordinator of non-member group. Clone (%d)"
102cc760  bl 1082f30c               ; log emitter (Clone (0))
```
**Clone path @`0x102cc76c`+** : écrit des slots de contexte (`[r20-23412/-23416/-23408]`), puis **`addi r9,r0,800` stocké `[r20-23400]`** @`0x102cc79c`, `bl 10291a90(r3=r1+0x17d40, r4=r30-25132, r5=r30-23472)` @`0x102cc7a8` ; si échec → **402** @`0x102cc7b4`.

**BGCAS — bloc refus @`0x102cd3e0`+ :** flag `[r25-24352]` (r25=r1+0x20000) @`0x102cd458` ; 718 @`0x102cd464` ; **800 @`0x102cd478`** ; log `0x10bef4f4` « …AndSource asked to become coordinator of non-member group. Clone (%d) » @`0x102cd484`. Clone path @`0x102cd4a8`+ : 800 écrit `[r25-24356]`, `bl 10291a90` → 402 en échec.

Entrées : `0x102cc4c0` log « BecomeGroupCoordinator » (`0x10bef02c`), `0x102cc814` « group member becoming group coordinator » (`0x10bef044`), wrappers BGCAS `0x102d88d4` / BCG `0x102d8db8` (header clone-gc `0x10bf0388`).

→ **Dérivé** : le 800 BGCAS/BCG se déclenche quand le **destinataire n'est pas membre du groupe cible** (« non-member group »). Le **flag de contexte** gate la « clone path ». Le 800 écrit dans un **slot de contexte** (pas forcément le faultcode) sur la clone path ; le faultcode retourné peut être **402** (cf. `10291a90` échec). **[OBS §8.5 : clone-gc toutes variantes → 402]** cohérent.
**[GAP]** : les ** writers** du flag de contexte (`[r1+0x20000-23396]`/`-24352`) ne sont pas identifiés — même classe que le flag donor `[-24312(r26)]` non résolu. La polarité exacte du `bc BO=12` (cf. §13.5 : BO=12 = branch if false) donne flag==0→clone, flag≠0→718/retour, mais la sémantique métier du flag reste partiellement ouverte.

### 4.2 AddMember 800/806/807 = compatibilité membre **[DÉR+OBS]**

Handler AddMember @**`0x1035e7cc`** (codes en r31, exit `0x1035e874`) — cf. `GROUPING_REFUSAL_RE.md` §12.4/§14.1 (valide) :
- **402** @`0x1035ea68` ;
- **800** @`0x1035eb60`/`0x1035ec58`/`0x1035ecf4` — échec **node-proto/invisibilité** via `bl 10d67490` @`0x1035ebe0` sur `[obj+528]`=GC/node + `[obj+288]`=memberID ; string `0x10bfe75c` « Rejecting AddMember: GC or new member is an **ungroupable** player (gcUUID=%s memberID=%s) » ;
- **804** @`0x1035eb7c` (satellite) ;
- **806** @`0x1035ecc8` — membre **incompatible** (`local10==0`) ;
- **807** @`0x1035e86c` — **succès** (log code 185) ;
- **808** @`0x1035eabc`.
Log `0x10bfeb74` « AddMember failed, coord = %s, res = %u ».

→ **[OBS §8.4/§9]** AddMember **806→SUCCESS** après **alignement description retail** (modelNumber ZP120, zoneType 3, audioTxProtocol=3 nested…) à 00:26:37 (code log 185, `GroupUUIDJoined=:857309520`). **Dérivé** : le 800/806 AddMember est un **gate de compatibilité** (description/node-proto du membre), **pas** un gate cloud. Une description non conforme → 800/806 ; conforme → 807.

### 4.3 Les verbes sanctionnés qui passent en LOCAL **[OBS]**

- **BCOSG** (BecomeCoordinatorOfStandaloneGroup) @`0x102d5150` → **200** **[OBS §6bis]** ;
- **DelegateGroupCoordinationTo** @`0x102d67e4` → **200** (00:15:24) / 1034 (pending ~16 s) / 402 (00:19:40, recette non rejouable) **[OBS §8.5]** ;
- **join `x-rincon:` joiner** → marche sur vrai matériel (soco/HA) + chaîne firmware locale (§2.4).
- BogusAction → 401 **[OBS]**.

→ **Dérivé** : un **contexte valide** pour un verbe de groupement local = **(1)** le device est **membre compatible** du groupe cible (description/node-proto conforme — AddMember 807 prouve que c'est suffisant localement), **+ (2)** le verbe est un **verbe de handoff sanctionné** (BCOSG/DelegateGC) **ou** un join joiner `x-rincon:` adressé au bon rôle. BGCAS/BCG exigent en plus d'être **déjà membre** du groupe cible (sinon « non-member group. Clone » 800/402).

### 4.4 Pourquoi les 7×800 de la VM **[INF+OBS]**

Les 7 refus **[OBS §6bis]** = BGCAS×2 variantes, BCG, AddMember, RemoveMember. **[INF]** La VM envoyait ces **verbes de handoff interne** à des devices **sans être membre sanctionné** du groupe cible et avec une **description non conforme** :
- BGCAS/BCG → « non-member group. Clone » (la VM n'est pas membre du groupe qu'elle veut coordonner) ;
- AddMember → 800/806 (description/node-proto incompatible à ce stade) ;
- RemoveMember → idem contexte membre manquant.
**Ce ne sont pas des erreurs « cloud requis »** : ce sont des erreurs de **rôle/membre/conformité**. La preuve que le local suffit : BCOSG→200, DelegateGC→200, AddMember→807 après conformité (§9), join `x-rincon:` joiner marche (soco).

---

## 5. Q4 — La VM peut-elle être un coordinateur local valide ?

### 5.1 Ce qui EST prouvé marche en local **[OBS]**

- **DelegateGroupCoordinationTo(NewCoordinator=VM, RejoinGroup=1, ClearSource=0)** → ZP120 **200** (00:15:24), puis **ZP120 ouvre mTLS :1843 et POST BGCAS vers la VM** (§8.1) → le **handoff coord sanctionné fonctionne SANS cloud**.
- **AddMember + convergence** (§9) : après alignement description, AddMember→807 SUCCESS, ZP120 fetch description VM (:1843), s'abonne GENA VM, probe VM, **ingère GM NOTIFY (LocalGroupUUID)** → convergence triple ZP120+VM+Era (00:31-00:32) ; rejoin matinal via `tools/rejoin_zp120.py` BGCAS POST 200 → convergence <3 s.
- **joiner VM** : `device.py::_set_uri` détecte `x-rincon:` → `_join_remote` (état membre, gid minté, URI `x-rincon-queue:<coord>#0`, QueueFollower) — implémenté `f85b1e2`, test_join_legacy 11/11.

### 5.2 Ce qui a ÉCHOUÉ à 00:15, et pourquoi **[INF+OBS]**

- `x-rincon:<VM>`→**501**, `x-rincon-queue:<VM>#0`→**714** **[OBS §8.5]** : la VM demandait à ZP120 de **rejoindre le groupe de la VM** ; ZP120 n'a **pas pu valider la VM comme coord** (VM hors topologie household conforme à ce moment). 501 = fault générique (§2.5), 714 = queue VM non valide.
- **ZP120 n'a jamais rejought le groupe VM** (§8.3) : il a vu le groupe VM dans son ZGS mais est resté standalone. **[INF]** Cause probable : à 00:15 la **description VM était non conforme** (le gate compatibilité AddMember/joiner aurait rejeté), + réponse :1843 incomplète (gap TLS ClientHello Python, réponses probe 404/403-nu).
- **[OBS §8.6]** La lecture terrain de l'époque (« H3 orchestration cloud renforcée » : 806 AddMember + DTO muse + canal WS `upnpGroupManagement` JWT)结论 que l'adhésion « semble exiger un contexte de session absent du SOAP brut local ». **Ma relecture firmware nuance** : le **SOAP local suffit** pour BCOSG/DelegateGC/AddMember(conforme)/join `x-rincon:` joiner ; ce qui manquait à la VM était le **contexte household/description**, pas un canal cloud par nature. Le canal WS `upnpGroupManagement` est **un** chemin (app), mais **pas le seul**.

### 5.3 Exigences pour une VM-coordinateur locale valide **[DÉR+INF]**

Synthèse binaire + terrain, **sans app/cloud** :
1. **Description conforme** (modelNumber, zoneType, audioTxProtocol nested, etc.) — **prouvé** par AddMember 807 §9 ; c'est le gate compatibilité (§4.2).
2. **Publication GM/ZGS GENA correcte** : builder §3.2 doit émettre `LocalGroupUUID`/`GroupCoordinatorIsLocal` cohérents ; la VM doit **ingérer** les NOTIFY pairs (lacune §8.7 : « la VM ne s'abonne PAS aux pairs ni n'accepte leurs NOTIFY »).
3. **Réponse au TopologyMonitorProbe sur :1843 (mTLS)** (§3.5) — la VM doit servir `/` en TLS proprement (gap ClientHello Python à combler) et gérer les attrs ZGT câblés (lacune §8.7).
4. **Contexte enrolment/PSK** : le canal **DTLS-PSK local** (`HhPsk`/`controlPsk`/`roomEncPsk`) est **gated by enrolment** (« Securely Registered », cf. `LOCAL_ASSOC_NO_CERT_RE.md`) ; « Requires Device Certificate » gate le TLS device-side. La VM est maintenant enrolée (cert donor) → ce gate est levé **pour la VM enrolée**, mais un vrai device pourrait exiger une chaîne de cert Sonos complète.
5. **Rôle correct** : pour qu'un vrai device rejoigne la VM, la VM doit être **coordonnanceur valide** que ZP120 recognize (topologie household) ; le verbe sanctionné est **DelegateGroupCoordinationTo** (200 prouvé) ou le joiner `x-rincon:` adressé au bon rôle.

### 5.4 Le verdict honnête **[INF]**

**Oui, la VM peut être un coordinateur local valide sans app/cloud**, à conditions §5.3. **Preuves locales** : DelegateGC 200 + BGCAS mTLS (§8.1), AddMember+convergence (§9), joiner `x-rincon:` (soco + `f85b1e2`). **Mais** : (a) je n'ai **pas** pu rejouer le terrain pour prouver qu'un vrai device accepte `x-rincon:<VM>` pleinement enrolé (contrainte : pas de sonde LAN / pas d'état-changing) ; (b) le handoff coord→VM a **200** mais la **rejoin effective de ZP120** n'a jamais abouti (§8.3) — reste à confirmer que la conformité description + :1843 propre suffit. **Ce sont des gaps de validation terrain, pas de mécanique firmware** : la mécanique locale existe et est sanctionnée.

---

## 6. Lacunes assumées (honest gaps)

- **[GAP] Prologue & callers de F_group** : pas de `stwu r1,-7200` retrouvé avant `0x1017ec00` (frame configurée autrement) ; callers non tracés. Le join par bouton est décrit par son corps, pas par son déclencheur.
- **[GAP] Writers du flag de contexte BGCAS/BCG** (`[r1+0x20000-23396]`/`-24352`) : non identifiés ; sémantique métier du flag partiellement ouverte (polarité `bc BO=12` dérivée de §13.5).
- **[GAP] Site 501 exact** pour `x-rincon:<VM>` : 74 sites génériques, cas précis non isolé.
- **[GAP] Consommateur de la file `106a2434`** : le dispatcheur est caractérisé (refcount atomique + submit) mais la fonction qui publie le NOTIFY suite au join n'est pas tracée jusqu'au socket GENA.
- **[GAP] Ordre GENA** (abonnement pré-existant maillage vs post-join membre) : terrain montre post-join, binaire ne tranche pas.
- **[GAP] Rejoin effective ZP120→groupe VM** : 200 handoff obtenu, mais l'aboutissement (ZP120 membre du groupe VM) jamais prouvé ; confirmation terrain requises hors contraintes.
- **[GAP] Classes d'instructions inconnues** : `4cc63182` (« misc19 XO=193 », avant chaque `bl 10d67b40`), op-12 (`0x30/31______` …FFFF, 2153 occ.), op31 XO=136 (`0x7c____10`, 3191 occ.) — vendor/custom ou artefacts de décodage ; désassemblage incomplet sur ces chemins (cf. `GROUPING_REFUSAL_RE.md` §4). capstone absent, objdump sans support PowerPC.
- **[GAP] Route `0x10bbd650`** : lit « ackSessions/{sessionId}/playbackSession/skipToItem » (fragment d'une route cloud playbackSessions/skipToItem) ; son rôle exact dans les appels join (`10643874`) non clarifié (back_start contradictoire).
- **[GAP] Corroboration 86.12 Fenway** : `bin_anacapad` (sha `f3f91171…`, 14 310 468 o) non analysé ; findings ci-dessus sont sur fw86.10 uniquement.

---

## 7. Table des preuves vérifiées (offsets sur MON binaire sha `8d2b6784`)

> Tous les offsets sont `vaddr = offset_fichier + 0x10000000`. **Aucun offset donor** (`anacapad.orig`) n'est cité comme mien. Les offsets §12–15 de `GROUPING_REFUSAL_RE.md` (AddMember `0x1035e7cc`, 714 `0x10298080`, wrappers `0x102d88d4`/`0x102d8db8`, BCOSG `0x102d5150`, SetAVTransportURI `0x102d6c78`, DelegateGC `0x102d67e4`, ChangeCoordinator `0x102d695c`, TopologyMonitorProbe `0x10115ba0`, etc.) sont **valides** (même binaire).

**Strings (cibles)**
| Offset | Contenu | Rôle |
|---|---|---|
| `0x10be8dfc` | `x-rincon:` (nu, len 9) | comparaison réception joiner |
| `0x10bd5b98` | `x-rincon:%s` | format construction URI join |
| `0x10bcf83c` | `x-rincon-queue:` (len 15) | queue join (helper `0x1012b728`) |
| `0x10bb41c0` | `x-rincon-cpcontainer:` (len 21) | container join (helper `0x1012bb44`) |
| `0x10bf4e88` | liste protocolInfo含 `x-rincon:*:*:*` | advertisement (xref `0x10301f44`) |
| `0x10bf0388`/`0x10bf039c` | `x-sonos-clone-gc` / `x-sonos-gc-cleared-content` | headers handoff GC |
| `0x10beccc4` | `avt_impl` | module log validation join |
| `0x10beef34` | `UUID %s not part of group` | refus appartenance → 402 |
| `0x10beeee8` | `cannot delegate to oneself` | refus délégation → 402 |
| `0x10beef7c` | `unexpected URI %s` | échec schéma URI |
| `0x10beefb4` | `failed to set %s on %s %d` | pose URI sur autre device |
| `0x10bef29c`/`0x10bef4f4` | `…non-member group. Clone (%d)` BCG/BGCAS | refus 800 handoff |
| `0x10bef2f0` | `bCloningGCState/bSourceGCClearedContent` | borne headers clone |
| `0x10bfe51c`/`534`/`544`/`55c` | `GroupCoordinatorIsLocal`/`LocalGroupUUID`/`VirtualLineInGroupID`/`SourceAreaIds` | champs XML GM |
| `0x10bfe634` | `failed notifying %s of changed transport` | notify transport (GM) |
| `0x10bfe75c` | `Rejecting AddMember: …ungroupable player` | refus AddMember 800 |
| `0x10bd5b78`/`af0`/`b1c`/`b4c` | `Attempting to group to`/`steal AVT state`/`Could not get AVT control URI for remote GC`/`Failed to fetch AVT state from GC` | séquence F_group |

**Code (sites)**
| Offset | Rôle |
|---|---|
| `0x102cb110` (frame 2752) | handler réception URI : cmp `x-rincon:` nu `0x102cb1ac`, extraction coord `obj+1493` `0x102cb1d0`, dispatch `106a2434` `0x102cb214` |
| `0x102cba00` (frame 1728, avt_impl) | validation appartenance : UUID `[obj+1100]`, check `102cb93c` `0x102cbb84`, « UUID not part of group » `0x102cbaa0`→402 `0x102cbac4` |
| `0x102cb93c` | check appartenance : `10d67490(uuid,[obj+988])` `0x102cb96c`, échec→« cannot delegate to oneself »+402, succès→tail `102cb574` |
| `0x102cc718`–`764` | BCG refus : flag `[r20-23396]`, 718, **800 `0x102cc73c`**, log `0x10bef29c` |
| `0x102cc76c`+ | BCG clone path : 800→`[r20-23400]` `0x102cc79c`, `10291a90`→402 |
| `0x102cc4c0`/`814`/`d14` | logs « BecomeGroupCoordinator »/« group member becoming group coordinator »/« Became Group Coordinator » |
| `0x102cd3e0`+ | BGCAS refus : flag `[r25-24352]`, 718, **800 `0x102cd478`**, log `0x10bef4f4`, clone `0x102cd4a8`+ |
| `0x102cda0c` | log « Became Group Coordinator and Source » |
| `0x1017ecxx`–`f4xx` | **F_group** (longpress) : construction `x-rincon:` `0x1017f0cc`, steal AVT `0x1017f228`, pull GC `10643874` |
| `0x102ceb9c`/`0x103247b8`/`0x1035b310` | 3 autres sites construction `x-rincon:%s` (site 3 = appelant SetAVTransportURI + log `0x10bfe6c0`) |
| `0x10359060`+ | **builder état GM** : GroupCoordinatorIsLocal `0x103590dc`, LocalGroupUUID `0x10359104`, VirtualLineInGroupID `0x10359138`, SourceAreaIds `0x1035916c` ; helpers XML `105db754/78c/a3c/a78/83c` |
| `0x1035a724` | log « failed notifying %s of changed transport » (région GM) |
| `0x106a2434` | dispatcheur action asynchrone (lwarx/stwcx + `10d67510`/`104c4fb8`) |
| `0x1035e7cc` | handler AddMember (402/800/804/806/807/808) — §12.4 valide |

**Helpers runtime (overlay `0x10d6xxxx`, corps hors image fichier)**
| Offset | Rôle |
|---|---|
| `0x10d67b40` | formateur URI snprintf-like (après `4cc63182`) |
| `0x10d67fe8` | strncmp-like (cmp préfixe `x-rincon:` len 9) |
| `0x10d67490` | lookup champ/membre (r3=clé, r4=objet/conteneur) |
| `0x10d671f0` | copie (len 1025 URI) |
| `0x10d67510` | submit file (dispatcheur) |

**Helpers .text**
| Offset | Rôle |
|---|---|
| `0x1082f058` / `0x1082f30c` | log get / log emitter |
| `0x10643874` | helper requête/appel (r6=route ; `0x10bbd650`=fragment playbackSessions/skipToItem) |
| `0x106a43e4` | getter UUID string |
| `0x102798d0` | check buffer URI |
| `0x10291a90` | status check (clone path → 402) |
| `0x1012b728`/`0x1012bb44` | helpers `x-rincon-queue:`/`x-rincon-cpcontainer:` |
| `0x1029800c`/`0x10298080` | fonction validation 714 / site 714 |
| `0x102bd6d8`/`0x102be3f8` | fonction parse topology / site 714 |
| `0x10115ba0` | TopologyMonitorProbe |

---

## 8. Références croisées

- **`GROUPING.md`** — historique terrain §1–§11 (7×800, délégation 200, carte 501/714/806, AddMember SUCCESS §9, convergence, TopologyMonitorProbe, clone-gc, patches A/B, rejoin). **Correction parent posée** (note après §6 + périmètre §7) — **non modifiée par moi**.
- **`GROUPING_REFUSAL_RE.md`** — analyse base §1–11 + §12–15 (DelegateGC, 714, AddMember 800 map, BGCAS wrapper, 806, TopologyMonitorProbe). **Même binaire (sha `8d2b6784`) → offsets §12–15 valides**, réutilisés ici.
- **`JOIN_FLOW_RE.md`** — analyse **donor** (`anacapad.orig`, offsets invalides ici) : routes cloud + endpoints SOAP locaux, table AVT 41 actions, 401/800. **Correction parent posée** (note « ⚠️ Correction (23/12) » après §0) — **non modifiée par moi**.
- **`LOCAL_ASSOC_NO_CERT_RE.md`** — Q1–Q5 association ; **DTLS-PSK local** (`HhPsk`/`controlPsk`/`roomEncPsk`) gated by enrolment (« Securely Registered ») ; « Requires Device Certificate » ; contexte household/PSK pour §5.3.
- **`GROUPING_LOCAL_RE.md`** (agent soco) — **compagnon expected** (mécanisme soco bibliothèque : join `core.py:1844-1855`, unjoin BCOSG `:1867`). N'existait pas au moment de ma rédaction ; à lire quand écrit pour la vue bibliothèque vs firmware.

*Fin de `GROUPING_LOCAL_FW_RE.md`. Aucun secret (JWT/apikey/HHID/email/token) dans ce document. Statique uniquement — aucun binaire exécuté, aucune sonde LAN, aucun appel cloud, `anacapad.orig` non touché.*