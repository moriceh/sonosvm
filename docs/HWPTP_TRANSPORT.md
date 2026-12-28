# HWPTP_TRANSPORT — Transport physique des messages `hm://hwptp/v1/` (anacapad fw86)

> Document produit le 2026-12-22 par analyse statique. Binaire UNTRUSTED : jamais exécuté.

Binaire analysé : `/home/<user>/ghidra_work/anacapad/bin/anacapad.orig` (ELF PPC32 big-endian ET_EXEC,
taille 0xd14a98, vaddr base 0x10000000). **Attention** : `donor0_jffs2/app/install/bin/anacapad`
= 193-NOP, PAS pristine — ne jamais l'utiliser. Outils : `scripts/ppcdec.py` (autorité du désasm)
et scripts `python3 -I` (ELF, .rela.plt, scans) dans le scratch `/tmp/transport_work_a7f3/`.
Complète `HWPTP_NANOPB.md` (schéma des messages) et `HWPTP_SCHEMA.md` (§6 transport, §7 questions).

**Résumé des réponses** (détail et preuves en §1-§3) :

- **Q1** : le pointeur d'envoi en ctx+0x1F188 est écrit par **FUN_10af1c28** (init du bus hwptp) ;
  la fonction installée est **FUN_10b13188** [CONFIRMÉ].
- **Q2** : FUN_10b13188 n'appelle **ni libcurl ni aucun socket directement** : il occupe un slot
  (16 slots × 12 o dans l'objet bus `*0x10D4DCAC`) et construit une frame via FUN_10b12e38, qui
  aboutit à `ring_send` FUN_10b09608 → ring TX (desc ctx+25748, buffer 8192 o) via l'objet
  transport `*0x10D4D8A8`. L'épuisement du ring passe par la boucle d'événements FUN_10ADC1B8
  (drain FUN_10B114C8 → push pool FUN_10AD8EE4 → pool `*0x10D4BD9C`). Le maillon consommateur
  final du pool (sortie physique réseau) **n'est pas identifié statiquement** (§5). `hm://` est
  résolu en interne : préfixe « hm://hwptp/v1/ » enregistré à l'init via FUN_10b13f40 ; aucun
  DNS/réseau dans la chaîne établie [CONFIRMÉ pour la chaîne, DÉDUIT au-delà du pool].
- **Q3** : layout complet du payload 0x88 (136 o) de FUN_10ae52fc extrait verbatim (§3) ; comble
  HWPTP_NANOPB.md Limite 17 (capabilities : payload 0x88 + tables descripteurs identifiées) ;
  la Limite 9 (StateRequest via FUN_10AEA930) reste hors périmètre des dumps — seul le mécanisme
  d'envoi est commun.
- **Q4** : plan de capture QEMU prospectif en §4 (hooks adresses réelles, watchpoints, capacités
  de drop observables). NON EXÉCUTÉ : le sysroot actuel est piloté par une boucle NOP qui tourne.

---

## 0. Méthode, conventions, corrections

### 0.1 Convention bl/bc (+4)

ppcdec imprime pour `bl`/`bc` une cible biaisée de +4 : **vraie cible = imprimée − 4**
(cf. HWPTP_NANOPB.md §5 Limites 1 ; preuve : 8+ échantillons, entrées stwu Ghidra). Les
adresses d'*instructions* imprimées par ppcdec sont les vraies adresses. Ancres re-vérifiées
cette session :

- memset stub PLT vraie 0x10d26dfc — `bl` @0x10af1c70 imprime 0x10d26e00 (raw `4823518d`).
- ring_send vraie 0x10b09608 — prologue `10b09608: 9421ffc0 stwu r1,-64(r1)` vérifié en
  désassemblant depuis l'adresse vraie.
- ring_init vraie 0x10b0dccc — `10b0dccc: 39200000 addi r9,r0,0` (prologue cohérent).

### 0.2 Symboles PLT (.rela.plt, dump `python3 -I` ce jour)

| stub (vraie) | symbole | usage établi |
|---|---|---|
| 0x10d264e4 | **memcpy** | builder payload §3 (`10ae53ec`) |
| 0x10d264f4 | **memmove** | drain §2.3 (@0x10b11678) |
| 0x10d26dfc | **memset** | inits ctx (§1, §2.2), pool (§2.3) |

Stubs I/O pertinents (r_offset .rela.plt) : accept 0x10d2727c, bind 0x10d27404, connect
0x10d26534, fcntl 0x10d26c44, listen 0x10d26274, poll 0x10d2753c, pthread_create 0x10d264b4,
pthread_once 0x10d274c4, recv 0x10d265fc, recvfrom 0x10d265e4, select 0x10d276d4, send
0x10d26af4, sendto 0x10d264bc, socket 0x10d26994, system 0x10d2746c, write 0x10d276bc.

### 0.3 Scan d'appelants — méthode validée et RÉTRACTION

Méthode : `LI = sx24((w>>2)&0xFFFFFF)` ; `tgt_imprimé = A+4+LI*4` ; A est appelant du stub PLT S
⇔ `tgt_imprimé == S+4`. Validée par recoupement : drain FUN_10b114c8 → 1 appelant 0x10adc854 ;
push pool FUN_10ad8ee4 → 45 appelants.

**RÉTRACTION** : la conclusion de la session précédente « 0 appelant direct PLT I/O /
hwmessagelib / code mort » était un **bug de scan** (double-multiplication du LI). Le rescan
propre trouve des dizaines d'appelants (ex. hwmessagelib connection_init @0x10405d8c, send ×7,
socket ×23, write ×50). Les conclusions « 0 appelant aux 17 wrappers du module socket » et
« 0 réf brute à la vtable 0x10cb2734 » ont été **RE-VÉRIFIÉES ce jour et restent valides**.

### 0.4 Adresses corrigées (globals .bss hwptp)

Tous atteints via `addis rX,r0,4309` (= 0x10D50000) + déplacement négatif :

| global | adresse vraie | D | erreur antérieure corrigée |
|---|---|---|---|
| objet transport | **0x10D4D8A8** | −10072 | — |
| pool/queue | **0x10D4BD9C** | −16996 | « 0x10D5BD9C » (inatteignable en lwz signé) |
| objet bus | **0x10D4DCAC** | −9044 | « 0x10D2DCAC »/« 0x10D5DCAC » (erreur de calcul mental) |

Log level global : 0x10D242C4 (.sdata). Voisin du pool : 0x10D4BDA0 (et 0x10D4BDA4).
Mapping fichier : .text/.rodata → off = vaddr − 0x10000000 ; sections data → off = vaddr −
0x10010000. .plt = NOBITS. .bss = 0x10d29000, taille 0x26c70 (fin 0x10d4fc70).

### 0.5 Deux contextes (ctx) distincts, pontés par les globals

- **ctx bus/eSDK** (alloué par FUN_10af1c28, taille 0x1F198) : vtable d'envoi +0x1F188, champs
  +3040…+3084, +688, +1296, +532, bloc 84 o +0xCD84..+0xCDD8.
- **ctx MediaOut/rings** (alloué par FUN_10ADD328, taille 0x68A0 = 26784) : desc ring RX +17540,
  buffer RX +132 (17408 o) ; desc ring TX +25748, buffer TX +17556 (8192 o) ; workspace +25796 ;
  état +7 ; +88 ; compteurs +25756/+25776/+25780/+25784.

L'entrée d'envoi FUN_10b13188 ponte les deux via les globals §0.4 (bus et transport).

---

## 1. Setter de la vtable — FUN_10af1c28 [CONFIRMÉ]

