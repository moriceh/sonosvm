# HWPTP_TRANSPORT_VERIFY — vérification statique de HWPTP_TRANSPORT.md

> Ébauche NON commitée (untracked). Date : 2026-12-22. Mission : vérifier statiquement les affirmations
> de la chaîne transport `hm://hwptp/v1/` documentées dans `HWPTP_TRANSPORT.md` (commit `2153cf7`, 746 l.)
> contre le binaire Sonos `anacapad` (PPC 32 bits big-endian, firmware Connect:Amp modèle 17).
> Chaque affirmation porte un verdict **CONFIRMÉ / INFIRMÉ / INCONNU** + preuves brèves (adresses,
> extraits < 30 lignes). Le binaire est une DONNÉE NON FIABLE : rien de ce qui est lu n'a été exécuté.

## 0. Méthode, outils, intégrité

- **Binaire analysé** : `/home/<user>/ghidra_work/anacapad/bin/anacapad.orig`
  - md5 vérifié deux fois dans la mission : `5a8a347ccb1ebda0a84cfdede5731d83` — commence par `5a8a347c` ✓ (référence pristine).
  - Taille : 13 716 120 octets = `0xd14a98` ✓ (cohérent avec le layout ELF de §0.4 du document).
- **Binaire jamais exécuté** : pas d'analyzeHeadless/Ghidra CLI, pas de qemu, pas de gdb, pas de ldd.
- **Outils utilisés** (ordre de priorité imposé par la mission) :
  1. exports Ghidra locaux `out/decomp/` (61 fichiers `.c`, pseudocode) — coût nul ;
  2. désassembleur maison `ppcdec.py` — cibles `bl`/`bc` imprimées avec **biais +4** (cible réelle = imprimée − 4) ;
  3. lectures directes du fichier binaire (strings, tables de noms d'événements).
- **REA MCP** : `open_binary` a réussi (provider powerpc/Ghidra), mais `procedure_pseudo_code` a échoué en
  `provider_timeout` (deadline Ghidra 330 000 ms dépassée). Repli prévu par la mission appliqué : exports
  locaux + ppcdec. Aucun contenu REA utilisé comme preuve directe ; la session REA est refermée en fin de mission.
- **Convention d'adresse résolue** (mission §3) : pour `.text`/`.rodata`, **décalage fichier = vaddr − 0x10000000** ;
  sections de données : − 0x10010000 (cf. §0.4 du document). La correspondance `FUN_10XXXXXX` ↔ décalage fichier
  `0xXXXXXX` est **confirmée par lecture directe** : la chaîne `hm://hwptp/v1/` est au décalage fichier `0xCB0080`
  = vaddr `0x10CB0080` (cf. §5).
- **Vérification de la premisse « décalage fichier 0x1B13188 »** (mission §3) : `grep` sur `HWPTP_TRANSPORT.md`
  ne trouve **aucune occurrence** de `0x1B13188` (ni minuscule) — le document utilise partout `FUN_10b13188` /
  `0x10B13188` (convention Ghidra). Sous la convention confirmée ci-dessus, le décalage fichier correct de
  `FUN_10b13188` est **`0xB13188`**. La premisse de la mission ne correspond à rien dans le document commité ;
  si elle avait été écrite telle quelle, elle serait fausse (préfixe `1` en trop).

## 1. Q1 — Chaîne vtable d'envoi FUN_10af1c28 → FUN_10b13188

**Verdict : CONFIRMÉ.**

La mission demande de vérifier : (a) l'init FUN_10af1c28 écrit `FUN_10b13188` dans la vtable à `ctx+0x1F188` ;
(b) FUN_10af1c28 enregistre le bus avec le préfixe `hm://hwptp/v1/` et le dispatcher FUN_10aee5e8.

Dump ppcdec 0x10af1c28-0x10af1ec0 (citations du document §1, revérifiées ligne à ligne) :

```
10af1c90: 3ca010b1  addis r5,r0,4273              ; r5 = 0x10B10000
10af1c98: 38a53188  addi r5,r5,12680              ; r5 = 0x10B13188  ← FUN_10b13188
10af1ca0: e3dc0002  addis r28,r31,2               ; r28 = ctx + 0x20000
...
10af1ccc: 90bcf188  stw r5,-3704(r28)             ; *(ctx+0x1F188) = FUN_10b13188  ★
...
10af1d08: 93dcf18c  stw r9,-3700(r28)             ; *(ctx+0x1F18C) = 1
```

- `ctx` = bloc de taille `0x1F198` (descripteur + 8) ; memset initial via stub `0x10d26dfc` ;
  défauts `3` @ `ctx+3040/3044/3048` ; `ctx+532` = 16 demi-mots ; `ctx+3070` = 1.
- **Enregistrement du bus** (même fonction) : `r3 = 0x10CB0080` (préfixe, cf. §5), `r4 = 0x10AEE5E8`
  (dispatcher, cf. §7), puis `10af1d34: bl` → cible réelle `0x10b13f40` = FUN_10b13f40
  (prefix, dispatcher, ctx) → écrit `bus+504` (copie du préfixe), `bus+568` (dispatcher), `bus+572` (ctx).
- Init de l'raise : `r3 = 92` (`0x5c`), `bl` → `0x10ada558` = FUN_10ADA55C (code 0x5c) — cohérent avec
  la table de noms d'événements §7.
- **Appelants** : FUN_10af1c28 n'a **aucun appelant direct** (`bl`) ; il est référencé comme valeur brute
  dans `.rodata` au décalage fichier `0xcab32c` (table de module ~`0x10CAB2F8-0x10CAB334`) → démarrage
  piloté par table **[DÉDUIT]**, ce que le document §1 signale déjà de la même façon.

Le point d'entrée `FUN_10b13188` est bien **installé dans la vtable** (`*(ctx+0x1F188)`) et la chaîne
`init → vtable → FUN_10b13188` est établie. (Réserve mineure déjà documentée §1 ligne 159 du document :
le 8e argument « extra » du pointeur de fonction n'a pas été observé — cf. §9.)

## 2. Q2 — Slot bus → ring TX 8192 o → pool

**Verdict : CONFIRMÉ** (avec la nuance que le chemin est un **file d'attente en mémoire**, pas un appel
réseau direct — ce que le document §2.1 affirme déjà explicitement : « file d'attente en mémoire, pas un
appel réseau »).

**Étape 1 — FUN_10b13188 = occupation d'un slot de file (pas de socket).** Dumps complets
0x10b13188-0x10b13520 (document §2.1) :
- erreurs : `−21` (bus/sub null), `−19` (état bus > 6), `−15` (16 slots pleins) ;
- file : 16 slots × 12 o à `bus+16+12k` ; layout slot : `[0]`=flag, `[1]`=arg5, `[2-3]`=compteur 16 bits,
  `[4-7]`=arg6, `[8-11]`=arg7 ;
- handler `0x10b1334c` ; frame_ctor `bl` → cible réelle `0x10b12e38` ; succès → retour `k+65` ;
  high-water `bus+576`.
- **0 appel vers libcurl ni socket** dans la plage — confirmé par le balayage du document §2.3
  (0 I/O direct dans 0x10AC0000-0x10AF0000, 0 `bl` vers hwmessagelib).

**Étape 2 — ring TX 8192 o.** Init MediaOut FUN_10ADD328 (document §2.2.1) :
- `ring_init(desc=ctx+17540, buf=ctx+132, 17408)` → RX ;
- `ring_init(desc=ctx+25748, buf=ctx+17556, 8192)` → **TX 8192 o** ★ ;
- `transport_ctor FUN_10b09a44(ctx+25748, ctx+25796)` ; `ctx+88 = −1` ; `ring_init = FUN_10b0dccc`
  (desc[0]=buffer, desc[4]=size, desc[8]=desc[12]=0).

FUN_10b09a44 (document §2.2.2) : objet 52 o, `obj[0]`=desc TX, `obj[4]`=workspace,
**`*0x10D4D8A8 = obj`** (writer unique du transport global).

**Étape 3 — ring_send FUN_10b09608** (document §2.2.3) : lit le transport via `*0x10D4D8A8`,
`size = desc[4]` (8192), `head = desc[8]`, réserve 6 o, capacité → **`−10`** (chemin 0x10b097e4) ;
`workspace[0]` compteur += 1 ; `ring_append FUN_10b0934c` ; checksum `FUN_10b191c4` ;
trailer `ring_append2 FUN_10b0e14c` ; log `"Sent %s(%d) to ap Size %d"`.

**Étape 4 — pool d'événements.** Push `FUN_10AD8EE4` (45 appelants ; pool = `*0x10D4BD9C` ; stride 72 ;
compteur @ 8268 (==0/==8 → handler 0x10ad8f8c), curseur @ 8264). Init pool 0x10AD9B8C (taille ≤ 8295,
objet 8296 o, writer unique `10ad9bf4: 93f7bd9c stw r31,-16996(r23)`, appelant unique 0x10ADAF40).
Drain `FUN_10B114C8` (sérialiseur `FUN_10AF9C24`, tables 0x10CB70FC / 0x10CB7088, memmove stub 0x10d264f4).

Conclusion : le chemin `slot (bus) → frame_ctor → ring TX 8192 → pool` est **établi de bout en bout**,
avec les adresses globales de §0.4 du document : bus = `*0x10D4DCAC`, transport = `*0x10D4D8A8`,
pool = `*0x10D4BD9C`.

## 3. Q3 — Payload 0x88 (136 o) verbatim

**Verdict : CONFIRMÉ** — layout revérifié **indépendamment** par ppcdec sur la plage 0x10ae5380-0x10ae5420
(builder FUN_10AE52FC) ; chaque écriture correspond à une ligne du tableau §3.5 du document.

Allocation du buffer (export Ghidra `send_putstate__FUN_10aea930`) : `FUN_10ad8d58(0x88)` → 136 o
(`addi r3,r0,136` + `bl` vers l'entrée réelle 0x10AD8D58, imprimée 0x10ad8d5c avec biais +4).

Écritures observées dans le builder (ppcdec, cibles réelles) :

```
10ae53d8: stw r10,0(r31)    ; buf[0..3]   = *(ctx+240)        (arg compteur bas)
10ae53e0: stw r9,4(r31)     ; buf[4..7]   = *(ctx+244)        (arg compteur haut)
10ae53ec: bl 0x10d264e4     ; memcpy(buf+8, ctx+0xCD84, 84)   → buf[8..91]  (stub = memcpy)
10ae53f0: lbz r9,91(r31)
10ae53f8: xori r9,r9,1
10ae5400: stw r9,92(r31)    ; buf[92..95] = ~buf[91]
10ae53f4: stw r24,96(r31)   ; buf[96..99] = arg3 (position)
10ae53fc: stw r21,124(r31)  ; buf[124..127] = arg7
10ae5408: stw r23,128(r31)  ; buf[128..131] = arg9 (pile)
10ae5404: stw r22,132(r31)  ; buf[132..135] = arg8
```

Correspondance avec le tableau §3.5 du document : `[0..3]`=ctx+240, `[4..7]`=ctx+244, `[8..91]`=copie
84 o de ctx+0xCD84, `[92..95]`=~buf[91], `[96..99]`=arg3, `[100..103]`=FUN_10af30e0(ctx[728])[168],
`[104..107]` non observé, `[108]`=ctx+3070, `[109..111]` non observé, `[112..115]`=(ctx[728])[40][680],
`[116..119]`=(ctx[728])[40][656], `[120..123]`=arg4, `[124..127]`=arg7, `[128..131]`=arg9,
`[132..135]`=arg8. → **layout verbatim confirmé** ; les champs `[104..107]` / `[109..111]` restent
non observés (cf. §9), comme le signale déjà le document §3.5.

Rapprochement des tables de descripteurs du sérialiseur `FUN_10AF9C24` (re-vérifié) : `r27 = 0x10CAD5CC`,
`r18 = +180 = 0x10CAD680`, `r17 = +432 = 0x10CAD780` — identique au document §3.5.

## 4. Chaîne de résolution `hm://hwptp/v1/...`

**Verdict : CONFIRMÉ.**

Strings vérifiées par lecture directe du fichier binaire (décalages = vaddr − 0x10000000) :

| Décalage fichier | vaddr | Chaîne |
|---|---|---|
| 0xCB0080 | 0x10CB0080 | `hm://hwptp/v1/` (préfixe d'enregistrement) |
| 0xCA9D8C | 0x10CA9D8C | `hm://hwptp/v1/devices` |
| 0xCA9DA4 | 0x10CA9DA4 | `hm://hwptp/v1/tsv` |
| 0xCA9DB8 | 0x10CA9DB8 | `hm://hwptp/v1` |
| 0xCA9EA0 | 0x10CA9EA0 | `hm://hwptp/v2/resolve/%s/%d/%s` |
| 0xCB68DC | 0x10CB68DC | `hm://hwp-events/v1/log_event` |

(6 occurrences `hm://` au total dans tout le binaire — balayage complet, aucune autre.)

Chaîne de résolution établie : FUN_10af1c28 appelle FUN_10b13f40 (préfixe `0x10CB0080`, dispatcher
`FUN_10aee5e8`, ctx) — cf. §1 ; FUN_10b13f40 écrit `bus+504` (copie du préfixe), `bus+568`
(dispatcher), `bus+572` (ctx). À la réception, le bus compare le préfixe et invoque le dispatcher avec
le sujet restant ; FUN_10aee5e8 fait un `strcmp` sur les sujets (cf. §7). La chaîne
`hm://hwptp/v1/<topic>` → dispatcher est donc **établie**.

## 5. §5.9 send_putstate FUN_10aea930 (StateRequest PUT /state)

**Verdict : CONFIRMÉ** pour les affirmations de la mission ; deux points de la mission sont
**conflations à noter** (détails ci-dessous). Le « §5.9 » de la mission désigne `HWPTP_SCHEMA.md` §5.9
(payload StateRequest PUT /state inconnu), et non une section de HWPTP_TRANSPORT.md.

Export Ghidra `send_putstate__FUN_10aea930.c` (195 lignes, lu intégralement) :

```c
/* ligne 109 */ uVar6 = FUN_10ad8d58(0x88);                    /* buffer 136 o ✓ */
/* ligne 110 */ FUN_10ae52fc(param_1, uVar6, uVar4, *(undefined4 *)(param_1 + 0xbf0), 0,
                             local_38, 0, pcVar8, 9);          /* builder 9 args ✓,
                                                                 prev_pos @0xBF0 ✓, arg9=9 ✓ */
/* ligne 114 */ (**(code **)(param_1 + 0x1f188))(7, param_1 + 0xcdd8, uVar6, local_38[0],
                              10, FUN_10aede04, param_1, 0);   /* vtable send type 7 ✓ */
```

- Ligne 102-104 : log `"State update, position: %lu previous position: %lu, empty: %d counter: %lu source: %d"`
  ← `uVar4` (position), `*(param_1+0xbf0)` (prev_pos), 0, 0, **9** → **source = 9 codé en dur** dans
  send_putstate ✓ (la mission dit « tag/source 9 »).
- Lignes 128-135 : `memset(ctx+0x4e0, 0, 0x30)` ou `memcpy(ctx+0x4e0, __src, 0x21)` → **state_id @0x4E0 ✓** ;
  `*(undefined4*)(param_1+0x508) = FUN_10ad9274()` → **timestamp @0x508 ✓** ; `*(void**)(param_1+0x50c) = __src`.
- Lignes 137-139 : log `"Schedule additional PUT state. state_id=%s, timestamp=%llu, reason=%d"` ← ...,9.
- Lignes 146-149 : `uVar4 = FUN_10ad8cec(0x55)` ; log `"raise %s"` ; `FUN_10ada55c(0x55, 0, 0)`
  → raise événement **85** ; table de noms §7 : 85 = `"METADATA"`.
- Ligne 143 : `FUN_10ad8ee4(uVar6, 0x88)` → push pool 136 o ✓ (cohérent avec §2 étape 4).
- Lignes 68/75 : `FUN_10b020c4(ctx+0xcd84, ctx+0x6cf0, 0x32)` et `FUN_10b020c4(ctx+0xcdb6, pcVar8, 0x21)`
  (copie de 50 / 33 o dans le bloc 84 o @0xCD84).

**Corrections / conflations à signaler :**

1. **« opcode 0x50 » (mission) = conflation.** Le builder `FUN_10AE52FC` ne contient **aucun champ 0x50**
   (ses octets `[0..7]` = compteur issu de ctx+0xF0/0xF4). D'après `HWPTP_NANOPB.md` §1.4, l'opcode
   **0x50** appartient au dispatcher interne `FUN_10AEF51C` (« annonce capabilities racine /devices,
   type 9 »). Verdict du sous-point : **INCONNU / conflation** — à ne pas reporter dans une future version
   du document sans recroiser FUN_10AEF51C.
2. **« source 9 codé en dur » est vrai pour send_putstate mais PAS pour sched_putstate.** Dans
   `sched_putstate FUN_10AE5A90`, le log ligne 22-24 prend `source` = **param_7** (raison) ;
   `prev_pos` est lu depuis ctx+0xBF0 (pas un argument). Raisons observées : 4 (ping), 6 (conflit),
   7 (position TL), 0xB (PUT correctif) — corroboration croisée avec HWPTP_NANOPB.md ligne 77.
3. **Limite 9 du document §3.5 LEVÉE.** HWPTP_TRANSPORT.md §3.5 (l. 622-624) indiquait « PUT /state type 7
   (FUN_10AEA930) : FUN_10AEA930 n'a pas été déassemblé dans cette session » ; la présente vérification
   (export Ghidra lu intégralement) confirme que send_putstate utilise le **même builder FUN_10AE52FC**
   (0x88), type 7, source 9, caches 0x4E0/0x508, raise 0x55, push pool. Le payload StateRequest n'est
   donc **pas** un message distinct inconnu : c'est le même blob 136 o que capabilities (type 9).

## 6. Dispatcher FUN_10aee5e8 — sujets `ping`, `log_out`, `product_state_change`

**Verdict : mapped (mapping complet).** Source : export Ghidra
`send_putstate_caller_FUN_10aee5e8__FUN_10aee5e8_0x10aee5e8.c` (lu) + ancrages ppcdec.

**Mécanisme d'entrée (commun à tous les sujets)** — lignes 21-48 : `*(param_1+0xbf0) = 0xffffffff`
(prev_pos = −1) ; si `*(char*)(param_1+0xbde) == 0` → log `"Got %s from hwptp"` puis strcmp ;
sinon si `**(int**)(param_1+0xbf4) == 0` → `uVar2 = FUN_10af274c()` (position depuis la structure
globale @ `0x10D4BEC8` : flag byte +0, value +4, shift +12, offset +16), log `"pos=%u"` si niveau ≥ 6,
cache ctx+0xbf0 ; sinon `*(param_1+0xbf0) = **(param_1+0xbf4)`.

### 6.1 `ping` (lignes 85-93 de l'export)

```c
uVar2 = FUN_10af274c();                                   /* position courante */
if (5 < DAT_10d242c4) { FUN_10aca150(..., 0xa9, &DAT_10caebd4, uVar2); }  /* "pos=%u" */
FUN_10ae5a90(param_1, uVar2, 0, FUN_10aede04, 0, 0, 4);   /* sched_putstate */
return 0;
```

- `&DAT_10caebd4` = `"pos=%u"` (vérifié par lecture directe).
- `FUN_10ae5a90` = `sched_putstate(ctx, position, empty, cb, arg5, arg6, **raison/param_7 = 4**)`,
  cb = `FUN_10aede04` (= dev_firststate). Raison **4 = ping**, corroboration croisée HWPTP_NANOPB.md
  ligne 77 (« raisons observées : 4 (ping), 6 (conflit), 7 (position TL), 0xB (PUT correctif) »).
- Ancrages ppcdec : `0x10aeea18: bl` → 0x10af274c ; `0x10aeea24: mr r29,r3` ;
  `0x10aeea30-40` : arg setup (`r6 = 0x10AEDE04` via addis 4271 + addi −8700 ; `r9 = 4`) ;
  `0x10aeea54: bl` → 0x10ae5a90.
- **Traitements** : le ping **déclenche un sched_putstate** (raison 4) avec la position courante ;
  il ne fait pas de raise d'événement, ne modifie pas la file, ne répond pas par un message hwptp.

### 6.2 `log_out` (lignes 76-84 de l'export)

```c
if (4 < DAT_10d242c4) {
    uVar2 = FUN_10ad8cec(0x50);                           /* nom d'événement */
    FUN_10aca150(..., 0xa43, "raise %s", uVar2);
}
FUN_10ada55c(0x50, 0, 0);                                 /* raise */
return 0;
```

- `FUN_10ad8cec(0x50)` → `"LOGOUT_REQUESTED"` (table de noms @ `0x10CAA044`, entrée 80 ; vérifié).
- `FUN_10ada55c(0x50, 0, 0)` = raise inconditionnel de l'événement **80** dans le pool `*0x10D4BD9C`
  (capacité 47/48, magique 0x2AAAAAAB).
- **Traitements** : le payload du message est **jeté** ; seul un événement interne 80 (LOGOUT_REQUESTED)
  est posé dans le pool. Pas de réponse hwptp, pas de sched_putstate.
- Ancrage ppcdec : `0x10aee7d0: addi r3,r0,80` ; `0x10aee7d4: bl` (imprimé 0x10ada560 → réel 0x10ADA55C).

### 6.3 `product_state_change` (lignes 146-153 de l'export)

```c
if (4 < DAT_10d242c4) {
    uVar2 = FUN_10ad8cec(0x58);
    FUN_10aca150(..., "raise %s", uVar2);
}
FUN_10ada55c(0x58, 0, 0);
return 0;
```

- `FUN_10ad8cec(0x58)` → `"NEW_PRODUCT_STATE"` (entrée 88 de la table @ `0x10CAA044`).
- `FUN_10ada55c(0x58, 0, 0)` = raise inconditionnel de l'événement **88** (NEW_PRODUCT_STATE).
- **Traitements** : identique à log_out — payload jeté, seul un événement interne 88 dans le pool.
- Ancrage ppcdec : `0x10aeea5c: addi r3,r0,88` ; `0x10aeea60: bl` (imprimé 0x10ad8cf0 → réel 0x10AD8CEC,
  la recherche de nom utilisée dans le bloc conditionnel ; le raise suit le bloc).

**Aide à la lecture des codes** : `FUN_10AD8CEC(code)` = table de noms (borne 150 → `"UNKNOWN"` @
0x10B83478 ; table @ 0x10CAA044 + 4×code, 151 entrées, entrée 0 = `"KORN_INITIALIZED"`).
`FUN_10ADA55C(code, val, ptr)` = raise dans le pool. **Mise au point importante** (réseau d'erreurs
de session résolu) : les cibles `bl` imprimées par ppcdec suivent **toutes** la règle +4 (réelle =
imprimée − 4) — `0x10ada560` (log_out) et `0x10ad8cf0` (product_state_change) sont deux **fonctions
distinctes** (raise vs lookup de nom), pas une divergence de convention.

### 6.4 Rappel des autres sujets (pour exhaustivité du dispatcher)

`set_volume` (l. 50-75 : décode SetVolumeCommand ; échec → raise 0x23 + log ; succès → `"Failed to
decode SetVolumeCommand: %s"` + assert `"SetVolumeCommand failed"`, retour 3) ; `observe_state`
(l. 94-143 : exige `*(char*)(param_1+0xc)`, chemin "OBSERVE", memcpy ctx+0x6c9c ← ctx+0xc10 (0x608c o),
checks first_state.state_index, FUN_10ae51a8 / FUN_10ae5d64 / FUN_10aea0ac(param_1,3)) ;
`stop_and_observe` (l. 144, 162+ : chemin "STOP_OBSERVE", même pattern) ; `replace_state` (autre branche
strcmp) ; sujet inconnu (l. 155-160) : `"Got unknown command from HWPTP: %s"` → **retour 3** — correspond
exactement à HWPTP_NANOPB.md §1.3.

## 7. Tableau de synthèse des verdicts

| # | Affirmation vérifiée | Verdict |
|---|---|---|
| 0 | md5 binaire pristine `5a8a347c…`, taille 0xd14a98 | **CONFIRMÉ** |
| 0 | Convention adresse : off fichier = vaddr − 0x10000000 ; FUN_10XXXXXX ↔ 0xXXXXXX | **CONFIRMÉ** |
| 0 | Premisse mission « off 0x1B13188 » | **INFIRMÉ** (absent du document ; off correct = 0xB13188) |
| 1 | Q1 : init FUN_10af1c28 écrit FUN_10b13188 en vtable ctx+0x1F188 ; enregistrement bus préfixe + dispatcher | **CONFIRMÉ** |
| 2 | Q2 : slot bus (16×12 o) → ring TX 8192 o → pool ; pas d'I/O direct | **CONFIRMÉ** |
| 3 | Q3 : payload 0x88 (136 o) verbatim, layout §3.5 | **CONFIRMÉ** |
| 4 | Chaîne hm://hwptp/v1/… → préfixe bus+504 → dispatcher bus+568 | **CONFIRMÉ** |
| 5 | §5.9 send_putstate : buffer 0x88, builder 9 args, prev_pos @0xBF0, source 9, vtable type 7, caches 0x4E0/0x508 | **CONFIRMÉ** |
| 5a | §5.9 sous-point « opcode 0x50 dans le builder » | **INCONNU / conflation** (opcode 0x50 = FUN_10AEF51C, pas un champ du builder) |
| 6 | Dispatcher ping / log_out / product_state_change | **MAPPED** (§6.1-6.3) |
| 6 | HWPTP_NANOPB.md §1.3 (sujets) et ligne 77 (raisons 4/6/7/0xB) | **CORROBORÉ** |

## 8. Questions ouvertes (héritées du document §5 + cette vérification)

1. **Sémantique exacte des octets d'en-tête du ring** `[17]`/`[18]` — déjà signalée §5 du document, non levée.
2. **Consommateur du pool** : candidat `0x10ADA43C` non identifié formellement (document §5) ; le drain
   FUN_10B114C8 est établi, mais la boucle de consommation ne l'est pas.
3. **Champs `[104..107]` et `[109..111]` du payload 136 o** : non observés (document §3.5) — à lever
   par capture dynamique (plan §4 du document, hors périmètre statique).
4. **8e argument « extra » du pointeur vtable FUN_10b13188** : non observé (document §1 ligne 159).
5. **Démarrage de FUN_10af1c28** : aucun appelant direct — démarrage piloté par table
   (référence brute .rodata @ 0xCAB32C) ; la table complète des modules n'a pas été re-déroulée.
6. **Opcode 0x50 / FUN_10AEF51C** : à recroiser dans une session dédiée si la distinction
   « StateRequest (type 7) vs capabilities (type 9) » doit être tranchée au niveau du message.