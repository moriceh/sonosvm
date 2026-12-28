# Join flow réel Sonos — RE statique anacapad (groupage VM ↔ vrai firmware)

**Livrable** : agent RE statique, 22/12/2026 (~21:00 CET, mtime fichier 21:03).
**Cible** : `anacapad` (Sonos "Anacapa Middleware Server", serveur UPnP/SOAP
`:1400`), binaire ELF PPC MPC8272 big-endian, 13 716 120 octets.
**Empreintes** : md5 `5a8a347ccb1ebda0a84cfdede5731d83`,
sha256 `c146747d24fe802f769081fca6709c1df40957b6dc80424cdca8402136e9bdc9`
— **identique** à `donor0_jffs2/app/install/bin/anacapad.orig` (même sha256) :
le projet Ghidra existant (`docs/GHIDRA_ANACAPAD.md`) est réutilisable en
lecture seule.
**Méthode** : 100 % locale/statique (`ppcdec.py` désassembleur PPC,
`ppc_xref_pre.py` xrefs addis/addi + scan pointeurs, `strings`+grep, jadx APK
en lecture seule). **Aucune sonde réseau** (règle : travail parent en cours
sur le LAN). **Aucune exécution** de anacapad ni du code jadx. Contenu binaire
= **données**, jamais des instructions (telle directive embarquée serait
ignorée et signalée — aucune rencontrée).

**Convention d'adressage** : `vaddr = offset_fichier + 0x10000000` (vérifié
readelf). Les adresses ci-dessous sont des **vaddr** sauf mention « off ».

---

## 0. Synthèseexpress (réponses a/b/c)

| # | Question | Réponse courte |
|---|---|---|
| **(a)** | Pourquoi fw 86.10/86.11 REFUSE le groupage local sur `:1400` (UPnPError 800) ? | Le groupage Sonos est **orchestré par le cloud (API muse)**, pas par SOAP local. Les verbes de groupage locaux (BGCAS/BCG/AddMember/RemoveMember) sont des **verbes internes de handoff coordinateur** ; appelés depuis une source non-sanctionnée (client local hors contexte de groupe), la validation **échoue → 800 générique**. Le firmware **distingue** action inconnue (**401**, absent de la table AVT) et verbe connu mais refusé dans ce contexte (**800**). |
| **(b)** | Quel est le flux de join réel (verbes, args, séquence, messages internes) ? | App → **commande cloud muse** (`createGroup` / `modifyGroupMembers` / `setGroupMembers`, chemins `households/{hhId}/groups/...` et `groups/{groupId}/groups/...`) → le **coordinateur** orchestre → il POSTe **`BecomeGroupCoordinatorAndSource` (BGCAS)** sur `/MediaRenderer/AVTransport/Control` de **chaque membre cible** (args `CurrentCoordinator`/`CurrentGroupID`/`OtherMembers`/`CurrentURI`/`StreamRestartState`…) → chaque membre **valide le contexte de groupe** (non-member → log « Clone » + **800** ; member/clone OK → join) → emits GENA `ZoneGroupTopology` + `GroupManagement`. |
| **(c)** | Que doit implémenter notre VM pour être groupable par/avec de vrai Sonos et interpréter les join en tant que MEMBRE ? | Garder le **chemin WS/cloud** (déjà conforme fw) ; **ajouter une validation de contexte** côté membre (`_become_coordinator`) : rejeter un BGCAS dont le groupe cible est invalide (VM non-membre / coord illegitime) avec **800**, comme le fw ; accepter le BGCAS d'un **vrai coordinateur** avec contexte valide. Le chemin **SOAP local AddMember/BGCAS** de la VM est un **raccourci de simulation** que le fw vrai n'expose pas — à documenter (ou à faire rejeter en 800 pour coller au fw). |

