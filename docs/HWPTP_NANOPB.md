# HWPTP_NANOPB — Schéma nanopb des messages hwptp (anacapad, fw 86)

> Document produit le 2026-12-22 par analyse statique. Binaire **UNTRUSTED** : jamais exécuté.
> Sources : `.rodata`/`.data` de `<repo>/donor0_jffs2/app/install/bin/anacapad.orig`
> (md5 5a8a347ccb1ebda0a84cfdede5731d83, lecture dd/Python `python3 -I` uniquement), décompilations Ghidra
> `/home/<user>/ghidra_work/anacapad/out/decomp/`, désassemblage `/tmp/nanopb_work_1342287/ppcdec.py`,
> chaînes log/assert du binaire. Parsing complet des descripteurs : `/tmp/nanopb_work_1342287/parse_out.txt`.
>
> **Légende** :
> - **[CONFIRMÉ]** = déduit directement des descripteurs `.rodata` et/ou d'une décompilation lisible
>   (log/assert/call site). La logique est citée.
> - **[DÉDUIT]** = inféré — la logique est expliquée dans la cellule ou en note.
> - tag nanopb = `(field_number << 3) | wire_type`. wire_type : `0` = varint (scalaires), `2` = length-delimited
>   (string/nested/blob). Décomposition donnée dans la colonne tag.

---

## 1. Vue d'ensemble du bus hwptp

Module source : `mod_track_playback.c` (chemin de build Spotify eSDK visible dans les chaînes :
`/var/lib/spotify/buildagent/teamcity/work/e48167fe44483028/esdk/src/modules/mod_track_playback.c`).
Contexte (« ctx ») alloué : 0x1F198 octets (`FUN_10af1c28`, init du module) ; vtable d'envoi à ctx+0x1F188.

### 1.1 URN / topics

| URN / topic | adresse .rodata | rôle |
|---|---|---|
| `hm://hwptp/v1` | 0x10CA9DB8 | base |
| `hm://hwptp/v1/devices` | 0x10CA9D8C | racine devices — **topic d'enregistrement** (trampoline `FUN_10ad6d68` : `addis r3,r0,0x10cb; addi r3,r3,-25204; blr` → retourne la chaîne, vérifié en Python) |
| `hm://hwptp/v1/tsv` | 0x10CA9DA4 | topic TSV (trampoline `FUN_10ad6d74` → −25180 = 0x10CA9DA4) |
| `%s/devices/%s/state` | 0x10CA9DC8 | PUT/GET état |
| `%s/devices/%s/state_conflict` | 0x10CA9DDC | conflit |
| `%s/devices/%s/volume` | 0x10CA9DFC | volume |
| `%s/devices/%s/play` | 0x10CA9E14 | PlayCommand |
| `%s/devices/%s` | 0x10CA9E28 | racine (capabilities) |
| `%s/devices/%s/set_shuffle` | 0x10CA9E38 | shuffle |
| `%s/devices/%s/set_repeat` | 0x10CA9E54 | repeat |
| `%s/devices/%s/pull_playback` | 0x10CA9E70 | pull playback |
| `%s/devices/%s/queue` | 0x10CA9E8C | queue |
| `%s/content_encryption_key/%s` | (trampoline FUN_10ad6f60) | clé de chiffrement (annexe) |
| `hm://hwptp/v2/resolve/%s/%d/%s` | 0x10CA9EA0 | resolve v2 (non analysé, hors périmètre playback) |

### 1.2 Fonction d'envoi

`FUN_10b13188(type, topic, payload, len, timeout/prio, cb, ctx, extra)` — stockée à ctx+0x1F188.
Types observés :

| type | usages observés |
|---|---|
| 3 | content_encryption_key |
| 7 | volume (/volume), PUT /state, enregistrement (2e envoi) |
| 8 | play, state_conflict, queue (prio 4), shuffle, repeat, pull_playback, TSV, enregistrement (1er envoi) |
| 9 | annonce capabilities (racine /devices nue) |

### 1.3 Topics reçus (dispatcher `FUN_10aee5e8`, strcmp)

`replace_state`, `set_volume`, `log_out`, `ping`, `observe_state`, `stop_and_observe`,
`product_state_change` ; inconnu → log « Got unknown command from HWPTP: %s », retour 3.

### 1.4 Opcodes internes (`FUN_10aef51c`, switch)

| opcode | action | preuve |
|---|---|---|
| 0x13 | position courante (« TL Current position: %u value: %d ») → sched_putstate raison 7 | [CONFIRMÉ] log |
| 0x1B | PlayCommand → /play, type 8 | [CONFIRMÉ] log « Error encoding PlayCommand request! » |
| 0x1C | URI queue (différée ctx+0x2DC) → AddToQueueCommand /queue | [CONFIRMÉ] logs « Delayed QueueUri (%d) », « Queueing delayed URI (%s) » |
| 0x21 | ConnectShuffleRequest → /set_shuffle, type 8 | [CONFIRMÉ] log « Error encoding ConnectShuffleRequest! » |
| 0x22 | ConnectRepeatRequest → /set_repeat, type 8 | [CONFIRMÉ] log « Error encoding ConnectRepeatRequest! » |
| 0x23/0x24 | volume → `FUN_10af7d20(ctx+0x2B0, valeur)` → /volume type 7 | [CONFIRMÉ] call site |
| 0x31 | PUT state correctif (raison 0xB) | [CONFIRMÉ] logique state_id/2000ms |
| 0x50 | annonce capabilities racine /devices, type 9 | [CONFIRMÉ] call site |
| 0x7C/0x7D | pull_playback → /pull_playback type 8 | [CONFIRMÉ] call site |
| 0x7E | capabilities mises à jour (memcpy 0x88 → ctx+0x220) | [CONFIRMÉ] log « Capabilities updated » |

Autres opcodes présents mais non documentés ici (0x14, 0x18, 0x19, 0x1A, 0x2A, 0x2B, 0x2D, 0x30, 0x40, 0x54…).

Raisons de `sched_putstate` (`FUN_10ae5a90`) observées : 4 (ping), 6 (conflit), 7 (position TL), 0xB (PUT correctif).

---
## 2. Descripteurs .rodata (format « nanopb » personnalisé)