**Réponse Q1** : c'est **FUN_10af1c28** qui écrit le pointeur d'envoi en ctx+0x1F188, et la
fonction installée est **FUN_10b13188**. Dump 0x10af1c28-0x10af1ec0 (citations ppcdec, cibles
ramenées à leurs vraies valeurs) :

```
10af1c28: 9421ffe0 stwu r1,-32(r1)          ; r30 = arg1 = descripteur module
10af1c38: 3c600001 addis r3,r0,1
10af1c40: 6063f198 ori r3,r3,61848          ; r3 = 0x1F198 (taille ctx)
10af1c4c: 389e0004 addi r4,r30,4
10af1c54: 907e0008 stw r3,8(r30)            ; desc+8 = 0x1F198
10af1c58: 4803351d bl → vraie 0x10ad9174    ; allocateur (r3=0x1F198, r4=desc+4)
10af1c64: 83fe0004 lwz r31,4(r30) … 10af1c6c: lwz r3,4(r30)
10af1c70: 4823518d bl → vraie 0x10d26dfc    ; memset(buffer, 0, 0x1F198)
```

Puis, l'écriture de la vtable (cœur de Q1) :

```
10af1c90: 3ca010b1 addis r5,r0,4273         ; 0x10B10000
10af1c98: 38a53188 addi r5,r5,12680         ; r5 = 0x10B13188  ← FUN_10b13188
10af1ca0: 3f9f0002 addis r28,r31,2          ; r28 = ctx+0x20000
10af1ccc: 90bcf188 stw r5,-3704(r28)        ; *(ctx+0x1F188) = FUN_10b13188  ★
10af1d00: 39200001 addi r9,r0,1
10af1d08: 913cf18c stw r9,-3700(r28)        ; *(ctx+0x1F18C) = 1
```

Descripteur module et defaults du ctx :

```
10af1c74/10af1c78: addis 4271 + addi −2788  ; r10 = 0x10AEF51C
10af1c80: 915e0010 stw r10,16(r30)          ; desc+16 = 0x10AEF51C
10af1c84/10af1c8c: addis 4271 + addi −24916 ; r10 = 0x10AE9EAC
10af1c94: 915e000c stw r10,12(r30)          ; desc+12 = 0x10AE9EAC
10af1c9c/ac/b0: stw r9(=3),3040/3044/3048(r31)   ; defaults = 3
10af1cb4: b13f0214 sth r9(=16),532(r31)
10af1cd4: 993f0bfe stb r9(=1),3070(r31)          ; ctx+3070 = 1 (cf. §3, buf[108])
10af1cf0/cfc/d04: stw r10(=−1),3072/0/3084(r31)
10af1ca8/10af1cc0: addis r6,r31,1 + addi r6,r6,−12840 ; r6 = ctx+0xCDD8
10af1ce0: 480063c5 bl → vraie 0x10af80a0          ; r3 = ctx+688 (10af1cd0)
```

Enregistrement du bus hwptp (fin de fonction) :

```
10af1ce4/10af1ce8: addis r3,r0,4306 + lwz r9,17092(r3) ; log level @0x10D242C4 ; cmpli r9,4
10af1d10-10af1d1c: (si level <4) r5=0, r4=ctx+1296, r3=92, bl → vraie 0x10ada558
10af1d24/10af1d28: addis r3,r0,4299 + addi r3,r3,128   ; r3 = 0x10CB0080 = « hm://hwptp/v1/ »
10af1d20/10af1d30: addis r4,r0,4271 + addi r4,r4,−6680 ; r4 = 0x10AEE5E8 (dispatcher RX)
10af1d34: 4802220d bl → vraie 0x10b13f40              ; FUN_10b13f40(prefix, dispatcher, r5=ctx)
10af1d38: (retour 0)
```

La string à 0x10CB0080 = « hm://hwptp/v1/ » a été **vérifiée par lecture directe du fichier**
(.rodata). Preuve [CONFIRMÉ].

Statut d'appel : FUN_10af1c28 a **0 appelant direct** (rescan §0.3) et est référencée comme
valeur brute dans .rodata @fichier 0xcab32c (= vaddr 0x10CAB32C), dans la table de modules
(~0x10CAB2F8-0x10CAB334, cf. §2.4 et §5) → démarrage piloté par table [DÉDUIT].

Cohérence avec HWPTP_NANOPB.md §1.2 : la signature documentée
`FUN_10b13188(type, topic, payload, len, timeout/prio, cb, ctx, extra)` et le fait que le pointeur
est « stockée à ctx+0x1F188 » sont confirmés par les citations ci-dessus.
---

## 2. Transport — de `hm://` au ring physique

### 2.1 Entrée d'envoi FUN_10b13188 [CONFIRMÉ]

Dumps complets 0x10b13188-0x10b13520. Arguments : r3→r29, r4→r28, r5→r27, r6→r26, r7→r30,
r8→r24, r9→r25 (7 arguments registre ; le 8e « extra » de HWPTP_NANOPB.md §1.2 n'a pas été
observé dans la plage déassemblée — §5).

```
10b13188: 9421ffc0 stwu r1,-64(r1)
10b13190: cmpli r7,255                     ; timeout/prio ≤ 255 ; sinon path log 0x10b13404
```

Chargement du bus et de son sous-objet :

```
10b131e0: 3ee010d5 addis r23,r0,4309       ; 0x10D50000
10b131e4: 8137dcac lwz r9,-9044(r23)       ; r9 = bus = *0x10D4DCAC
        ; null → 10b134fc: addi r3,r0,-21 + bl → vraie 0x10b13310 (épilogue, retour −21)
10b131f0: 810900d0 lwz r8,208(r9)          ; sub = bus+208 ; null → −21
10b131fc: 89080007 lbz r8,7(r8)            ; état = sub+7
10b13200: cmpli r8,6                       ; >6 → 10b13468: r3=−19 + bl épilogue (retour −19)
```

Allocation d'un slot parmi 16 (bus+16+12k, k=0..15 ; le champ bus+208 suit immédiatement le
tableau 16×12 = 192 o depuis bus+16) :

```
; lbz r8,off(r9) + addi r31,r9,off + cmplwi r8,0 pour off = 16..196 (pas de 12)
; slot libre (flag==0) → pose r22=k, cibles 0x10b13450 (k=0) … 0x10b134f4 (k=12), 0x10b13348 (k=14)
; slot 15 : 10b13300: addi r22,r0,15 + 10b13308: addi r3,r0,-15 + bc → handler
; les 16 slots occupés → retour −15 (queue/slots pleins)
```

Handler de slot (0x10b1334c) et construction de la frame :

```
10b1334c: a0ff0002 lhz r7,2(r31)           ; compteur 16 bits du slot
10b13354: stw r24,4(r31)                   ; slot+4 = arg6 (r8)
10b1335c: addi r7,r7,1
10b13360: stw r25,8(r31)                   ; slot+8 = arg7 (r9)
10b13364: rlwinm r7,r7,16,0,15
10b13368: 9bdf0001 stb r30,1(r31)          ; slot+1 = arg5 (r7, timeout/prio)
10b1336c: add r7,r7,r22                    ; (compteur + k)
10b1337c: 4bfffabd bl → vraie 0x10b12e38   ; FUN_10b12e38 (frame_ctor) avec r3-r6 = args 1-4,
                                           ; r7 = (compteur+k) mod 2^16, r8 = r10 sauvé
10b13380: cmplwi r3,0                      ; ≠0 → épilogue (propage l'erreur du ctor)
```

Succès :