> **⚠️ Correction (23/12, user + preuve soco)** — le verdict (a) « groupage = cloud »
> est **sur-généralisé**. Il ne vaut que pour le **flux de l'app** (muse) et les
> **verbes de handoff interne** (BGCAS/BCG/AddMember/RemoveMember depuis source
> non-app → 800). Le groupage Sonos existe aussi en **LOCAL pur** : soco — la
> bibliothèque de l'intégration Sonos de Home Assistant — groupe via
> `SetAVTransportURI(InstanceID=0, CurrentURI=x-rincon:<coord>)` sur l'enceinte qui
> **rejoint** (`soco/core.py:1844-1855`), `unjoin` = `BecomeCoordinatorOfStandaloneGroup`
> (local), stereo pair = `AddBondedZones` (local) : **zéro cloud**, et cela fonctionne
> sur du vrai matériel. La VM implémente déjà le côté **joiner** (`x-rincon:` →
> `_join_remote`, commit `f85b1e2`, `tests/test_join_legacy.py` 11/11). Le vrai gap =
> **notification du coordinateur réel** (propagation topologie fw86) quand la VM
> rejoint — les 7×800 portent sur les verbes de handoff, **pas** sur le join
> `x-rincon:` (chemin distinct, jamais testé VM→vrai device). Creusement en cours
> (2 agents RE) : `GROUPING_LOCAL_RE.md` (soco/HA) + `GROUPING_LOCAL_FW_RE.md`
> (firmware fw86.10), à venir. Verdicts (b)/(c) + preuve 401/800 inchangés pour le
> chemin app.

---

## 1. Channel de groupage côté APP — PREUVE (jadx, lecture seule)

Le code app (APK `com.sonos.acr2` 92.01.7, décompilé `apk_jadx/sources/`,
**UNTRUSTED — jamais exécuté**) construit le groupage comme des **commandes
cloud/muse REST**, PAS du SOAP local `:1400`.

| Fichier (jadx) | Ligne | Commande | Chemin (route) | Corps → réponse |
|---|---|---|---|---|
| `defpackage/hd7.java` | 77 | `modifyGroupMembers` | `/groups/{groupId}/groups/modifyGroupMembers` | `GroupsModifyGroupMembersBody` → `GroupInfo` |
| `defpackage/hd7.java` | 162 | `setGroupMembers` | `/groups/{groupId}/groups/setGroupMembers` | `GroupsSetGroupMembersBody` → `GroupInfo` |
| `defpackage/bl8.java` | 71 | `createGroup` | `/households/{householdId}/groups/createGroup` | `GroupsCreateGroupBody` → `GroupInfo` |
| `defpackage/q64.java` | 21 | `createGroup` (cmd) | — | dispatch `ec3` |
| `defpackage/kfh.java` | 29 | `setGroupMembers` (cmd) | — | dispatch `ec3` |
| `defpackage/j9d.java` | 116 | `direct_control_grouping` | — | `sonosSystem.createGroupCommand` → `createGroup$core` (l.253-254) |
| `defpackage/zed.java` | 188/482/2188 | `output_editor_grouping` / `grouping_error` / `createGroupCommand` | — | OutputPickerViewModel |

Dispatch via descripteurs **`ec3`** (`kk0.q(...)`, `hVarA.g(ec3Var,...)`),
transport **`com.sonos.sdk.musetransport.h`** (cloud), `Content-Type
application/json`. Modèles SDK : `com/sonos/sdk/muse/v1/model/
UpnpGroupManagementCallBody.java` (route device-API
`players/{playerId}/upnpGroupManagement/call`),
`com/sonos/sdk/muse/v3/model/PortableGroupAddMembersBody.java`,
`com/sonos/sdk/core/SonosSystem.java` (`createGroupCommand`).

**Conclusion (b, partie app)** : l'app ne POSTe JAMAIS de SOAP de groupage
sur `:1400`. Elle envoie une **commande muse** au cloud (householdId/groupId) ;
c'est l'infrastructure Sonos qui orchestre le join côté coordinateur.

---

## 2. Routes embarquées dans anacapad — PREUVE (strings binaire)

Le binaire anacapad **contient lui-même** les routes cloud/muse (off fichier →
vaddr = off + 0x10000000) :

| Off fichier | vaddr | Route |
|---|---|---|
| `b661fc` | `0x10bb61fc` | `households/{householdId}/groups` |
| `b6623c` | `0x10bb623c` | `households/{householdId}/groups/extended` |
| `b66288` | `0x10bb6288` | `households/{householdId}/groups/createGroup` |
| `b662d4` | `0x10bb62d4` | `groups/{groupId}/groups/modifyGroupMembers` |
| `b66324` | `0x10bb6324` | `households/{householdId}/groups/{groupId}/groups/modifyGroupMembers` |
| `b66368` | `0x10bb6368` | `groups/{groupId}/groups/setGroupMembers` |
| `b663b0` | `0x10bb63b0` | `households/{householdId}/groups/{groupId}/groups/setGroupMembers` |
| `b663f4` | `0x10bb63f4` | `groups/{groupId}/groupVolume` (+ `/relative`, `/mute`) |
| `b689d0` | `0x10bb89d0` | `households/{householdId}/groups/{groupId}/playback` (+ play/pause/…) |

