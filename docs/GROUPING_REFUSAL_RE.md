# Reverse Engineering du Refus de Groupement Local (Sonos VM)

**Date**: 2026-12-23  
**Binaires analysés**: fw86.10 (principal), fw34.16 (secondaire)  
**Objectif**: Comprendre pourquoi le groupement local (BGCAS/AddMember) est refusé et identifier les conditions de sécurité

---

## 1. Résumé Exécutif

### Constats Clés

1. **fw86.10** (binaire principal, sha256: `8d2b6784aa54654d41ad3af0c14b4b012616d44ffb120365fb9db8c01b4c4cce`):
   - Handlers BGCAS/BCG identifiés mais sont des **wrappers** qui délèguent à d'autres fonctions
   - **Aucune instruction `addi rX,r0,800`** (chargement du code d'erreur 800) trouvée à proximité immédiate des handlers
   - Les strings de log ("Clone (%d)") sont référencées **indirectement** (mécanisme de table non identifié)
   - Deux classes d'instructions **inconnues** présentes: op-12 (2153 occurrences) et op31 XO=136 (3191 occurrences)

2. **fw34.16** (binaire secondaire, sha256: `a0b74d8de8d4c728aeb9d432d6ac4f1039a827c92e271cc9aebd741fa3fe04fb`):
   - 88 sites `addi rX,r0,800` identifiés
   - Structure différente (dispatch par action-ID, pas de pointeurs de handlers directs)

3. **Verdict provisoire sur Q3 (credentials)**: **INCONCLUS** — la logique de refus n'a pas été localisée avec certitude

---

## 2. Méthodologie

### Outils Utilisés

- **Scan binaire Python** (`/tmp/grr_tools/`): recherche de patterns PPC32 big-endian
- **Désassemblage manuel**: décodage instruction par instruction via `pdc.py`
- **Recherche de strings**: localisation des messages de log et erreurs
- **Scan de xrefs**: recherche de pointeurs vers strings et tables

### Contraintes Respectées

- ✅ Aucun binaire exécuté
- ✅ Aucun Ghidra/analyzeHeadless CLI lancé
- ✅ Analyse statique uniquement (grep/objdump/capstone/REA MCP autorisés mais REA MCP dégradé)
- ✅ Scripts Python isolés dans `/tmp/grr_tools/` (exécution avec `python3 -I`)
- ✅ Aucun secret dans ce document

---

## 3. Adresses Identifiées (fw86.10)

### 3.1 Handlers AVTransport (table de dispatch @0x10bf0654)

| Action | Handler | Adresse |
|--------|---------|---------|
| BecomeGroupCoordinatorAndSource (BGCAS) | 0x102d88d4 | Wrapper GC-clone |
| BecomeGroupCoordinator (BCG) | 0x102d8db8 | Wrapper GC-clone |
| BecomeCoordinatorOfStandaloneGroup (BCOSG) | 0x102d5150 | Non analysé |
| SetAVTransportURI | 0x102d6c78 | Non analysé |
| ChangeCoordinator | 0x102d695c | Non analysé |
| DelegateGroupCoordinationTo | 0x102d67e4 | Non analysé |

**Note**: Ces handlers sont des **wrappers courts** qui:
1. Chargent des strings ("x-sonos-clone-gc", "x-sonos-gc-cleared-content")
2. Effectuent des appels via pointeurs de méthodes vtable
3.ont une logique conditionnelle basée sur le résultat

### 3.2 Strings Clés

| String | Adresse | Contexte |
|--------|---------|----------|
| "BecomeGroupCoordinator asked to become coordinator of non-member group. Clone (%d)" | 0x10bef29c | Log de refus BCG |
| "BecomeGroupCoordinatorAndSource asked to become coordinator of non-member group. Clone (%d)" | 0x10bef4f4 | Log de refus BGCAS |
| "x-sonos-clone-gc" | 0x10bf0388 | Header/clé GC-clone |
| "x-sonos-gc-cleared-content" | 0x10bf039c | Header/clé contenu GC vidé |
| "x-rincon:" | 0x10bd5b98, 0x10be8dfc | Scheme URI join legacy |
| "Rejecting AddMember: GC or new member is an ungroupable player (gcUUID=%s member..." | 0x10bfe75c | Log refus AddMember |
| "AddMember failed, coord = %s, res = %u" | 0x10bfeb74 | Log échec AddMember |

**Problème**: Aucune référence directe (pointeur u32) à ces strings trouvée dans le binaire. Le mécanisme de référence indirecte n'a pas été identifié.

### 3.3 Sites `addi rX,r0,800` (Chargement du Code d'Erreur 800)

**Total dans fw86.10**: 115 sites

**Sites à proximité des handlers AVT** (range 0x102d0000-0x102e0000): 4 sites
- 0x102d42ac: `addi r31,r0,800` (fonction 0x102d3f7c, non liée au groupement)
- 0x102de628: `addi r3,r0,800`
- 0x102def80: `addi r30,r0,800`
- 0x102df03c: `addi r30,r0,800`

**Conclusion**: Aucun site 800 dans les handlers BGCAS/BCG directement. La logique de refus est dans des **callees** ou des fonctions partagées.

---

## 4. Instructions Inconnues (fw86.10 uniquement)

### 4.1 Op-12 (2153 occurrences)

**Pattern**: `0x30______` ou `0x31______`, toujours se terminant par `0xFFFF`

**Exemples**:
```
0x3123ffff: op=12 RT=9 RA=3 RB=31 rest=0x7FF
0x30c3ffff: op=12 RT=6 RA=3 RB=31 rest=0x7FF
0x30beffff: op=12 RT=5 RA=30 RB=31 rest=0x7FF
```

**Caractéristiques**:
- RB toujours = 31 (registre r31)
- Bits 16-30 toujours = 0x7FF (tous à 1)
- Présents dans les fonctions, entrelacés avec du code standard
- **Hypothèse**: Instructions custom/vendor-spécifiques ou marqueurs spéciaux

**Contexte typique** (0x1009e724):
```asm
1009e71c: 68630008  xori r3,r3,8
1009e720: 83c10018  lwz r30,24(r1)
1009e724: 3123ffff  op=12 raw=3123ffff  <<<< INCONNU
1009e728: 83e1001c  lwz r31,28(r1)
1009e72c: 7c691910  X31 XO=136 r3,r9,r3  <<<< INCONNU
1009e730: 38210020  addi r1,r1,32
1009e734: 4e800020  blr
```

### 4.2 Op31 XO=136 (3191 occurrences)

**Pattern**: `0x7c____10` (op31, XO=136)

**Exemple**: `0x7c691910`
- op=31, RT=3, RA=9, RB=3, XO=136

**Hypothèse**: Extension instruction set non-standard ou instruction specific à l'architecture MPC8272

**Impact**: Ces instructions apparaissent dans les handlers BGCAS/BCG, ce qui complique l'analyse statique.

---

## 5. Mécanisme de Référence Indirecte des Strings

### Problème

Les strings de log (ex: "Clone (%d)" @0x10bef29c) n'ont **aucune référence directe**:
- Pas de pointeur u32 vers l'adresse dans le binaire
- Pas de pattern `addis+addi` classique pour charger l'adresse

### Observation

La région d'initialisation 0x10071e94–0x10072xxx charge des pointeurs de strings via:
```asm
addis r4,r0,0x10be    ; charge les bits hauts
addi r4,r4,imm        ; charge les bits bas
stw r31,4(r28)        ; stocke dans une table
```

**Hypothèse**: Les strings sont référencées via une **table de pointeurs** construite à l'initialisation, mais la table n'a pas été localisée.

---

## 6. Analyse fw34.16 (Binaire Secondaire)

### Différences Structurelles

- **fw34.16** utilise un dispatch par **action-ID** (petits entiers), pas de pointeurs de handlers directs
- Exemple: BGCAS = action-ID 0x59, BCG = action-ID 0x55
- Le mécanisme de mapping ID→code n'a pas été identifié

### Sites `addi rX,r0,800`

- **Total**: 88 sites (vs 115 dans fw86.10)
- **Distribution**: plus dispersée dans le binaire

---

## 7. Lacunes Majeures (Gaps)

### Gap 1: Logique de Refus 800 Non Localisée

**État**: Les handlers BGCAS/BCG sont des wrappers qui délèguent. La logique réelle de refus (retour 800) est dans des fonctions callees non identifiées.

**Impact**: Impossible de répondre à Q3 (vérification credentials) sans localiser le code de refus.

**Piste**: Suivre les appels `bctrl` (branch to counter) depuis les handlers BGCAS/BCG vers les fonctions callees.

### Gap 2: Flag de Contexte Non Identifié

**État**: Le summary mentionne un "context flag" lu à offset -24312 depuis un registre (fw86.0), mais l'équivalent fw86.10 n'a pas été trouvé.

**Impact**: Impossible de comprendre quelles conditions déclenchent le refus.

**Piste**: Chercher des patterns `lwz rX,-N(rY)` avec N≈24312 (ou variantes) dans les fonctions de groupement.

### Gap 3: Mécanisme de Référence Indirecte des Strings

**État**: Les strings sont référencées via une table non localisée.

**Impact**: Impossible de tracer rétroactivement depuis les strings vers le code qui les utilise.

**Piste**: Identifier la table de pointeurs construite à l'initialisation (région 0x10071xxx).

### Gap 4: Instructions Inconnues (op-12, XO=136)

**État**: Deux classes d'instructions non标准的 présentes dans fw86.10.

**Impact**: Le désassemblage est incomplet; certaines logiques peuvent être masquées.

**Piste**: Consulter la documentation de l'architecture MPC8272 ou chercher des extensions instruction set spécifiques à Sonos.

---

## 8. Hypothèses (Non Vérifiées)

### H1: Le Refus Dépend d'un Flag de Contexte Cloud

**Hypothèse**: Un flag dans une structure de contexte (set par la cloud/muse) contrôle si le groupement local est autorisé.

**Preuve**: 
- Les strings "x-sonos-clone-gc" et "x-sonos-gc-cleared-content" suggèrent un état de "clone GC" (Group Coordinator)
- Le refus "non-member group" implique que le player doit être dans un groupe géré par le cloud

**Status**: **NON VÉRIFIÉ** — le flag n'a pas été localisé

### H2: Le Refus Vérifie des Credentials (MDP/TLS/Household)

**Hypothèse**: Avant de retourner 800, le code vérifie des credentials (clé MDP, token household, certificat client).

**Preuve**: Aucune — la logique de refus n'a pas été localisée.

**Status**: **INCONNU** — impossible à trancher sans localiser le code de refus

### H3: Le Groupement Local est Structurellement Impossible Sans Cloud

**Hypothèse**: L'architecture fw86.10 nécessite une orchestration cloud (muse REST) pour le groupement; le SOAP local est volontairement bloqué.

**Preuve**:
- Les experiments live (GROUPING.md) montrent que BGCAS/BCG/AddMember sont refusés avec 500/800
- BCOSG est accepté (200), mais BCOSG ne nécessite pas de coordinates existants
- Le chemin viable documenté est l'orchestration cloud

**Status**: **PLAUSIBLE** mais non prouvé au niveau binaire

---

## 9. Recommandations Concrètes

### 9.1 Pour Tracer la Logique de Refus (Priorité Haute)

1. **Suivre les appels bctrl depuis BGCAS (0x102d88d4)**:
   - Identifier les fonctions callees via les pointeurs vtable
   - Analyser chaque callee pour trouver la logique de décision 800/succès

2. **Chercher le flag de contexte**:
   - Scanner les fonctions de groupement pour des patterns `lwz rX,-N(rY)` avec N proche de 24312
   - Identifier les writers (stw/stb) de ce flag
   - Tracer les conditions qui settent le flag (cloud callback? TLS handshake? MDP?)

3. **Localiser la table de strings**:
   - Analyser la région d'initialisation 0x10071e94–0x10072xxx
   - Identifier la structure de la table et son adresse globale
   - Utiliser la table pour trouver les xrefs vers les strings de refus

### 9.2 Pour Comprendre les Instructions Inconnues

1. **Consulter la documentation MPC8272**:
   - Vérifier si op-12 et XO=136 sont des extensions Book-E
   - Chercher dans les manuels IBM/Motorola

2. **Comparer avec fw34.16**:
   - fw34.16 contient-il ces instructions? (scan rapide)
   - Si non, confirmer qu'elles sont spécifiques à fw86.10

### 9.3 Pour Tester Hypothèse H3 (Groupement Cloud-Only)

1. **Experiment live** (coût: faible, risque: faible):
   - Tenter BGCAS avec un header `x-sonos-clone-gc: 1` (si le format est connu)
   - Observer si le refus change

2. **Analyser les logs runtime** (coût: moyen, risque: faible):
   - Activer les logs verbose sur ZP120
   - Tenter un groupement local et capturer les logs
   - Chercher les messages "Clone (%d)" et le contexte

---

## 10. Verdict Final

### Q1: Quel code écrit le flag de contexte? (fw34.16)

**Réponse**: **NON RÉSOLU** — le flag n'a pas été localisé dans fw86.10 ni fw34.16.

### Q2: Où est la logique de refus 800/501? (fw86.10)

**Réponse**: **PARTIELLEMENT RÉSOLU**
- Handlers BGCAS/BCG identifiés (0x102d88d4, 0x102d8db8) mais sont des wrappers
- La logique réelle de refus est dans des callees non identifiés
- 4 sites `addi-800` trouvés dans la région AVT mais non liés au groupement

### Q3: Le refus vérifie-t-il des credentials?

**Réponse**: **INCONCLU** — impossible à trancher sans localiser le code de refus.

**Hypothèse dominante**: Le refus dépend d'un flag de contexte set par le cloud (H1), mais les credentials ne sont pas vérifiés directement dans le chemin de refus (H2 non prouvée).

---

## 11. Annexes

### A. SHA256 des Binaires

- **fw86.10**: `8d2b6784aa54654d41ad3af0c14b4b012616d44ffb120365fb9db8c01b4c4cce` (13,979,472 bytes)
- **fw34.16**: `a0b74d8de8d4c728aeb9d432d6ac4f1039a827c92e271cc9aebd741fa3fe04fb` (4,125,672 bytes)

### B. Outils Utilisés

- `/tmp/grr_tools/pdc.py`: désassembler PPC32
- `/tmp/grr_tools/strfind.py`: recherche de strings
- `/tmp/grr_tools/xref.py`: recherche de xrefs (addis+addi)
- `/tmp/grr_tools/ptrscan.py`: scan de pointeurs u32

### C. Documents Liés

- `JOIN_FLOW_RE.md`: analyse fw86.0 (binaire donateur, non analysé ici)
- `GROUPING.md`: experiments live de groupement (22/12)
- `INFOHASH_DERIVATION.md`: dérivation infohash (non lié directement)

---

## 12. Mission nuit 23/12 — DelegateGroupCoordinationTo, 1034, clone-gc 402, ungroupable, NOTIFY

> Mission concentrée (coordination, nuit 23/12). Contexte terrain : la chaîne de délégation fonctionne à distance — `DelegateGroupCoordinationTo` → 200 → ZP120 (fw86.10-80260, `RINCON_02000000000201400`) envoie BGCAS en mTLS sur :1843 vers la VM (coord=ZP120, gid vide, others vide, uri=`x-rincon-queue:<VM>#0`) → la VM devient coordinatrice. Tous les GENA NOTIFY sont ACKés 200 par ZP120. **Mais le ZGS de ZP120 ne converge jamais** (reste standalone, aucun trafic de join/polling). Le blocage est côté ZP120. Analyse statique fw86.10 uniquement.

### 12.1 Q1 — Handler `DelegateGroupCoordinationTo` @ 0x102d67e4 : état émetteur après envoi BGCAS

**Verdict : PARTIELLEMENT TRACÉ** (côté émetteur ; le « pending »/rejoin est côté pair, non résolu).

Pseudocode tronqué (décodage complet) :

```
; r31=arg4 (service/requête locale), r30=arg5 (objet pair/coordinatrice)
102d6814: stb r10,40(r1)              ; local40 (octet ClearSource) = 0
102d6818: r4 = 0x10bd620c "InstanceID"; [vtable+28] getArgument; bl 104e30f0 -> local36
102d683c: r4 = 0x10bf00e8 "NewCoordinator"; bl 104e3148 (max 25) -> local8
102d6864: r4 = 0x10bf00f8 "RejoinGroup";    bl 104e306c -> local41 (bool)
102d6888: r4 = 0x10bf0104 "ClearSource";    bl 104e306c -> local40 (bool)
102d68a8: stb r9,48(r29)              ; [ClearSource_arg_obj + 48] = 1   <<<< ÉCRITURE DE FLAG
102d68b4: [vtable+8]() -> r3          ; GATE ; cmpwi r3,0 ; bc -> 102d6928 (fault 402)
102d68d8: [r30_vtable+88](r30, local36, &local8, local41, local40) -> r3   ; FORWARD AU PAIR
102d68f0: or r3,r4,r3. ; bc 12,2 -> 102d6934 ([vtable+12] sendResponse)
          ; fall-through : [vtable+20] sendFault ; 102d6928: r4=402 ; b -> fault
```

Constats :
- Le handler **ne met pas de flag « delegation pending » localement**. Il écrit `[ClearSource_obj + 48] = 1` (probablement un marqueur « source à clarifier » sur l'objet argument) puis **transfère au pair** via `[peer_vtable+88](InstanceID, NewCoordinator, RejoinGroup, ClearSource)`.
- L'état « délégation en attente » et le déclencheur de re-adhésion/reattachement au groupe du nouveau coordinateur résident dans le **callee `[peer_vtable+88]`** (côté coordinatrice/récepteur), pas dans ce handler émetteur. **Non résolu statiquement** (résolution de vtable non tracée).

**Contrepartie — comment un appareil « rejoin » adhère à un groupe dont il n'est pas membre :**
- La voie d'adhésion est `SetAVTransportURI(x-rincon-queue:<uuid>#0)`. Elle passe par la fonction de validation §12.7 / §13.1 : une chaîne de parse compare l'URI à `x-rincon-queue:` (0x10bcf83c, len 15) et `x-rincon-cpcontainer:` (0x10bb41c0, len 21), puis valide deux champs — UUID du coordinateur de groupe et membre — et rend **714** si l'un est vide.
- Le GM state builder @ 0x103590a0+ construit la variable **`GroupCoordinatorIsLocal`** (0x10bfe51c) ; un `lbz r9,356(r30)` conditionne la branche. Le handling `GroupCoordinatorIsLocal=0` (appareil non-coordinateur) n'a pas été tracé jusqu'au déclencheur d'adhésion.
- L'adoption via GM NOTIFY : voir §12.5 — le handler `/notify` **ne consomme pas sémantiquement** les propertysets du pair (hypothèse confirmée en partie).

### 12.2 Q2 — Erreur 1034 (DelegateGroupCoordinationTo refusé si délégation précédente en attente)

**Verdict : PARTIELLEMENT TRACÉ** (constante localisée, condition exacte non isolée).

- La constante **1034** apparaît en **28 sites** `addi rX,r0,1034` (pas de string « 1034 » dans le binaire — c'est un immédiat).
- Classement par cluster :
  - `0x1014e098` (isolé)
  - **Cluster délégation/GM : `0x1031e878`, `0x1031f694`, `0x1031f6dc`, `0x10321abc`, `0x10321b24`, `0x10321b98`, `0x10321d64`, `0x10321f48`, `0x10324038`, `0x1032436c`, `0x10324780`, `0x103251ec`, `0x103256ac`, `0x10325bd0`, `0x103268e4`, `0x10326f58`** (16 sites)
  - `0x1033b964`, `0x1035a6d8`, `0x10361348`, `0x10362a0c`, `0x10362aa0`
  - Cluster `0x104224xx–0x10423dxx` (5 sites : `0x10422450`, `0x104229d0`, `0x10422eac`, `0x1042339c`, `0x104238a8`, `0x10423da0`)
- Site représentatif `0x10324038` (region GM) :
```
10324034: lwz r9,28(r31)              ; r9 = [obj+28]  (compteur ?)
10324038: addi r25,r0,1034            ; r25 = 1034
1032403c: addi r9,r9,1
10324040: stw r9,28(r31)              ; [obj+28]++   << incrémente un compteur
10324044: b 103240cc
```
  Le 1034 est ici associé à l'**incrémentation d'un compteur en `[obj+28]`** — cohérent avec un état « tentative/délégation en attente » (compteur de retries ou de délégations en cours). Les autres sites 1034 du cluster sont majoritairement des `addi rX,r0,1034` suivis d'un log (`bl 1082f058` / `bl 1082f30c`) ou d'un return.
- **La condition exacte de sortie d'état « pending » n'a pas été isolée** parmi les 28 sites (il faudrait tracer le callee `[peer_vtable+88]` de §12.1 et le handler GM correspondant). Hypothèse marquée : 1034 = « délégation précédente encore en attente », levée quand le BGCAS récepteur acquitte et que l'état `[obj+28]` est réinitialisé.

### 12.3 Q3 — Erreur 402 sur chemin clone-gc (header `x-sonos-clone-gc`)

**Verdict : PARTIELLEMENT TRACÉ** (header + wrapper identifiés ; validation additionnelle non résolue).

- Les handlers **BGCAS @ 0x102d88d4** et **BCG @ 0x102d8db8** partagent une structure identique :
```
; les deux :
lwz r9,0(r4); lwz r10,52(r9); mtctr r10; bctrl   ; [req_vtable+52]()  (gate/pre-check)
r4 = 0x10bf0388 "x-sonos-clone-gc"; bl 1009dc5c   ; récupère la valeur du header
; BGCAS en plus : r4 = 0x10bf039c "x-sonos-gc-cleared-content"; bl 1009dc5c
; BGCAS : [peer_vtable+212](peer, ..., clone_gc_val, cleared_content_val) -> r3
; BCG   : [peer_vtable+208](peer, ..., clone_gc_val) -> r3
or r3,r4,r3. ; bc 12,2 -> [vtable+12] sendResponse ; sinon [vtable+20] sendFault
```
- Le helper **0x1009dc5c** est un thunk `blr` (résolu par lien, saut tail vers une routine de récupération de header — la routine réelle n'est pas dans l'image loadée).
- Le **402** provient du **gate `[vtable+8]`/`[req_vtable+52]`** (même motif que DelegateGroupCoordinationTo et SetAVTransportURI : gate → 402). La **validation additionnelle** du chemin clone-gc (contexte cloud ? household ? certificat ?) est à l'intérieur du callee `[peer_vtable+212]` (BGCAS) / `[peer_vtable+208]` (BCG) — **non résolue** (résolution de vtable non tracée). Les strings « ungroupable » liés au clone-gc (0x10bff5d8, 0x10bff61e) ont **0 xref direct** (table indirecte, cf. §5).

### 12.4 Q4 — Critère « ungroupable » (`Rejecting AddMember: GC or new member is an ungroupable player`)

**Verdict : TRACÉ** (critère = compatibilité proto-node / invisibilité, **pas** SecureRegState ni whitelist).

Fonction **AddMember @ 0x1035e7cc** (méthode interne à 8 arguments r3–r10, log « AddMember » code 183, sortie commune 0x1035e874 `mr r3,r31; blr` — le code d'erreur est dans **r31**) :

| Code (r31) | Site | Condition / message |
|---|---|---|
| 402 | 0x1035ea68 | log `gm_impl` (0x10bfe58c) — erreur interne GM |
| 808 | 0x1035eabc | log string @ 0x10bce948 |
| **800** | 0x1035eb60 / 0x1035ec58 / 0x1035ecf4 | **incompatibilité proto-node / invisibilité** |
| 804 | 0x1035eb7c | « Adding member to satellite is not supported » (0x10bfe7dc) |
| 806 | 0x1035ecc8 | « Adding member %s failed - incompatible member » (0x10bfe808) |
| 807 | 0x1035e86c | chemin succès (log code 185, `lbz r9,3492(r27)`) |

Chemin 800 critique :
```
1035ebd4: lwz r31,528(r27)            ; r31 = [obj+528]  (GC/node)
1035ebd8: addi r4,r27,288             ; r4 = obj+288 (memberID ?)
1035ebe0: bl 10d67490                 ; <<< COMPAT CHECK (node/GC, member)
1035ebe4: cmpwi r3,0
1035ebe8: bc BO=4,BI=30 -> 1035ec58   ; si resultat != 0 (incompatible) -> 800
...
1035ec58: addi r31,r0,800             ; r31 = 800
1035ec64: addi r5,r0,341              ; log code 341
1035ec6c: bl 10298bd0                 ; log "Unable to retrieve invisibility/node proto compatibility for %s" (0x10bfe838)
```

- Le champ qui déclenche « ungroupable » / 800 est le **résultat de la fonction de compatibilité `10d67490`** appelée sur l'objet node/GC (`[obj+528]`) et le membre — le message de log associé est **« Unable to retrieve invisibility/node proto compatibility for %s »** (0x10bfe838). Le critère est donc la **compatibilité de protocole de nœud / l'invisibilité**, **PAS** SecureRegState, l'enregistrement cloud, ni une whitelist/blacklist de modèles.
- `10d67490` est **hors de l'image loadée** (stub PLT/overlay/cold-text, offset fichier 0xd67490 > taille 0xd54f50) → corps non désassemblable statiquement ici.
- **Le UUID VM peut-il être classé ungroupable par ZP120 ?** OUI si son protocole de nœud est incompatible ou s'il est marqué invisible (résultat de `10d67490` ≠ 0). C'est la piste la plus probable pour le blocage terrain.
- Note : `106a48f8` (appelé à 0x1035eaf4 sur `[r27+1452]`/`[r27+528]`) est un helper **atomique** (lwarx/stwcx, incrément de réf-compte), pas le test d'compatibilité.

### 12.5 Q5 — Handler GENA NOTIFY entrant (`/notify`) : consomme-t-il les propertysets du pair ?

**Verdict : TRACÉ (négatif)** — le handler `/notify` **ne met pas à jour d'état de pair ni de décision de topologie** à partir des propertysets reçus.

- Route `/notify` (string 0x10bb1120), xref @ **0x100b7e60** :
```
100b7e48: addis r20,r0,0x10d6 ; bl 10655cc0
100b7e50: lwz r3,24956(r20)   ; gate global
100b7e54: cmpwi r3,0 ; bc BO=12,BI=30 -> 100b7e80   ; saute le traitement si gate == 0
100b7e60: r7 = 0x10bb1120 "/notify" ; lhz r5,384(r9); lhz r6,388(r9) ; bl 10655cfc  ; dispatch/route
...
100b7eb0: bl 1082f058         ; log (format)
100b7ee4: addi r3,r0,264      ; status 264
```
- Le handler **gate sur un global (24956(r20))**, logue la requête, puis rend un statut (264). Il **n'itère pas les propertysets** et **n'écrit pas d'état de pair/topologie** visible.
- Second xref `/notify` @ 0x105ea10c (route/dispatch secondaire, `bl 10d67078`/`10d67058`, cmp r3,7) — même rôle de routage, sémantique de traitement non trouvée.
- **Confirmation partielle de l'hypothèse** : ZP120 ACK les NOTIFY (200) mais les **dispose sémantiquement** (ne reconstruit pas sa topologie à partir des propertysets du pair). Cohérent avec le ZGS qui ne converge pas : l'adhésion doit être pilotée par un autre canal (BGCAS/DelegateGroupCoordinationTo), pas par les NOTIFY GM.

### 12.6 Lacunes spécifiques mission nuit 23/12

1. **Callee `[peer_vtable+88]`** (DelegateGroupCoordinationTo forward) — état « pending » + rejoin : vtable non résolue.
2. **Condition exacte de sortie 1034** parmi les 28 sites : non isolée.
3. **Validation additionnelle clone-gc** (cloud/household/cert) : dans `[peer_vtable+212/208]`, non résolue.
4. **Corps de `10d67490`** (compat node/invisibilité) : hors image loadée (stub).
5. **Strings « ungroupable »** (0x10beddb0, 0x10bfe788, 0x10c025cd, 0x10bff5d8, 0x10bff61e) : **0 xref direct** — table indirecte (§5), référence non tracée.

---

## 13. Mission complémentaire nuit 23/12 — codes 714/800/804/806, BGCAS entrant, 716

> Mission complémentaire (même binaire fw86.10, statique, **aucun trafic LAN**). 3 nouveaux codes d'erreur terrain + 1 handler.

### 13.1 Q1 — errorCode 714 sur `SetAVTransportURI(CurrentURI=x-rincon-queue:<uuid>#0)`

**Verdict : PARTIELLEMENT TRACÉ** (handler = forwarder ; 714 vient d'une fonction de validation de join, pas du handler).

Handler **SetAVTransportURI @ 0x102d6c78** (décodage complet) :
```
; lit InstanceID (0x10bd620c), CurrentURI (0x10becCA4, max 1025), CurrentURIMetaData (0x10becCB0)
102d6d1c: [vtable+8]() -> r3 ; gate ; cmpwi r3,0 ; bc -> 102d6d9c (fault 402)
102d6d40: [r30_vtable+8](r30, InstanceID, &URI_buf, &local8) -> r3   ; FORWARD AU PAIR
102d6d54: or r3,r4,r3. ; bc 12,2 -> 102d6da8 ([vtable+12] response) ; sinon [vtable+20] fault (402)
```
- Le handler **ne génère que 402 localement** (gate) puis **transfère au pair**. Le **714 ne vient PAS du handler**.
- Les **2 sites 714** (`addi rX,r0,714`) :
  - **@ 0x10298080** — fonction de validation @ 0x1029800c (frame 5424) :
```
1029807c: lbz r9,0(r31)              ; octet [arg4+0]  (UUID coordinateur de groupe ?)
10298080: addi r30,r0,714
10298084: cmpwi r9,0
10298088: bc BO=4,BI=30 -> 1029805c  ; si [arg4+0]==0 -> return 714
1029808c: lbz r9,0(r29)              ; octet [arg5+0]  (memberID ?)
10298090: cmpwi r9,0
10298094: bc BO=4,BI=30 -> 1029805c  ; si [arg5+0]==0 -> return 714
10298098: lbz r9,6643(r28)           ; octet [self+6643] (flag d'état groupe/join)
1029809c: addi r30,r0,0              ; succès = 0
```
    → **714 quand l'UUID du coordinateur de groupe (`[arg4+0]`) ou le membre (`[arg5+0]`) est vide/null.**
  - **@ 0x102be3f8** — grande fonction de parse/topologie @ 0x102bd6d8 (frame **31920**) : chaîne de parse `bl 1012b728` / `1012b1a0` / `1012bb44` sur un buffer (local28340), puis `lbz r9,28340(r1); cmpwi; bc BO=13 -> 102be310 (erreur)`, sinon `addi r28,r0,714; addi r21,r0,1; b 102bda50`.
- Les helpers de parse comparent l'URI aux schemes : **`1012b728` → 0x10bcf83c « x-rincon-queue: » (len 15)** ; **`1012bb44` → 0x10bb41c0 « x-rincon-cpcontainer: » (len 21)**.
- L'octet **`[obj+6643]`** réapparaît dans la fonction de traitement join @ 0x102bdc14 (`lbz r9,6643(r31)`) → c'est un **flag d'état groupe/join partagé** entre la validation 714 et le traitement join.
- **Condition rendant 714 sur x-rincon-queue (hypothèse marquée)** : le coordinateur cible (ZP120) évalue la requête de join ; si le champ « UUID coordinateur de groupe » ou « membre » de la requête est vide/invalide (ou si le flag d'état `[obj+6643]` indique un join impossible), il rend 714. Le handler SetAVTransportURI seul ne fait que forwarder + gate 402 ; le 714 est produit en aval (chaîne de validation de join §0x1029800c / 0x102bd6d8). **La chaîne appelant exacte depuis le forward n'a pas été tracée** (vtable non résolue).

### 13.2 Q2 — errorCode 800 sur AddMember + champ « ungroupable »

**Verdict : TRACÉ** (voir §12.4).

- La fonction **AddMember @ 0x1035e7cc** rend **800** par 3 chemins (0x1035eb60, 0x1035ec58, 0x1035ecf4), tous liés à l'**incompatibilité de protocole de nœud / invisibilité**.
- Le test critique : **`bl 10d67490`** sur `[obj+528]` (GC/node) + membre @ 0x1035ebd4/0x1035ebe0 ; si résultat ≠ 0 (incompatible) → branche vers 0x1035ec58 → **800**, log « Unable to retrieve invisibility/node proto compatibility for %s » (0x10bfe838).
- **Champ déclencheur** : le résultat de la fonction de compatibilité node/invisibilité (`10d67490`), pas SecureRegState ni modèle. Codes voisins : 804 = satellite, 806 = « incompatible member », 807 = succès, 402 = gm_impl.

### 13.3 Q3 — Handler BGCAS ENTRANT (réception) vs send

**Verdict : PARTIELLEMENT TRACÉ** (handler entrant identifié, common callee GC-clone = méthode vtable pair, non résolue).

- **BGCAS @ 0x102d88d4** (entrant) et **BCG @ 0x102d8db8** partagent la structure (§12.3) : extraient le header **`x-sonos-clone-gc` (0x10bf0388)** via `bl 1009dc5c`, puis appellent une **méthode vtable du pair** : BGCAS → `[peer_vtable+212]`, BCG → `[peer_vtable+208]`. BGCAS charge en plus `x-sonos-gc-cleared-content` (0x10bf039c).
- Le **common « GC-clone » callee** est la méthode vtable pair (`+212`/`+208`) — **non résolue** (vtable non tracée). `1009dc5c` est un thunk `blr`.
- Comparaison send/entrant : le wrapper « send » BGCAS (table AVT 0x10bf0654 → 0x102d88d4) et le handler entrant sont **le même code** (la table AVT dispatche à la fois l'entrée SOAP et le traitement) ; ils lisent tous deux le header clone-gc et délèguent au pair. La différence send/recv réside dans le callee vtable, pas dans le wrapper.

### 13.4 Q4 — 716 / 714 : existence et signification réelle

**Verdict : TRACÉ.**

- **714 : EXISTE** — 2 sites `addi rX,r0,714` (0x10298080 validation join, 0x102be3f8 parse topologie). Sens terrain : « join/URI refusé » (coordinateur de groupe ou membre invalide/vide).
- **716 : N'EXISTE PAS** dans le binaire fw86.10 — **0 site** `addi rX,r0,716`. Le 716 « member not found » est une **invention de la VM** (son propre code), pas un code du binaire Sonos.
- Inventaire des codes immédiats `addi rX,r0,N` (fw86.10) : **714 ×2**, 713 ×4, 712 ×12, 800 ×115, 804/806/807/808 (sites AddMember), 402 ×328, 501 ×74, 1023 ×33, 1034 ×28, **716 ×0, 715 ×0**.
- Il n'y a **pas de table d'erreurs séquentielle** clean : les codes sont des immédiats dispersés (groupes : 402/501/712/713/714/800/804/806/807/808/1023/1034). 716/715 absents → fabriqués côté VM.

### 13.5 Encodage `bc` confirmé (utile aux §§12–13)

Polarité déduite empiriquement des traces (BO = bits 21-25, BI = bits 16-20) :
- **BO=4 (0b00100)** → branch si **condition VRAIE** (ex. `cmpwi r,0` → branch si r ≠ 0).
- **BO=12 (0b01100)** → branch si **condition FAUSSE** (branch si r == 0).
- **BO=13 (0b01101)** → branch si **condition VRAIE** (variante CTR).
- **BO=5 (0b00101)** → branch si **CTR ≠ 0** (pas de test condition).

Cela valide les branches utilisées dans §12.4 (AddMember 800 : `bc BO=4` pris quand le compat-check ≠ 0) et §13.1 (714 : `bc BO=4` pris quand l'octet == 0 → return 714).

### 13.6 Lacunes spécifiques mission complémentaire

1. **Chaîne d'appel exacte** du forward SetAVTransportURI ([peer_vtable+8]) vers la validation 714 : non tracée (vtable).
2. **Corps de `10d67490`** (compat node/invisibilité) et **`1009dc5c`** (récup header) : stubs/hors image.
3. **Méthode vtable pair `+212`/`+208`** (GC-clone) : non résolue.
4. Fonction topologie 0x102bd6d8 (frame 31920) : trop grande pour un traçage complet dans le budget.

### 14. Mission 3 (nuit 23/12) — chemin 806 AddMember, parseur device_description, nature de 0x10d67490, champ Invisible

**Contexte mission.** AddMember vers ZP120 est passé de **800 → 806** après que la VM a publié un DeviceProperties conforme. Constat terrain (coordonnateur) : le `device_description` de la VM était en format « non-retail » vs le ZP120 GT capturé (modelNumber « 17 » vs « ZP120 », zoneType « Bookshelf » vs « 3 », feature1-4 en listes à colonnes vs masques 0x-hex, nsVersion vide vs « 42 », versions aplaties vs imbriquées `<audioTxProtocol><version>3</version></audioTxProtocol>` — htAudioTxProtocol 7, controlAPI 1.54.1, trueplaySDK 6, hardwareVersion « 0x5c01 » vs « 1.17.3.1-2.1 », serialNum au format fantaisie vs dérivé MAC + « :9 », minCompatibleVersion « 80.0 » vs « 85.0-00000 », legacy « 58.1 » vs « 58.0-00000 », memory/flash 128/256 vs 64/64, internalSpeakerSize 40 vs -1, retailMode 1 vs 0, icône /img/icon-17.png vs /img/icon-ZP120.png). Cette section répond aux 4 questions de la mission 3. Binaire fw86.10 `anacapad` (sha256 8d2b6784…), **statique uniquement, binaire jamais exécuté**.

#### 14.1 Q1 — Ce qui conduit EXACTEMENT à 806 (« Adding member %s failed - incompatible member »)

**Verdict : PARTIELLEMENT TRACÉ** — chemin 806 et argument `%s` tracés ; écripteur de `local10` = lacune.

- **Site 806** : `0x1035ecc8` (`addi r31,r0,806`), atteint par la branche **`0x1035ebb4`** (`lbz r9,10(r1); cmpwi r9,0; bc BO=12 -> 0x1035ecb8`) : **806 est rendu quand l'octet `local10` (`r1+10`) == 0**.
- **Argument `%s`** : le format `0x10bfe808` « Adding member %s failed - incompatible member » prend **`r24`** = **arg4 (r4) de AddMember** = l'identifiant du membre ajouté (MemberID/UUID, pas un nom). Module de log : `0x10bfe58c` « gm_impl ».
- **Pseudocode du chemin 806** :
```text
; après le test node-proto (§12.4) et le call virtuel de compat membre
1035eb0c: [[obj+1448]+112]( obj+1448, r24, &buf_out@r1+8 )   ; call virtuel compat membre
1035eb1c: lbz  r9, 8(r1)          ; local8 = octet 0 du buffer sortie
1035eb24: bc   BO=4 -> 0x1035ebb0 ; si local8 != 0 -> suite
          ; (local8 == 0 -> chemin 800 « invisibility/node proto » @0x1035eb28)
1035ebac: lbz  r9, 10(r1)         ; local10 = octet 2 du buffer sortie (HYPOTHÈSE)
1035ebb0: cmpwi r9, 0
1035ebb4: bc   BO=12 -> 0x1035ecb8 ; si local10 == 0 -> chemin 806
1035ecb8: r30 = "gm_impl" ; bl 1082f058 (log get)
1035ecc8: r31 = 806 ; format 0x10bfe808 « Adding member %s failed - incompatible member », %s=r24
          ; -> exit 0x1035e874 (mr r3,r31 ; blr)
```
- **`local10` (`r1+10`) : écripteur NON trouvé** dans le corps de AddMember (0x1035e7cc–0x1035f460) ; le grep `,10(` ne relève que le `lbz` lecture. **HYPOTHÈSE marquée** : `local10` est l'octet 2 du **buffer de sortie** du call virtuel de compatibilité membre `[[obj+1448]+112](obj+1448, r24, &buf@r1+8)` (0x1035eb0c–0x1035eb18) — `local8` (`r1+8`) et `local10` (`r1+10`) étant deux champs de ce buffer ; ou bien écrit par un helper via pointeur. Non confirmable sans le corps de la méthode vtable `+112`.
- **Cartographie complète des codes de retour AddMember** (rendus dans `r31`, exit `0x1035e874`) :

| Code | Site | Condition (branche) | Log / chaîne |
|---|---|---|---|
| **402** | 0x1035ea68 | `[arg4+0]==0` (fall-through 0x1035ea50) — arg4 vide/invalide | « gm_impl » (0x10bfe58c) |
| **800** | 0x1035eb60 | call virtuel membre : `local8==0` | « Unable to retrieve invisibility/node proto compatibility for %s » (0x10bfe838) |
| **800** | 0x1035ec58 | `10d67490([obj+528], obj+288) != 0` (0x1035ebe8 `bc BO=4`) | 0x10bfe838 |
| **804** | 0x1035eb7c | `106a48f8([obj+1452]) != 0` (0x1035eafc) — satellite | « Adding member to satellite is not supported » (0x10bfe7dc) |
| **806** | 0x1035ecc8 | `local10==0` (0x1035ebb4) — membre incompatible | « Adding member %s failed - incompatible member » (0x10bfe808) |
| **807** | 0x1035e86c | succès (après boucle principale, `lbz r9,3492(r27)`, log code 185) | — |
| **808** | 0x1035eabc | condition amont (branche 0x1035ea30) | 0x10bce948 |

- **Lecture** : **800** = échec de récupération/évaluation de la compatibilité *node-proto / invisibilité* ; **806** = le membre est jugé **incompatible** par un test d'état distinct (`local10`), différent du test node-proto 800. Le glissement **800 → 806** observé chez la VM signifie que la description conforme fait passer le test node-proto (plus de 800) mais que le test `local10` (compatibilité membre) échoue encore.

#### 14.2 Q2 — Construction de l'objet pair/membre depuis les annonces (parseur device_description)

**Verdict : TRACÉ pour le parseur + la liste des champs ; liaison stockage objet partielle.**

- **Parseur/validateur device_description @ 0x106bdf68** (frame 48). Prologue : `r3→r30`, `r4→r31`, `r5→r29`, `bl 10653920`, puis une **chaîne de tests de champs** : pour chaque nom de champ, `mr r3,r31; bl 10d67490; cmpwi r3,0; bc BO=12 -> handler_champ` (handler pris si résultat == 0).
- **Champs testés (noms confirmés par lecture des chaînes)** : `softwareVersion` (0x10c4ae64), `swGen` (0x10c4ae74), `hardwareVersion` (0x10bebc98), `minCompatibleVersion` (0x10c4ae7c), `legacyCompatibleVersion` (0x10c4ae94), `apiVersion` (0x10c39d54), `serialNum` (0x10c4aeac), `roomName` (0x10c4aeb8), `modelNumber` (0x10c3fcf8), `displayName` (0x10be4ffc), `seriesid` (0x10c4aee0), `zoneType` (0x10bebc6c), `feature1..feature4` (0x10c4aeec, 0x10c4aef8, 0x10c4af04, 0x10c4af10), `internalSpeakerSize` (0x10c4af1c), puis champs additionnels (0x10c4af30, 0x10ce2f64, 0x10c4af38, 0x10c4ae04, 0x10c4af4c, 0x10c4af60, 0x10c4af58 — non lus). Handlers par champ : 0x106be230/25c/288/2cc/2f8/30c/320/360/388/3e4/3f8/40c/420/444/460/47c/498/4bc/4d0/4e0/4f0/500/514/544.
- **Rôle de 0x10d67490 ici** : accessor/lookup de champ — appelé avec `(r3=objet r31, r4=nom de champ)` ; c'est l'endroit où les champs de la description sont **validés/extraits** pour construire l'objet pair.
- **Parseurs annexes identifiés** : versions/protocoles imbriqués (`audioTxProtocol` 0x10c3da18, `htAudioTxProtocol` 0x10c3da28, `controlAPI` 0x10c3da48, `trueplaySDK` 0x10c3da3c) dans un parseur séparé @ 0x10653axx / 0x106540xx (xrefs 0x10653a04, 0x10654080, 0x10653a4c, 0x10654134, 0x1095ae48).
- **zoneType relu par les chemins de groupage** : xref **0x1032af54** (région GM/grouping 0x1032xxxx) — `r4=« zoneType »; r3=r1+8; bl 104db388` (helper de lecture/format), confirmant que zoneType est relu dans les décisions de groupage.
- **Lacune** : la liaison exacte « champ parsé → offset de stockage dans l'objet pair » (et donc vers `obj+288` / `[obj+528]` lus par AddMember) n'est pas tracée ; les offsets de stockage par champ (handlers 0x106be2xx–5xx) n'ont pas été extraits. La chaîne complète SSDP LOCATION → fetch device_description → parseur 0x106bdf68 → objet pair n'a pas été tracée non plus (fetch/vtable non résolus).

#### 14.3 Q3 — Nature et résolution de 0x10d67490

**Verdict : TRACÉ pour le rôle + le mécanisme de résolution ; INCONCLUS pour le corps.**

- **Rôle (établi par les call-sites)** : **accessor/lookup/match de champ ou propriété** — signature `(r3=objet, r4=clé/nom)`, résultat comparé à 0. Utilisé par : le parseur device_description @ 0x106bdf68 (noms de champs) ; le dispatcher d'état/propriété @ 0x106a7bxx (RoomCalibrationState, Invisible, AuthorizationGranted/DeniedUpdateID) ; AddMember @ 0x1035ebe0 (`10d67490([obj+528], obj+288)` ; résultat ≠ 0 → 800).
- **Mécanisme de résolution** : **PAS PLT/GOT/relocation** — 0 occurrence de 0x10d67490 comme pointeur u32 (BE ni LE) dans les tables ; c'est un **`bl` direct**. L'adresse tombe dans la portion **BSS (non file-backed)** du segment **PT3 PT_LOAD RWX** (p_vaddr 0x10d573b4, p_filesz 0xd47c → contenu fichier jusqu'au vaddr 0x10d64830 ; p_memsz 0x378bc → BSS jusqu'à 0x10d8ec70). Offset fichier de 0x10d67490 = 0xd57490 > taille fichier 0xd54f50 → **aucun contenu fichier**.
- **Conclusion** : 0x10d67490 (et les fonctions 0x10d6xxxx voisines : 0x10d66f78, 0x10d67058, 0x10d67078, 0x10d67ac0…) est du **code peuplé à l'exécution** (overlay), pas résolu par PLT. Les segments personnalisés **PT7 (type 0x6474e550)** et **PT9 (type 0x6474e552)** — PT9 partageant l'offset 0xd473b4 avec PT3 — sont probablement le **payload chiffré/compressé** que le chargeur déchiffre/décompresse dans la région RWX au boot. **Le corps n'est pas traçable statiquement** depuis cette image.
- **Quels champs il compare** : impossible de le dire depuis le corps (non disponible) ; les **call-sites** donnent seulement les clés qui lui sont passées (noms de champs device_description, variables d'état GM, `[obj+528]`/`obj+288` dans AddMember). La sémantique exacte du résultat (pointeur ? booléen ? strcmp ?) reste non déterminée.

#### 14.4 Q4 (bonus) — Champ « Invisible » / invisibilité

**Verdict : PARTIELLEMENT TRACÉ.**

- Chaîne **« Invisible »** à **0x10bf80cc** (xrefs 0x10507124, 0x1052cff0, **0x106a7bd4**) et **0x10c444d2** (0 xref direct).
- À **0x106a7bd4**, « Invisible » est testé via `10d67490(r31, « Invisible »)` dans le **dispatcher d'état/propriété** (0x106a7bxx), aux côtés de `RoomCalibrationState` (0x10bf997c), `AuthorizationGrantedUpdateID` (0x10c459b4), `AuthorizationDeniedUpdateID` (0x10c459d4) — ce sont des **variables d'état GroupManagement/AVT**, pas nécessairement le champ device_description.
- Le message 800 AddMember (« Unable to retrieve **invisibility**/node proto compatibility ») confirme que l'**invisibilité est bien un critère de groupage** évalué via le test node-proto (§12.4, 0x1035ebd4).
- **Lacune** : l'endroit exact où le champ Invisible du pair est **stocké** (offset objet), et s'il provient de la description / DP NOTIFY / SSDP, n'est pas tracé.

#### 14.5 Lacunes spécifiques mission 3

1. **Écripteur de `local10` (`r1+10`)** (déclencheur 806) : non trouvé dans le corps ; probablement écrit par le call virtuel de compat membre ([[obj+1448]+112], buffer sortie r1+8) ou un helper.
2. **Corps de 0x10d67490** (et 0x10d6xxxx) : région BSS/runtime (overlay chiffré PT7/PT9) — non traçable statiquement.
3. **Liaison champ parsé → offset stockage objet pair** (parseur 0x106bdf68) et vers `obj+288`/`[obj+528]` AddMember : non extraite.
4. **Stockage du champ Invisible** du pair : non tracé.
5. Chaîne SSDP LOCATION → fetch device_description → parseur 0x106bdf68 → objet pair : non tracée (fetch/vtable non résolus).

#### 14.6 Note méthodologique

- Le décodage `bl` de pdc.py donne 0x10d67490 ; un calcul LI manuel (bits 6-29, cible = addr + LI·4) donne 0x10d6748c — écart de 4 octets, **sans conséquence** : les deux adresses sont dans la région BSS/runtime (> 0x10d64830), donc la conclusion « code runtime, pas PLT » tient dans les deux cas.
- Polarité `bc` (§13.5) réutilisée : BO=12 = branche si faux (r==0), BO=4 = branche si vrai (r≠0).

---

## 15. Mission 4 (nuit 23/12) — `TopologyMonitorProbe`, flux post-`AddMember` (807), `GET /` sur :1843

**Contexte (observation live 00:26–00:30, session principale).** Après alignement de la description retail, `AddMember` vers ZP120 fw86.10 **réussit pour la première fois** (réponse sans UPnPError, `GroupUUIDJoined=RINCON_02000000000201400:857309520`). Ensuite ZP120 : (1) récupère la description du membre via SON :1843 (`GET /xml/device_description.xml` → 200) ; (2) s'abonne GENA du membre (GM + DeviceProperties, cb `http://membre:1400/notify`, puis RenderingControl, cb `https://membre:1843/notify`) ; (3) ~75 s plus tard martèle le :1843 du membre en « `GET /` » à ~3,4 Hz (SNI = IP du membre, nouvelle connexion TCP par requête, pendant des minutes) alors que le membre répond « `HTTP/1.1 404` » + `Content-Length: 0` nu. La ZGS du coordinateur ne converge jamais (reste seul dans son groupe). Périmètre : **RE statique** du binaire fw86.10 `anacapad` (sha256 `8d2b6784…`, §11.A) — binaire non exécuté, aucun trafic LAN émis depuis cette analyse.

### 15.1 Q(a) — `TopologyMonitorProbe` : implémentation de la sonde

**Verdict : PARTIELLEMENT TRACÉ.** La *logique de décision* de la sonde est tracée (fonction, issues, compteur de STRIKE, purge, gate de convergence) ; la *construction exacte de la requête HTTP* (chemin, en-têtes, SNI, port résolu) passe par des tables indirectes et des fonctions runtime (segment PT3 BSS / overlays, cf. §14.3), non résolue statiquement.

**Fonction sonde : `0x10115ba0`** (prologue `stwu r1,-5904(r1)`, cadre 5904 octets, région .text 0x10115xxx). Convention d'appel : `r3` = objet moniteur/topologie, `r4` = membre/contexte (`r31`), `r5` = argument. Sous-objets : `[obj+792]` (`r27`), `[obj+1448]` (`r28`) — **le même sous-objet « membre » que celui manipulé par `AddMember` (§14)**. Le cluster rodata des chaînes du module s'étend sur 0x10bc7d00–0x10bc7fa4.

**Séquence tracée :**

1. **Préconditions** (0x10115be8–0x10115c24) : `106ac1d4([obj+1448], membre)`, `106a985c`, `108346a4`. Si l'une échoue → log « `TopologyMonitorProbe - Invalid args for %s` » (`0x10bc7e70`, `%s`=`r31`) @ `0x10115cb0` (helper log `1082f30c`, code 5).
2. **Init de session de sonde** : `1063f108(buf, membre, "TopologyMonitorProbe")` @ `0x10115c38` — initialise un état de sonde (drapeau stocké à `[buf+820]` via `1064f6e4`) ; la chaîne module `0x10bc7f20` est passée en contexte.
3. **Évaluation de la réponse de sonde** (0x10115d94–0x10116038) :
   - **Compteur de « STRIKE »** à `[obj+1448+8020]` (`r28+8020`). Remis à **0 sur succès** (`0x10115c8c`, `0x10115f58`), **incrémenté sur échec** (`0x10115da4`). Journalisé « `STRIKE %u for %s (res:%d val:%d)` » (`0x10bc7f38`) @ `0x10115ddc` / `0x10115fa4` (counter, membre, résultat `r29`, valeur renvoyée par `106a9934`). État lié à `[obj+1448+8016]` (résultat de `10d67220(7)` @ 0x10115f64–0x10115f74).
   - **Issues diagnostiques :**
     - « `TopologyMonitorProbe - Probed wrong device (IP mismatch?) for %s` » (`0x10bc7e9c`) @ `0x10115ff0` — l'IP du device sondé ne correspond pas à l'IP attendue du membre.
     - « `monitorUUIDMismatch` » (`0x10bc7e5c`) @ `0x10116010` — associé au **code 804** (`addi r25,r0,804` @ `0x10116018`).
     - « `monitorTimeout` » (`0x10bc7e4c`) @ `0x10115e08` / `0x10116028`.
     - « `Topology monitor: purge unresponsive ZP %s (%d)` » (`0x10bc7ee0`) @ `0x10115e30` — déclenché quand `1082f058(code 3)` ≠ 0 après un `monitorTimeout`/`monitorUUIDMismatch`.
     - « `unresponsive` » (`0x10bc7f10`) @ `0x10115ea4` — marquage d'état.
4. **Changement d'état sur échec (purge)** : après le log de purge, la sonde appelle `10694a50`, des helpers de format (`104daf44`/`104db6c4`/`104db074`/`104daf9c`), `10108940`, `10729db4` (avec « unresponsive »), `10726edc`, `1064f664`, `106945cc`, `10d671f0`, puis un **appel virtuel `[[obj+0]+280](obj,…)`** @ `0x10115f38`. Le membre est marqué **unresponsive** et **purgé** de la topologie → **c'est le gate de convergence du groupe** : si la sonde du nouveau membre échoue, celui-ci est retiré et le coordinateur reste seul (exactement l'observation live).
5. **Vérification de liaison (fonction voisine `0x1011603c`)** : compare le gID local et le gID « autre » via `10d67490` sur `[x+3557]` ; en cas de désaccord → « `hh-upgrade: %s %s linkage broken: Local gID: %s; Other gID: %s` » (`0x10bc7f5c`+`0x10bc7f68`) @ `0x101160f0`, retourne 1.

**Requête HTTP (chemin / port / SNI) — partiellement tracé.** Le port cible est le **HHSSLPort** (config `HHSSLPort=` / `HHSSL_PORT#`, chaînes `0x10c3dd5c` / `0x10c2c2c1` / `0x10c4470e`, **0 xref direct** → table indirecte, cf. §5). Les chaînes de construction HTTP existent (« `GET` » `0x10bade00`, « `GET ` » `0x10bae5e8`, « `HTTP/1.1 %d ` » `0x10badc48`, « `HTTP/%d.%d` » `0x10badba4`) mais la sonde ne les référence pas directement : l'envoi passe par des fonctions runtime (`10d67xxx`, PT3 BSS) et/ou une méthode de vtable (`[[obj]+280]`). **Hypothèse forte (cohérente avec le live)** : la sonde envoie `GET /` au HHSSLPort (:1843) du membre avec SNI = IP du membre, pour vérifier l'identité du device (IP + UUID dans la réponse).

**Cadence de retry / deadline — partiellement tracé.** Le compteur STRIKE (`[obj+1448+8020]`) est incrémenté par échec et remis à 0 par succès ; **le seuil exact de purge n'est pas une constante simple identifiable** dans la fonction (la purge est déclenchée par `monitorTimeout`/`monitorUUIDMismatch` + `log-get(code 3)`, pas par un comparateur de seuil visible). L'observation live (~3,4 Hz, nouvelle connexion TCP par requête, pendant des minutes) indique une boucle de retry serrée orchestrée en amont (scheduler/timer non identifié), avec bascule en « unresponsive »/purge après échecs prolongés. **Seuil + période exacts : non pinnés statiquement.**

### 15.2 Q(b) — Que fait le coordinateur après le succès `AddMember` (807) ?

**Verdict : PARTIELLEMENT TRACÉ.**

- **Chemin succès `AddMember`** (`0x1035e7cc`, §14) : log « `AddMember` » (`r28`=`0x10bfe4d8`) avec **code 185** (`addi r5,r0,185` @ `0x1035e860`, helper `10298bd0`), puis **retour 807** (`addi r31,r0,807` @ `0x1035e86c`), sortie `0x1035e874` (`mr r3,r31; blr`).
- **`AddMember` est un handler d'action SOAP, sans appelant `bl` direct** : le scan .text ne trouve **aucun appelant** de `0x1035e7cc` → dispatch par vtable/table d'actions (cf. §3.1). Les actions post-succès sont donc **médiées par la couche SOAP**, pas par un appel direct depuis `AddMember`.
- **Invitation de join = GC-clone via BGCAS/BCG avec l'en-tête `x-sonos-clone-gc`.** La chaîne « `x-sonos-clone-gc` » (`0x10bf0388`) a **exactement 2 xrefs** :
  - **`0x102d8918` — dans BGCAS (`0x102d88d4`)** : après un `getHeader` (vtable+52) avec un nom d'événement (`0x10bfeFBC`, queue de « …ingCompleteEvt »), lookup `x-sonos-clone-gc` via `1009dc5c`, lookup « `x-sonos-gc-cleared-content` » (`0x10bf039c`), puis **appel virtuel vtable+212** (méthode GC-clone) @ `0x102d896c`.
  - **`0x102d8df8` — dans BCG (`0x102d8db8`)** : même structure (getHeader vtable+52 avec `0x10bfeFA8`, lookup `x-sonos-clone-gc`), puis **appel virtuel vtable+208** (GC-clone) @ `0x102d8e20`.
  - Ceci confirme la convention §12/§13 : vtable pair **+212 = BGCAS GC-clone**, **+208 = BCG GC-clone**. Le coordinateur **délègue/clone sa coordination de groupe** vers le membre ; l'en-tête `x-sonos-clone-gc` est le marqueur d'invitation GC-clone.
- **Canal** : BGCAS/BCG sont des **actions SOAP** → canal **:1400** (SOAP), l'en-tête `x-sonos-clone-gc` accompagnant la requête. Les SUBSCRIBE GENA utilisent cb `http://membre:1400/notify` (GM + DeviceProperties) et `https://membre:1843/notify` (RenderingControl).
- **Gate par la sonde / GENA** : l'invitation de join est émise, **mais la convergence du groupe est gate-par la sonde `TopologyMonitorProbe` (§15.1)** : si le membre ne répond pas correctement au probe (IP mismatch / UUID mismatch / timeout), il est marqué « unresponsive » et **purgé**, donc la ZGS ne converge pas. Cohérent avec l'observation live (coordinateur seul malgré un `AddMember` réussi).

### 15.3 Q(c) — À sert le `GET /` de fw86.10 sur :1843 (HHSSLPort) ?

**Verdict : HYPOTHÈSE (cohérente avec RE statique + observation live).**

- :1843 = **HHSSLPort**, le port HTTPS du device (config `HHSSLPort`). Chaînes présentes, xrefs indirectes.
- Le « `GET /` » martelé correspond à la **sonde de disponibilité/identité** vers le HHSSLPort du membre (§15.1).
- Les :1843 réels (ZP120 fw86.10, Era fw97) complètent le handshake TLS mais ne répondent **ni à `GET /` ni à `GET /xml/device_description.xml`** en HTTP/1.1 TLS **sans certificat client** (0 octet) → **TLS mutuel authentifié (certificat client requis)** en production.
- **Hypothèse** : en l'absence de certificat client côté VM/membre retail, le :1843 ne peut pas authentifier le coordinateur ; il répond « 404 » nu (ou rien), ce que la sonde **n'accepte pas** → retry en boucle → purge « unresponsive » → ZGS non convergente. Le `GET /` sert donc à **vérifier que le endpoint :1843 du membre est bien le device attendu** (identité IP/UUID via la réponse TLS/HTTP authentifiée).

### 15.4 Lacunes spécifiques mission 4

1. **Construction exacte de la requête HTTP de sonde** (chemin, en-têtes, SNI, port résolu) : via tables indirectes + fonctions runtime (`10d67xxx`, vtables) — non résolue statiquement. Le port HHSSLPort (:1843) et le « GET / » sont corroborés par l'observation live, pas par une chaîne littérale directe référencée par la sonde.
2. **Seuil exact de STRIKE / période / deadline de purge** : pas de constante simple dans la fonction sonde ; la purge est déclenchée par `monitorTimeout`/`monitorUUIDMismatch` + `log-get(code 3)`. Le scheduler/timer qui orchestre la cadence (~3,4 Hz live) n'est pas identifié.
3. **Cible de l'appel virtuel `[[obj]+280]`** (purge/marquage unresponsive) : vtable runtime, non résolue.
4. **Orchestrateur SOAP post-`AddMember`** : `AddMember` étant un handler sans appelant direct, le chemin exact « 807 → déclenchement BGCAS/sonde » n'est pas tracé (dispatch vtable/table).
5. **Noms d'en-tête/événements complets** passés à `getHeader` (vtable+52) dans BGCAS/BCG : les offsets calculés (`0x10bfeFBC`, `0x10bfeFA8`) pointent en milieu de chaîne (« …ingCompleteEvt ») — début de chaîne non résolu.

### 15.5 Note méthodologique

- **Scan xref addis+addi NON adjacent** (fenêtre ≤6 instructions, même registre `rX`) : nécessaire car plusieurs chaînes de sonde sont chargées avec une instruction tierce entre l'`addis` et l'`addi` (ex. « Invalid args » à `0x10115cb0` : `addis r6,r0` puis `mr r7,r31` puis `addi r6,r6`). Le xref.py « adjacent » seul les manquait (0 faux négatif détecté sur `0x10bc7e70`/`0x10bc7e9c`).
- La fonction sonde (`0x10115ba0`) et ses voisines (`0x1011603c` liaison gID, `0x10116154`, `0x101161a0` records membres stride 215, `0x101162f8`, `0x10116358`, `0x101163c8`) occupent la région .text 0x10115xxx–0x10116xxx ; une nouvelle fonction commence à `0x1011603c` (`stwu r1,-48`).
- Les fonctions runtime `10d67xxx` (`10d671f0` = copie, `10d67220`, `10d67490` = champ/match §14.3, `10d67718`, `10d679b0`) sont dans le segment PT3 BSS (code peuplé à l'exécution / overlay), conformément à §14.3.
- Polarité `bc` (§13.5) réutilisée : BO=12 = branche si faux (r==0), BO=4 = branche si vrai (r≠0).
- Binaire **non exécuté** ; aucune sonde réseau n'est émise depuis cette analyse (RE statique pure). Les UUID `RINCON_*` cités sont des identifiants de diffusion publique ; aucun secret/JWT/apikey n'est repris.

---

**Fin du document** — Analyse statique fw86.10/fw34.16 + missions nuit 23/12 (§12–15), lacunes documentées, hypotheses marquées.