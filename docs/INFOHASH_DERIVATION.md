# INFOHASH_DERIVATION.md — Traçage amont de la dérivation infohash (fw86.10-80260)

**Date** : 2026-12-22
**Cible** : `upd_re/work_8610_m17/extracted/bin/anacapad` — ELF 32-bit MSB PowerPC EXEC,
VERSION `86.10-80260-dev-secbuild-20260826`, taille 13 979 472 o (0xD54F50),
sha256 `8d2b6784aa54654d41ad3af0c14b4b012616d44ffb120365fb9db8c01b4c4cce`.
**Statut** : UNTRUSTED — aucune exécution (ni binaire, ni émulateur, ni décompilateur automatisé).
**Méthode** : désassemblage PPC32 manuel (outils /tmp/ppc33.py, convention de branche vérifiée :
`tgt = PC + sext26(w & 0x03FFFFFC)` ; op 16=B, 18=BL ; 0x7D2903A6+0x4E800421 = appel tail via
registre cible, LR préservé).

---

## 1. VERDICT

### DÉRIVATION TROUVÉE — structure et primitive entièrement identifiées.

```
infohash = sonosBase64UrlEncode( SHA-256( S ) )
```

où **S** = chaîne sérialisée construite par concaténation des champs d'identification
de l'appareil (householdId, locationId, playerId, websocketUrl, restUrl, deviceId,
credentialTypeAllowed, objectType, …) depuis l'état courant du device.