```
10b13388: lhz r9,2(r31) ; 10b1338c: addi r10,r0,1
10b13390: 995f0000 stb r10,0(r31)          ; flag slot = 1 (utilisé)
10b13398: addi r9,r9,1
10b133a0: b13f0002 sth r9,2(r31)           ; compteur+1
10b133a4: lbz r9,576(r10)                  ; high-water bus+576 (r10 = bus rechargé 10b1339c)
10b133f4/10b133f8: mr r9,r8 + stb r9,576(r10) ; high-water mis à jour
10b133b4: 38760041 addi r3,r22,65          ; retour = k+65 (sémantique DÉDUITE : handle/index)
```

Layout du slot (12 o) : [0]=flag utilisé, [1]=arg5, [2-3]=compteur 16 bits, [4-7]=arg6,
[8-11]=arg7 [CONFIRMÉ par les stw/stb ci-dessus].

**Réponse Q2 (partie 1)** : FUN_10b13188 est une **file d'attente en mémoire**, pas un appel
réseau : ni libcurl (absente des DT_NEEDED, §2.4), ni socket, ni thread dans cette fonction.
`hm://` n'est pas résolu ici : le topic est passé en argument (r4) ; le préfixe « hm://hwptp/v1/ »
a été enregistré à l'init (§1, FUN_10b13f40). La frame part dans le ring TX via FUN_10b12e38
(§2.2). Erreurs : −21 (bus/sub null), −19 (état bus >6), −15 (16 slots pleins) — cohérentes
avec la table d'erreurs de HWPTP_NANOPB.md.

### 2.2 Rings et objet transport

#### 2.2.1 Init MediaOut FUN_10ADD328 [CONFIRMÉ]

Dump 0x10add300-0x10add3e0. 0 appelant direct (rescan) ; référencée dans la table .rodata
(§2.4) → démarrage par table [DÉDUIT].

```
10add328: 9421fff0 stwu r1,-16(r1)         ; r3 = desc
10add330: 392068a0 addi r9,r0,26784        ; 0x68A0 = taille ctx
10add348: 91230008 stw r9,8(r3)            ; desc+8 = 0x68A0
10add350: bl → vraie 0x10ad9174            ; alloc
10add368: 48249a95 bl → vraie 0x10d26dfc   ; memset(buffer, 0, 26784)
10add36c/10add370: addis r9,r0,4270 + addi r9,r9,−15944 ; r9 = 0x10ADC1B8 (event loop)
10add378: 913e000c stw r9,12(r30)          ; desc+12 = FUN_10ADC1B8  ★
10add37c/10add380: addis 4270 + addi −19588 ; r9 = 0x10ADB37C
10add384: 913e0010 stw r9,16(r30)          ; desc+16 = 0x10ADB37C (step/state fn)
10add388-10add398: ring_init(desc=ctx+17540, buf=ctx+132, 17408)   ; ring RX
10add39c-10add3a8: ring_init(desc=ctx+25748, buf=ctx+17556, 8192)  ; ring TX
10add3b0: bl → vraie 0x10b13fa0            ; FUN_10b13fa0(ctx)
10add3b4/b8: mr r3,r30 (ctx+25748) ; addi r4,r31,25796
10add3bc: bl → vraie 0x10b09a44            ; transport_ctor(ctx+25748, ctx+25796)  ★
10add3d4: 913f0058 stw r9(=−1),88(r31)     ; ctx+88 = −1
```

`ring_init` = FUN_10b0dccc (verbatim) : `desc[0]=buffer`, `desc[4]=size`, `desc[8]=0`, `desc[12]=0`
(`10b0dccc: addi r9,r0,0` ; `stw r4,0(r3)` ; `stw r5,4(r3)` ; `stw r9,8(r3)` ; `stw r9,12(r3)` ; `blr`).
`10b0dce4-10b0dcf0` = ring_reset (desc[8]=desc[12]=0). `10b0dcf4` = état/occupation d'un ring
(head/tail vs size) — appelée par la boucle d'événements.

#### 2.2.2 Constructeur transport FUN_10b09a44 [CONFIRMÉ — dump verbatim ce jour]

Contradiction de la session précédente (champ0 vs champ4) **résolue** par ce dump :

```
10b09a44: 9421ffe0 stwu r1,-32(r1)
10b09a50: 7c9e2378 mr r30,r4               ; r30 = arg2 = workspace (ctx+25796)
10b09a5c: 7c7f1b78 mr r31,r3               ; r31 = arg1 = desc TX ring (ctx+25748)
10b09a64: 38600034 addi r3,r0,52           ; taille objet = 52
10b09a68: 4bfcf70d bl → vraie 0x10ad9174   ; alloc(52)
10b09a70: 409e004c bc → 0x10b09ac0         ; si null → erreur
10b09a80: 4821d37d bl → vraie 0x10d26dfc   ; memset(obj, 0, 52)
10b09a84: 81210008 lwz r9,8(r1)            ; r9 = obj
10b09a88: 93e90000 stw r31,0(r9)           ; obj[0] = desc TX (ctx+25748)   ★
10b09a90: 93c90004 stw r30,4(r9)           ; obj[4] = workspace (ctx+25796) ★
10b09a8c: 3d4010d5 addis r10,r0,4309
10b09a98: 912ad8a8 stw r9,-10072(r10)      ; *0x10D4D8A8 = obj               ★ (writer)
10b09a9c: 4bfff849 bl → vraie 0x10b092e4   ; FUN_10b092e4(r3=desc) — rôle DÉDUIT
10b09aa0: 38600000 addi r3,r0,0            ; retour 0
```

Donc : l'objet transport (52 o, tas) a `obj[0]` = **pointeur vers** la desc du ring TX et
`obj[4]` = **pointeur vers** le workspace. Il n'y a pas de contradiction avec ring_send (§2.2.3) :
la déréférence de champ4 y lit/écrit le mot 0 du workspace (compteur de messages), pas une desc.

#### 2.2.3 ring_send FUN_10b09608 [CONFIRMÉ]

Arguments : r3=type (→r25), r4=liste de segments (→r31, descriptors 8 o), r5=nb segments,
r6=enc. Somme des tailles (boucle 0x10b0965c-0x10b09668 : `lwz r9,4(r8)` ; `addi r8,r8,8` ;
`add r29,r29,r9`) → r29 = Σ tailles.

Bloc capacité (verbatim ce jour) :

```
10b0966c: 3d4010d5 addis r26,r0,4309       ; 0x10D50000
10b09670: 80fad8a8 lwz r7,-10072(r26)      ; r7 = transport = *0x10D4D8A8
10b09674: 81070000 lwz r8,0(r7)            ; r8 = desc TX (obj[0])
10b09678: 81480004 lwz r10,4(r8)           ; r10 = desc[4] = size (8192)
10b0967c: 81280008 lwz r9,8(r8)            ; r9 = desc[8] = position head
10b09680: 7d295050 X31 XO=40 RT=9 RA=9 RB=10 ; opération non mnémorisée par ppcdec (§5)
10b09684: 3929fffa addi r9,r9,-6           ; réserve 6 o
10b09688: 7f89e800 cmp-family XO=0 RT=28 RA=9 RB=29
10b0968c: 409d0158 bc → 0x10b097e4         ; capacité insuffisante → −10 (path établi)
10b09690: 81270004 lwz r9,4(r7)            ; r9 = &workspace (obj[4])
10b0969c: 80720000 lwz r3,0(r9)            ; r3 = workspace[0] (compteur)
10b096ac: stw r10,0(r9)                    ; workspace[0] += 1 (via addi r10,r3,1 @0x10b096a8)
```

En-tête de trame (3 o empilés à r1+16) et premier append (verbatim ce jour) :