Le bus n'utilise **pas** les tables `pb_field_t` standard de nanopb : un format personnalisé à 3 niveaux.
Tout a été vérifié en Python (arithmétique d'adresses confirmée, cf. §2.5 et Limites).

### 2.1 Table principale @ 0x10CAD680

En-tête de 12 octets : `{entry0_ptr = 0x10CAD68C, region_ptr = 0x10CAE070, 0}`.
Puis **32 entrées de 16 octets** à `0x10CAD68C + 16k` (k = 0..31).

Entrée 16 octets (format `>IHHHHB3x`, vérifié) :

| offset | taille | champ | sémantique |
|---|---|---|---|
| 0 | u32 BE | `block_ptr` | pointeur vers le bloc de champs (14 o/champ) de l'entrée |
| 4 | u16 | `A` | 0xFFFF normalement ; **entité 4 = 0x00FC = taille du struct** (0xF8+4) → A = taille de struct quand connue [CONFIRMÉ par tilings §3.10] |
| 6 | u16 | `B` | 0 normalement ; entité 4 = 0x0100 (sémantique inconnue → Limites) |
| 8 | u16 | `C` | 0xFFFF |
| 10 | u16 | `D` | 0 |
| 12 | u8 | `count` | nombre de champs (14 o chacun) |
| 13..15 | pad | 0 | |

**Preuve de packing** (vérifiée en Python, chaîne complète) : `block(k) + count(k)×14 = block(k−1)`
les blocs sont empilés en descendant : entité 31 (0x10CAE150) … entité 0 (0x10CAE9CA) ;
`region (0x10CAE070) + 14×16 = 0x10CAE150 = block(31)` ; `block(0) + 9×14 = 0x10CAEA48` (fin). [CONFIRMÉ]

Adresses des entrées : `0x10CAD68C + 16k` — ex. entité 7 = 0x10CAD6FC, entité 14 = 0x10CAD76C,
entité 16 = 0x10CAD78C, entité 22 = 0x10CAD7EC, entité 27 = 0x10CAD83C, entité 31 = 0x10CAD87C.

### 2.2 Champ 14 octets

Format `>HHHHHBBBB` (9 valeurs, vérifié) :

| offset | taille | nom interne | sémantique |
|---|---|---|---|
| 0 | u16 | `off` | offset du champ dans le struct |
| 2 | i16 | `s2` | **gate de présence** : −1/0xFFFF = pas de gate ; sinon = offset d'un mot de gate — le champ n'est encodé que si `*(int32*)(struct+s2) != 0` (helper présence 0x10AF8434 : `r3 = *(struct+s2)`, skip si 0). `s2=0` → gate sur le mot compteur @0. [CONFIRMÉ via décompilations + tilings §2.5] |
| 4 | u16 | `w4` | **nombre d'éléments répétés** quand ≠ 0 et type tableau (§2.5) ; normalement 0 ; écho de la taille pour blobs exotiques (0x231/0x211) ; sémantique non universelle → Limites |
| 6 | u16 | `size` | taille : 1 = bool, 4 = int32, 8 = int64/u64, grand (type 0) = octets max string, type 3 = span du struct imbriqué ; pour tableaux = **stride par élément** (§2.5) |
| 8 | u16 | `type` | code de type (§2.6) |
| 10 | u8 | `fn` | field_number (numéro protobuf) |
| 11 | u8 | `C` | index (1-based) dans la région de défauts ; 0 = aucun défaut |
| 12 | u8 | `D` | index (0-based) d'entrée = message imbriqué (récursion encode/decode) |
| 13 | u8 | — | 0 |

### 2.3 Région de défauts @ 0x10CAE070

14 × 16 octets `{i64 value, u32 0, u32 0x40000}`. L'init calcule `r7 = region + C×16 − 16` ;
`C == 0` → `r7 = region − 16` (pas de défaut). Valeurs par index C (1-based) :

| C | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| défaut | −1 | −1 | 30000 | 0 | 3600 | −1 | 1000 | −1 | 0xFFFFFFFF | 0 | −1 | −1 | −1 | −1 |

[CONFIRMÉ] (dump Python). C=9 = 0xFFFFFFFF (u32 −1) ; les autres sont des i64.
La table TSV et la table content-key ont `region_ptr = 0`, tous leurs champs `C=0`.

### 2.4 Sémantique de `size` (cross-validée)

`size` == n de strncpy/memcpy == span du struct imbriqué (recoupé plusieurs fois) :
bool → 1, int32 → 4, int64/u64 → 8, string → octets max, type 3 → span de l'entrée D.
Exemples vérifiés : entrée 7 span 0x54 (str50+str33+bool) ; entrée 11 span 0xF8 ;
entrée 14 span 0x608C ; entrée 13 span 0x6018 ; entrée 22 span 0x830. [CONFIRMÉ]

### 2.5 `w4` = nombre d'éléments répétés (preuves de tilings)

Quand `w4 ≠ 0` et que le champ est un tableau (type 3/4 ou scalar répété), le champ occupe
`w4 × size` octets et le **mot de gate `s2` est placé juste après le tableau**. Six cas prouvés en Python :

| entrée.champ | offset | stride | w4 | fin du tableau | gate s2 | verdict |
|---|---|---|---|---|---|---|
| 13.f01 (D=1) | 0x34 | 0x500 | 12 | 0x3C34 | 0x3C34 | ✓ |
| 13.f02 (D=11) | 0x3C38 | 0xF8 | 0x25=37 | 0x6010 | 0x6010 | ✓ |
| 17.f01 (D=7) | 0x54 | 0x54 | 3 | 0x150 | 0x150 | ✓ |
| 17.f02 (u64) | 0x158 | 8 | 3 | 0x170 | (= début f03) | ✓ |
| 31.f17 (D=29) | 0x88 | 0x48 | 8 | 0x2C8 | 0x2C8 | ✓ |
| 31.f19 (D=30) | 0x2D8 | 0x10 | 8 | 0x358 | 0x358 | ✓ |
| 31.f22 (D=2) | 0x370 | 8 | 4 | 0x390 | (= début f23) ; gate 0x36C avant | ✓ (gate inversée) |
| 21.f01 | 0xC | 4 | 0x25=37 | 0xA0 | 0xA0 (= gate f02) | ✓ |
| 1.f01 (D=1) | 0x2C4 | 0x34 | 3 | 0x360 | 0x360 | ✓ (anomalie self-nesting, Limites) |

Cas particuliers : entrée 18 (`w4=3`, size 0x608C) = **max 3 éléments**, compteur dynamique dans le mot
caché @0 (gate `s2=0`) ; buffer ctx+0xCFE0..0x1F188 = `4 + 3×0x608C` exactement (slot vtable d'envoi)
[CONFIRMÉ arithmétique]. Entrée 0.f01 (`w4=0x14=size`, type 0x231) = blob, `w4` = écho de taille.
Blobs exotiques (0x231/0x211/0x201) : `w4` = span réel (content-key f01 : `w4=0x10` = 16 o = 4 u32
DAT_10CB81D0..DC) [CONFIRMÉ].

### 2.6 Codes de type observés

| code | sémantique | wire_type | statut |
|---|---|---|---|
| 0 | string (size = octets max) | 2 | [CONFIRMÉ] (strlen+copy dans encodeur) |
| 2 | int32 | 0 | [CONFIRMÉ] (varint helper 0x10AFA0A8) |
| 3 | nested (size = span struct D) | 2 | [CONFIRMÉ] (récursion ; préfixe longueur = **varint**, résolu §2.7) |
| 4 | bool (size 1) | 0 | [CONFIRMÉ] (lbz+cntlzw → varint helper) |
| 8 | string variante (size 0x40) | 2 | [DÉDUIT] (entrée 1 f09/f10/f11/f14) |
| 0x202 | int64/u64 (size 4 ou 8) | 0 | [CONFIRMÉ] (dispatch taille 8 → paire lwz → varint) |
| 0x205 | bool gated (size 1, gate s2) | 0 | [DÉDUIT] (variante de bool avec gate) |
| 0x22 / 0x42 | int32/bool variantes | 0 | [DÉDUIT] (taille 4 / 1) |
| 0x222 | int32 variante | 0 | [DÉDUIT] (entrée 12) |
| 0x201 / 0x211 / 0x231 | blob (w4 = span) | 2 | [DÉDUIT] (length-delimited) |

Le chemin wire est branché sur `type & 3` (`cmpli r8,2` @0x10AF9D60) ; la sémantique exacte des branches
est non résolue (numérotation CR/BO non résolue → Limites), mais les affectations ci-dessus sont cohérentes avec
tous les call sites lus.

### 2.7 Format wire (encodeur `FUN_10AF9C24`)

- tag = `(fn << 3) | wire_type` — `rlwinm r9,r5,3,0,28` @0x10AF9D5C, `ori r9,r9,2` pour length-delimited @0x10AF9D64.
- varint : groupes 7 bits, continuation 0x80, dispatch par nombre d'octets (<127 / <16383 / sinon).
- string : `strlen` + copie (taille max = `size`).
- nested : récursion ; préfixe longueur = **varint** (résolu ci-dessous — la « pré-réservation sur
  2 octets » mentionnée dans une première lecture est une mouline de buffer encodeur, pas le format wire).
- dispatch par `size` : 1 → bool (lbz+cntlzw), 2 → lha, 4 → lwz, 8 → paire lwz, tous vers le helper
  varint 0x10AFA0A8 ; type 0 grand → strlen+copy ; type 3 → récursion.

**Résolution du préfixe longueur (2026-12-22, désasm directe ppcdec.py sur anacapad.orig)** :
le préfixe de longueur nested/string est un **varint**, pas un uint16 fixe. Preuves :

- Décodeur 0x10AF8C7C→0x10AF8CFC : lecteur varint déplié — `lbz` + `andi. 0x80` (continuation) +
  `rlwinm` décalages 0/7/14/21 (+28), avance du pointeur r3 de 1/2/3/4 octets ; sorties
  0x10AF911C/0x10AF9120 (1 o), 0x10AF911C (2-3 o), 0x10AF9530 (4 o), helpers 0x10AF8DC0/0x10AF8DD8.
- Tag décodeur (même patron varint) 0x10AF8AB4→0x10AF8BB0 ; extraction @0x10AF8BE0-BEC :
  `rlwinm r16,r8,0,29,31` = wire_type (3 bits bas du tag), fn = tag>>3.
- Encodeur 0x10AF9EC8→0x10AF9EDC : classes de taille `cmpldi r3,0x7f`→1 octet, `cmpldi r3,0x3fff`
  →2 octets, sinon 3 ; boucle d'écriture `stb`/`stbu` @0x10AF9F2C-0x10AF9F74 ; writer @0x10AF9EE4.
- Encodeur tag @0x10AF9D5C-D64 : `rlwinm <<3` + `ori 2` (length-delimited) ; 2e octet conditionnel
  (`stb r7,1(r31)` @0x10AF9DA8) = varint multi-octets pour fn≥16 (fn observés ≤ 8 → tag 1 octet).

→ **Format wire = protobuf standard** : tag varint, préfixe longueur varint, wire types 0 (varint)
et 2 (length-delimited) observés ; aucun wire type fixe (1/5) dans l'encodeur. Conséquence codec :
les tailles struct C (1/2/4/8) sont des représentations mémoire — sur le wire tout passage scalaire
est varint, tout agrégat/string est length-delimited.

### 2.8 Fonctions codec

| fonction | adresse | signature déduite |
|---|---|---|
| init | 0x10AF8920 | `(struct, entry, table)` — stwu r1,−32 |
| init-helper | 0x10AF81DC | stwu r1,−48 (LR@52(r1) = framesize+4 standard) |
| helper présence | 0x10AF8434 | `(struct, s2)` → gate ; lhz r9,8(r4) |
| encode | 0x10AF9C24 | `(struct, buf_start, buf_end, entry, table)` — stwu r1,−96 |
| decode | 0x10AF89D0 | `(struct, buf_start, buf_end, entry, table)` |

**Anomalie de cible de branchement (résolue, vérifiée Python sur 8+ échantillons)** : la vraie cible
`bl/bc` = `a + (LI/BD << 2)`, **sans +4** (la formule architecturale standard tombe 4 octets après la vraie
entrée, sur `mflr` au lieu de `stwu`). Preuves : labels Ghidra FUN_10AF8920/FUN_10AF9C24/FUN_10AF89D0 =
entrées stwu = cibles « +4 » ; entrée helper 0x10AF81DC (stwu r1,−48) ; boucles sur `mr r4,r30`.
→ les cibles imprimées par ppcdec.py sont **biaisées de +4 : vraie cible = imprimée − 4**.
Le binaire encode LI/BD avec un biais −1 unité vs l'architecture. Documenté dans Limites (non « corrigé »
dans ppcdec.py, laissé tel quel).

### 2.9 Autres tables

- **Table TSV** : `.data` @0x10CB00D8 = `{0x10CB00E4, 0, 0}` ; entry0 @0x10CB00E4 = `{block 0x10CB0118,
  count 8}` ; region = 0. 8 champs, tous `s2=−1 C=0 D=0`. Struct 0x135.
- **Table content-key** : @0x10CB81E0 = `{entry0 0x10CB81EC, region 0, 0}` ; entry0 = `{block 0x10CB823E,
  A=0xFFFF, count 4}`. 4 champs (§3.20).
---

## 3. Messages — tableaux de champs

Convention : « D=n » = message imbriqué décrit par l'entrée n de la table principale.
Les offsets sont dans le struct du message ; « span » = taille totale déduite du tiling.

### 3.1 StateResponse (tp_StateResponse) — entrée 16 @0x10CAD78C

Réponse au PUT /state (type 7) et au ping ; décode dans ctx+0xC10 (buffer 0x608C) ;
handler `FUN_10AEDE04` (dev_firststate). Span déduit 0x6078 (tiling parfait, buffer surdimensionné
pour ReplaceStateCommand → Limites).

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 4 | state_machine | 34 (0x22) | (4<<3)\|2 | 0x0000 | state_machine* (D=13) | 0x6018 | [CONFIRMÉ] assert « state_machine.state_machine_id[0] » ; « Null state machine » = octet +0 |
| 5 | first_state | 42 (0x2A) | (5<<3)\|2 | 0x6018 | first_state* (D=8) | 0xC | [CONFIRMÉ] log « first_state.state_index %d out of range » ; state_index lu en +0x6018 |
| 6 | state_ref (référence précédente) | 50 (0x32) | (6<<3)\|2 | 0x6024 | state_ref* (D=7) | 0x54 | [CONFIRMÉ] log « Got previous state reference that doesn't match our current local state reference, ignoring state response » |

Preuves de lecture (dev_firststate) : `state_index = *(param_1+0x6C28) = *(StateResponse+0x6018)` ;
dwords 0xCD08/0CD0C/0CD10 ← +0x6018/0x601C/0x6020 ; `paused = *(param_1+0x6C2C)` = D8.f01 ;
`memcpy(param_1+0x6CF0, __s, 0x6018)` (0x6CF0 = 0x6C9C+0x54 = offset state_machine ✓) ;
`strncpy(0xCD84, 0x6CF0, 0x32)` (state_machine_id).

### 3.2 ReplaceStateCommand — entrée 14 @0x10CAD76C

Topics reçus : `replace_state`, `observe_state`, `stop_and_observe` ; décode `FUN_10AE5E14` ;
struct de travail ctx+0xC10 (0x608C), copie courante ctx+0x6C9C. Span 0x608C (tiling parfait).
Nom [DÉDUIT] du topic « replace_state » (pas de log nommant le message).

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 3 | state_ref | 26 (0x1A) | (3<<3)\|2 | 0x0000 | state_ref* (D=7) | 0x54 | [DÉDUIT] identité D=7 (cf. §3.6) |
| 4 | state_machine | 34 (0x22) | (4<<3)\|2 | 0x0054 | state_machine* (D=13) | 0x6018 | [CONFIRMÉ] assert work+0x54 = « state_machine.state_machine_id[0] != 0 » |
| 5 | first_state | 42 (0x2A) | (5<<3)\|2 | 0x606C | first_state* (D=8) | 0xC | [DÉDUIT] identité D=8 |
| 6 | (non nommé) | 48 (0x30) | (6<<3)\|0 | 0x6078 | int32 (C=8 → −1) | 4 | [DÉDUIT] type 2 |
| 7 | first_state (2e) | 56 (0x38) | (7<<3)\|2 | 0x607C | first_state* (D=8) | 0xC | [DÉDUIT] — le check d'index observe_state lit une copie de ce champ (tension de nommage → Limites) |
| 8 | (non nommé) | 64 (0x40) | (8<<3)\|0 | 0x6088 | u64-ish (type 0x202, size 4) | 4 | [DÉDUIT] — timestamp ? |

### 3.3 state_machine (D=13, entrée 13) — span 0x6018

Blob d'état complet. Tiling parfait vérifié en Python : 0x34 + 12×0x500 = 0x3C34 (gate f02) ;
0x3C38 + 37×0xF8 = 0x6010 (gate f03) ; 0x6014 + 3 = 0x6017 → span 0x6018.
Le « trou 0x534..0x3C38 » des premières passes = **12 instances de l'entrée 1** (§3.5), pas un trou.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | state_machine_id | 8 (0x08) | (1<<3)\|2 | 0x0000 | char[50] (str50) | 0x32 | [CONFIRMÉ] assert « state_machine.state_machine_id[0] » (copie dans state_ref @0xCD84 via strncpy 0x32) |
| 2 | items[12] (track/item info) | 16 (0x10) | (2<<3)\|2 | 0x0034 | entrée1[12] | 0x500 ×12 | [DÉDUIT] nom ; count 12 [CONFIRMÉ tiling §2.5], gate mot caché @0x3C34 |
| 3 | records[37] (state records) | 24 (0x18) | (3<<3)\|2 | 0x3C38 | entrée11[37] | 0xF8 ×37 | [DÉDUIT] nom ; count 37 [CONFIRMÉ w4=0x25 + tiling], gate mot caché @0x6010 |
| 5 | flags[3] | 40 (0x28) | (5<<3)\|2 | 0x6014 | bool[3] (D=6 → D=5) | 3 | [DÉDUIT] 3 bools non nommés |

fn 4 absent (trou). Instances record : `param_1+0x2D8` = pointeur record ; array stride 0xF8 à
`param_1+0xA928 + idx×0xF8`, idx ∈ [0, *(param_1+0xCD00)) ; log « first_state.state_index %d out of range ».

### 3.4 State record (D=11, entrée 11) — span 0xF8

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | state_id | 8 (0x08) | (1<<3)\|2 | 0x000 | char[33] (str33) | 0x21 | [CONFIRMÉ] log « expected state_id %s got %s » (copies 0x21) ; record+0 = state_id (33 o) |
| 2 | (non nommé bool) | 16 (0x10) | (2<<3)\|0 | 0x021 | bool (type 2, size 1) | 1 | [DÉDUIT] |
| 3 | (non nommé int) | 24 (0x18) | (3<<3)\|0 | 0x024 | u64-ish type 0x202 size 4 | 4 | [DÉDUIT] — passé à FUN_10AE51A8 (position ?) |
| — | ptr objet ctx | — | (caché) | 0x028 | void* | 4 | [DÉDUIT] hors descripteur — pointe un objet layout entrée 1 (§3.5 : +0x3F4 url, +0x360 num_files, +0x4F4 compteur) |
| 4 | paires[5] {int32,bool} | 32 (0x20) | (4<<3)\|2 | 0x02C | entrée9[5] | 0xC ×5 | [DÉDUIT] 5 paires D=8 (5×0xC = 0x3C ✓) |
| 5 | (non nommé int) | 40 (0x28) | (5<<3)\|0 | 0x068 | type 0x202 size 4 | 4 | [DÉDUIT] |
| 6 | tableau[10] int | 48 (0x30) | (6<<3)\|2 | 0x06C | entrée10[10] | 0x28 (10×4) | [DÉDUIT] 10 int32 type 0x202 |
| 7 | (non nommé str33) | 56 (0x38) | (7<<3)\|2 | 0x094 | char[33] | 0x21 | [DÉDUIT] |
| 8 | (non nommé str65) | 64 (0x40) | (8<<3)\|2 | 0x0B5 | char[65] | 0x41 | [DÉDUIT] — URN-ish ? |

### 3.5 Track/item info (entrée 1) — span 0x500, 19 champs

12 instances dans state_machine.f02 ; l'objet pointé par record+0x28 a le même layout
(+0x3F4 external_url, +0x360 num_files, +0x4E0 state_id caché, +0x4F4 compteur — tous confirmés par logs).

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 10 | (non nommé str128) | 80 (0x50) | (10<<3)\|2 | 0x000 | char[128] | 0x80 | [DÉDUIT] |
| 12 | (non nommé str40) | 96 (0x60) | (12<<3)\|2 | 0x080 | char[40] | 0x28 | [DÉDUIT] |
| 11 | (non nommé str40) | 88 (0x58) | (11<<3)\|2 | 0x0A8 | char[40] | 0x28 | [DÉDUIT] |
| 16 | (non nommé str128) | 128 (0x80) | (16<<3)\|2 | 0x0D0 | char[128] | 0x80 | [DÉDUIT] |
| 17 | (non nommé str128) | 136 (0x88) | (17<<3)\|2 | 0x150 | char[128] | 0x80 | [DÉDUIT] |
| 13 | (non nommé str64, type 8) | 104 (0x68) | (13<<3)\|2 | 0x1D0 | char[64] | 0x40 | [DÉDUIT] |
| 15 | (non nommé str64, type 8) | 120 (0x78) | (15<<3)\|2 | 0x210 | char[64] | 0x40 | [DÉDUIT] |
| 14 | (non nommé str64, type 8) | 112 (0x70) | (14<<3)\|2 | 0x250 | char[64] | 0x40 | [DÉDUIT] |
| 2 | sous-éléments[3] (D=1 self) | 16 (0x10) | (2<<3)\|2 | 0x2C4 | entrée1[3] stride 0x34 | 0x34 ×3 | [DÉDUIT] — anomalie self-nesting (0x2C4+3×0x34 = 0x360 = gate ✓ mais le descripteur imbriqué implique 0x500 → Limites) |
| — | num_files | — | (caché) | 0x360 | int32 | 4 | [CONFIRMÉ] log « num_files=%d » (*(obj+0x360)) ; sert aussi de gate f02 (s2=0x360) |
| 3 | blob 20 o (type 0x211) | 26 (0x1A) | (3<<3)\|2 | 0x364 | blob[0x14] | 0x14 | [DÉDUIT] w4=0x14 = écho taille |
| 4 | (non nommé) | 34 (0x22) | (4<<3)\|0 | 0x378 | type 0x202 size 4 | 4 | [DÉDUIT] |
| 1 | (non nommé) | 8 (0x08) | (1<<3)\|0 | 0x37C | int32 C=1 (−1) | 4 | [DÉDUIT] |
| 6 | (non nommé) | 48 (0x30) | (6<<3)\|0 | 0x380 | int32 C=2 (−1) | 4 | [DÉDUIT] |
| 7 | (non nommé) | 56 (0x38) | (7<<3)\|0 | 0x384 | int32 | 4 | [DÉDUIT] |
| 18 | (non nommé str64, type 8) | 144 (0x90) | (18<<3)\|2 | 0x388 | char[64] | 0x40 | [DÉDUIT] |
| 19 | (non nommé) | 152 (0x98) | (19<<3)\|0 | 0x3EC | type 0x202 size 4 C=3 (30000) | 4 | [DÉDUIT] |
| 20 | (non nommé) | 160 (0xA0) | (20<<3)\|0 | 0x3F0 | type 0x202 size 4 C=4 (0) | 4 | [DÉDUIT] |
| 22 | external_url | 176 (0xB0) | (22<<3)\|2 | 0x3F4 | char[256] | 0x100 | [CONFIRMÉ] log « External URL=%s, num_files=%d, state_id=%s » (obj+0x3F4) ; 0x3F4+0x100 = 0x4F4 = compteur ✓ |
| — | state_id caché | — | (caché) | 0x4E0 | char[48] | 0x30 | [DÉDUIT] chemin PUT correctif (memset 0x30) — chevauche la queue de str256 (bizarrerie → Limites) |
| — | compteur | — | (caché) | 0x4F4 | int32 | 4 | [DÉDUIT] incrémenté (`*(int*)(obj+0x4F4) += 1`) |
| 24 | (non nommé) | 192 (0xC0) | (24<<3)\|0 | 0x4FC | int32 | 4 | [DÉDUIT] |

fn manquants : 5, 8, 9, 21, 23.
### 3.6 first_state (D=8) / state_ref (D=7) / paires (D=9) / tableau (D=10)

**first_state (D=8, entrée 8, span 0xC)** — [CONFIRMÉ] par logs « first_state.state_index » et « expected paused ».

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | state_index | 8 (0x08) | (1<<3)\|0 | 0x000 | int32 (C=6 → −1) | 4 | [CONFIRMÉ] log « first_state.state_index %d out of range » |
| 2 | paused | 16 (0x10) | (2<<3)\|0 | 0x004 | bool (type 2, size 1) | 1 | [CONFIRMÉ] log « expected paused %d got %d » |

**state_ref (D=7, entrée 7, span 0x54)** — « previous state reference » (log dev_firststate) ;
copie de state_machine_id dans ctx+0xCD84 (strncpy 0x32). Noms fn2/fn3 [DÉDUIT].

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | state_machine_id | 8 (0x08) | (1<<3)\|2 | 0x000 | char[50] | 0x32 | [DÉDUIT] même id que D=13.f00 (copie prouvée par strncpy 0x32 → 0xCD84) |
| 2 | state_id | 16 (0x10) | (2<<3)\|2 | 0x032 | char[33] | 0x21 | [DÉDUIT] |
| 3 | (non nommé bool) | 24 (0x18) | (3<<3)\|0 | 0x053 | bool type 2 | 1 | [DÉDUIT] — lu (inversé) pour D12.f00 du StateConflictRequest |

**D=9 (entrée 9)** : 5 champs D=8 de 0xC → 5 paires {int32, bool} (5×0xC = 0x3C ✓ dans record.f04). [DÉDUIT]
**D=10 (entrée 10)** : 10 champs type 0x202 size 4 (10×4 = 0x28 ✓ dans record.f06). [DÉDUIT]

### 3.7 StateConflictRequest — entrée 17 @0x10CAD79C (/state_conflict, type 8, cb FUN_10AED7F0)

Émetteur `FUN_10AE8A14` : log « Sending state conflict: machine: %s state: %s paused: %d available: %d position: %u » ;
struct ctx+0xCE50 (buffer 0x190 = span ✓ : 0x18C+1 → 0x190). Log « Error encoding StateConflictRequest! » ;
succès → ctx+0xBEE=1, ctx+0xCFA0=0. Nom [CONFIRMÉ] par les logs.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | state_ref (machine) | 10 (0x0A) | (1<<3)\|2 | 0x000 | state_ref* (D=7) | 0x54 | [CONFIRMÉ] memcpy depuis state_ref ctx+0xCD84 ; log « machine/state » |
| 2 | refs[3] | 18 (0x12) | (2<<3)\|2 | 0x054 | D=7[3] | 0x54 ×3 | [DÉDUIT] 3 state_refs ; gate @0x150, w4=3 (0x54+3×0x54 = 0x150 ✓) |
| 3 | u64s[3] | 26 (0x1A) | (3<<3)\|0 | 0x158 | type 0x202[3] size 8 | 8 ×3 | [DÉDUIT] timestamps ? ; même gate @0x150 (0x158+3×8 = 0x170 = début f04 ✓) |
| 4 | timing | 34 (0x22) | (4<<3)\|2 | 0x170 | D=12 | 0x1C | [DÉDUIT] nom « timing » (writes prouvés ci-dessous) |
| 5 | (non nommé bool) | 40 (0x28) | (5<<3)\|0 | 0x18C | bool type 2 | 1 | [DÉDUIT] écrit = 1 (`*(param_1+0xCFDC) = 1`, écriture prouvée FUN_10AE8A14) |

**D=12 timing (entrée 12, span 0x1C)** — writes prouvés dans FUN_10AE8A14 (struct base ctx+0xCE50) :

| fn | nom | tag | décomposition | offset | type C | taille | écriture prouvée | statut |
|---|---|---|---|---|---|---|---|---|
| 1 | (non nommé) | 8 (0x08) | (1<<3)\|0 | 0x000 | int32 type 0x222 | 4 | ← `*(byte*)(ctx+0xCEA3)^1` = NON(state_ref.f02 @+0x53) | [DÉDUIT] |
| 2 | timestamp | 16 (0x10) | (2<<3)\|0 | 0x004 | int32 type 0x222 | 4 | ← `now` (FUN_10AF274C) | [DÉDUIT] |
| 3 | (non nommé) | 24 (0x18) | (3<<3)\|0 | 0x008 | int32 type 0x202 size 4 | 4 | ← `*(ctx_obj+0x378)` | [DÉDUIT] |
| 6 | (non nommé) | 48 (0x30) | (6<<3)\|0 | 0x00C | int32 type 2 | 4 | — | [DÉDUIT] |
| 7 | available | 56 (0x38) | (7<<3)\|0 | 0x010 | bool type 0x22 size 1 | 1 | ← `*(param_1+0xBFE)` (available) ; log « available: %d » | [DÉDUIT] nom |
| 8 | (non nommé) | 64 (0x40) | (8<<3)\|0 | 0x014 | int32 type 2 | 4 | ← `*(ctx_obj+0x2A8)` | [DÉDUIT] |
| 9 | (non nommé) | 72 (0x48) | (9<<3)\|0 | 0x018 | int32 type 2 C=7 (1000) | 4 | ← `*(ctx_obj+0x290)` | [DÉDUIT] |

fn 4/5 absents. Handler de réponse : `FUN_10AED7F0` (StateConflictResponse, §3.8) ; chemins « REPLACE »/« CONFLICT »
(`FUN_10AE4AC8`), raison 6, state_id comparisons 0x21, `FUN_10AE5A90(..., 6)`.

### 3.8 StateConflictResponse — entrée 18 @0x10CAD7AC (décode ctx+0xCFE0)

Nom [CONFIRMÉ] : log « Failed to decode StateConflictResponse: %s » + assert « StateConflictResponse failed ».
Buffer ctx+0xCFE0..0x1F188 = `4 + 3×0x608C` exactement (slot vtable d'envoi à 0x1F188) [CONFIRMÉ arithmétique].

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| — | count (caché) | — | (caché, gate s2=0) | 0x000 | int32 | 4 | [DÉDUIT] hors descripteur — boucle du handler : `while (i < *(int*)(param_1+0xCFE0))` |
| 1 | items[] (ReplaceStateCommand) | 10 (0x0A) | (1<<3)\|2 | 0x004 | D=14[≤3] | 0x608C × w4=3 | [CONFIRMÉ] handler : memcpy item (taille ReplaceStateCommand) par pas 0x608C, tag « REPLACE » puis dernier « CONFLICT » |

Chemin d'erreur HTTP (in_r5 ∈ [−1998,−999]) : décode **entrée 23** (error response, §3.18) —
logs « State conflict cb error. Error code %d. Failed to decode error response: %s », « Message: %s (%s, %d, %s) ».

### 3.9 DevicesRequest / register — entrée 31 @0x10CAD87C

Topic : `hm://hwptp/v1/devices` (racine nue — trampoline FUN_10ad6d68, §1.1). Émetteur `FUN_10AE91E8`/`FUN_10AEB060` :
**deux envois** — type 8 (cb FUN_10AE7668 = handler DevicesResponse) et type 7 (cb FUN_10AE88F8) ;
buffer 0x69B ; log « Failed to send register request (registered:%d) (error %d) » ; retry « Will try again to register
in HWPTP in %lu ms » (FUN_10AE6D84). Nom [DÉDUIT] (« register request » dans les logs ; « DevicesRequest » = nom de tâche).
Tous les champs non nommés [DÉDUIT] ; structure lisible (tilings §2.5).

| fn | tag | décomposition | offset | type C | taille | note |
|---|---|---|---|---|---|---|
| 1 | 8 | (1<<3)\|0 | 0x000 | bool type 4 | 1 | |
| 2 | 16 | (2<<3)\|0 | 0x004 | bool type 4 | 1 | |
| 3 | 24 | (3<<3)\|0 | 0x008 | bool type 4 | 1 | |
| 5 | 40 | (5<<3)\|2 | 0x00C | char[65] | 0x41 | |
| 7 | 56 | (7<<3)\|0 | 0x050 | u64 type 0x202 size 8 | 8 | |
| 10 | 80 | (10<<3)\|0 | 0x058 | bool gated type 0x205 | 1 | gate @0x5C |
| 11 | 88 | (11<<3)\|0 | 0x060 | bool type 4 | 1 | |
| 12 | 96 | (12<<3)\|0 | 0x064 | bool type 4 | 1 | |
| 15 | 120 | (15<<3)\|0 | 0x068 | int32 type 2 | 4 | |
| 16 | 128 | (16<<3)\|0 | 0x06C | bool type 2 size 1 | 1 | |
| 17 | 136 | (17<<3)\|0 | 0x070 | bool type 4 | 1 | |
| 18 | 144 | (18<<3)\|0 | 0x074 | type 0x202 size 4 | 4 | |
| 19 | 152 | (19<<3)\|0 | 0x078 | bool type 4 | 1 | |
| 20 | 160 | (20<<3)\|0 | 0x07C | bool type 2 size 1 | 1 | |
| 21 | 168 | (21<<3)\|0 | 0x07D | bool type 2 size 1 | 1 | |
| 22 | 176 | (22<<3)\|0 | 0x080 | type 0x202 size 4 | 4 | |
| 23 | 184 | (23<<3)\|0 | 0x084 | bool type 2 size 1 | 1 | |
| 25 | 200 | (25<<3)\|2 | 0x088 | D=29[8] | 0x48 ×8 | gate @0x2C8 (0x88+8×0x48 = 0x2C8 ✓) |
| 27 | 216 | (27<<3)\|0 | 0x2CC | bool gated type 0x205 | 1 | gate @0x2D0 |
| 28 | 224 | (28<<3)\|2 | 0x2D8 | D=30[8] | 0x10 ×8 | gate @0x358 (0x2D8+8×0x10 = 0x358 ✓) |
| 29 | 232 | (29<<3)\|0 | 0x360 | u64 type 0x202 size 8 | 8 | |
| 31 | 248 | (31<<3)\|0 | 0x368 | bool type 2 size 1 | 1 | |
| 34 | 272 | (34<<3)\|2 | 0x370 | D=2[4] | 8 ×4 | gate @0x36C (avant) ; 0x370+4×8 = 0x390 = début f23 ✓ |
| 35 | 280 | (35<<3)\|0 | 0x390 | bool type 4 | 1 | |

fn manquants : 4, 6, 8, 9, 13, 14, 24, 26, 30, 32, 33. Span struct ≈ 0x394.

### 3.10 DevicesResponse — entrée 4 @0x10CAD6CC

Décode dans le ctx d'enregistrement (+4) ; handler `FUN_10AE7668` : log « Failed to decode DevicesResponse »
+ assert « DevicesResponse failed » ; raises 0x62/0x79/0x80 (registered : byte +3 = 1)/0x82 ; flags +5/+6/+7 ;
erreurs : « Devices response error », retry, « Permanent error. Requesting logout. », error == −1403 → logout, raise 0x50.
**Header spécial** : A=0x00FC = taille du struct (0xF8+4) [CONFIRMÉ par tiling ci-dessous], B=0x0100 (inconnu).
Tous les champs non nommés [DÉDUIT]. Tiling : 0xE8+0x10 = 0xF8 → fn21 @0xF8, +4 = 0xFC = A ✓.

| fn | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|
| 1 | 8 | (1<<3)\|0 | 0x000 | u64 type 0x202 size 8 | 8 | [DÉDUIT] |
| 2 | 16 | (2<<3)\|0 | 0x008 | u64 type 0x202 size 8 | 8 | [DÉDUIT] |
| 3 | 26 | (3<<3)\|2 | 0x010 | char[128] | 0x80 | [DÉDUIT] — device id ? |
| 4 | 34 | (4<<3)\|2 | 0x090 | char[32] | 0x20 | [DÉDUIT] |
| 5 | 42 | (5<<3)\|0 | 0x0B0 | int32 type 2 | 4 | [DÉDUIT] |
| 6 | 50 | (6<<3)\|2 | 0x0B4 | char[32] | 0x20 | [DÉDUIT] |
| 10 | 82 | (10<<3)\|0 | 0x0D4 | bool gated type 0x205 | 1 | [DÉDUIT] gate @0xD8 |
| 11 | 90 | (11<<3)\|0 | 0x0E0 | u64 type 0x202 size 8 | 8 | [DÉDUIT] |
| 12 | 98 | (12<<3)\|2 | 0x0E8 | D=3 | 0x10 (span interne 0xC) | [DÉDUIT] |
| 21 | 170 | (21<<3)\|0 | 0x0F8 | type 0x202 size 4 C=5 (3600) | 4 | [DÉDUIT] |

fn manquants : 7, 8, 9, 13..20. **D=3 (entrée 3)** : {u64 fn1 @0 size 8, int32 fn2 @8 type 0x202 size 4}, span 0xC.
### 3.11 PlayCommand — entrée 22 @0x10CAD7EC (/play, type 8, cb FUN_10AE85AC)

Opcode 0x1B ; buffer 0x71C ; struct span 0x830 (tiling parfait vérifié : 0x208+0x44D → 0x658 ;
0x660+0x188 = 0x7E8 ; 0x7E8+0x41 → 0x82C ; 0x82C+4 = 0x830). Header « X-Spotify-Connect-Disabled: 1 » si ctx+0xE.
Logs : « Error encoding PlayCommand request! », « Failed to send play request (error %d) ». Nom [CONFIRMÉ].

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | (URL) | 8 (0x08) | (1<<3)\|2 | 0x000 | char[511] | 0x1FF | [DÉDUIT] rôle URL : strncpy 0x1FF depuis l'opcode 0x1B |
| 2 | (non nommé) | 16 (0x10) | (2<<3)\|0 | 0x200 | int32 C=11 (−1) | 4 | [DÉDUIT] candidat num_files |
| 3 | (non nommé) | 24 (0x18) | (3<<3)\|0 | 0x204 | int32 C=12 (−1) | 4 | [DÉDUIT] candidat num_files |
| 4 | sous-message (D=20) | 34 (0x22) | (4<<3)\|2 | 0x208 | entrée20 | 0x44D | [DÉDUIT] tiling 63+511+511+16 = 0x44D ✓ |
| 6 | (non nommé) | 50 (0x32) | (6<<3)\|0 | 0x658 | type 0x202 size 4 | 4 | [DÉDUIT] |
| 7 | (non nommé) | 56 (0x38) | (7<<3)\|0 | 0x65C | int32 C=13 (−1) | 4 | [DÉDUIT] |
| 8 | sous-message (D=21) | 64 (0x40) | (8<<3)\|2 | 0x660 | entrée21 | 0x188 | [DÉDUIT] — tiling interne ne couvre que 0x138 (trou 0x50 → Limites) |
| 9 | (non nommé str65) | 74 (0x4A) | (9<<3)\|2 | 0x7E8 | char[65] | 0x41 | [DÉDUIT] playback_id-ish ? |
| 10 | (non nommé) | 82 (0x52) | (10<<3)\|0 | 0x82C | int32 C=14 (−1) | 4 | [DÉDUIT] |

fn 5 absent.

**D=20 (entrée 20, span 0x44D)** : fn1 char[63] @0 ; fn2 char[511] @0x3F ; fn3 char[511] @0x23E ;
fn4 char[16] @0x43D. [DÉDUIT] tous non nommés (3 chaînes + 1 petite).
**D=21 (entrée 21, size déclarée 0x188)** : fn1 u64 type 0x202 size 8 C=10 (0) @0 ; mot caché gate @8 ;
fn2 type 4 size 4 [37×4] @0xC (gate @0xA0 ✓) ; fn3 type 4 size 4 [37×4] @0xA4 (fin 0x138) ; trou 0x138..0x188.
[DÉDUIT] — deux tableaux de 37 (même count que les state records).

### 3.12 ConnectShuffleRequest — entrée 25 @0x10CAD81C (/set_shuffle, type 8, cb FUN_10AE8358)

Opcode 0x21. Nom [CONFIRMÉ] : logs « Error encoding ConnectShuffleRequest! », « Failed to send shuffle request (error %d) ».
Topic FUN_10AD6E34.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | (valeur bool) | 8 (0x08) | (1<<3)\|0 | 0x000 | bool type 2 size 1 | 1 | [DÉDUIT] = `param_2[1] != 0` |

### 3.13 ConnectRepeatRequest — entrée 26 @0x10CAD82C (/set_repeat, type 8, cb FUN_10AE8428)

Opcode 0x22. Nom [CONFIRMÉ] : logs « Error encoding ConnectRepeatRequest! », « Failed to send repeat request (error %d) ».
Topic FUN_10AD6E58.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | (valeur int) | 8 (0x08) | (1<<3)\|0 | 0x000 | int32 type 2 | 4 | [DÉDUIT] = param_2[1] |

### 3.14 ConnectPullPlaybackRequest — entrée 27 @0x10CAD83C (/pull_playback, type 8, cb &UNK_10AE84F8)

Opcodes 0x7C/0x7D. Nom [CONFIRMÉ] : logs « Error encoding ConnectPullPlaybackRequest! »,
« Failed to send pull playback request (error %d) ». Struct local (bit bool en 0x18 du word local).
Champs non nommés [DÉDUIT].

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | (non nommé bool) | 8 (0x08) | (1<<3)\|0 | 0x000 | bool type 2 size 1 | 1 | [DÉDUIT] = `(iVar6==0) ? 1 : 0` |
| 2 | (non nommé int) | 16 (0x10) | (2<<3)\|0 | 0x004 | type 0x202 size 4 | 4 | [DÉDUIT] |

### 3.15 AddToQueueCommand — entrée 24 @0x10CAD80C (/queue, type 8 prio 4, cb FUN_10AE90C8)

Opcode 0x1C. Nom [CONFIRMÉ] : log « Error encoding AddToQueueCommand! » ; chemin différé : log
« Queueing delayed URI (%s) » (buffer ctx+0x2DC), « Delayed QueueUri (%d) » ; échec : « Error sending queue request »
+ raise 0x1D de fallback ; succès → ctx+0x2DC = 0. Topic FUN_10AD6EA0.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | URI | 8 (0x08) | (1<<3)\|2 | 0x000 | char[511] | 0x1FF | [DÉDUIT] rôle URI (logs « QueueUri »/« delayed URI », strncpy 0x1FF) |

### 3.16 SetVolumeCommand — entrée 19 @0x10CAD7BC (topic reçu « set_volume »)

Décode dispatcher FUN_10AEE5E8 ; logs « Failed to decode SetVolumeCommand: %s » + assert « SetVolumeCommand failed »
→ nom [CONFIRMÉ]. Valeur → `FUN_10ADA55C(0x23, 0, valeur)` (raise 0x23). Quirk : fn 1/2 absents, seul fn 3 existe.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 3 | volume | 26 (0x1A) | (3<<3)\|0 | 0x000 | type 0x202 size 4 | 4 | [DÉDUIT] rôle valeur de volume (raise 0x23 avec la valeur décodée) |

### 3.17 TSV — table .data @0x10CB00D8 (topic « hm://hwptp/v1/tsv », type 8, cb FUN_10AF1E5C)

Formatter `FUN_10AF20E4` ; struct 0x135 ; stockage ring (base+0x20, count@+0x3CC max 3, total@+0x3C0) ;
encode vers buffer +0x12F ; saute les URN « spotify:ad: ». Log format :
« TSV: play_track: %s ** ms_played: %llu ** playback_id_v3: %s ** next_playback_id: %s ».
Log échec : « Failed to send tsv (error %d) ». Tous les champs `s2=−1 C=0 D=0`.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | play_track | 8 (0x08) | (1<<3)\|2 | 0x000 | char[128] | 0x80 | [CONFIRMÉ] log « play_track: %s » |
| 2 | ms_played | 16 (0x10) | (2<<3)\|0 | 0x088 | u64 type 0x202 size 8 | 8 | [CONFIRMÉ] log « ms_played: %llu » |
| 3 | (non nommé str16) | 26 (0x1A) | (3<<3)\|2 | 0x090 | char[16] | 0x10 | [DÉDUIT] — source DAT_10D4BDAC |
| 4 | (non nommé u64) | 34 (0x22) | (4<<3)\|0 | 0x0A8 | u64 type 0x202 size 8 | 8 | [DÉDUIT] — paire i32 depuis global+0x18/0x1C |
| 5 | playback_id_v3 | 42 (0x2A) | (5<<3)\|2 | 0x0B0 | char[33] | 0x21 | [CONFIRMÉ] log « playback_id_v3: %s » |
| 6 | next_playback_id | 50 (0x32) | (6<<3)\|2 | 0x0D1 | char[33] | 0x21 | [CONFIRMÉ] log « next_playback_id: %s » |
| 7 | (non nommé str32) | 58 (0x3A) | (7<<3)\|2 | 0x0F2 | char[32] | 0x20 | [DÉDUIT] — param_5 |
| 8 | (non nommé str30) | 66 (0x42) | (8<<3)\|2 | 0x112 | char[30] | 0x1E | [DÉDUIT] — param_6 |

### 3.18 Error response — entrée 23 @0x10CAD7FC (décode sur erreurs HTTP)

Décodée quand `in_r5 ∈ [−1998,−999]` (chemins conflict/register). Logs : « Failed to decode error response: %s »,
« Message: %s (%s, %d, %s) » (buffers 96/64 o cohérents avec les sizes 0x60). Nom [DÉDUIT]. Span 0x104.

| fn | nom | tag | décomposition | offset | type C | taille | statut |
|---|---|---|---|---|---|---|---|
| 1 | error code | 8 (0x08) | (1<<3)\|0 | 0x000 | int32 type 2 | 4 | [DÉDUIT] log « Error code %d » |
| 2 | message (partie 1) | 16 (0x10) | (2<<3)\|2 | 0x004 | char[64] | 0x40 | [DÉDUIT] |
| 3 | message (partie 2) | 26 (0x1A) | (3<<3)\|2 | 0x044 | char[96] | 0x60 | [DÉDUIT] |
| 4 | message (partie 3) | 34 (0x22) | (4<<3)\|2 | 0x0A4 | char[96] | 0x60 | [DÉDUIT] — log « (%s, %d, %s) » |
### 3.19 Volume request (/volume, type 7, cb FUN_10AF790C) — [DÉDUIT, incertain]

Opcodes 0x23/0x24 → `FUN_10AF7D20(ctx+0x2B0, valeur)`. Sender jumeau `FUN_10AF798C`/`FUN_10AF7D20` :
ctx volume : [0] = ongoing (max 5), [2]/[3] = fenêtre rate-limit (200 ms), [4] = volume pending,
[5] = retry planifié, [6] = queue (items 8 o), [7] = fn envoi, [8] = buffer topic (+0x20).
Payload **≤ 17 octets** (fenêtre auStack_50..auStack_3F). Rate-limit : erreurs −1000 (0xFFFFFC18) / −302
(0xFFFFFED2) → « rate limited » → retry FUN_10ADA884 (500 ms). Logs : « Sent volume request, volume %u,
ongoing %u, ch %d », « Pending volume %u, %u/%d ongoing », « Failed to send volume request (error %d) ».

**Builder** : `FUN_10AF1B88` (seuls appelants = les deux senders volume) est le **milieu d'une chaîne
plus grande** couvrant les entrées 21..31 en paires (encode→init) sur le même struct/buffer, avec un
**decode de l'entrée 23** en milieu de chaîne (0x10AF1AD0 → 0x10AF89D0). En entrant par FUN_10AF1B88,
seuls les paires e28..e31 s'exécutent. Sémantique exacte non résolue (Limites).

Candidats les plus plausibles pour le payload volume (layouts e28/e30, 2 champs chacun) :

| entrée | fn | tag | offset | type C | taille |
|---|---|---|---|---|---|
| 28 | 1 | 8 | 0x000 | type 0x202 size 4 (int-ish) | 4 |
| 28 | 2 | 16 | 0x008 | u64 type 0x202 size 8 | 8 |
| 30 | 1 | 8 | 0x000 | int32 type 2 | 4 |
| 30 | 2 | 16 | 0x008 | u64 type 0x202 size 8 | 8 |

[DÉDUIT] lecture : volume u32 (fn1) + timestamp/canal u64 (fn2) ; payload ≤ 17 o compatible (tag+4 + tag+8 ≈ 11 o).
**Non confirmé** — la chaîne e21..e31+decode e23 reste expliquable seulement par un usage interne inconnu.

### 3.20 Annexe — content_encryption_key request (table @0x10CB81E0, type 3)

Hors périmètre playback (demande de clé). Topic `%s/content_encryption_key/%s` (trampoline FUN_10AD6F60,
key id via FUN_10B10A1C). Émetteur `FUN_10B1AB5C` : struct local = {int32=4 @0, DAT_10CB81D0..DC @4..0x10,
int32=1 @0x14, cmd ∈ {1,2,3} sinon 0 @0x18} ; encode vers fenêtre 32 o ; envoi type 3.

| fn | tag | décomposition | offset | type C | taille | note |
|---|---|---|---|---|---|---|
| 1 | 8 | (1<<3)\|0 | 0x000 | int32 type 2 | 4 | = 4 (constante) |
| 2 | 16 | (2<<3)\|2 | 0x004 | blob type 0x201 (w4=0x10) | 16 | = 4 u32 DAT_10CB81D0..DC = 0x01AA2F69, 0xBF9196C6, 0xF832E0FB, 0x2E6CB687 |
| 4 | 34 | (4<<3)\|0 | 0x014 | int32 type 2 | 4 | = 1 |
| 5 | 42 | (5<<3)\|0 | 0x018 | int32 type 2 | 4 | cmd ∈ {1,2,3} sinon 0 |

fn 3 absent. [DÉDUIT] — table et champs entièrement lus ; rôle métier inconnu.

### 3.21 Annexe — annonce capabilities racine /devices (type 9)

Opcodes 0x50 (envoi) et 0x7E (« Capabilities updated », memcpy 0x88 → ctx+0x220, ptr ctx+0x218).
Payload 0x88 construit par `FUN_10AE52FC` — **descripteur inconnu** (pas de table identifiée). [DÉDUIT/Limites]

### 3.22 Entrées non rattachées à un message

- **Entrée 0** (span 0x34, 9 champs) : fn1 type 0x22 size 4 @0 ; fn2 blob type 0x231 size 0x14 (w4=0x14) @4 ;
  fn4..fn9 int32 type 2 @0x18..0x2C ; fn10 type 0x42 size 4 @0x30. Aucune référence dans les décompilations lues.
- **Entrée 15** (span 0x85, 7 champs) : fn1 u64 @0 ; fn2 D=7 (0x54) @8 ; fn3 D=12 (0x1C) @0x5C ;
  fn4 type 0x202 size 4 C=9 (0xFFFFFFFF) @0x78 ; fn5 int32 @0x7C ; fn6 type 0x202 size 4 @0x80 ; fn7 bool type 4 @0x84.
  Ressemble à un message « state+machine+timing » — non rattaché.
- Sous-messages déjà décrits : 2 ({bool,bool} — reg fn34), 3 (devresp fn12), 5/6 (3 bools wrapper — state_machine fn5),
  9/10 (record), 20/21 (PlayCommand), 28/29/30 (volume chain / reg).
- Entrées 29 (D=29, {int32 type 0x202 fn1 @0, char[65] fn2 @4, bool fn3 @0x45}) et 30 (D=30,
  {int32 fn1 @0, u64 fn2 @8}) : layouts donnés, rôle inconnu (utilisés par reg fn25/fn28).

---

## 4. Noms prouvés — provenance

| nom | source | emplacement |
|---|---|---|
| state_machine_id | assert « tmp_replace_cmd->state_machine.state_machine_id[0] != 0 » | D=13.f00 @0 (et copie D=7.f00) |
| state_id | logs « expected state_id %s got %s », « Ignore correcting PUT state. state_id mismatch %s vs %s » | entrée 11.f01 @0 ; record+0 ; ctx+0x2D8 ; cache obj+0x4E0 |
| paused | log « expected paused %d got %d » ; « Sending state conflict: ... paused: %d » | D=8.f02 @4 ; ctx+0xCDD7 |
| first_state.state_index | log « first_state.state_index %d out of range » | D=8.f00 @0 |
| external_url | log « External URL=%s, num_files=%d, state_id=%s » | entrée 1.f22 @0x3F4 (str256) |
| num_files | même log (*(obj+0x360)) | entrée 1 mot caché @0x360 (aussi gate f02) |
| play_track / ms_played / playback_id_v3 / next_playback_id | log « TSV: play_track: %s ** ms_played: %llu ** playback_id_v3: %s ** next_playback_id: %s » | TSV fn1/fn2/fn5/fn6 |
| state_machine (nom du D=13) | assert ci-dessus | entrée 13 |
| state_ref / « previous state reference » | log « Got previous state reference that doesn't match our current local state reference, ignoring state response » | D=7 / entrée 7 |
| tp_StateResponse / StateResponse | logs « Failed to decode tp_StateResponse. », « Failed to decode StateResponse » | entrée 16 |
| ReplaceStateCommand | topic « replace_state » (+ observe_state, stop_and_observe) — nom de tâche | entrée 14 |
| StateConflictRequest / Response | log « Sending state conflict: ... », « Failed to decode StateConflictResponse: %s », assert « StateConflictResponse failed » | entrées 17/18 |
| DevicesResponse | log « Failed to decode DevicesResponse », assert « DevicesResponse failed » | entrée 4 |
| register request (DevicesRequest) | log « Failed to send register request (registered:%d) (error %d) » ; topic racine devices | entrée 31 |
| PlayCommand | log « Error encoding PlayCommand request! » | entrée 22 |
| ConnectShuffleRequest / ConnectRepeatRequest | logs « Error encoding Connect...Request! » | entrées 25/26 |
| ConnectPullPlaybackRequest | log « Error encoding ConnectPullPlaybackRequest! » | entrée 27 |
| AddToQueueCommand | log « Error encoding AddToQueueCommand! », « Queueing delayed URI (%s) » | entrée 24 |
| SetVolumeCommand | log « Failed to decode SetVolumeCommand: %s », assert « SetVolumeCommand failed » | entrée 19 |
| TSV | log « TSV: ... », « Failed to send tsv (error %d) » | table 0x10CB00D8 |
| StateRequest (PUT state) | log « Failed to send put state request (error %d) » ; topic /state type 7 cb FUN_10AEDE04 | payload inconnu (Limites) |
| error response | log « Failed to decode error response: %s » | entrée 23 |

---

## 5. Limites

1. **Anomalie de cible bl/bc (résolue mais contournée)** : vraie cible = `a + (LI/BD << 2)` sans +4
   (biais −1 unité dans l'encodage du binaire vs architecture). Preuves : 8+ échantillons (entrées stwu
   Ghidra, helper 0x10AF81DC, boucles `mr r4,r30`). ppcdec.py imprime des cibles biaisées +4
   (vraie cible = imprimée − 4) ; non « corrigé » dans l'outil, documenté ici.
2. **Paradoxe r0/LR non résolu** : coexistence de `mflr r0` et de chargements de constantes via
   `addis rX,r0` (qui exigent r0=0) — non expliquée.
3. **Numérotation CR/BO/BI non résolue** ; XOs inconnus (824, 32, 235, 24) + op19 0x4CC63182 ;
   bug imm ori/andi de ppcdec.py corrigé en session antérieure (documenté).
4. **Sémantique de `w4` non universelle** : count prouvé sur 9 tableaux (§2.5), mais entrée 18 = max
   (compteur dynamique @0), entrées 0.f01/1.f02 = écho de taille (blob), entrée 21 f02 = trou 0x50.
5. **Entrée 21 / entrée 22.f06 (D=21)** : size déclarée 0x188 mais tiling interne ne couvre que 0x138
   (trou 0x50 inexpliqué).
6. **Entrée 1.f01 self-nesting** : D=1 avec stride 0x34 ×3 (gate 0x360 ✓) alors que le descripteur
   imbriqué (entrée 1) implique un span 0x500 — tension non résolue.
7. **Mots cachés hors descripteur** : count entrée 18 @0 ; num_files @0x360 et compteur @0x4F4 (entrée 1) ;
   state_id caché @0x4E0 (48 o, chevauche la queue de str256 → bizarrerie) ; ptr objet record @0x28 ;
   mots de gate (0x5C, 0xD8, 0x150, 0x2C8, 0x2D0, 0x358, 0x36C, 0x3C34, 0x6010, 8, 0xA0).
8. **Builder volume FUN_10AF1B88** : milieu d'une chaîne e21..e31 (encode→init) + decode e23 —
   format wire volume exact incertain ; candidats e28/e30 seulement [DÉDUIT].
9. **StateRequest payload inconnu** : PUT /state type 7 (FUN_10AEA930) — payload/longueur non identifiés.
10. **Entrées 0 et 15 non rattachées** ; trous de fn dans plusieurs messages (reg : 11 trous ; devresp : 8 ; etc.).
11. **Taxonomie des types de code partielle** : 0x22/0x42/0x201/0x205/0x211/0x222/0x231/8 sémantique
    exacte incertaine ; branchement encodeur sur `type & 3` (`cmpli r8,2`) sans résolution CR.
12. **TSV fn3/fn4/fn7/fn8 non nommés** ; fn3 depuis DAT_10D4BDAC ; fn4 = paire i32 global+0x18/0x1C.
13. **« first_state » (D=8) apparaît deux fois dans ReplaceStateCommand** (fn5 @0x606C, fn7 @0x607C) —
    tension de nommage ; le check d'index observe_state lit une copie (chemin 0xCD18 = 0x6C9C+0x607C).
14. **Entrée 16 span 0x6078 vs buffer décode 0x608C** : buffer dimensionné pour ReplaceStateCommand.
15. **Header entrée 4 spécial** : A=0xFC (= span, prouvé), B=0x0100 — sémantique de B inconnue ;
    A/B/C/D des autres entrées (0xFFFF/0/0xFFFF/0) non compris.
16. **Défauts de largeur mixte** : C=9 = 0xFFFFFFFF (u32) alors que les autres défauts sont des i64.
17. **Capabilities (type 9)** : payload 0x88 construit par FUN_10AE52FC, descripteur non identifié.
18. **Analyse statique uniquement** : aucun test dynamique (binaire UNTRUSTED, oracle nop_loop en cours —
    Ghidra/analyzeHeadless interdits) ; quelques décompilations lues partiellement (grep/cases isolées).

---

*Fin du document. Parsing brut complet : `/tmp/nanopb_work_1342287/parse_out.txt` (280 lignes).*