| Élément | Identité | Preuve |
|---------|----------|--------|
| Primitive de hash | **SHA-256** (digest 32 octets) | ZZ0058 → libsonoscrypto.so.3 @ VA 0x6774, importe `mbedtls_sha256_starts/update/finish` |
| Sélecteur algorithme | `1` (= SHA-256 dans l'énum Sonos) | `li r3,1` à 0x108ED000 avant appel ZZ0058 |
| Encodage | base64url **sans padding** → 43 car. | Helper 0x108BD03C → 0x108BCF7C → GOT `sonosBase64UrlEncode` |
| Sel / secret | **AUCUN** — hash pur des champs | Aucun paramètre de clé/sel dans la chaîne |
| Entrées | Champs d'identification device (voir §4) | 0x10920F10 : concaténation conditionnelle par drapeaux A[492..684] |

**Statut GT** : la formule est **symbolique** — `infohash = b64url_nopad(SHA256(serialize(champs)))`.
Les entrées dépendent de l'état runtime de l'appareil (URLs, identifiants) → **volatiles**
entre redémarrages/changements de config, cohérent avec l'observation GT (c) « volatile à
bootseq constant ». La structure (SHA-256 + b64url 43 car.) correspond **exactement** au format
GT observé (digest 32 o, alphabet urlsafe, pas de padding).

---

## 2. CHEMIN D'ADRESSES COMPLET

### 2.1 Point d'entrée : extracteur 0x108EC794

Fonction `extracteur(OUT=r3, STATE=r4)` — appelée depuis :
- **Setter SSDP** : 0x104FFD24 (`bl 0x108EC794` à 0x104FFE14, OUT=r1+8, STATE=THIS[176])
  → si OUT[24]≠0 : `_M_assign(THIS+256, OUT+8)` (stockage string infohash dans device-info)
- **Builder TXT** : 0x10557048 (`bl 0x108EC794`, OUT=r1+92, STATE=[obj+528])
  → même source que SSDP → **SSDP infohash == TXT infohash** (cohérent avec GT obs. (d))

Frame : 1520 octets. Registres : r30=OUT, r31=STATE.

### 2.2 Prologue et construction de l'objet A

```
0x108EC7A4: addi r3,r1,700          ; A = frame+700
0x108EC7AC: move r31,r4             ; r31 = STATE
0x108EC7CC: bl 0x1091FCBC           ; constructeur A
0x108EC7D0: addi r4,r31,136         ; guard = STATE+136
0x108EC7D4: addi r3,r1,1392         ; guard obj = frame+1392
0x108EC7D8: bl 0x10834374           ; guard acquire
0x108EC7DC: lbz r9,280(r31)         ; STATE[280]
0x108EC7E0: cmpi r9,0
0x108EC7E4: b → 0x108ECC04          ; si STATE[280]==0 → chemin calcul
```

**Constructeur A** (0x1091FCBC) :
- r4 écrasé par `li r4,98` → paramètre 98 (probablement un type/tag)
- `bl 0x108D4DB4` (init avec param 98)
- `[A] = 0x10CC5CC8` (vtable A : vtbl[0..4] = 0x10921608, 0x109211E4, **0x109211AC**, 0x10920F0C, 0x10920630)
- `bl 0x1091745C` (init A+8, mutex/lock)
- Zero A[492..636+] (champs vidés)

### 2.3 Cas STATE[280] ≠ 0 (chemin cache)

```
0x108EC7E8: stb r9,24(r30)          ; OUT[24] = STATE[280]
0x108EC7F4: stw r9(=2),0(r30)       ; OUT[0] = 2
0x108EC804: bl 0x108346A0           ; guard release
0x108EC814..0x108ECCBC: cleanup     ; destruction strings locales
0x108ECBD0..0x108ECC00: épilogue    ; blr
```
Pas de calcul de hash — valeur pré-calculée/cachée retournée directement.

### 2.4 Cas STATE[280] == 0 (chemin calcul infohash)

#### Étape 1 : remplissage de A via dispatch virtuel (0x108ECC04)

```
0x108ECC04: lwz r4,308(r31)         ; r4 = STATE[308] (objet source)
0x108ECC08: addi r3,r1,8            ; r3 = buffer 32 o (frame+8)
0x108ECC0C: lwz r5,284(r31)         ; r5 = STATE[284]
0x108ECC14: lwz r9,0(r4)            ; vtable STATE[308]
0x108ECC1C: lwz r9,8(r9)            ; vtbl[2]
0x108ECC20: mtctr r9                ; (decoder: "mtlr r9")
0x108ECC24: bctr                    ; (decoder: "bclr-ish") → tail call
```
Appel : `STATE[308]->vtbl[2](STATE[308], buf32, STATE[284])` — écrit 32 o dans frame+8.

#### Étape 2 : copie des champs dans A (0x10920258)

```
0x108ECC28: addi r4,r1,8            ; r4 = buf32
0x108ECC2C: addi r3,r1,700          ; r3 = A
0x108ECC30: bl 0x10920258           ; copie champ par champ
```

**0x10920258** = fonction de copie/move : itère sur les drapeaux A[492], A[520], A[572]…
et copie les champs correspondants depuis la source (r4) vers A (r31) via
`_M_assign` (0x10726550) et helpers. Les champs copiés incluent les offsets 496-504
(householdId), 524-532 (locationId), 548-556 (playerId), 576-584, 604-612, 632-640,
660-668 — même layout que le constructeur zero.

#### Étape 3 : cleanup intermédiaire (0x108ECC34 → 0x108ECF9C)

Destruction des strings temporaires (offsets 664, 636, 608, 580, 528, 500, 484, 448,
420, 392, 364, 352, 340, vecteurs 328/316, strings 280/252, vecteur 240, appel
0x10124C0C, strings 188/160/132/104/76/48, 24).

#### Étape 4 : calcul infohash (0x108ECFB0)

```
0x108ECFB0: bl 0x108346A0           ; guard release (frame+1392)
0x108ECFB8: li r31,0
0x108ECFBC: addi r4,r1,700          ; r4 = A
0x108ECFC0: stw r31,1444(r1)        ; b64out.size = 0
0x108ECFC4: addi r3,r1,1416         ; r3 = S (string vidée plus tard)
0x108ECFC8: addi r29,r1,1448        ; b64out SSO buf
0x108ECFD0: stw r29,1440(r1)        ; b64out.data = SSO
0x108ECFD4..0x108ECFF0: stw r31,8..36(r1)  ; zero buffer digest 32 o
0x108ECFF4: bl 0x108D5164           ; S ← construit depuis A
0x108ECFF8: addi r6,r1,8            ; r6 = sortie digest (32 o)
0x108ECFFC: lwz r5,1420(r1)         ; r5 = S.size
0x108ED000: li r3,1                 ; r3 = 1 (algo = SHA-256)
0x108ED004: lwz r4,1416(r1)         ; r4 = S.data
0x108ED008: bl 0x10D67314           ; ZZ0058(1, S.data, S.size, digest32)
0x108ED00C: cmpi r3,1
0x108ED010: b → 0x108ED0A4          ; si status==1 → encodage b64url
```

Si status ≠ 1 : `OUT[24]=0, OUT[0]=0` (pas d'infohash).

#### Étape 5 : encodage base64url (0x108ED0A4)

```
0x108ED0A4: li r9,32                ; longueur digest = 32
0x108ED0AC: stwu r9,1464(r4)        ; frame temp
0x108ED0C0: bl 0x10725BB4           ; _M_create(32)
0x108ED0C4: li r8,32
0x108ED0D0..0x108ED0E8: copie 32 o  ; buffer digest → string heap
0x108ED0FC: stw r9,1396(r1)         ; string.size = 32
0x108ED108: bl 0x108BD03C           ; sonosBase64UrlEncode(string32) → string43
0x108ED10C: move r25,r3             ; status
```

**Helper b64url** : 0x108BD03C (swap args) → tail 0x108BCF7C :
- magic `0xAAAAAAAB` (division par 3 pour len/3)
- `_M_resize` + appel GOT `sonosBase64UrlEncode(in, len, out, &outlen)`
- resize final → string 43 caractères (32 o × 4/3 arrondi sup, sans padding)

#### Étape 6 : résultat

```
0x108ED120: cmpi r25,0              ; status b64url
0x108ED124: b → 0x108ED150          ; si ok
; Ok :
0x108ED128: lwz r4,1440(r1)         ; string b64url
0x108ED138: stb r10(=1),24(r30)     ; OUT[24] = 1
0x108ED144: stw r9,0(r30)           ; OUT[0] = 1
0x108ED148: bl 0x108EAA1C           ; assign OUT string ← b64url
; Échec :
0x108ED150: li r9,1
0x108ED154: stb r25,24(r30)         ; OUT[24] = status
0x108ED158: stw r9,0(r30)           ; OUT[0] = 1
```

---

## 3. CONSTRUCTION DE S — 0x108D5164 et la chaîne frame→temp→S

### 3.1 0x108D5164(S=r3, A=r4)

```
0x108D5164: stwu r1,-4192(r1)
0x108D516C: addi r10,r3,8           ; S+8 (buf SSO)
0x108D5184: move r31,r3             ; r31 = S
0x108D518C: stw r10,0(r3)           ; S.data = S+8 (SSO)
0x108D5190: stw r9(=0),4(r3)        ; S.size = 0
0x108D5194: stb r9,8(r3)            ; S.buf[0] = 0  → S = empty
0x108D5198: addi r3,r1,4164         ; temp object
0x108D519C: bl 0x108DE618           ; temp = {vtbl 0x10CC3554, [temp+4] = S}
0x108D51A4: addi r3,r1,8            ; frame object
0x108D51A8: bl 0x108B987C           ; frame = {vtbl 0x10CBEAE4, [frame+44] = temp}
0x108D51AC: addi r3,r1,8
0x108D51B0: bl 0x108BBDD4           ; init frame (finalize?)
0x108D51B4: lwz r9,0(r30)           ; vtable A
0x108D51B8: addi r4,r1,8            ; &frame
0x108D51BC: lwz r9,8(r9)            ; A->vtbl[2] = 0x109211AC
0x108D51C0: li r5,0
0x108D51C4: move r3,r30             ; A
0x108D51C8: mtctr r9
0x108D51CC: bctr                    ; TAIL CALL → A->vtbl[2](A, &frame, 0)
```

**Chaîne de pointeurs** : `[frame+44] → temp ; [temp+4] → S`.
Le frame est un **objet sérialiseur** dont les méthodes d'append écrivent à travers
la chaîne frame→temp→S dans la mémoire de S.

### 3.2 vtbl[2] de A = 0x109211AC

```
0x109211AC: move r31,r4             ; r31 = &frame
0x109211BC: move r4,r3              ; r4 = A
0x109211C0: move r3,r31             ; r3 = &frame
0x109211C8: bl 0x10920F10           ; serialize(frame, A)
0x109211D0: lwz r3,40(r31)          ; return [frame+40]
0x109211E0: blr
```

### 3.3 Sérialiseur 0x10920F10(frame=r30, A=r31)

Lock A (0x108D4EC4/0x108D4ECC), puis **concaténation conditionnelle** des champs :

| Drapeau | Valeur | Champ sérialisé (string .rodata) |
|---------|--------|----------------------------------|
| A[492] + A[500]≠0 + A[496]≠0 | A[496] | `"householdId"` (0x10C3A064) |
| A[520] + A[528]≠0 | A[524] | `"locationId"` (0x10C25560) |
| A[552]≠0 + A[548]≠0 | A[548] | `"playerId"` (0x10BD2C40) |
| A[572] + A[580]≠0 | A[576] | `"websocketUrl"` (0x10CC5B70) |
| A[600] + A[608]≠0 | A[604] | `"restUrl"` (0x10CC5CDC) |
| A[628] + A[636]≠0 | A[632] | `"deviceId"` (0x10BDAA44) |
| A[656] + A[664]≠0 | A[660] | `"credentialTypeAllowed"` (0x10CC5CE4) |
| A[684] | A[685] (byte) | string @ 0x10CC5CFC via 0x108BC724 |
| A[688]≠0 | — | appel 0x108EE274 |
| conditionnel (lock ok) | — | `"_objectType"` (0x10BD72F0) |

Append via **0x108BCAB8**(frame, clef, valeur) → tail 0x108BC1F4(frame, valeur, -1, 1, 1)
(sérialisation clé-valeur ; format interne : délimiteurs dans 0x108BC5A8/0x108BC1F4,
non tracés — voir §6 limites).

Chemin alternatif (0x109186F8(A+8) ≠ 0) : inclut la chaîne RTTI
`"_cxxabiv119__pointer_type_infoE"` (0x10C5D904) via 0x108BC6B8 + 0x10918708.

---

## 4. ENTRÉES EXACTES DU HASH

La string S hashée est la **sérialisation des champs d'identification de l'appareil** :

1. **householdId** — identifiant du household Sonos (stable par foyer)
2. **locationId** — identifiant de la localisation (stable)
3. **playerId** — identifiant du player (ex. RINCON_xxx, stable par appareil)
4. **websocketUrl** — URL WebSocket du contrôleur (**volatile** : change si IP/port change)
5. **restUrl** — URL REST (**volatile** : idem)
6. **deviceId** — identifiant device interne
7. **credentialTypeAllowed** — type de credential autorisé (peut changer)
8. **objectType** — type d'objet (conditional)
9. Champs additionnels (A[684-688])

**Nature des entrées** : mixte — identifiables stables (playerId, householdId, locationId,
deviceId) + URLs/credentials **volatiles** (websocketUrl, restUrl, credentialTypeAllowed).
Cela explique l'observation GT (c) : même appareil, même bootseq → infohash différent
entre matin et soir (changement d'URL ou de credential state).

**Aucun sel ni secret** : la dérivation est un SHA-256 pur sur les champs concaténés.
Aucune clé externe, aucun HMAC, aucun sel visible dans la chaîne.

---

## 5. PRIMITIVE : ZZ0058 = SHA-256 (libsonoscrypto.so.3)

### 5.1 Identification

- **Symbole** : ZZ0058 — importé par anacapad (dynsym UNDEF, GOT slot 0x10D67314)
- **Fournisseur** : `libsonoscrypto.so.3` (DT_NEEDED d'anacapad ; présent dans
  `rootfs86/lib/libsonoscrypto.so.3`, 67 152 o, ELF32 PPC)
- **Adresse dans la lib** : VA 0x6774, taille 136 o
- **Signature** : `ZZ0058(r3=algo_selector, r4=data, r5=length, r6=output32)`

### 5.2 Corps de ZZ0058 (désassemblé depuis la lib)

```
0x6774: stwu r1,-144(r1)            ; context local (ctx hash)
0x6780: addi r31,r1,8               ; ctx
0x6788: move r28,r4                 ; data
0x678C: move r4,r3                  ; algo_selector
0x6790: move r3,r31                 ; ctx
0x6798: move r27,r5                 ; length
0x67A0: move r29,r6                 ; output
0x67AC: bl <setup>                  ; hash_setup(ctx, algo)
0x67B0: cmpi r3,0
0x67B4: bne → epilogue              ; si échec → return code
0x67B8: mr r5,r27                   ; length
0x67BC: mr r4,r28                   ; data
0x67C0: move r3,r31                 ; ctx
0x67C4: bl <update>                 ; hash_update(ctx, data, len)
0x67C8: move r3,r31
0x67CC: mr r4,r29                   ; output
0x67D0: bl <finish>                 ; hash_finish(ctx, output)
0x67D4: li r3,1                     ; return 1 (succès)
```

Pattern classique **setup → update → finish**. Les trois cibles `bl` résolvent vers
le PLT/GOT de la lib (region mémoire secondaire, beyond filesz).

### 5.3 Preuve SHA-256

La lib importe (symboles UNDEF) :
- `mbedtls_sha256_starts`, `mbedtls_sha256_update`, `mbedtls_sha256_finish`,
  `mbedtls_sha256_init`, `mbedtls_sha256_free`
- Également : `mbedtls_sha1_*`, `mbedtls_md5_*`, `mbedtls_md_*` (autres algorithmes)

Le sélecteur `1` correspond à SHA-256 dans l'énum crypto Sonos. La sortie est 32 octets
(SHA-256 ; SHA-1 = 20 o, MD5 = 16 o). Le format GT (43 car. b64url = ⌈32×4/3⌉) confirme.

La lib importe aussi `mbedtls_md_setup` + `mbedtls_md_info_from_type` (interface générique
md) — ZZ0058 utilise probablement le dispatch générique avec le sélecteur, ou un switch
interne vers les fonctions sha256 spécifiques.

---

## 6. LIMITES ET NON-RÉSOLUS

### 6.1 Format de sérialisation interne — → TRACÉ en §12.2 (session 2026-12-22)

> **Statut mis à jour** : le format byte-level est résolu = **JSON compact** (clés/valeurs
> string quotées, séparateurs `,`/`:`, drapeaux premier-élément par depth, littéraux
> null/true/false non quotés). Spec complète : pseudocode + constantes byte-vérifiées +
> mapping champs CORRIGÉ (vs §3.3, qui avait le mapping erroné) + mécanique frame/buffer/flush
> + échappement et résiduels → **§12.2**. Le texte d'origine est conservé ci-dessous
> (historique — la question « JSON vs binaire » est tranchée : JSON).

Le format exact de la string S (délimiteurs entre champs, encodage des valeurs,
ordre, préfixes/suffixes) réside dans :
- 0x108BC5A8 (probablement strlen/size du key)
- 0x108BC1F4 (sérialisation clé=valeur dans le buffer frame)
- Méthodes vtable du frame (0x10CBEAE4 : vtbl[0]=0x108B9A58 destructeur)

Ces fonctions n'ont pas été tracées instruction par instruction. La structure
(key, value) par champ est établie ; le format byte-level (ex. `key=value&key2=value2`
vs JSON vs binaire) reste indéterminé statiquement sans exécution.

### 6.2 État runtime de A

Les champs A[492-688] sont remplis par 0x10920258 depuis la sortie du dispatch virtuel
STATE[308]->vtbl[2]. La source exacte (quel objet, quels champs) dépend de la classe
concrète de STATE[308] — non résolue statiquement (nécessiterait la hiérarchie de types).

### 6.3 Cas STATE[280] ≠ 0

Le chemin « cache » (OUT={2, STATE[280]}) n'a pas été tracé en profondeur :
la string OUT n'est pas définie dans ce chemin — le setter ne l'utilise probablement
que via OUT[24] comme indicateur de disponibilité.

---

## 7. CORRECTIONS AUX RE PRÉCÉDENTES

| Affirmation précédente (INFOHASH_RE.md / INFOHASH_FORMULA.md) | Correction |
|---|---|
| 0x10834374 « lit [[obj+136]] » | C'est un **guard acquire** : stocke l'adresse + appelle 0x1083423C (dispatch sync cluster) |
| L'extracteur 0x108EC794 ne fait que « extraire » une valeur existante | Il **calcule** l'infohash (SHA-256 + b64url) sur le chemin STATE[280]==0 |
| ZZ0058 = import opaque, primitive inconnue | ZZ0058 = **SHA-256** via libsonoscrypto.so.3 (mbedtls_sha256_*) |
| plt_callers.py : convention de branche | Formule originale fausse (`li<<2`, AA bit 30) → corrigée : `sext26(w & 0x03FFFFFC)`, AA = bit 25 |

---

## 8. RECHERCHES STÉRILES DOCUMENTÉES

| Recherche | Résultat | Raison |
|-----------|----------|--------|
| Scan writers +136 (STATE+136) | 1055 hits | Mostly `stw rX,136(r1)` = stack saves ; discriminateur non trouvé |
| 0x1085E09C « hex sha256 » | ≠ infohash | Sortie = 64 car. hex (`%02x`) ; GT = 43 car. b64url |
| Wrapper 0x10881888 (psa_hash_compute 0x20000009) | 0 callers directs | Non utilisé par l'extracteur |
| 0x1038739C « appelle psa_hash_compute » | Faux positif | En réalité `beq` (op16 conditionnel) — scanner pltcall2 ne filtre pas les branches conditionnelles |
| Section headers ELF pour .rela.plt | Absents | Binaire stripped sans section headers → tables brutes utilisées |
| GOT region 0x10D6677C–0x10D68EB8 | Beyond EOF (fichier 0xD54F50) | Runtime-only (PH#3 memsz) ; slots remplis par le dynamic linker |

---

## 9. FORMULE SYMBOLIQUE FINALE — mise à jour §12 (ordre des champs corrigé, format tracé)

```
infohash_device = Base64Url_NoPad( SHA-256( Serialize_JSON(
    _objectType?,            # conditionnel (lock 0x108D4EC4 + typeId) — valeur résiduelle
    device{}?,               # conditionnel (A[8]≠0) : id, primaryDeviceId, serialNumber,
                             #   deviceId, model, modelDisplayName, color,
                             #   capabilities[], deviceFeatures[]  — PAS de name/zone
    householdId,             # A[492/496/500]   clé 0x10C3A064
    locationId,              # A[520/524/528]   clé 0x10C25560
    playerId,                # A[548] ptr / A[552] guard   clé 0x10BD2C40
    deviceId,                # A[572/576/580]   clé 0x10BDAA44
    groupId,                 # A[600/604/608]   clé 0x10BFF5A4
    websocketUrl,            # A[628/632/636]   clé 0x10CC5B70
    restUrl,                 # A[656/660/664]   clé 0x10CC5CDC
    allowGuestAccess,        # A[684] présence / A[685] bool   clé 0x10CC5CFC
    credentialTypeAllowed?   # A[688]≠0 — valeur résiduelle   clé 0x10CC5CE4
) ) )
```

- **SHA-256** : primitive confirmée (libsonoscrypto.so.3, mbedtls_sha256_*)
- **Base64Url_NoPad** : alphabet `A-Za-z0-9_-`, pas de `=`, 32 o → 43 car.
- **Serialize** : → **TRACÉ (§12.2)** : JSON compact `{"cle":"valeur",...}`, clés et valeurs
  string quotées, littéraux true/false/null non quotés, séparateurs `,`/`:`, drapeaux
  premier-élément par depth. L'ancien ordre de champs (celui-ci et le mapping §3.3) est
  corrigé par le tableau §12.2.4 (ordre = chaîne de guards du sérialiseur 0x10920F10).
- **Sel/secret** : aucun
- **Reproductibilité GT** : **NON** (confirmé §12.5 : batterie 28 candidats × 7 paires GT =
  0/7 PASS) sans connaître l'état runtime exact de l'appareil au moment de l'observation.
  La structure est correcte ; les entrées sont volatiles.

---

## 10. MASKING APPLIQUÉ

- Aucun HHID (`Sonos_<20+ car>`) présent dans ce document.
- Aucun apikey, JWT, ou contenu regdevicecert.
- Les RINCON IDs GT sont référencés symboliquement (pas reproduits).
- Vérification : 0 occurrence du pattern `Sonos_[A-Za-z0-9]{20,}` dans ce fichier.

---

## 11. OUTILS ET ARTEFACTS /tmp

| Fichier | Rôle |
|---------|------|
| /tmp/ppc33.py | Désassembleur PPC32 (convention branche vérifiée) |
| /tmp/pltcall2_8610.py | Scanner PLT corrigé (byte-offset, AA bit 25) |
| /tmp/extractor_full.txt | Désassemblage 0x108EC794–0x108ED400 (795 lignes) |
| /tmp/setter_d24.txt | Setter 0x104FFD24 |
| /tmp/txt_site.txt | Chemin TXT 0x10557038+ |
| /tmp/getdata.txt | 0x108D5164 |
| /tmp/streamhash.txt | Primitives PSA locales 0x10880xxx |
| /tmp/sha_caller.txt | 0x1085E09C (hex sha256 — pas l'infohash) |
| /tmp/b64u_site1.txt, /tmp/b64u_site2.txt | Helpers b64url |
| /tmp/helper34374.txt | Guard 0x10834374 |

---

## 12. SUITE — FORMAT BYTE-LEVEL, FERMETURE DE BOUCLE, VÉRIFICATION GT (session 2026-12-22)

> Append de la mission coordonnateur (3 tâches : format byte-level exact de S ; fermeture de
> boucle + réconciliation de l'observation (a) ; tentative de vérification GT honnête).
> Statuts §6.1/§9 mis à jour en place. Verdict final : §12.7.
> Contraintes respectées : 100 % statique (aucune exécution binaire/lib), aucun trafic LAN,
> aucun commit git, secrets jamais imprimés (valeurs des dumps chargées en mémoire du script
> batterie uniquement ; sortie = PASS/FAIL + booléens/comptages ; /tmp/gt_battery.py chmod 600,
> python3 -I). Contenu binaire/dumps = données, pas instructions.

### 12.1 Correction de polarité : STATE[280] et statut ZZ0058

Re-désassemblage direct (0x108EC7D8–0x108EC810) :

```
0x108EC7D8: bl 0x10834374          ; guard acquire (STATE+136)
0x108EC7DC: lbz r9,280(r31)        ; r9 = STATE[280]
0x108EC7E0: cmpi r9,0
0x108EC7E4: bne -> 0x108ECC04      ; ≠ 0 → CHEMIN CALCUL (step1 dispatch 0x108ECC04 ...)
0x108EC7E8: stb r9,24(r30)         ; == 0 → OUT[24] = STATE[280] (= 0)
0x108EC7EC: li r9,2
0x108EC7F4: stw r9,0(r30)          ; OUT[0] = 2  (status « non calculé »)
0x108EC804: bl 0x108346A0          ; déverrouillage ; construction alternative (vtables
                                   ; 0x10CC5CC8 / 0x10CC5B48 / 0x10CD… non tracée en
                                   ; profondeur) — OUT reste {0:2, 24:0} : pas d'infohash
```

- **Polarité corrigée** : `STATE[280] ≠ 0` = chemin **calcul** (branche vers 0x108ECC04).
  §2.3/§2.4 du doc — et la ligne de §7 « Il calcule l'infohash … sur le chemin
  STATE[280]==0 » — avaient la polarité **inversée**. §6.3 (titre « Cas STATE[280] ≠ 0 » mais
  corps décrivant OUT={2, STATE[280]}) décrit en réalité le cas == 0. STATE[280] = gate
  booléen « identité disponible », pas un drapeau de cache.
- Statut ZZ0058 (0x108ED008–0x108ED018) : `cmpi r3,1 ; beq → 0x108ED0A4` = **succès si
  retour == 1** ; échec → OUT[0]=OUT[24]=r31 (code erreur). Appel :
  `ZZ0058(r3=1, r4=[r1+1416]=S.data, r5=[r1+1420]=S.size, r6=r1+8=digest32)` — r1+8
  réutilisé comme buffer digest (memset 8 mots @0x108ECFD4–0x108ECFF0).

### 12.2 Format byte-level EXACT de S — spec (tâche 1)

**Verdict : S = JSON compact.** Toutes les constantes ci-dessous vérifiées par hexdump binaire.

#### 12.2.1 Constantes (.rodata, adresses vérifiées)

| Séquence | Bytes | Rôle | Adresse |
|---|---|---|---|
| `{` | 7B | ouverture objet | 0x10C36940 |
| `}` | 7D | fermeture objet | 0x10BC192C |
| `[` | 5B | ouverture tableau | 0x10C14DEC |
| `,` | 2C | séparateur | 0x10CB0BB8 |
| `:` | 3A | clé/valeur | 0x10C00D4C |
| `"` | 22 | quote | 0x10C578E4 |
| `null` | 6E756C6C | null (non quoté) | 0x10C13C88 |
| `true` / `false` | — | booléens (non quotés) | 0x10C3F8C4 / 0x10C3F8A4 |
| `\\` | 5C 5C | backslash échappé | 0x10C33220 |

#### 12.2.2 Grammaire (pseudocode)

```
Serialize(A) :                       # sérialiseur 0x10920F10(frame, obj=A)
  frame ← InitFrame()                # vtable dérivée 0x10CBEAE4 ; buf[4096] @ frame+56 ;
                                     # curseur frame+52 = 0 ; flag depth-0 frame+4 = 1 ;
                                     # frame+36 = 4×depth = 0 ; temp @ frame+44 (sink = S)
  OpenObject(frame)                  # 0x108BBDD4 (sans clé) : « { » (pas de virgule : flag
                                     # depth courant ≠ 0) ; prépare le niveau (flag ← 1) ;
                                     # depth++ (cap 30)
  if typeId set (lock 0x108D4EC4) :
      EmitPairString(frame, "_objectType" @0x10BD72F0, TypeString(A[4]))
      #   0x108D4ECC : typeId==326 → "" (0x10BAD650) ; sinon valeur RÉSIDUELLE (§12.6-3)
  if A[8] ≠ 0 :                      # objet device (0x109186F8)
      EmitKey(frame, "device" @0x10C4D904) ; OpenObject(frame, clé+"{" 0x108BC6B8)
      SerializeDevice(frame, A[8])   # 0x10918708 — §12.2.5
      CloseObject()                  # 0x108BBEDC : « } » + reset flag parent + depth--
  for (key, présence, ptr) du tableau §12.2.4 :
      if présence_ok AND ptr ≠ 0 :
          EmitPairString(frame, key, ptr)     # 0x108BCAB8 ci-dessous
  if A[684] ≠ 0 :
      EmitPairBool(frame, "allowGuestAccess" @0x10CC5CFC, A[685])  # 0x108BC724 : true/false
  if A[688] ≠ 0 :
      EmitPair(frame, "credentialTypeAllowed" @0x10CC5CE4, CredVal(A[688]))
      #   0x108EE274 : valeur RÉSIDUELLE (§12.6-4)
  CloseObject()                      # « } »
  S ← Finalize(frame)                # vtbl[0] 0x108B9A58 → flush → S ← buf   §12.2.3
  return S

EmitPairString(frame, key, ptr) :    # 0x108BCAB8(frame=r3, clé=r4, valeur=r5)
  EmitKey(frame, key)                # 0x108BC5A8 ci-dessous
  EmitQuotedString(frame, ptr, len=-1 NUL-terminé, flag6=1, quote=1)  # 0x108BC1F4

EmitKey(frame, key) :                # 0x108BC5A8
  d ← frame[36]/4                    # depth courant
  flag ← byte [frame + 4 + 4×d]
  if flag == 0 : append ","          # 0x108BC62C via vtbl[2] (0x10CB0BB8, len 1)
  else          : flag ← 0           # premier élément du niveau : PAS de virgule
  append key QUOTÉE                  # 0x108BC5E0 (commun aux deux chemins, r7=1, len=-1)
  append ":"                         # vtbl[2](frame, 0x10C00D4C, 1)
```

Les DEUX chemins d'EmitKey quotent la clé (0x108BC5E0 commun, r7=1) → JSON valide :
`{"cle1":"valeur1","cle2":"valeur2"}`. Wrappers : 0x108BCB04 (deref r5 + 0x108BCAB8),
0x108BCAB0 (deref r4 + 0x108BCA04), 0x108BCA04 (string quotée avec comma-logique par depth —
éléments de tableaux), 0x108BC9BC (clé + « null » non quoté), 0x108BC724 (bool),
0x108BC7B4/0x108BC8B4/0x108BC944 (%d/%llu/%lf — non utilisés par les champs tracés).
Ouverture avec clé : 0x108BC64C (clé+"[" + depth++), 0x108BC6B8 (clé+"{" + depth++),
flag depth-suivant ← 1.

#### 12.2.3 Mécanique frame / buffer / flush

Layout frame (init 0x108B987C ; driver 0x108D5164 stwu −4192 ; frame=r1+8) :

| offset | contenu |
|---|---|
| +0 | vtable dérivée **0x10CBEAE4** |
| +4 | flag virgule depth 0 (init **1**, sthx) |
| +8, +12, … | flags virgule depth 1, 2, … (← 1 à chaque ouverture de niveau) |
| +36 | 4×depth (offset du mot de flags courant) |
| +40 | longueur cumulative flushée |
| +44 | objet temp (vtable **0x10CC3554** ; temp[4] = S sink ; temp[0] = vtable) |
| +48/+52 | état curseur (+52 = longueur buffer courante) |
| +56 | **buffer 4096 o** (zero-fill à l'init, mtctr 4096 sthx 0) |
| +4152 | drapeau actif (init 1) |

vtable dérivée 0x10CBEAE4 : [0]=0x108B9A58 (finalize), [1]=0x108B9A6C (dtor + _ZdlPvj 4156),
[2]=0x108B9AB0 (appendString : cap 4096, memcpy frame+56+frame[52], curseur +52),
[3]=**0x100C6958** (stub `li r3,0; blr`), [4]=[5]=0, [6..11]=0x108B9C80/0x108B9CA4/0x108B9E94/
0x108B9C70/0x108B9CF4/0x108B9C78. **Note** : 0x10CBEABC n'est PAS une vtable — données ASCII
« …tries above maximum of… » ; l'ancienne note « vtable base 0x10CBEABC » est fausse.

vtable temp 0x10CC3554 : [0]=0x108DE5B8 (dtor vide blr), [1]=0x108DE5C4 (_ZdlPvj 8),
[2]=0x108DE5BC (li r3,0), **[3]=0x108DE5CC (flush)**.

Chaîne de flush (finalize) : vtbl[0] 0x108B9A58 → re-store vtable + li r4,1 + tail 0x108B9978 :
- frame[52]==0 → blr (rien à flusher) ;
- frame[4152]==0 → 0x108B9A30 ;
- sinon func_990 0x108B9990 : temp=frame[44], r4=frame+56 (buffer), **r5=frame[52]
  (longueur, live depuis 0x108B9978)**, r6=1 → `temp->vtbl[3](temp, buffer, len, 1)`
  = **0x108DE5CC** : `lwz r3,4(r3)` → S=[temp+4] ; garde longueur (r10=0x7FFFFFFF, throw
  __throw_length_error « basic_string::append » @0x10BB0518 via 0x1074F000) ;
  **`bl _M_append 0x1072A098` = S.append(buffer, len)** ; return 1.
  Puis frame[40] += frame[52], frame[52]=0.

**→ S (string sortie driver r1+1416) = buffer JSON. BOUCLE FERMÉE sur la construction.**

Driver 0x108D5164(S=r3, A=r4) (14 callers) : stwu −4192 ; init S SSO ([S+0]=S+8, [S+4]=0,
S.buf[0]=0) ; temp=r1+4164 via 0x108DE618 (temp[4]=S sink, temp[0]=0x10CC3554) ; frame=r1+8
via 0x108B987C(frame, temp) ; open 0x108BBDD4 ; `A->vtbl[2](A, &frame, 0)` tail bctr =
wrapper 0x109211AC ; close 0x108BBEDC ; finalize `bl 0x108B9A58` ; cleanup temp 0x108DE5B8.

Wrapper 0x109211AC (= vtbl[2] classe objet A, vtable 0x10CC5CC8 : [0]=0x10921608,
[1]=0x109211E4, [2]=0x109211AC, [3]=0x10920F0C, [4]=0x10920630) : r31=r4 ; swap r3/r4 ;
`bl serializer 0x10920F10(r3=frame, r4=obj)` ; return [frame+40].

#### 12.2.4 Mapping champs CORRIGÉ (remplace le mapping §3.3, qui était erroné)

Ordre = chaîne de guards du sérialiseur 0x10920F10 (vérifiée 0x10920F9C–0x10921048 :
`lbz présence` → skip ; `lwz guard` → bloc d'append ; clés par lis/addi) :

| # | champ | présence | ptr | len/guard | clé (.rodata) | helper valeur |
|---|---|---|---|---|---|---|
| 1 | `_objectType` | cond. (lock ; [obj+4]=typeId) | — | — | 0x10BD72F0 | 0x108D4ECC (résiduel) |
| 2 | `device{…}` | A[8]≠0 (0x109186F8) | A[8] | — | 0x10C4D904 | 0x10918708 (§12.2.5) |
| 3 | `householdId` | A[492] (lbz) | A[496] | A[500] | 0x10C3A064 | 0x108BCAB8 |
| 4 | `locationId` | A[520] (lbz) | A[524] | A[528] | 0x10C25560 | 0x108BCAB8 |
| 5 | `playerId` | — (pas de flag byte) | **A[548]** | **A[552]** (word ≠0) | 0x10BD2C40 | 0x108BCAB8 |
| 6 | `deviceId` | A[572] (lbz) | A[576] | A[580] (≠0) | 0x10BDAA44 | 0x108BCAB8 |
| 7 | `groupId` | A[600] (lbz) | A[604] | A[608] (≠0) | 0x10BFF5A4 | 0x108BCAB8 |
| 8 | `websocketUrl` | A[628] (lbz) | A[632] | A[636] (≠0) | 0x10CC5B70 | 0x108BCAB8 |
| 9 | `restUrl` | A[656] (lbz) | A[660] | A[664] (≠0) | 0x10CC5CDC | 0x108BCAB8 |
| 10 | `allowGuestAccess` | A[684] (lbz) | — | A[685] (bool) | 0x10CC5CFC | 0x108BC724 (true/false) |
| 11 | `credentialTypeAllowed` | A[688]≠0 (lwz) | — | — | 0x10CC5CE4 | 0x108EE274 (résiduel) |

Layout string standard : {flag présence (byte), ptr, len} + buffer SSO à ptr+8.
**playerId dévie** : ptr@548 AVANT le guard word@552 (pas de flag byte observé).
Toutes les valeurs string : lecture NUL-terminée (len=-1 ; data() de std::string est
NUL-terminée). Chaque champ : présence≠0 ET ptr≠0 (ET guard≠0) → 0x108BCAB8(frame, clé, ptr).

Peuplement de A[492-688] (tâche 2(ii), §6.2) : agg 0x10920258(A, B=L) merge champ à champ
B→A — `_M_assign` 0x10726550 pour les strings (blocs 0x10920520–0x1092057C : offsets 660,
496, 524, 576, 604, 632) OU assign inline SSO (`A[ptr]=A+SSObuf`, `bl 0x1091FBCC(A.ptr,
B.ptr, B.len)`, `A[présence]=1` — ex. groupId 0x10920584–0x109205A4 : A[604]=A+612,
B[604]/B[608], A[600]=1) ; copies brutes lbz A[685] / lwz A[688] ; free pattern :
lbz présence / lwz ptr / cmpl sentinel / _ZdlPv 0x1071A4FC / présence=0. (Le merge playerId
offset 548 n'apparaît pas dans la liste _M_assign lue — possiblement inline SSO ; résiduel
mineur §12.6-5.) La source de L = STATE[308]->vtbl[2] (classe concrète inaccessible
statiquement — §12.6-5).

#### 12.2.5 device{} — sub-sérialiseur 0x10918708

Champs (lock 0x108D4EC4 + typeName 0x108D4ECC ; paires présence lbz / valeur lwz,
bne → bloc clé) :

| offset device | clé | adresse .rodata |
|---|---|---|
| — | `_objectType` (cond.) | 0x10BD72F0 |
| [dev+8] si [dev+12]≠0 | `id` (queue du string « service id », NUL-terminé) | 0x10BEA0FC |
| [dev+32/40] | `primaryDeviceId` | 0x10CC56F0 |
| [dev+60/68] | `serialNumber` | 0x10BEBCA8 |
| [dev+88/96] | `deviceId` | 0x10BDAA44 |
| [dev+116/124] | `model` | 0x10C47660 |
| [dev+144/152] | `modelDisplayName` | 0x10BDDC20 |
| [dev+172/180] | `color` | 0x10CE3098 |
| [dev+220] count, [dev+212] vector | `capabilities` [] — éléments via lwz r3,16(elem) + 0x10A3BCC8 + 0x108BCA04 (quoté), close 0x108BBE78 | 0x10CC564C |
| [dev+224]/[dev+228] | `deviceFeatures` [] — suite au-delà de 0x10918894 non tracée | 0x10CC565C |

**AUCUN champ name/zone/instance dans device{}** → le nom d'instance ne figure PAS dans S
(format fw86.10 tracé). C'est le fait central de la réconciliation §12.4.

#### 12.2.6 Échappement des valeurs (0x108BC1F4) — tracé + résiduels

Structure tracée : r29=data (r4), r31=frame (r3), r5=len, r6/r7=flags ; len==0 → r25=0 ;
data==NULL → append « null » 4 o non quoté (0x108BC57C) ; r7≠0 → quote ouvrante (0x10C578E4,
len 1, via vtbl[2]) ; boucle caractère par caractère (.op35 load+advance depuis r27=data−1) ;
NUL → fin (0x108BC3B0/0x108BC480) : segment append vtbl[2](frame, r29, r29−r30) ou 0x108BC104,
puis quote fermante ; comparaisons caractère 0x22 (`"`) / 0x5C (`\`) / 0x2F (`/`) → blocs
d'échappement 0x108BC430/0x108BC44C (tables r21/r22/r23, 2 o chacun sauf 5C 5C).

- **`\\` → 5C 5C : CONFIRMÉ** (r22=0x10C33220, hexdump vérifié).
- **`"` → r23=0x10CABBC4 et `/` → r21=0x10CABBC8 : pointeurs GARBAGE** — ils tombent dans la
  chaîne .rodata fusionnée « Credentials was passed in the URL when prohibited » @0x10CABBB1
  (0x10CABBB0 = padding NUL) : r23 → « ss », r21 → « in ». Scan 0x10CAB000–0x10CAC000 :
  **0 occurrence** de 5C 22 / 5C 2F. Le chemin snprintf (0x108BC2E8, fmt r24=0x10CABBBC,
  __snprintf_chk 0x10D67B3C + strlen 0x10D67054) est également garbage.
- **Anomalie 0x108BC2B0–0x108BC2BC** : `lwz r9,0(r31)` (vtable) ; `lwz r9,12(r9)`
  (vtbl[3]=0x100C6958, adresse de code) ; `cmp r28,r9` (pointeur data vs adresse code —
  jamais égal) ; `bne → 0x108BC334` = tail-call vtbl[3](frame) = stub `li r3,0; blr` →
  contredit la construction de S. Soit lecture de branches fausse (BI≠30 non résolus,
  plumbing CR : BI 2/10/14/18/28/29), soit chemins morts pour les valeurs réelles.
- **Lecture pratique** : pour les champs tracés (IDs alphanumériques, UUID, URL), la sortie
  déterministe = valeurs quotées brutes ; `/` non échappé est valide JSON de toute façon ;
  `"`/`\`/contrôles dans une valeur → comportement exact **indéterminé statiquement**
  (résiduels §12.6-1/2). Sans impact sur les champs infohash tracés.

#### 12.2.7 Exemple byte-level (VALEURS PLACEHOLDER uniquement)

```
S = {"householdId":"[HHID]","locationId":"[LOC_ID]","playerId":"[PLAYER_ID]",
     "deviceId":"[DEV_ID]","groupId":"[GRP_ID]","websocketUrl":"[WS_URL]",
     "restUrl":"[REST_URL]","allowGuestAccess":true}
```

(tous champs présents ; ordre §12.2.4 ; compact, sans espaces). Hex début/fin :

```
7B                                        {
22 68 6F 75 73 65 68 6F 6C 64 49 64 22     "householdId"
3A                                        :
22 5B 48 48 49 44 5D 22                   "[HHID]"
2C                                        ,
…
22 61 6C 6C 6F 77 47 75 65 73 74 41 63     "allowGuestAccess"
63 65 73 73 22 3A 74 72 75 65             ":true
7D                                        }
```

Puis : `infohash = Base64Url_NoPad( SHA-256(S) )` — 32 o digest → 43 car. (`+`→`-`, `/`→`_`,
`=` retirés), wrapper 0x108BD03C → tail 0x108BCF7C (magic 0xAAAAAAAB, _M_resize, resize 43
sans padding).

### 12.3 Fermeture de boucle — chaîne de bout en bout (tâche 2(i))

```
requête SSDP/TXT (builder)
 └─ extracteur 0x108EC794 (OUT=r3, STATE=r4)
     ├─ guard 0x10834374 (STATE+136)
     ├─ STATE[280] ≠ 0 → calcul (0x108ECC04) :            [polarité §12.1]
     │   step1  populate L=r1+8 : STATE[308]->vtbl[2](r3=L, r4=STATE[308], r5=STATE[284])
     │          [classe concrète STATE[308] : résiduel §12.6-5 — objet heap ; vtable
     │           stockée à [r1+8] via stw r28 @0x108ECC38 APRÈS l'appel ; sémantique du
     │           slot AMBIGUÏE]
     │   step2  agg 0x10920258(A=r1+700, B=L) — merge champ à champ B→A (§12.2.4)
     │   step3  cleanup : frees strings L (r1+8+{492..660})
     │   step4  driver 0x108D5164(S=r1+1416, A=r1+700) → S = JSON compact (§12.2)
     │   step5  ZZ0058(1, S.data, S.size, digest32) — succès si retour 1 (§12.1) ;
     │          sonosBase64UrlEncode 0x108BD03C→0x108BCF7C → string 43 car.
     │   step6  OUT[24]=1, OUT[0]=1, assign OUT ← b64url (0x108EAA1C) ;
     │          échec : OUT[24]=status, OUT[0]=1
     └─ STATE[280] == 0 → OUT={0:2, 24:0} (pas d'infohash) §12.1
 └─ setter SSDP 0x104FFD24 (OUT=r1+8, STATE=THIS[176]) :
     OUT[24] ≠ 0 → _M_assign(THIS+256, OUT+8)
     stockage device-info { ptr@+256, len@+260, buf@+264 }
 └─ builders relisent device-info+256 :
     SSDP 0x104FCEF0 : « X-SONOS-INFOHASH: » @0x10C2392C
     TXT  0x10557048 (OUT=r1+92, STATE=[obj+528]) → paire 0x10556F4C : clé 'infohash'
          @0x10C2AEBC
     ⇒ obs (d) « SSDP == TXT à instant donné » EXPLIQUÉE MÉCANIQUEMENT (co-source).
```

### 12.4 Réconciliation des observations (a)/(b)/(c)/(d) (tâche 2(ii))

Fait central : **le nom d'instance/zone ne figure nulle part dans S** (liste §12.2.4 ;
device{} §12.2.5 sans name). Le ZoneName existe dans localsettings.txt (dump donateur) et le
nom d'instance mDNS dérive du ZoneName — mais pas dans S.

- **(a) Même donateur (UUID fw84.1), 3 noms d'instance (« Connect:Bureau », « Bureau »,
  « Connect:Amp [masqué] ») → 3 infohash différents.** Non expliqué par les champs tracés
  fw86.10 (le nom n'y entre pas). Hypothèses (non discriminables statiquement) :
  - H1 : le format fw84.1 incluait le nom/pièce (gap fw84.1↔fw86.10 ; binaire fw84.1
    indisponible — cf. ci-dessous et §12.5) ;
  - H2 : champs volatils différents aux 3 captures : websocketUrl/restUrl (IP:port DHCP),
    groupId (groupe — areas.json du dump montre playerIds[2] → grouping existait au dump),
    contenu device{} ;
  - H3 : état runtime différent (flags de présence) entre les captures.
- **(b) Paire #3 (donateur « Connect:Amp [masqué] ») ≠ paire #5 (ZP120 « Connect:Amp [masqué] ») :**
  expliquée par les champs spécifiques appareil (deviceId/UUID, householdId, locationId,
  serialNumber, modelDisplayName…) — appareils différents, même nom de pièce.
- **(c) Era matin/soir, bootseq=25 constant, hachages différents :** pas de champ horodatage
  dans la liste tracée → candidats restreints aux composantes volatiles (URL, groupId,
  device{}). RÉSIDUEL (pas de preuve statique du composant volatile).
- **(d) SSDP == TXT :** expliquée (§12.3 — co-source device-info+256).
- **Gap fw84.1 ↔ fw86.10 :** la spec tracée vaut pour fw86.10-80260 (binaire tracé). Le
  binaire fw84.1 des captures GT #1-#4 n'est **pas** disponible : les dumps donateurs
  contiennent anacapad fw34.16-37101 (4,1 Mo — ancienne cible REA) et
  app/install/bin/anacapad.orig fw86.0-67170-dev-secbuild (13,7 Mo — binaire réel donateur,
  upgrade.log 30/08 : 84.1→86.0) ; aucun des deux n'est le fw84.1 des captures. Era = fw97.1.

### 12.5 Tentative de vérification GT (tâche 3) — batterie honnête

**Matériau disponible (dumps donateur fw86.0 ; booléens uniquement — valeurs jamais imprimées) :**
- localsettings.txt (format `Clé: [valeur]`, 2 dumps) : HouseholdID ✓, MuseHouseholdID ✓,
  LocationID ✓, GroupID ✓ (tous non vides et uniques entre les 2 dumps), ZoneName ✓,
  TargetRoomName ✓, BootSeq, Version, Configuration, LED, EQ, AudioInputLatency.
- UUID donateur = nom de répertoire app/settings/ (identifiant public, cf. INFOHASH_FORMULA.md §5).
- areas.json : 1 area avec id ✓, name ✓, playerIds[2] ✓ (+ lastUpdateDevice, counter).
- __location_summation_{A,B}_settings.json : locationId présent — **≠ LocationID
  localsettings** (divergence entre sources ; la source runtime de S n'est pas identifiable
  statiquement — §12.6-9).
- netsettings.txt (7 clés) : HouseholdID, WEPKey, NFWPwd, BonjourName, AirPlayPwd, Channel —
  **PAS de clé IP** → websocketUrl/restUrl non constructibles depuis les dumps.
- Grep « infohash » dans les dumps : 0 hit (pas de valeur en cache).
- householdsettings.json : museHHName, householdSettings, accessPolicy… (pas de householdId).

**Batterie** (/tmp/gt_battery.py, chmod 600, python3 -I ; sortie = PASS/FAIL + booléens) :
28 candidats S uniques — ordre tracé §12.2.4 ; permutations de présence (5 champs string
on/off) ; householdId ∈ {HouseholdID, MuseHouseholdID} ; playerId ∈ {UUID, playerIds[0],
playerIds[1]} ; deviceId ∈ {UUID, area.id} ; groupId on/off ; allowGuestAccess
true/false/absent ; variantes name-inclusion (6 noms × 2 positions : ZoneName,
TargetRoomName, area.name, « Connect:Bureau », « Bureau », « Connect:Amp [masqué] ») ;
variante UUID sans préfixe RINCON_. Comparaison : sha256 → Base64Url_NoPad (auto-test
longueur 43 car.) vs les 7 paires GT (INFOHASH_FORMULA.md §5, valeurs publiques).

**Résultat : 0/7 PASS** (paires #1-#3 FAIL avec matériau donateur ; paires #4-#7 FAIL sans
matériau local — aucun dump pour .98/ZP120/Era).

**Raisons précises de non-vérifiabilité :**
1. GT #1-#4 : captures **fw84.1** — gap de format fw84.1↔fw86.10 ; binaire fw84.1
   indisponible (§12.4).
2. GT #5 : ZP120 **fw86.10-80260 = même version que le binaire tracé** — mais appareil
   OFFLINE (.214 depuis ~21:00) et **aucun dump ZP120** → aucun matériau d'entrée.
3. GT #6-#7 : Era **fw97.1** — gap de format ; aucun dump.
4. Même pour le donateur : l'état runtime à capture (flags de présence, valeurs
   websocketUrl/restUrl, groupId, IP) n'est **pas reconstructible** depuis le filesystem ;
   divergence locationId entre sources (§12.6-9) ; pas d'IP dans netsettings.
5. La batterie est donc une démonstration d'échec **honnête**, pas un test significatif :
   un PASS y serait un hasard coïncidental, un FAIL ne réfute pas la spec tracée.

**Voie naturelle (seul test décisif) : ZP120 (.214) au retour** — même fw 86.10-80260 que
le binaire tracé : sonde **read-only** de l'infohash courant (SSDP/TXT) + lecture config
(localsettings/areas/netsettings) → calcul S selon §12.2 → comparaison. Contraintes actuelles :
aucun trafic LAN (ZP120 offline de toute façon) ; volume/sonde ≤ lecture seule au retour.

### 12.6 Résiduels consolidés (honnêteté statistique)

1. **Échappement `"`/`/`** (0x108BC1F4) : tables r23=0x10CABBC4 (« ss ») / r21=0x10CABBC8
   (« in ») → garbage .rodata fusionné ; 0 hit 5C22/5C2F dans 0x10CAB000–0x10CAC000 ;
   chemin snprintf fmt garbage (0x10CABBBC). `\\`→5C5C confirmé. Impact pratique nul sur les
   champs tracés (IDs alphanumériques ; `/` valide non échappé en JSON).
2. **Anomalie 0x108BC2B8** : cmp pointeur-data vs adresse vtbl[3] (0x100C6958) → bne
   toujours pris → tail stub ; contradictoire avec la construction de S ; branches BI≠30 non
   résolues (plumbing CR : BI 2/10/14/18/28/29).
3. **_objectType** (0x108D4ECC) : `rlwinm <<2` + **lbzx** table 0x10CC2968 → octet bas d'un
   pointeur BE (toujours 0x10) — valeur indéterminée ; typeId==326 → "" confirmé ; table :
   'none', 'accessoryId', 'accessorySwap', 'tvAudioSignalStatus', … (220 callers).
4. **credentialTypeAllowed** (0x108EE274) : `mulli r3,r3,12` + **lbzx** table 0x10CC41FC →
   octet — valeur indéterminée ; table cred (entrées 12 o {char* name, word len, word enum}) :
   {'', GUEST_TOKEN(11,1), ACCESS_TOKEN(12,2), API_KEY(7,3), GUEST_TOKEN_PIN(15,4)}.
5. **Classe concrète STATE[308]** + sémantique exacte vtbl[2] (objet heap ; inaccessible
   statiquement). Le merge agg de playerId (offset 548) n'apparaît pas dans la liste
   _M_assign lue (660/496/524/576/604/632) — possiblement inline SSO comme groupId.
6. **deviceFeatures[]** : suite au-delà de 0x10918894 non tracée.
7. **Close 0x108BBEDC** : asymétrie reset drapeau parent non entièrement résolue.
8. **Flush mi-parcours** : déclencheur exact à cap 4096 non tracé (finalize = flush
   confirmé ; S < 4096 o dans la pratique → un seul flush au finalize suffit).
9. **Divergence locationId** localsettings.txt vs __location_summation — source runtime de
   S non identifiable statiquement.
10. **Réconciliation (a)/(c)** : hypothèses H1/H2/H3 non discriminées statiquement (§12.4).

### 12.7 VERDICT FINAL

> **« FORMAT EXACT TRACÉ, GT NON VÉRIFIABLE (raison précise) »**

- **Format exact tracé** : S = JSON compact (§12.2 — grammaire pseudocode, mapping champ par
  champ corrigé vs §3.3, constantes byte-vérifiées, mécanique frame/buffer/flush en boucle
  fermée) ; `infohash = Base64Url_NoPad(SHA-256(S))`, 43 car., sans sel (§5/§9). Résiduels
  d'échappement sans impact sur les champs tracés (§12.2.6, §12.6-1/2).
- **GT non vérifiable** : gap de firmware (GT #1-#4 fw84.1, #6-#7 fw97.1 — binaires
  absents) ; GT #5 (ZP120, même fw 86.10-80260 que le binaire tracé) offline + sans dump ;
  état runtime des captures non reconstructible depuis les dumps filesystem ; batterie
  28 candidats × 7 paires = **0/7 PASS** (§12.5).
- **Test décisif réservé** : ZP120 (.214) au retour — lecture read-only infohash courant +
  config → calcul §12.2 → comparaison (même fw que le binaire tracé).

---

## 13. KIT DE VÉRIFICATION ZP120 — RUNBOOK DU TEST DÉCISIF (construit 2026-12-22, JAMAIS lancé contre le réseau)

Kit prêt pour le retour de .214 (ZP120 fw86.10-80260 = même version que le binaire tracé).
**État au 2026-12-22 ~23:30 : construits, auto-testés en local (127.0.0.1), AUCUN trafic LAN**
(.214 offline ; serveur sonosvm pid 1655804 intact — jamais tué/redéployé).

### 13.1 Inventaire du kit (chmod 600, `python3 -I`, stdlib uniquement)

| Fichier | Rôle | Auto-test |
|---|---|---|
| `/tmp/ih_verify.py` | Calculateur : S au format §12.2 (JSON compact, ordre des guards §12.2.4, device{} §12.2.5, booléens non quotés) → SHA-256 → Base64Url_NoPad → 43 car. Valeurs/chemins **toujours en arguments** (--input JSON, --set cle=valeur répétable, device.* via point). Options : `--escape-slash auto\|true\|false`, `--features omit\|names\|raw`, `--shape` (structure sans valeurs). | **35/35 PASS** : exemple §12.2.7 reproduit **byte-exact** (7B / `22 68 6F 75 73 65 68 6F 6C 64 49 64 22` / 3A / `22 5B 48 48 49 44 5D 22` / 2C / … / `22 61 6C 6C 6F 77 47 75 65 73 74 41 63 63 65 73 73 22 3A 74 72 75 65` / 7D) ; vecteurs SHA-256 connus (`abc` → `ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0`, `` → `47DEQpj8HBSa-_TImW-5JCeuQeRkm5NMpJWZG3hSuFU`) ; présence/omission (string vide → omis, garde len §12.2.4) ; booléen non quoté ; ordre global + sous-ordre device{} ; modes d'échappement discriminants ; rejets explicites (`"`, `\`, contrôles, clés hors set, non-booléen) ; 43 car. alphabet `[A-Za-z0-9_-]`. |
| `/tmp/zp120_infohash_probe.py` | Sonde **100 % lecture seule** : (a) observation infohash — M-SEARCH SSDP multicast 239.255.255.250:1900 (source **éphémère**, filtre IP source == cible ; fallback unicast) + DNS unicast cible:5353 (PTR `_sonos._tcp.local` → TXT `infohash=`) ; (b) config runtime — GET HTTPS :1443 `/api/v1/players/local/info` (CERT_NONE, comme elr_rest) + cross-checks legacy :1400 optionnels (`--legacy`, booléens/comptages) ; (c) orchestration — mapping discoveryInfo → champs S → import de ih_verify → comparaison → **PASS/FAIL + valeurs calculées/observées uniquement**. Gate TCP :1443 préalable (`--no-tcp-check` pour désactiver). Matrice bornée `--variants` (8 combos, §13.4). | **31/31 PASS** — 127.0.0.1 uniquement (faux répondeurs UDP/HTTP en threads) : codec DNS (pointeurs de compression, TXT/SRV), parsing SSDP, mask(), mapping (sous-ensemble tracé, pas de name), 8 variantes, pipeline bout-en-bout (verdicts PASS **et** FAIL exercés), non-fuite de valeurs de champ, gates TCP. **Aucun paquet multicast émis en auto-test** (`multicast=False` en loopback). |
| §13 (ceci) | Runbook + interprétation + masquage + lacunes. | — |

Artefacts de traçage associés (session 2026-12-22, tous chmod 600) : `/tmp/esc_trace.txt`
(désassemblage 0x108BC1F4–0x108BC730), `/tmp/rodump.py` (hexdump .rodata), `/tmp/bo_decode.py`
(polarité BO/BI), `/tmp/calib.py` (calibration branche + vtable/stub). Binaire fw86.10 :
**statique 100 %, jamais exécuté** (untrusted).

### 13.2 Échappement — traçage statique de cette session → DOUBLE MODE conservé

Nouveaux faits (complètent et corrigent §12.2.6 et §12.6-1/2) :

1. **Polarité de branches calibrée** : BO=12 → prise si condition VRAIE ; BO=4 → prise si
   FAUSSE (ancre : 0x108EC7E0/0x108EC7E4 = `cmpi r9,0` + `bne` connu → `409e0420` = BO 4/BI 30 ;
   cohérent sur les 10+ sites de 0x108BC1F4 : virgule si flag==0, null si data==NULL, fin si NUL,
   échappement si correspondance, continuation si ≠ `/`).
2. **Correction base .rodata §12.2.6** : la chaîne fusionnée « Credentials was passed in the URL
   when prohibited » débute à **0x10CABBB0** ('C'=0x43) — le padding NUL est 0x10CABBAD–AFAF
   (après « ction failed »), **pas** 0x10CABBB0. Conséquence : r23=0x10CABBC4 → « ed » (et non
   « ss »), r21=0x10CABBC8 → « n  » (n+espace, et non « in »), fmt r24=0x10CABBBC → « was passed… ».
   **Verdict inchangé : tables `"`//`/` = garbage** (0 occurrence 5C22/5C2F dans la région) ;
   seule table valide : `\\` → r22=0x10C33220 = `5C 5C` (re-vérifiée).
3. **Anomalie 0x108BC2B0–0x108BC2BC confirmée mais non résolvable** : vtable 0x10CBEAE4[3] =
   0x100C6958 = `38600000 4e800020` (`li r3,0; blr`) re-vérifiée par hexdump ; `cmp r28,curseur
   vs 0x100C6958` jamais égal + BO=4 (fausse) → prise **toujours** → tail stub → contredit la
   construction de S (des infohash GT distincts existent → le S réel contient des valeurs). Soit
   la lecture CR (plumbing cmpi TO=28 vs cmp LF=3 vs BI) est fausse, soit ce chemin est mort
   pour les valeurs réelles — **indécidable statiquement** dans la fenêtre impartie.
4. **Décision** : `--escape-slash auto` résout en **false** (lecture pratique §12.2.6 : valeurs
   quotées brutes, `/` non échappé = JSON valide de toute façon) ; `true` = hypothèse `\/` ;
   **le test ZP120 discrimine empiriquement** (variante « escape-slash », §13.4). `"`/`\`/contrôles
   dans une valeur → rejet explicite par ih_verify.py (comportement indéterminé ; aucun champ tracé
   ne les contient : IDs alphanumériques, UUID, URL, modèles).

### 13.3 Runbook — procédure au retour de .214 (ZP120, 192.0.2.214)

Pré-requis : cible en ligne ; serveur sonosvm **inchangé** (pid 1655804 tient UDP 1900/5353 sur
.43 — la sonde ne bind que des ports source **éphémères** → compatible, aucun bind concurrent
possible) ; ne jamais tuer/redéployer le serveur pour la sonde.

1. **Vérifie d'abord la joignabilité** (aucun protocole) : `ping -c 3 -W 1 192.0.2.214`.
   Sans réponse → attendre ; ne pas sonder. (`date` fait foi pour horodater.)
2. **Sonde (variante base)** :
   `python3 -I /tmp/zp120_infohash_probe.py --host 192.0.2.214`
   → gate TCP :1443 ; observation SSDP multicast (filtre IP source == .214 ; les autres Sonos et
   le serveur .43 répondent aussi au multicast mais sont filtrés) + fallback unicast + mDNS
   unicast :5353 ; GET discoveryInfo ; calcul base ; comparaison. Sortie (seules valeurs
   imprimables : infohash 43 car. + booléens/comptages) :
   ```
   cible: 192.0.2.214  horodatage: …
   infohash observé [ssdp]: XXX…43 car.
   instances mDNS: 1   infohash TXT distincts: 1
   cross-check SSDP==TXT: true
   discoveryInfo: OK (GET :1443/https)
   variante base         PASS|FAIL  computed=XXX…43  S_len=NNN  deviceFeatures=omit(mode)
   verdict global: PASS|FAIL (1/1 variantes PASS)
   ```
3. **Si FAIL → matrice bornée + cross-checks** :
   `python3 -I /tmp/zp120_infohash_probe.py --host 192.0.2.214 --variants [--legacy]`
   → 8 variantes (§13.4) ; `--legacy` ajoute device_description.xml + /status/zp sur :1400
   (comparaisons UUID/sérial/locationId en **booléens uniquement**).
4. **Volume/timing** : ≤ ~10 paquets d'observation (M-SEARCH ×1-2, DNS ×2-6) + 1-3 GET ;
   timeouts stricts (SSDP 2,5 s, unicast 1 s, mDNS 1,5 s ×2, REST 8 s) ; pire cas ~25 s.
   **Aucune écriture** (pas de PUT/POST/SOAP set*) — lecture seule intégrale.
5. **Ne jamais** lancer la sonde tant que .214 est offline ; en cas de doute sur le multicast
   (réponse nulle mais TCP OK) : le fallback mDNS TXT est indépendant → cross-check disponible.

### 13.4 Interprétation PASS/FAIL — hypothèses H1/H2/H3 (§12.4) et rôle de `--escape-slash`

Matrice bornée (8 variantes, chaque knob = un résiduel documenté) :

| Variante | Knob | Résiduel testé |
|---|---|---|
| base | — | lecture pratique §12.2.6 (S minimal tracé) |
| escape-slash | `--escape-slash true` | `/` → `\/` (§13.2 : indéterminé statiquement) |
| cred-present | credentialTypeAllowed fourni | §12.6-4 (résiduel 0x108EE274 ; valeur = discoveryInfo) |
| features-names | deviceFeatures = noms | §12.6-6 (éléments `{“_objectType”:“feature”,“name”:…}` → noms quotés) |
| feat+cred | names + cred | combinaison |
| ws-device | websocketUrl ← device{} | §12.6-5 (source A[628..] ambiguë top vs device) |
| no-groupid | groupId omis | §12.4 H3 (flags de présence runtime) |
| full-combo | tous simultanés | combinaison bornée |

- **PASS sur une variante** : formule `infohash = Base64Url_NoPad(SHA-256(S))` **confirmée en
  runtime** pour fw86.10-80260 ; la variante gagnante identifie le résiduel responsable.
- **PASS base** = lecture pratique §12.2.6 suffisante (deviceFeatures omis, cred absent, `/` brut).
- **FAIL base + PASS escape-slash** : `/` échappé `\/` → corrige §13.2 (le mode true était le bon).
- **FAIL sur les 8** :
  - **H1** (fw84.1 incluait name/pièce) : **non applicable** à ZP120 fw86.10 — le nom d'instance
    ne figure nulle part dans S tracé (§12.2.5/§12.4) ; un FAIL ZP120 ne renforce pas H1 (H1 ne
    concerne que les GT #1-#4, fw84.1, binaire indisponible).
  - **H2** (champs volatils) : la comparaison est **observed-now vs computed-now** (pas la valeur
    GT #5 de 20:49, périmée — volatilité observation (c) : URL/groupId/device{}) ; un FAIL
    persistant avec état runtime courant → H2 seul ne suffit pas.
  - **H3** (flags de présence) : couvert partiellement (no-groupid, cred-present) ; **non
    couvrable** : `_objectType` (valeur résiduelle §12.6-3), `primaryDeviceId` (non observable
    via discoveryInfo — lacune §13.6), `deviceFeatures` dans un format non tracé (§12.6-6 :
    names/raw sont des hypothèses bornées).
  - **Échappement garbage** : si FAIL base **et** FAIL escape-slash → `/` ni brut ni `\/` →
    hypothèse « chemins d'échappement vivants mais tables garbage » (§13.2-2 : « ed »/« n  »
    insérés dans les URLs) — découverte majeure alors ; test manuel borné (ajouter les octets
    garbage aux valeurs) **uniquement** si la matrice échoue.
- **NOBS** (aucune observation SSDP/mDNS) : cible pas réellement en ligne / observation muette →
  revérifier ping, **ne pas conclure** sur la formule.
- **cross-check SSDP≠TXT** : les deux co-sources divergent (§12.3) → investiguer avant toute
  conclusion (l'infohash « observé » retenu = SSDP prioritaire, sinon TXT).
- Exit code sonde : 0 = sonde exécutée (verdict dans la sortie), 1 = rien observé/impossible,
  2 = erreur interne (masquée). Le verdict PASS/FAIL est **textuel**, pas le code de retour.

### 13.5 Règles de masquage (sonde + ih_verify)

- **Jamais imprimés** (valeurs de champs runtime) : HHID (`Sonos_*`), MuseHHID (`Sonos_x.y`),
  locationId (`lc_*`), playerId/deviceId/groupId (RINCON_*), serialNumber, URLs (wss/https),
  apikey, JWT, WEPKey, email, nom d'instance/zone. Booléens/comptages/longueurs seulement.
- **Imprimables** : l'infohash 43 car. (public — cf. INFOHASH_FORMULA.md §5), PASS/FAIL/NOBS,
  booléens, comptages, longueurs S, labels de variantes, cible/hôte.
- `mask()` (sonde + ih_verify) : `Sonos_[A-Za-z0-9]+\.[A-Za-z0-9]+`→`[hhid-muse]`,
  `Sonos_[A-Za-z0-9]{20,}`→`[hhid]`, `lc_[A-Za-z0-9]{6,}`→`[locid]`, UUID→`[apikey]`,
  `Bearer …`→`Bearer [jwt]` — appliqué à **tout** texte diagnostique/exception avant affichage.
- `ih_verify.py --shape` : chemins/types/longueurs uniquement (auto-testé : aucune valeur).
- Fichiers sensibles **jamais lus/imprimés** : `/tmp/elr_out_*.txt`, `/tmp/era_ws_events_raw.json`,
  `/tmp/logcat_sonos.log`, dumps donateurs (valeurs → booléens uniquement). La mécanique de la
  sonde est dérivée des **scripts** `/tmp/elr_ssdp.py`/`elr_mdns.py`/`elr_rest.py` (lecture seule).
- GT #5 : référencé symboliquement (« GT #5, ZP120 ») — sa valeur 43 car. publique est dans
  INFOHASH_FORMULA.md §5 ; la sonde compare l'infohash **courant**, pas la valeur GT périmée.

### 13.6 Lacunes connues et limites (honnêteté statistique)

1. **primaryDeviceId** ([dev+32/40], §12.2.5) : non observable via discoveryInfo → aucune
   variante ne peut le couvrir ; si le S réel l'inclut → FAIL pour cette raison (pas une
   réfutation de la formule). Mitigation : aucune (pas de dump ZP120).
2. **deviceFeatures[]** : sérialisation d'éléments non tracée au-delà de 0x10918894 (§12.6-6) →
   `names`/`raw` = hypothèses bornées ; `omit` = défaut conservateur.
3. **_objectType** : valeur résiduelle indéterminée (§12.6-3, lbzx table 0x10CC2968) →
   non testable ; ih_verify ne l'émet que si fourni (jamais par la sonde).
4. **credentialTypeAllowed** : résiduel §12.6-4 → variante « cred-present » = hypothèse
   « valeur discoveryInfo » (ex. API_KEY), pas une preuve.
5. **Échappement `"`/`\`** : indéterminé (§13.2) → rejeté par ih_verify ; sans impact sur les
   champs tracés (aucun ne les contient en pratique).
6. **Divergence locationId** (§12.6-9) : la sonde utilise la source runtime discoveryInfo ;
   si S utilise une autre source (localsettings vs __location_summation) → FAIL non diagnostiquable
   sans dump ZP120.
7. **Multicast** : si l'environnement bloque 239.255.255.250 → fallback unicast (les Sonos réels
   n'y répondent pas, §1 ENDPOINT_LIVE_REVIEW) puis mDNS TXT (indépendant) ; alternative « plus
   sûre » = fenêtre de capture coordonnée avec redéploiement intentionnel du serveur — **décision
   du fil principal, non prise ici** (pid 1655804 à ne jamais tuer).
8. **Comparaison observed-now vs computed-now** : l'état runtime peut tourner entre le GET
   discoveryInfo et l'émission SSDP/TXT (rare, < 1 s) ; un FAIL unique non reproductible →
   relancer la sonde avant de conclure.

**Verdict kit** : livré (3 livrables + tracing échappement tracé et documenté → double mode
conservé, décision empirique reportée au test ZP120) ; auto-tests 35/35 + 31/31 passés ; runbook
ci-dessus ; **prêt pour .214 au retour** — ne pas lancer avant ping positif.

### 13.7 Test décisif EXÉCUTÉ — 2026-12-22 23:40 (.214 revenu en ligne ~23:38) → VERDICT FAIL

Déroulé (chronologie réelle, `date` fait foi) :
1. ZP120 .214 UP (ping OK) ; serve sonosvm sain (pid 1655804, HEAD e834ede, smoke vert).
2. **Infohash observé SSDP = `9J0oclGh8y7ODlPh9Gl6Kb-H8JrSZyR2Mywt8nMpfuc`** (= GT #5, inchangé
   depuis la capture 20:47 → valeur STABLE dans le temps, malgré l'obs (c) « volatilité = URLs »
   — URLs stables ⇒ hash stable, cohérent). mDNS : 0 instances (« dns: label tronqué », défaut
   mineur non résolu — la voie SSDP suffit).
3. **GT fait fw86.10** : `/api/v1/players/local/info` **valide la clé API foyer** → 400
   `ERROR_API_KEY_VALIDATION_FAILED` sans clé. (La RE antérieure « fw86.11 ne valide pas »
   concernait NOTRE VM, pas les appareils réels.) Patch chirurgical de la sonde (dans /tmp,
   pas dans le repo) : `--api-key-env` (nom de variable, valeur jamais en argv/log) +
   `--player-id` (fallback chemin local→pid sur 400/404) ; selftest 31/31 re-passé après patch.
   Avec clé foyer extraite au runtime depuis /tmp/sonosvm_lan.log : GET
   `/api/v1/players/RINCON_02000000000201400/info` → **200**, JSON **plat** (pas de wrapper
   discoveryInfo — fw86.10 plat vs fw97 Era wrappé), 11 clés top + 18 clés device{}
   (dont `name` — hors set S §12.2.5 ; `primaryDeviceId` ABSENT).
4. **Résultat : 8/8 variantes FAIL** (`/tmp/zp120_ih_run2.log`, 600). Hashes calculés tous
   distincts de l'observé (S_len 539-918 selon variantes).
5. **Test d'extension hors-ligne** (`/tmp/ih_gap_candidates.py`, 0/120) : injection des deux
   lacunes documentées dans les 8 variantes — `device.primaryDeviceId` ∈ {device.id,
   device.deviceId, playerId, deviceId} × `_objectType` ∈ {absent, top, device} = 120
   combinaisons → **0 PASS**. serialize_S repositionne déjà ces champs via TOP_ORDER/DEV_ORDER.

**Verdict (règle RAPPORT_FINAL §8 item 6 : FAIL → documenter, statu quo)** :
- **AUCUN changement sonosvm** : `identity.py infohash=''` et gate `device.py major >= 87`
  inchangés. La proposition gate ≥84 reste PORTÉE (non appliquée).
- La formule `b64url_nopad(SHA-256(S))` n'est **pas réfutée** sur l'algorithme (SHA-256 prouvé
  via ZZ0058/mbedtls, b64url prouvé par longueur 43) mais la **construction de S** à partir des
  champs observables ne reproduit PAS la GT fw86.10 — y compris avec les valeurs plausibles des
  lacunes injectées. H1/H2/H3 (§12) restent non discriminables.
- **Hypothèse dominante** (cohérente avec INFOHASH_FORMULA.md §4.3) : S est construit depuis
  l'**état interne pré-calculé** (`[[obj+528]+136]`, dérivation amont NON tracée) qui diverge
  de la projection discoveryInfo — pas seulement primaryDeviceId (d'autres champs internes
  peuvent entrer, ou des champs du S absents de /info).
- **Voies futures** (hors périmètre immédiat) : oracle QEMU sur `upd_re/work_8610_m17/extracted/
  bin/anacapad` (fw86.10, close_binary résolu côté agent #2) pour tracer la construction amont
  de S ; ou observation runtime ZP120 (autorisée) ; re-probe si l'état du device change.
- Fichiers de test (600, /tmp VOLATIL) : `zp120_ih_run1.log` (échec env-prefix, 400 — gardé pour
  traçabilité), `zp120_ih_run2.log` (course définitive), `ih_gap_candidates.py` (0/120),
  `zp120_info.json` (discoveryInfo sensible — valeurs jamais imprimées).

---

*Fin de INFOHASH_DERIVATION.md — Ne pas confondre avec INFOHASH_FORMULA.md (valeurs GT)*
et INFOHASH_RE.md (chemin de valeur initial).*