```
10b096b0: 4bfcd185 bl → vraie 0x10ad6834   ; FUN_10ad6834 (helper varint/compteur)
10b096b4-b8: r9 = *0x10D4D8A8 ; r3 = obj[4] (workspace)
10b096bc: 38a00004 addi r5,r0,4            ; len 4
10b096c0: 38810010 addi r4,r1,16           ; src = en-tête r1+16
10b096c4: 38630008 addi r3,r3,8            ; dst = workspace+8
10b096c8: 4800cc2d bl → vraie 0x10b162f4   ; FUN_10b162f4(dst=ws+8, src=r1+16, 4)
10b096cc: 7fa94670 X31 XO=824 RT=29 RA=9 RB=8 ; XO non mnémorisé (§5)
10b096d0: 99210011 stb r9,17(r1)           ; en-tête[1]
10b096d4: 38a00003 addi r5,r0,3            ; len 3
10b096d8: 9ba10012 stb r29,18(r1)          ; en-tête[2]
10b096dc: 38810010 addi r4,r1,16
10b096e4: 9b210010 stb r25,16(r1)          ; en-tête[0] = type (r25)
10b096e8: 80c90004 lwz r6,4(r9)            ; r6 = workspace ; 10b096f0: addi r6,r6,8 → ws+8
10b096ec: 80690000 lwz r3,0(r9)            ; r3 = desc TX
10b096f4: 4bfffc59 bl → vraie 0x10b0934c   ; ring_append(desc, ws+8, 3)  ★ en-tête 3 o
10b096f8: 40910038 bc bo=4 bi=17 → 0x10b09734
```

Boucle segments (0x10b096fc-0x10b0972c) : pour i = 0..r28−1 : `lwz r5,4(r31)` ; `addi r31,r31,8` ;
`lwz r4,-8(r31)` ; `lwz r6,4(r9)` + `addi r6,r6,8` ; `lwz r3,0(r9)` ; `bl → vraie 0x10b0934c`
(ring_append(desc, seg[i].ptr, seg[i].len, ws+8)) ; `cmp r28,r30` + `bc → 0x10b09708` (boucle).

Checksum et append2 (verbatim ce jour) :

```
10b09734: 38a00004 addi r5,r0,4 ; 10b09738: addi r4,r1,16 ; 10b0973c: lwz r3,4(r9)
10b09740: 38630008 addi r3,r3,8            ; dst = ws+8, src = r1+16, len 4
10b09744: 4800fa7d bl → vraie 0x10b191c4   ; FUN_10b191c4 (checksum 4 o)
10b09748-10b09754: r9 = *0x10D4D8A8 ; r3 = obj[0] (desc) ; r4 = r1+16 ; r5 = 4
10b09758: 480049f9 bl → vraie 0x10b0e14c   ; ring_append2(desc, r1+16, 4) ★ trailer 4 o
10b0975c-10b09768: addis r9,r0,4306 + lwz r10,17092(r9) ; log level @0x10D242C4 ; cmpli r10,4
10b0976c: 419d003c bc → 0x10b097ac         ; si level < 4 : log « Sent %s(%d) to ap Size %d »
                                           ; via FUN_10ACA150 (imprimée 0x10aca154)
```

Trame TX sur le ring = **[en-tête 3 o][segments…][trailer 4 o]** ; la capacité réserve 6 o
(`addi r9,r9,-6`) et renvoie **−10** si insuffisante. La desc TX = ctx+25748, buffer = ctx+17556,
size = 8192 (§2.2.1). Le workspace ctx+25796 sert aussi de zone de travail au drain (§2.3) et
son mot 0 est un compteur de messages incrémenté par ring_send.

**Note de réconciliation** : la session précédente lisait « en-tête[18] = taille (r29) » ; le dump
verbatim ce jour montre que r29 est **recalculé** par FUN_10b162f4 + XO=824 avant `stb r29,18(r1)`
(0x10b096c8-0x10b096d8) — sémantique exacte des octets [17]/[18] non déterminée (§5).

### 2.3 Boucle d'événements, drain, pool/queue [CONFIRMÉ]

**Boucle d'événements FUN_10ADC1B8** (stockée en desc+12 par FUN_10ADD328, §2.2.1) : 0 appelant
direct, 0 réf brute dans le fichier → invoquée via le descripteur ; mécanisme exact non identifié
(§5). Séquence TX établie (0x10adc830-0x10adc994) :

- `bl → vraie 0x10b0dcf4` (état/occupation du ring TX) ;
- drain @0x10adc854 → `bl → vraie 0x10b114c8` (unique appelant, rescan ✓) ;
- push @0x10adc868 : FUN_10AD8EE4(r24, 3072) ; machine à états ctx+7 ; set_state ;
- builder GET FUN_10b09ac4 ; compteurs ctx+25776/25780 ;
- push #2 @0x10adc8f4 : FUN_10AD8EE4(r24, 1084) ;
- r24 = ctx+25748 ; `bl → vraie 0x10b0dcf4` ; builder #2 FUN_10B1188C (r3=r16, r4=ctx+88,
  r5=ctx+25796, r6=*(r1+80), r7=r1+76, r8=r1+16) → parseur FUN_10AF89D0 ; commit ring
  FUN_10B0DDC8 ; compteurs RX ctx+17548/17552.

**Drain FUN_10B114C8** : workspace ctx+25796, memset 520 ; en-tête message empilé à r1+16
(`stw 5,16` / `stw 15,24` / `stw 0xFF0003CD,32` / `stw 0xCD,36` / `stb 30,160` / `stb 8,161` /
`stb 1,162` / `stw 1,140`) ; ctor msg FUN_10B0CF60 ; sérialiseur FUN_10AF9C24 (r3=r1+16,
r4=ctx+25796+6, r5=ctx+25796+164, r6=0x10CB70FC, r7=0x10CB7088 ; varints FUN_10AD6874/FUN_10AD6834) ;
`memmove(dest=*(r1+60), ctx+25796, *r30)` @0x10b11678 (stub vraie 0x10d264f4 = memmove, §0.2) ;
retour 0. Mots non décodés 0x4e800421 @0x10b115e0/0x10b115fc (§5).

**Pool/queue** :