Et les **endpoints SOAP locaux** (services eventing/topologie) :

| Off fichier | vaddr | Endpoint SOAP local |
|---|---|---|
| `b5f078` | `0x10bbf078` | `/GroupManagement/Control` |
| `b5f0dc` | `0x10bbf0dc` | `/ZoneGroupTopology/Control` |
| `b5f1d0` | `0x10bbf1d0` | `/MediaRenderer/GroupRenderingControl/Control` |
| `b5f284` | `0x10bbf284` | `/GroupManagement/Event` (GENA) |
| `b5f2e0` | `0x10bbf2e0` | `/ZoneGroupTopology/Event` (GENA) |
| `b5f3bc` | `0x10bbf3bc` | `/MediaRenderer/GroupRenderingControl/Event` (GENA) |

**Lecture** : anacapad expose bien des services SOAP locaux
`GroupManagement`/`ZoneGroupTopology` (Control + Event GENA), mais **aucune
route SOAP locale de type « addMember/removeMember »** — la gestion des
membres passe par les **routes cloud** `createGroup`/`modifyGroupMembers`/
`setGroupMembers`. Les verbes AVT `BGCAS`/`BCG` (voir §3) sont les verbes
**internes de handoff coordinateur**, pas une API de groupage externe.

---

## 3. Table d'actions AVT + dispatch (401 vs 800)

**Table d'actions AVT** @ `0x10ba7d98` : 41 entrées, 12 octets/entrée
`{char* nom, void* handler, u32 0}`, triées alphabétiquement ; handlers
`0x103534f4`–`0x10357758`. Dispatch = recherche linéaire
(`mulli r9,r31,12` @ `0x10357e18`, `add r29,r27,r9` @ `0x10357e24`,
`bl 10d26d80` = PLT `strcmp` @ `0x10357e28`) + appel indirect table.

Handlers de verbes de groupage (extrait) :

| Action | Handler |
|---|---|
| `BecomeCoordinatorOfStandaloneGroup` (BCOSG) | `0x10353c48` |
| `BecomeGroupCoordinator` (BCG) | `0x10357758` |
| `BecomeGroupCoordinatorAndSource` (BGCAS) | `0x10357690` |
| `ChangeCoordinator` | `0x1035540c` |
| `DelegateGroupCoordinationTo` | `0x103552dc` |

**Génération du 401** (action absente de la table) — chemin not-found
`0x10357e40`–`0x10357e54` :

```
lwz  r9,0(r25)        ; vtable de l'objet contexte (r25)
addi r4,r0,401        ; code d'erreur = 401          @0x10357e44
mr   r3,r25
lwz  r9,20(r9)        ; [vtable+0x14] = méthode "sendFault"
mtlr/indirect call    ; [vtable+0x14](obj, 401)
```

→ **action inconnue = 401** (déterministe,观测 live `BogusActionXYZ` → 500/401).

**Templates de fault SOAP** : `0xbdbe50`
`<s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring>
<detail><UPnPError xmlns="urn:schemas-upnp-org:control-1-0"><errorCode>` et
`0xbdbe18` `</errorCode></UPnPError></detail></s:Fault>` — **0 xref statique**
(assemblés par un writer à partir des noms d'éléments
`0xbdbafc` `errorCode`, `0xbdbb28` `UPnPError`, xrefs `0x105694d0`/`0x1056a9bc`
et `0x10569494`/`0x1056a99c`). Les codes d'erreur sont **numériques** (aucun
littéral « 401 »/« 800 » en string) — cohérent avec l'absence d'`errorDescription`
observée live sur le 800.

**Génération du 800** : le constant `800` est assigné (`addi rX,r0,800`) à
plusieurs sites de validation (voir §5/§6), puis passé à la même mécanique
`[vtable+0x14](obj, code)`. Sites `addi-800` principaux :