- Push FUN_10AD8EE4 (45 appelants, rescan ✓, dont la boucle d'événements ×2 et le builder §3) :
  `10ad8ee4: stwu r1,-32(r1)` ; `10ad8eec: addi r4,r4,7` ; `10ad8ef4: addis r27,r0,4309` ;
  `10ad8efc: 813bbd9c lwz r9,-16996(r27)` → **pool = \*0x10D4BD9C** ; `10ad8f08: lwz r10,8268(r9)`
  (compteur ; ==0 ou ==8 → handler 0x10ad8f8c) ; `10ad8f30: lwz r4,8264(r9)` (curseur) ;
  `10ad8f40: X31 XO=40 RT=4 RA=30 RB=4` + `10ad8f44: stw r4,8264(r9)` (curseur += taille alignée,
  sémantique DÉDUITE — XO non mnémorisé §5) ; stride 72 (`10ad8f4c: addi r9,r9,72`) ; wraps
  0x10ad9028/0x10ad9074.
- Init pool 0x10AD9B8C : `10ad9bd4: cmpli r4,8295` (taille arg ≤ 8295) ; `10ad9bec: addi r5,r0,8296`
  (objet 8296 o) ; **`10ad9bf4: 93f7bd9c stw r31,-16996(r23)` = writer unique de 0x10D4BD9C** ;
  memset ×4 (0x10ad9bf8/c84/ce8/d2c). Appelant unique : 0x10ADAF40
  (`10adaf40: 4bffec4c bl → imprimée 0x10ad9b90 → vraie 0x10ad9b8c`) ; contexte :
  `10adaf30: stw r9,-16992(r10)` (\*0x10D4BDA0), `10adaf3c: stw r9(=6),4(r8)` (\*0x10D4BDA4 = 6),
  puis `bl → vraie 0x10ada43c`.
- 57 lectures du pool (op32 D=−16996), toutes dans 0x10AD7xxx-0x10ADAxxx.
- **Consommateur candidat 0x10ADA43C** : `10ada440: lwz r9,-16996(r9)` ; `10ada464: lwz r28,0(r9)` ;
  boucle stride ~20 ; `10ada4a4: 4e800421` (op19 non décodé, en plein loop) ; error log niveau ≥2,
  strings 0x10CAA01C/0x10CAA714 ; **0 appelant direct** → consommateur du pool NON IDENTIFIÉ
  formellement (§5).
- Step fn 0x10ADB37C (desc+16) : `cmpli r10,129` (\*r4) ; jump table 0x10CAB378 ;
  `10adb3c8: 4e800420` (op19) ; touche ctx+7 (état, −5), ctx+25780 (=0), ctx+25756, ctx+25784
  (`bl → vraie 0x10b19c24`) ; machine à états ; 0 appelant direct.

Scans (rescan propre §0.3) : **0 appel I/O direct (send/write/socket/connect/recv/hwmessagelib)
dans 0x10AC0000-0x10AF0000** (zone hwptp) ; **0 bl de 0x10AD8000-0x10AE0000 vers le module
hwmessagelib 0x103F0000-0x10420000**.

### 2.4 I/O physique — ce qui existe et ce qui n'est pas

- **DT_NEEDED (29 libs) : PAS de libcurl.** Liste : libwifi.so.1, **libhwmessagelib.so.1**,
  libsonoscrypto.so.2, libmbedtls.so.14, libmbedx509.so.1, libmbedcrypto.so.7,
  libsonosminiutils.so.1, libsonos-mdp.so.1, libflash.so.1, libsyslib_hal.so.1, libtomlc99.so.1,
  libsonos-time-c.so.1, libprotobuf-nanopb.so.0, libatomic.so.1, libz.so.1, libsonos-certval.so.1,
  libsonos-root-cert-bundle.so.1, libdns_sd.so.1, libmpg123.so.0, libsmb2.so.1, libsbc.so.1,
  libanl.so.1, libsonoseventreporter.so.1, libsonosutils.so.1, libm.so.6, libgcc_s.so.1,
  libpthread.so.0, libc.so.6, ld.so.1.
- **Module client hwmessagelib 0x10405xxx-0x1040cxxx : vivant** (597 bl internes + appelants
  externes pages 0x1008/0x100a/0x1015/0x1017/0x1018/0x1019/0x102f/0x1030/0x103d/0x104d/0x1056) :
  connection_init appelant @0x10405d8c ; readNextMsg @0x1040713c ; getReadFD @0x104053c8/0x1040ca84 ;
  destroy @0x10405e1c/0x1040c650 ; multicast_group_{BUTTON 0x10405d24, AUDIO 0x10405d14, CAPZONE
  0x10405d2c, SENSOR 0x10405d44, SWITCH 0x10405d54, BATTERY 0x10405d1c, TEMP 0x10405d4c, LED
  0x10405d3c, HT 0x10405d34}. **Jamais appelé depuis la zone hwptp** [CONFIRMÉ scan].
- **Appelants directs PLT I/O (rescan validé)** : accept 2 (0x1009d980, 0x10b0509c) ; bind 12 ;
  connect 6 (dont 0x10b0422c, module socket) ; fcntl 39 ; listen 2 (dont 0x10b04320, module
  socket) ; poll 5 ; pthread_create 3 (0x1009e9fc, 0x109a4004, 0x109bb2b4 — aucun en zone hwptp) ;
  recv 10 ; recvfrom 8 ; select 31 ; send 7 (0x105431a4, 0x105500a4, 0x106644f0, 0x107c4874,
  0x109c72a4, 0x109cc7ac…) ; sendto 14 ; socket 23 ; system 2 ; write 50.
- **Module socket 0x10b03d00-0x10b04e00** (vtable 0x10cb2734, 17 entrées : 10b04958, 10b045e0,
  10b04348, 10b043f0, 10b0430c, 10b04148, 10b04dfc, 10b03ffc, 10b03f4c, 10b03ddc, 10b03d24,
  10b02150, 10b0215c, 10b02168, 10b03d20, 10b047ec, 10b02174) : **0 appelant direct aux 17
  wrappers (RE-VÉRIFIÉ ce jour)**, 0 réf brute de la vtable dans TOUT le fichier (scan octets BE),
  0 ctor → jamais référencé statiquement (mais appelle connect/listen en interne). Statut
  « code mort » : non prouvé formellement (table runtime possible) — §5.
- **Table .rodata modules (~0x10CAB2F8-0x10CAB334)** : mots = 0x10AD44F8, 0x10AD45A8,
  0x10BB13B8(→« API »), 0x10AE490C, 0, 0x10CAB348(→« MediaOut »), **0x10ADD328**, 0,
  0x10CAB354(→« APConn »), 0x10AFC5F0, 0x10AFC5E8, 0x10CAB35C(→« Streamer »), **0x10AF1C28**, 0,
  0x10CAB368(→« TrackPlayback »), puis ASCII « SocketManager »@0x10CAB338, « MediaOutA… »@0x10CAB340.
  Structure exacte non déterminée (pairing nom↔init ambigu, §5). Tous les init ont 0 appelant
  direct (0x10add328, 0x10af1c28, 0x10ae490c, 0x10afc5f0 vérifiés) → démarrage piloté par table
  [DÉDUIT]. **Loader de table NON trouvé** (scan addis 4299 + addi/ori fenêtre : 0 réf ;
  cross-check .ctors crashé — bytes/int TypeError, §5). .ctors : 397 entrées, ctors[0]=0xffffffff,
  aucune entrée dans les zones hwptp/socket, aucune == vtable.
- .rela.dyn (16 entrées, dump complet) : rien de rapporté à hwptp (slots 0x10d1d9d4/f0,
  0x10d1da28/44 sym 138 ; 0x10d1f3dc sym 371 ; 0x10d23c3c sym 223 ; .bss 0x10d29000-0x10d2902c).

**Bilan Q2** : la chaîne établie instruction par instruction est
`FUN_10b13188 → slot bus → FUN_10b12e38 → ring_send FUN_10b09608 → ring TX (8192 o) →
[consommation par la boucle FUN_10ADC1B8] → drain FUN_10B114C8 → push FUN_10AD8EE4 → pool
(8296 o, compteur max 8) → [consommateur NON IDENTIFIÉ]`. Aucune sortie réseau physique n'est
statiquement rattachée à cette chaîne : les strings HTTP de HWPTP_SCHEMA.md §6 (async_http_client
.cxx, « Failed to send … ») existent ailleurs dans le binaire, mais le lien hwptp↔HTTP/hwmessagelib
n'est **pas prouvé** statiquement (§5). HWPTP_SCHEMA.md §7 questions 5 et 8 (« hm:// resolver »,
« routeur hm:// → socket ») restent ouvertes ; la capture dynamique (§4) est le seul moyen de les
trancher.

---

## 3. Layout du payload 0x88 — FUN_10ae52fc [CONFIRMÉ]

**Réponse Q3** : FUN_10ae52fc construit une frame de **136 octets (0x88)**, la remplit, la
sérialise via FUN_10af9c24 avec les tables descripteurs 0x10CAD780/0x10CAD680, puis la pousse
directement dans la pool (tail-call FUN_10AD8EE4). Dumps verbatim 0x10ae52fc-0x10ae55a8
(cibles ramenées à leurs vraies valeurs).

### 3.1 Arguments et prologue

Arguments : r3→r30 (**ctx bus**, cf. §1), r4→r29, r5→r24, r6→r25, r7→r26, r8→r20, r9→r21,
r10→r22, **9e argument sur la stack** : `10ae537c: 82e10058 lwz r23,88(r1)` → r23.

```
10ae52fc: 9421ffb0 stwu r1,-80(r1)
10ae5300: 7d800026 mfcr r12                ; CR sauvé (16(r1))
10ae5304: 7c0802a6 mflr r0
10ae5308: 93810040 stw r28,64(r1)
10ae530c: 3f8010d2 addis r28,r0,4306       ; 0x10D20000
10ae5310: 817c42c4 lwz r11,17092(r28)      ; log level @0x10D242C4
10ae531c: cmpli r11,5 ; 10ae5380: bc → 0x10ae555c   ; level ≥5 → path trace verbeux (§3.5)
10ae5384: cmplwi r29,0                     ; arg2 null → 0x10ae5508 (erreur)
```

### 3.2 Allocation, tables, compteur, copie

```
10ae538c: 38600088 addi r3,r0,136          ; taille = 136 (0x88) ★
10ae5390: 4bff39c9 bl → vraie 0x10ad8d54   ; allocateur (≠ 0x10ad9174 des inits) ; null → 0x10ae5508
10ae539c/10ae53a0: addis r27,r0,4299 + addi r27,r27,−10804 ; r27 = 0x10CAD5CC
10ae53a8: addi r18,r27,180                 ; r18 = 0x10CAD680 = table principale (NANOPB §2.1)
10ae53ac: addi r17,r27,432                 ; r17 = 0x10CAD780
10ae53b8: 48013569 bl → vraie 0x10af8924   ; FUN_10af8924(buf=r31, r4=0x10CAD780, r5=0x10CAD680)
```

Compteur 64 bits ctx+240/244 → buf[0..7] (op=12 et XO=202 non mnémorisés par ppcdec, §5 ;
sémantique d'incrémentation DÉDUITE) :

```
10ae53bc: 813e00f4 lwz r9,244(r30) ; 10ae53c0: 815e00f0 lwz r10,240(r30)
10ae53c4: 31090001 op=12 ; 10ae53c8: 7cea0194 X31 XO=202 RT=7 RA=10 RB=0
10ae53cc: 911e00f4 stw r8,244(r30) ; 10ae53d0: 90fe00f0 stw r7,240(r30)  ; ctx+240/244 += 1
10ae53d8: 913f0004 stw r9,4(r31)           ; buf[4] = ancienne valeur ctx+244
10ae53e0: 915f0000 stw r10,0(r31)          ; buf[0] = ancienne valeur ctx+240
```

Copie du bloc 84 o du ctx (bloc ctx+0xCD84..+0xCDD8, cf. §1 : FUN_10af1c28 passe r6 = ctx+0xCDD8) :

```
10ae53d4: 3c9e0001 addis r4,r30,1          ; r4 = ctx+0x10000
10ae53e4: 3884cd84 addi r4,r4,−12924       ; r4 = ctx+0xCD84
10ae53dc: 38a00054 addi r5,r0,84           ; len = 84
10ae53e8: 387f0008 addi r3,r31,8           ; dst = buf+8
10ae53ec: 482410f9 bl → vraie 0x10d264e4   ; memcpy(buf+8, ctx+0xCD84, 84)  ★ (stub §0.2)
10ae53f0: 893f005b lbz r9,91(r31) ; 10ae53f8: xori r9,r9,1 ; 10ae5400: stw r9,92(r31)
                                           ; buf[92..95] = ~buf[91] (mot, zéros étendus)
```

Stockages d'arguments :

```
10ae53f4: stw r24,96(r31)                  ; buf[96..99] = arg3 (r5)
10ae53fc: stw r21,124(r31)                 ; buf[124..127] = arg7 (r9)
10ae5404: stw r22,132(r31)                 ; buf[132..135] = arg8 (r10)
10ae5408: stw r23,128(r31)                 ; buf[128..131] = arg9 (stack)
10ae540c: bc bi=18 → 0x10ae559c            ; condition sur arg9 (sémantique CR non résolue, §5)
10ae5410: lwz r9,3064(r30) ; null → 0x10ae5594
10ae541c: 807e02d8 lwz r3,728(r30)         ; X = ctx+728
```

### 3.3 Champs conditionnels X/Y (dump verbatim ce jour)

```
10ae5420: 2f830000 cmplwi r3,0 ; 10ae5424: bc → 0x10ae5468     ; X==0 → saute les champs
10ae5428: 81230028 lwz r9,40(r3) ; 10ae5430: bc → 0x10ae5468   ; Y = X[40] ; Y==0 → idem
10ae5434: 4800dcad bl → vraie 0x10af30e0                       ; ret = FUN_10af30e0(X)
10ae5438: 813e02d8 lwz r9,728(r30) ; 10ae543c: cmplwi r3,0
10ae5440: bc → 0x10ae55ec                                      ; ret==0 → saute
10ae5444: 810300a8 lwz r8,168(r3)                              ; ret[168]
10ae5448: 81290028 lwz r9,40(r9)                               ; Y = X[40]
10ae544c: 814902a8 lwz r10,680(r9)                             ; Y[680]
10ae5450: 81290290 lwz r9,656(r9)                              ; Y[656]
10ae5454: 911f0064 stw r8,100(r31)                             ; buf[100..103] = ret[168]
10ae5458: 915f0070 stw r10,112(r31)                            ; buf[112..115] = Y[680]
10ae545c: 913f0074 stw r9,116(r31)                             ; buf[116..119] = Y[656]
10ae5460: bc bi=18 → 0x10ae546c                                ; condition arg9 (CR non résolue)
10ae5464: 933f0078 stw r25,120(r31)                            ; buf[120..123] = arg4 (r6)
10ae5468: cmplwi r26,0 ; 10ae546c: bc → 0x10ae547c             ; condition arg5 (r7) (CR non résolue)
10ae5470: 39200000 addi r9,r0,0 ; 10ae5474: 993f003a stb r9,58(r31)  ; buf[58] = 0 (conditionnel)
10ae5478: 893e0bfe lbz r9,3070(r30)                            ; ctx+3070 (octet)
10ae5484: 993f006c stb r9,108(r31)                             ; buf[108] = ctx+3070
```

Cross-référence : ctx+3070 = 1 est posé par FUN_10af1c28 (§1, `10af1cd4: stb r9,3070(r31)`) →
**buf[108] = 1 dans le flux normal** [DÉDUIT]. Les conditions exactes de buf[58]/buf[108]/buf[120]
dépendent de la résolution CR/BO/BI non établie (HWPTP_NANOPB.md Limites 3) — lectures établies
session précédente : [58]=0 si arg5==0, [120]=arg4 si arg9≠0 [DÉDUIT].

### 3.4 Sérialisation et mise en pool

```
10ae547c: 7e479378 mr r7,r18               ; r7 = 0x10CAD680 (table principale)
10ae5480: 7e268b78 mr r6,r17               ; r6 = 0x10CAD780
10ae5488: 38bd0088 addi r5,r29,136         ; r5 = arg2+136 (fin du span de sortie)
10ae548c: 7fa4eb78 mr r4,r29               ; r4 = arg2 (début du span de sortie)
10ae5490: 7fe3fb78 mr r3,r31               ; r3 = buf (struct source 136 o)
10ae5494: 48014791 bl → vraie 0x10af9c24   ; FUN_10af9c24(buf, arg2, arg2+136, 0x10CAD780, 0x10CAD680)
10ae5498: 2c030000 cmplwi r3,0 ; 10ae549c: bc → 0x10ae55b8       ; erreur sérialiseur
10ae54a0: 7fbd1850 X31 XO=40 RT=29 RA=29 RB=3                    ; XO non mnémorisé (§5)
10ae54a4: 93b40000 stw r29,0(r20)          ; *arg6 = f(ret sérialiseur, arg2) — sémantique DÉDUITE
                                           ; (probable taille écrite ; voir anomalie §5)
```

Épilogue en **tail-call vers la pool** :

```
10ae54a8: 80010054 lwz r0,84(r1)           ; LR sauvegardé
10ae54ac: 7fe3fb78 mr r3,r31               ; r3 = buf
10ae54b4: 38800088 addi r4,r0,136          ; r4 = LR+136  ← ANOMALIE (§5)
10ae54b0-10ae54f8: lwz r12,16(r1) … lwz r31,76(r1)   ; restauration r12, r17-r31
10ae54bc: 7c0803a6 mtlr r0                 ; LR restauré
10ae54fc: 38210050 addi r1,r1,80
10ae5500: 4bff39e4 bl → vraie 0x10ad8ee4 (lk=0)      ; FUN_10AD8EE4 = push pool (§2.3) ★
```

Le builder alimente **directement la pool** hwptp — même fonction que les pushes de la boucle
d'événements (45 appelants). L'anomalie r4 = LR+136 est documentée §5.

Un second épilogue (erreur/nettoyage) existe : 0x10ae5504-0x10ae5554 (restaurations + `blr`
à 0x10ae5554), atteint notamment depuis 0x10ae5508 (cible d'erreur arg2/alloc null).

### 3.5 Table récapitulative du layout 136 o

| offset | contenu | preuve |
|---|---|---|
| [0..3] | ctx+240 (ancienne valeur, compteur 64 o) | `10ae53e0: stw r10,0(r31)` |
| [4..7] | ctx+244 (ancienne valeur) | `10ae53d8: stw r9,4(r31)` |
| [8..91] | copie 84 o depuis ctx+0xCD84 | `memcpy` @0x10ae53ec |
| [58] | 0 (conditionnel arg5) — écrase l'octet copié | `10ae5474: stb r9,58(r31)` |
| [92..95] | ~buf[91] (mot) | `10ae53f0/f8/100` |
| [96..99] | arg3 (r5) | `10ae53f4: stw r24,96(r31)` |
| [100..103] | FUN_10af30e0(ctx[728])[168] | `10ae5434/44/54` |
| [104..107] | **non observé** — candidat : écrit par FUN_10af8924 [DÉDUIT] | — |
| [108] | ctx+3070 (octet ; =1 flux normal, cf. §1) | `10ae5478/10ae5484` |
| [109..111] | **non observé** | — |
| [112..115] | (ctx[728])[40][680] | `10ae5448/4c/58` |
| [116..119] | (ctx[728])[40][656] | `10ae5450/5c` |
| [120..123] | arg4 (r6), conditionnel arg9 | `10ae5460/64` |
| [124..127] | arg7 (r9) | `10ae53fc: stw r21,124(r31)` |
| [128..131] | arg9 (stack 88(r1)) | `10ae5408: stw r23,128(r31)` |
| [132..135] | arg8 (r10) | `10ae5404: stw r22,132(r31)` |

Le sérialiseur FUN_10af9c24 transforme ensuite cette struct 136 o en protobuf binaire dans le
span [arg2, arg2+136) avec les tables r6=0x10CAD780 / r7=0x10CAD680 (format wire : NANOPB
§2.7/§2.8 ; le drain §2.3 utilise le même sérialiseur avec d'autres tables 0x10CB70FC/0x10CB7088).

**Comblement des lacunes HWPTP_NANOPB.md** :

- **Limite 17** (« Capabilities (type 9) : payload 0x88 construit par FUN_10AE52FC, descripteur
  non identifié ») : le **payload est maintenant identifié octet par octet** (table §3.4) et les
  **tables descripteurs utilisées sont identifiées** : r7 = 0x10CAD680 = table principale
  (NANOPB §2.1, confirmé par ce dump), r6 = 0x10CAD780 = région adjacente à l'entrée 16
  StateResponse @0x10CAD78C (NANOPB §3.1). L'entrée descripteur *parfaite* du message capabilities
  reste à désigner [DÉDUIT partiel].
- **Limite 9** (« StateRequest payload inconnu : PUT /state type 7 (FUN_10AEA930) ») : FUN_10AEA930
  n'a **pas** été déassemblé dans cette session (hors périmètre des dumps) — la limite n'est pas
  levée ; seul le mécanisme d'envoi est commun (§2 : même chaîne slot→ring→pool, même type 7).

Call sites du 9e argument (session précédente) : FUN_10ae5bd0, 0x10ae9718, 0x10aea824,
0x10aeac58, 0x10aeb598, 0x10aed60c, 0x10aef5dc ; valeurs observées ∈ {0, 5, 9, 0xB}.

**Réconciliation d'adresses** : le résumé de session précédente donnait les tables de FUN_10af8924
comme 0x10CBD690/0x10CBD5CC — **rétracté** ; le dump verbatim ce jour donne r27 = 0x10CAD5CC,
r18 = 0x10CAD680, r17 = 0x10CAD780, cohérent avec NANOPB §2.1 (table principale @0x10CAD680).

---

## 4. Plan de capture dynamique (PROSPECTIF — NON EXÉCUTÉ)

**Note** : le sysroot QEMU actuel est piloté par une boucle NOP qui tourne ; ne pas toucher
`/tmp/sysroot` ni `/tmp/noploop_run.log`. Ce plan est destiné à une future session d'oracle.
Rappel convention : les breakpoints gdb se posent aux **adresses vraies** = imprimées ppcdec − 4.

### 4.1 Hooks code (chaîne TX complète, adresses vraies)

| adresse | fonction | point de capture |
|---|---|---|
| 0x10b13188 | FUN_10b13188 (send entry) | args type/topic/payload/len ; retour slot+65 ou −21/−19/−15 |
| 0x10b12e38 | FUN_10b12e38 (frame_ctor) | frame construite par slot |
| 0x10b09608 | ring_send FUN_10b09608 | trame assemblée ; retour 0/−10 |
| **0x10b0934c** | **ring_append FUN_10b0934c** | **capture exhaustive des octets finaux (r3=desc, r4=src, r5=len)** |
| 0x10b0e14c | ring_append2 FUN_10b0e14c | trailer 4 o |
| 0x10ae52fc | FUN_10ae52fc (builder 0x88) | struct 136 o avant sérialisation |
| 0x10af9c24 | FUN_10af9c24 (sérialiseur) | deux familles de tables : 0x10CAD780/0x10CAD680 (builder) vs 0x10CB70FC/0x10CB7088 (drain) |
| 0x10ad8ee4 | FUN_10AD8EE4 (push pool) | objets mis en queue (résout l'anomalie r4 §5.6) |
| 0x10b114c8 | drain FUN_10B114C8 | ring TX → workspace → memmove |
| 0x10adc1b8 | boucle d'événements FUN_10ADC1B8 | cadencement (invoquée via desc+12) |
| 0x10adb37c | step fn 0x10ADB37C | machine à états ctx+7 |
| 0x10b0dcf4 | état ring 0x10b0dcf4 | occupation RX/TX |
| 0x10b13f40 | FUN_10b13f40 (enregistrement bus) | prefix « hm://hwptp/v1/ » + dispatcher |

Chaîne RX (exhaustivité) : dispatcher 0x10aee5e8 ; builder #2 FUN_10B1188C ; parseur
FUN_10AF89D0 ; commit ring FUN_10B0DDC8 ; compteurs RX ctx+17548/17552.

### 4.2 Watchpoints données

- Globals : \*0x10D4D8A8 (transport), \*0x10D4BD9C (pool), \*0x10D4DCAC (bus) — écritures/init.
- Objet bus : slots bus+16..+207 (flags 12 o), bus+208 (sub), sub+7 (état), bus+576 (high-water).
- Ring TX : via transport[0] → desc[0] = buffer (ctx+17556, 8192 o) ; desc[8]/desc[12] (têtes).
- Ring RX : desc ctx+17540 / buffer ctx+132 (17408 o).
- ctx bus : +0x1F188 (vtable d'envoi), +3070 ; ctx MediaOut : +7 (état).
- Log level 0x10D242C4 : le passer à ≥4 force le log « Sent %s(%d) to ap Size %d » de ring_send
  (0x10b0976c) ; ≥5 active le path trace verbeux du builder (0x10ae5380 → 0x10ae555c).

### 4.3 Comportement sans daemon HM ni réseau

Sans consommateur HM, les capacités se saturent de façon **observable par codes de retour** :
ring TX 8192 o → **−10** (capacité, 0x10b0968c → 0x10b097e4) ; 16 slots bus → **−15** ;
compteur pool max 8 → handler 0x10ad8f8c. La capture exhaustive avant drops passe par
**ring_append 0x10b0934c** (tous les octets finaux y transissent : en-tête 3 o, segments,
trailer 4 o).

### 4.4 Mécanismes QEMU classés par faisabilité

1. **gdbstub** (`-s -S` + gdb) : breakpoints aux adresses du tableau §4.1, inspection
   registres/mémoire à chaque hit — faisabilité maximale, non invasif.
2. **Watchpoints gdb** (watch/rwatch) sur les adresses §4.2 — détecte l'activité de queue sans
   connaître les chemins code ; idéal pour trouver le consommateur du pool (§5.1).
3. **Plugin TCG / trace** (`-d in_trace`, plugin guest_addr) : log exhaustif des écritures du
   buffer ring — capture complète même en cas de drops.
4. **Remplacement NOP ciblé** dans une copie du sysroot : prologues de ring_send/ring_append →
   instruction illégale attrapée par l'oracle (dump registres) — prospectif, ne pas toucher la
   boucle NOP en cours.

---

## 5. Limites et questions ouvertes

1. **Consommateur final du pool NON IDENTIFIÉ** : candidat 0x10ADA43C (0 appelant direct ;
   mot op19 0x4e800421 @0x10ada4a4 en plein loop). La sortie physique réseau au-delà du pool
   n'est pas rattachée statiquement à hwptp.
2. **Invo de la boucle d'événements** via desc+12 : 0 appelant direct, 0 réf brute fichier ;
   loader de la table .rodata non trouvé (scan addis 4299 fenêtre table : 0 réf ; cross-check
   .ctors crashé — TypeError bytes/int, non refixé, non critique).
3. **Lien hwptp ↔ libhwmessagelib/HTTP non prouvé** : les strings HTTP (async_http_client.cxx,
   « Failed to send … ») existent ailleurs (HWPTP_SCHEMA.md §6) ; module hwmessagelib vivant mais
   jamais appelé depuis la zone hwptp ; SCHEMA §7 Q5/Q8 (« hm:// resolver », « routeur hm:// →
   socket ») restent ouvertes.
4. **Mots non décodés ppcdec (op19)** : 0x4cc63182 @0x10ad9b40, 0x10ad9b80, 0x10b134cc,
   0x10ae5584 ; 0x4e800421 @0x10b115e0, 0x10b115fc, 0x10ada4a4 ; 0x4e800420 @0x10adb3c8.
5. **XOs sans mnémonique ppcdec** : XO=40 (@0x10b09680 capacité, @0x10ae54a0 builder,
   @0x10ad8f40 push), XO=824 (@0x10b096cc), XO=202 (@0x10ae53c8), op=12 (@0x10ae53c4).
   Contrainte dure respectée : aucun calcul d'encodage à la main ; sémantiques des opérandes
   [DÉDUITES] du contexte.
6. **Anomalie épilogue builder** : tail bl vers 0x10ad8ee4 avec r4 = stack[84]+136 (LR sauvegardé
   + 136, `10ae54a8` + `10ae54b4`) — si la cible est bien le push pool (obj, taille), r4 est
   anormal comme taille ; hypothèses : (a) mauvaise lecture du slot 84(r1), (b) double rôle de
   FUN_10ad8ee4, (c) désalignement de décodage. À trancher dynamiquement (hook §4.1).
7. **Module socket 0x10b03d00-0x10b04e00** : 0 appelant aux 17 wrappers, 0 réf brute vtable
   0x10cb2734, 0 ctor → jamais référencé statiquement ; « code mort » non prouvé formellement
   (table runtime possible).
8. **Table .rodata modules (~0x10CAB2F8-0x10CAB334)** : structure exacte non déterminée
   (pairing nom↔init ambigu) ; tous les init à 0 appelant direct.
9. **Internes non déassemblés** : sérialiseur FUN_10af9c24, FUN_10af8924, parseur FUN_10AF89D0,
   FUN_10af30e0, FUN_10b162f4, FUN_10ad6834/0x10ad6874 (varints), FUN_10b191c4 (checksum),
   FUN_10b12e38 (frame_ctor), FUN_10b092e4.
10. **Bloc 84 o ctx+0xCD84..0xCDD8** : contenu non lisible statiquement (ctx tas, memset 0 à
    l'init). **buf[104..107] et buf[109..111]** : non observés dans les dumps — candidats écrits
    par FUN_10af8924 [DÉDUIT].
11. **En-tête ring_send octets [17]/[18]** : lecture session précédente « enc/taille » ; le dump
    verbatim ce jour montre r29 recalculé via FUN_10b162f4 + XO=824 avant `stb r29,18(r1)` —
    sémantique exacte non déterminée.
12. **Retour FUN_10b13188 = k+65** : sémantique [DÉDUITE] (handle/index ?). 8e argument « extra »
    (NANOPB §1.2) non observé dans la plage déassemblée.
13. **CR/BO/BI non résolus** (NANOPB Limites 3) : conditions exactes de buf[58]/buf[108]/buf[120]
    et sens des branches @0x10ae540c, 0x10ae5460, 0x10ae546c, 0x10b0968c, 0x10b096f8.
14. **StateRequest (NANOPB Limite 9)** : FUN_10AEA930 non analysé cette session — limite non levée.
15. **Analyse statique uniquement** : binaire UNTRUSTED jamais exécuté (ni qemu, ni Ghidra,
    ni ld.so) ; le plan §4 est prospectif (oracle NOP loop en cours).

**Rétractions/corrections accumulées dans ce document** : « 0 appelant PLT I/O/hwmessagelib »
(bug de scan LI, §0.3) ; queue = 0x10D4BD9C et bus = 0x10D4DCAC (§0.4) ; tables FUN_10af8924 =
0x10CAD780/0x10CAD680 (pas 0x10CBD690/0x10CBD5CC, §3.5) ; builder = memcpy 0x10d264e4 (pas
memmove, §0.2/§3.2) ; contradiction transport champ0/champ4 résolue (§2.2.2).

---

*Fin du document. Dumps bruts : sessions RE transport (scratch /tmp/transport_work_a7f3/,
ppcdec.py + python3 -I). Livrable produit dans le cadre de la tâche AGENT RE TRANSPORT hwptp.*