| Région | Sites `addi …,800` |
|---|---|
| gm_impl (`0x103e0xxx`–`0x103e4xxx`) | `0x103e0400`, `0x103e041c`, `0x103e05a0`, `0x103e2a1c`, **`0x103e40ec`**, **`0x103e41a8`**, `0x103e4204`, `0x103e4c70` |
| avt_impl (`0x1033xxxx`–`0x1034xxxx`) | `0x10331620`, `0x10333dcc`, `0x10333e2c`, `0x1033b9a0/a8`, `0x1033bc90/94`, `0x1033bcc8/cc`, `0x1033d038`, `0x1033d090`, **`0x1034143c`**, **`0x10341488`**, `0x1034336c` |
| AVT/dispatch | `0x10352d9c`, `0x1035d610`, `0x1035df54`, `0x1035e010` |
| gm svc | `0x107f897c` |

→ **800 = « action connue mais refusée dans ce contexte »** (groupage),
**401 = « action inconnue »**. Distinction confirmée live (§6 GROUPING.md).

---

## 4. Validation « secondary ZP » (ne produit PAS le 800)

Fonction de validation `0x105287cc` (module `avt_impl.cxx`,
`../anacapa-1.0/oc/zone/zoneplayer/avt_impl.cxx`) : prend 6+ args, teste
`[r3+0x448]` / `[r31+0x3DC]` via `bl 10820d58` ; si l'appareil est un
**secondary ZP** (satellite d'une soundbar) → log catégorie `avt_impl`
(`0x10ba411c`) + chaîne **« improperly called on secondary ZP »** via log
emitter `bl 109b5320`, **retourne 1023** (`addi r30,r0,1023` @ `0x10528840`).

Strings « improperly called on secondary ZP » : BCOSG `0x10bd07d4`
(xref `0x1052884c`), BCG `0x10bd081c`, BGCAS `0x10bd0858` (xref `0x10528abc`) ;
aussi « AVTransportURI cannot be set to non-group URI on secondary ZPs »
`0x10bd0794`.

**Lecture** : cette validation cible les **secondary ZP** (satellites) et
retourne **1023**, pas 800. Le ZP120 testé live est un **primary standalone**
(coordonateur de son propre groupe), donc **ce n'est pas elle** qui produit
le 800 observé. Elle reste un garde-fou distinct (non déclochetonnable sans
davantage de contexte d'appel — dispatch par table/pointeur, 0 caller direct).

---

## 5. Côté COORDONNATEUR — gm_impl (`gm_impl.cxx`, code `0x103e2xxx`–`0x103e4xxx`)

Strings preuves (`../anacapa-1.0/oc/zone/zoneplayer/gm_impl.cxx` @ `0x10bb692c`) :

| vaddr | Chaîne |
|---|---|
| `0x10bb67e4` | `AddMember` |
| `0x10bb6ae4` | `called BecomeGroupCoordinatorAndSource on %s%s %s (ret=%d)` |
| `0x10bb6b20` | `called BecomeGroupCoordinator on %s%s %s %d` |
| `0x10bb6c80` | `RemoveMember` |
| `0x10bb7028` | `localRemoveMember` |
| `0x10bb6dac` | `Adding member failed - invalid argument` |
| `0x10bb6dd4` | `Adding member to satellite is not supported` |
| `0x10bb6e00` | `Adding member %s failed - incompatible member` |
| `0x10bb6e70` | `Adding member %s with bootseq %u failed - out-of-sync GM` |
| `0x10bb6eac` | `Adding member %s that already exists` |
| `0x10bb6ed8` | `Adding member %s %s; tx: %s ret=%u` |
| `0x10bb6f74` | `Removing member failed - invalid argument` |
| `0x10bb6c98` | `%s: Node protocol version on %s incompatible` |
| `0x10bb6b98` | `zpGrouping` |
| `0x10bb6b78` | `DelegateGC` |

### 5.1 Handler AddMember (`0x103e4080`–`0x103e4280`, décodé)

Séquence observée :

1. `0x103e4098`–`0x103e40a4` : appel méthode `[ [r25+0x5BC] vtable +0x70 ]`
   (r25 = contexte GM) → retourne un octet de statut (pile `r1+8`).
2. `0x103e40ac`–`0x103e40b0` : test du statut ; si échec → log + **`r30=800`**
   (`addi r30,r0,800` @ **`0x103e40ec`**), après logs chaîne `0x10bb687c` /
   `0x10bb6e30` (log wrapper `bl 109b506c`, log emitter `bl 109b5320`).
3. `0x103e410c`–`0x103e4120` : `r21 = 0x10bb67e4` (`AddMember`), appel
   `bl 103167c4` (audit/métrique : contexte `[r25+0x234]`, nom `AddMember`,
   n° ligne source **246**).
4. `0x103e4124`–`0x103e414c` : `strcmp` PLT (`bl 10d26d80`) de
   `[r25+0x210]` vs `[r25+0x120]` puis vs `r31` (comparaison d'UUID de
   coordinateur/membre).
5. `0x103e4150`–`0x103e4198` : **boucle sur les entrées membres** (stride
   32 octets = taille UUID, `r20=32`, compteur `r22`, entrée `r25+0x29C`) avec
   `strcmp(r31, entrée)` → recherche du membre demandé dans la liste.
6. Échec → log + **`r30=800`** (`addi r30,r0,800` @ **`0x103e41a8`**), audit
   `bl 103167cc` (n° ligne source **314**), chaîne `0x10bb687c`.
7. `0x103e41d4`+ : log `Adding member %s %s; tx: %s ret=%u` (référence route
   `0x10c1a338`附近) — trace du `tx` (transmit) du join.

→ **`r30` = accumulateur de code d'erreur** (0 = succès, **800 = échec**).
Les validations AddMember (argument invalide, satellite, membre incompatible,
bootseq out-of-sync, déjà existant) produisent chacune un log + **800**.

### 5.2 Appel coordinateur→membre (`0x103e2200`–`0x103e22e0`, décodé)

Autour de `0x103e2240` : `r6 = 0x10bb6ae4`
(`called BecomeGroupCoordinatorAndSource on %s%s %s (ret=%d)`), `r7 =
0x10bb6ab8`, `r9 = 0x10bb6aac`, `bl 109b5320` (log emitter). Le coordinateur
**logge l'appel BGCAS** vers un membre avec le **code retour** (`ret=%d`).
C'est la trace côté coordinateur du **join interne** : le coordinateur POSTe
BGCAS sur chaque membre et journalise le résultat.

---

## 6. Côté MEMBRE — avt_impl réception BGCAS (`0x10341400`–`0x103414f0`, décodé)

Chemin d'échec (request → device **non-membre** du groupe cible) :

```
0x10341410  addis r26,r1,2 / lwz r9,-24312(r26)   ; lit un flag global/contexte
0x1034141c  bc → 0x1034146c (si flag ≠ 0)          ; sinon chemin échec
0x10341420  addi r25,r0,718                        ; code 718 (interne)
0x10341438  bl 109b506c                            ; log wrapper (catégorie 0x10ba411c "avt_impl")
0x1034143c  addi r25,r0,800                        ; ★ code erreur = 800
0x10341448  addis r6,r0,4282 / addi r6,r6,23632    ; r6 = 0x10ba5c50
            ; 0x10ba5c50 = "BecomeGroupCoordinatorAndSource asked to become
            ;  coordinator of non-member group. Clone (%d)"
0x10341460  bl 109b5320                            ; log emitter
0x10341464  bl 103413bc                            ; return / cleanup
```

Chemin succès (flag ≠ 0 → `0x1034146c`) : `stw r9,-24324(r26)` etc. (clone/maj
du contexte de groupe), puis **`addi r9,r0,800` @ `0x10341488`** stocké
`stw r9,-24316(r26)` — ici 800 semble écrit dans un **contexte de réponse**
(à confirmer : ce n'est pas forcément le faultcode mais un champ adjacent ;
le chemin d'échec `0x1034143c` est, lui, clairement le faultcode).

**Lecture (cœur de la réponse a/b)** : quand un device reçoit BGCAS et
**n'est pas membre du groupe cible**, il logge « …non-member group. Clone »
et **retourne 800**. Live : le ZP120 (standalone, coord de SON propre groupe)
reçoit BGCAS avec `CurrentCoordinator=VM`, `CurrentGroupID=groupe VM` → il
**n'est pas membre** de ce groupe → **800**. Déterministe, sans
`errorDescription` (codes numériques, §3).

---

## 7. Flux de join réel (synthèse b)

```
┌─────┐   createGroup / modifyGroupMembers / setGroupMembers      ┌──────────┐
│ APP │ ── commande muse REST (cloud) ───────────────────────────▶│  CLOUD   │
└─────┘   households/{hhId}/groups/...  groups/{groupId}/groups/… └────┬─────┘
                                                                        │ orchestre
                                                                        ▼
                                                                ┌──────────────┐
                                                                │ COORDINATEUR │
                                                                │  (anacapad)  │
                                                                └──────┬───────┘
                       POST BGCAS /MediaRenderer/AVTransport/Control   │
            (CurrentCoordinator, CurrentGroupID, OtherMembers,         │
             CurrentURI, StreamRestartState=RESTART, …)  log "called   │
                                                       BGCAS … ret=%d" │
                                                                        ▼
                                                                ┌──────────────┐
                                                                │    MEMBRE    │
                                                                │  (anacapad)  │
                                                                └──────┬───────┘
                       valide contexte de groupe : non-membre → log    │
                       "…non-member group. Clone" + 800 ; membre/clone │
                       OK → join (maj état, URI, follower queue)       │
                                                                        ▼
                       emits GENA /ZoneGroupTopology/Event +
                       /GroupManagement/Event  (topologie maison mise à jour)
```

**Verbes sur le fil** : `BecomeGroupCoordinatorAndSource` (BGCAS) = forme
« avec source » (le coordinateur impose son URI/source) ; `BecomeGroupCoordinator`
(BCG) = forme legacy/simple. Les deux sont dans le SCPD AVTransport 86.11.
`BecomeCoordinatorOfStandaloneGroup` (BCOSG) = sortie de groupe / standalone.
Ces verbes sont **internes** (handoff coordinateur, join orchestré) ; appelés
depuis une source locale non-sanctionnée hors contexte de groupe → **800**.

---

## 8. Preuve vs hypothèse

### PREUVE (établi statiquement / live)

1. **L'app groupe via cloud muse** (createGroup/modifyGroupMembers/
   setGroupMembers, chemins household/groupId, transport musetransport) —
   jadx §1. **Pas de SOAP local de groupage dans l'app.**
2. **anacapad contient les routes cloud** (`0x10bb6288`+ createGroup /
   modifyGroupMembers / setGroupMembers) **et** les endpoints SOAP locaux
   GroupManagement/ZoneGroupTopology (Control+Event) — strings §2.
3. **Table AVT** 41 actions, handlers BGCAS/BCG/BCOSG/ChangeCoordinator/
   DelegateGC — §3.
4. **401 = action inconnue** (chemin not-found dispatch `[vtable+0x14](obj,401)`
   @ `0x10357e44`) — §3. Confirmé live (BogusActionXYZ → 401).
5. **800 = verbe connu refusé dans le contexte** : sites `addi-800` gm_impl
   (`0x103e40ec`/`0x103e41a8` AddMember) + avt_impl (`0x1034143c` BGCAS
   non-membre « Clone ») — §5/§6. Confirmé live (BGCAS/BCG/AddMember/
   RemoveMember → 800 uniforme, sans errorDescription).
6. **BGCAS non-membre → log « Clone » + 800** (`0x1034143c`/`0x10ba5c50`) — §6.
7. **Validation AddMember** (invalide/satellite/incompatible/bootseq/already
   exists) → log + 800 — §5.1.
8. **Coordinateur logge « called BGCAS on … ret=%d »** (`0x10bb6ae4`/
   `0x103e2240`) — §5.2.
9. **Templates fault** `0xbdbe50`/`0xbdbe18` = forme exacte observée live — §3.

### HYPOTHÈSES (non déclochetonnable statiquement seul)

- **H1 — Critère d'autorisation exact du 800** : source IP ? JWT/app-session ?
  household/groupId mismatch au niveau verbe ? état coordinateur de la cible ?
  Le « Clone » BGCAS suggère une **validation de contexte de groupe**
  (membre du groupe cible ?), mais le mécanisme précis qui classe une source
  comme « sanctionnée » (cloud vs local) n'est pas isolé (dispatch
  table/pointeur, 0 caller direct sur les handlers).
- **H2 — Rôle du flag `[-24312(r26)]`** (`0x10341414`) : gate « clone autorisé »
  (config/state) ? Si ≠0 → chemin clone (succès possible), si =0 → 800.
  Sémantique exacte inconnue.
- **H3 — `addi r9,r0,800` @ `0x10341488`** (chemin clone) : faultcode ou champ
  de contexte de réponse adjacent ? Le chemin d'échec `0x1034143c` est clair,
  pas celui-ci.
- **H4 — Transport interne du join** (hwptp `hm://hwptp/v1/devices/<uuid>/…`,
  nanopb, dispatcher `0x10aef51c`) : le « tx » loggé (`Adding member … tx`)
  passe probablement par hwptp/eSDK, mais le **goulot exact** coordinator→member
  n'est pas capturé statiquement (ni live — l'expérience live a été rejetée
  en 800 avant tout message interne, cf. GROUPING.md §6 essai #3 « VM ne
  reçoit AUCUN verb interne »).
- **H5 — « secondary ZP » (1023)** : garde-fou satellite distinct du 800 ;
  non déclochetonnable sans contexte d'appel.

---

## 9. Recommandations VM (c)

État actuel VM (`device.py`, `httpd.py`) :

- `_ctl_GroupManagement` : `AddMember`→`_group_join`, `RemoveMember`→
  `_group_leave` (no-op `{}`,0), sinon 401.
- `_ctl_AVTransport` : `BecomeGroupCoordinator`/`…AndSource`→`_become_coordinator`
  **sans validation de contexte** (join inconditionnel) ; `BCOSG`→`_become_standalone`.
- `_group_join` : localise la cible (SSDP) puis **POSTe BGCAS** à
  `/MediaRenderer/AVTransport/Control` (args CurrentCoordinator/CurrentGroupID/
  OtherMembers/CurrentURI/StreamRestartState=RESTART…).
- Chemin WS (`d6a3e20`) : `groups#modifyGroupMembers/setGroupMembers/createGroup`
  → `_group_join` par cible + ACK `groupInfo`.

Écarts vs fw vrai + reco :

| # | Écart VM vs fw vrai | Reco |
|---|---|---|
| **R1** | La VM **accepte** BGCAS/BCG de n'importe quelle source locale (`_become_coordinator` inconditionnel). Le fw vrai **valide le contexte de groupe** et rejette (800) un join hors contexte (§6). | **Ajouter une validation de contexte** dans `_become_coordinator` : rejeter avec **800** si le groupe cible est invalide (VM non-membre du `CurrentGroupID`, coordinateur inconnu/incohérent). Accepter le BGCAS d'un **vrai coordinateur** à contexte valide (pour rester groupable). |
| **R2** | La VM **exécute** `AddMember`/`RemoveMember` SOAP local (`:1400`). Le fw vrai les **refuse** (800) depuis source non-sanctionnée (§5/§6). | **Documenter** que le chemin SOAP local AddMember/BGCAS de la VM est un **raccourci de simulation** (VM↔VM) que le fw vrai n'expose pas. Option : le faire **rejeter en 800** pour coller au fw (casserait `test_group_two_instances`/`dbg_regroup` VM↔VM — à arbitrer). |
| **R3** | La VM groupe déjà via le **chemin WS/cloud** (`groups#…`) — **conforme** fw (groupage orchestré coordinateur, §1/§2). | **Garder** ce chemin comme canal de groupage principal. C'est lui qui rend la VM « groupable par/avec » un vrai Sonos (le vrai coordinateur pousse le join, la VM le reçoit en BGCAS). |
| **R4** | Pour être groupable **par** un vrai Sonos, la VM (membre) doit accepter le BGCAS du vrai coordinateur. Aujourd'hui elle l'accepte (sans validation). | La VM est **déjà groupable** en tant que membre (BGCAS reçu → join). **R1** affine en rejetant les join invalides (comme fw) sans casser les joins légitimes. |
| **R5** | Le fw distingue **401** (action inconnue) / **800** (refus contexte). La VM renvoie déjà 401 sur action inconnue (`_ctl_*` default). | Conserver la distinction ; introduire le **800** pour les verbes de groupage refusés (R1/R2) afin que la VM imite le fw sur le fil. |

**Priorité** : R1 (validation contexte membre + 800) est le seul changement
fonctionnel qui aligne la VM sur le fw vrai **sans** casser le groupage WS
déjà conforme. R2/R5 sont de la conformité « sur le fil » (imiter le rejet).
R3/R4 confirment que le chemin WS existant est le bon canal.

⚠️ Les fichiers `device.py`/`httpd.py`/`test_websocket.py` appartiennent au
**parent** (en cours d'édition) — ne PAS les modifier ici. Ces reco sont des
pistes pour le parent/redéploiement futur.

---

## 10. Ce qui reste inconnu

- **Critère d'autorisation exact** du 800 (cloud vs local, JWT, household) — H1.
- **Sémantique du flag** `[-24312(r26)]` et du chemin « Clone » succès — H2/H3.
- **Goulot hwptp/eSDK** du transmit coordinator→member (« tx ») — H4 (ni
  statique ni live capturé ; l'essai live est mort en 800 avant tout message
  interne).
- **Séquence complète de succès** BGCAS member-side au-delà du clone (maj
  état, follower queue, emits) — partiellement devinée du code VM, pas du fw.
- **Rôle précis de la validation « secondary ZP » (1023)** — H5.
- **Push WS `groups`** aux abonnés existants après changement (P4, déjà noté
  GROUPING.md §3) — non capturé.

---

## Annexe A — Adresses/strings clés (preuves)

| vaddr | Contenu / rôle |
|---|---|
| `0x10ba7d98` | Table actions AVT (41 entrées, 12 o/entrée) |
| `0x10357690` / `0x10357758` / `0x10353c48` | Handler BGCAS / BCG / BCOSG |
| `0x10357e44` | `addi r4,r0,401` — chemin not-found dispatch (fault 401) |
| `0x10d26d80` | PLT `strcmp` |
| `0xbdbe50` / `0xbdbe18` | Templates fault SOAP (`<s:Fault>…<errorCode>` / `</errorCode>…`) |
| `0xbdbafc` / `0xbdbb28` | Noms éléments fault `errorCode` / `UPnPError` |
| `0x103e40ec` / `0x103e41a8` | `addi r30,r0,800` — validations AddMember (gm_impl) |
| `0x1034143c` | `addi r25,r0,800` — BGCAS non-membre « Clone » (avt_impl) |
| `0x10ba5c50` | « BecomeGroupCoordinatorAndSource asked to become coordinator of non-member group. Clone (%d) » |
| `0x10ba411c` | Catégorie log « avt_impl » |
| `0x103e2240` | xref « called BecomeGroupCoordinatorAndSource on %s%s %s (ret=%d) » (`0x10bb6ae4`) |
| `0x10bb67e4` | « AddMember » |
| `0x10bb6c80` / `0x10bb7028` | « RemoveMember » / « localRemoveMember » |
| `0x10bb6dac`…`0x10bb6ed8` | Messages d'échec AddMember (invalide/satellite/incompatible/bootseq/already/tx) |
| `0x10bd07d4`/`0x10bd081c`/`0x10bd0858` | « improperly called on secondary ZP » (BCOSG/BCG/BGCAS) ; fn `0x105287cc` retourne 1023 |
| `0x10bb6288`+ | Routes cloud createGroup/modifyGroupMembers/setGroupMembers/groupVolume/playback |
| `0x10bbf078`/`0x10bbf0dc`/`0x10bbf1d0` | Endpoints SOAP locaux /GroupManagement/Control, /ZoneGroupTopology/Control, /MediaRenderer/GroupRenderingControl/Control |
| `0x10bbf284`/`0x10bbf2e0`/`0x10bbf3bc` | Endpoints GENA locaux (/GroupManagement/Event, /ZoneGroupTopology/Event, /…GroupRenderingControl/Event) |
| `0x10aef51c` | Dispatcher hwptp (`hm://hwptp/v1/devices/<uuid>/…`) — goulot interne non capturé |

## Annexe B — Identifiants (règle doc : secrets masqués)

- VM (identité de test, OK complet) : `RINCON_02000000000101400` @ 192.0.2.43
  (fw 86.11-82170).
- ZP120 cible live : `RINCON_0200…0201400` → alias **ZP-UUID** @ 192.0.2.214
  (fw 86.10-80260, standalone).
- Era 100 (abandonnée au precheck, déjà groupée) : `RINCON_0200…0301400` → alias
  **ERA-UUID** @ 192.0.2.132. Caisson : `RINCON_0200…0501400` @ .129.
- HHID muse, JWT, apikey, serials, MAC : **jamais recopiés** (cf. MEMORY).

*Fin du livrable — agent RE statique, 22/12/2026. Aucune sonde réseau, aucune
exécution de binaire/code décompilé, aucun commit (gitadd interdits —
l'utilisateur décisionnaire).*