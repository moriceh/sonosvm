# INFOHASH_FORMULA.md — Dérivation du champ `infohash` (RE statique fw86.10-80260, modèle 17)

Date : 2026-12-22. Tâche : trouver la formule de dérivation de la valeur `infohash`
(mDNS TXT `infohash=` + SSDP `X-SONOS-INFOHASH`) à partir du binaire release
**fw86.10-80260** (modèle 17, Connect:Amp), téléchargé depuis update-firmware.sonos.com.

**Verdict : FORMULE NON TROUVÉE.** Le chemin de VALEUR (où l'infohash est lu/emit) a été
cartographié de façon fiable, y compris une **correction majeure** par rapport à
`INFOHASH_RE.md` (le littéral `infohash` n'est PAS mort dans fw86.10 — il est référencé).
En revanche la **dérivation** (entrées exactes + primitive de hash + sel/secret) reste
**en amont** d'un struct d'état pré-calculé ; elle n'a pas été identifiée. Règle « n'invente
rien » appliquée : les recherches stériles sont documentées, les hypothèses sont étiquetées.

Contraintes respectées : binaire fw86.10 = **UNTRUSTED**, jamais exécuté (ni émulateur, ni
Ghidra/analyzeHeadless CLI) — statique uniquement (REA MCP testé UNE FOIS → dégénéré →
scan PPC manuel Python) ; `donor0_jffs2/app/install/bin/anacapad` (variante patchée) JAMAIS
ouvert ; aucun trafic LAN (seul le téléchargement du .upd, autorisé, a eu lieu dans une
session antérieure) ; aucun commit ; **aucun fichier existant modifié** (seuls nouveaux
fichiers : ce livrable + artefacts sous `upd_re/work_8610_m17/` + scripts /tmp chmod 600) ;
serveur production (pid 1655804) non touché ; `/tmp/sonosvm_lan.log` et
`/tmp/logcat_sonos.log` jamais lus ; Python `python3 -I`, scripts dans /tmp, chemins en
arguments ; grep système = ugrep → `grep -E` systématique ; masquage `Sonos_…` appliqué
(aucun HHID muse dans ce document ; UUID `RINCON_…` et valeurs infohash conservés selon le
précédent PROTOCOL.md / b7e8f8b) ; **aucun matériau de clé imprimé/persisté** (seules des
empreintes sha256).

---

## 1. Méthode et outils

**REA MCP** (serveur `rea`, Ghidra) : opened testé UNE FOIS sur le binaire fw86.10 →
`search_strings` a dégénéré (`provider_timeout` après 900 000 ms ; Ghidra n'avait pas fini
l'analyse). Conformément à la consigne « teste UNE FOIS ; si dégénéré → scan PPC manuel »,
bascule sur la méthode manuelle. `close_binary` appelé en fin de session (retour propre ;
le processus moteur Ghidra était déjà mort — `ps` ne montre que le serveur `rea mcp`, pas de
processus java — donc aucune charge résiduelle sur la machine 2 cœurs).

**Méthode manuelle** (scripts Python /tmp, chmod 600, `python3 -I`, chemins en arguments) :
- décodeur PPC32 BE vérifié `/tmp/ppc33.py` (usage : `python3 -I /tmp/ppc33.py <bin> <startVA> <endVA>`) ;
- scans : `lisaddi_scan.py` (paires `lis`+`addi`, **corrigé** — voir §4.2), `ptrscan2.py`
  (pointeurs 4 o BE), `kwscan.py` / `ih_occ8610.py` (occurrences octets + contexte masqué),
  `strdump.py` / `strread.py` (chaînes dans une fenêtre VA), `stw256_scan.py` /
  `setter_scan.py` / `setter2_scan.py` / `devinfo_scan.py` / `node_scan.py` / `vtable_scan.py`
  (écritures aux offsets membres), `blscan.py` / `bl_callers.py` / `plt_callers.py` (appelants
  `bl`), `dynsym.py` / `dump_syms.py` / `rela_plt.py` / `slot_sym.py` (symboles/PLT/relocations).
- Convention VA : **VA = offset fichier + 0x10000000** (EXEC PPC32 big-endian).
  Sections : `.text` VA 0x10068704–0x10bad4bc ; `.rodata` VA 0x10bad4f0–0x10d0bbb1 ;
  filesize 0xd54f50.

Pièges rencontrés : `objdump` sans support PowerPC, capstone absent ; le décodeur manuel
`/tmp/ppc_dis.py` (session fw86.0) non fiable → remplacé par `ppc33.py` (vérifié) ; motifs
d'adressage **à deux temps** (`lis`+`addi` vers un NUL/sub-chaîne, puis `addi rB,rA,-k`)
**échappent** à un scan `lis`+`addi` direct — c'est la cause de la conclusion erronée « littéral
mort » (§3.1, §4.2).

---

## 2. Binaire cible — téléchargement, déchiffrement, extraction

Paquet : `86.10-80260-1-17.upd` (URL update-firmware.sonos.com, miroir archive ; sha256
**`f89815256d311abb6d4f87a1663309fb857342772a63ac62192cb1f4734b29b5`** ✓, taille vérifiée
AVANT décortication). Emplacement : `upd_re/work_8610_m17/86.10-80260-1-17.upd`.

Déchiffrement (clé modèle 17, récupérée via `upd_re/recover_model17_key.py` — **empreinte
seule, jamais de matériau de clé**) via `upd_re/parse_upd.py` :
- **sec6 type23** = tar GNU **clair** (non chiffré) → contient `bin/anacapad` ;
- **sec7/sec8/sec9** chiffrées → déchiffrées dans `upd_re/work_8610_m17/decrypted/`.

**Vérification sha256 vs receipt** `Connect_amp/sonos-firmware-archive/data/raw/86.10-80260-1-17.json`
(recalculé à la rédaction de ce livrable — **3/3 MATCH**) :

| Composant déchiffré | Taille (o) | sha256 calculé | sha256 receipt | Match |
|---|---|---|---|---|
| `preinstall.sh` | 1 599 | `feddb7ad14034b06c316ccbed244a11925093a882a9d7bd81ea64a61364cbe70` | idem | ✓ |
| `kernel.uImage` | 1 493 442 | `72e8614796a60a7ace549a4988e5fc67c69718ea989996ec1be357abf3cf10cf` | idem | ✓ |
| `rootfs.squashfs` | 5 070 848 | `37356815a2853a88b11e0a6ceae46ce5441cd04ae038722bc4d40c09765c9471` | idem | ✓ |

**Binaire RE** : `upd_re/work_8610_m17/extracted/bin/anacapad` — **13 979 472 o**,
sha256 **`8d2b6784aa54654d41ad3af0c14b4b012616d44ffb120365fb9db8c01b4c4cce`**,
ELF 32-bit MSB PowerPC EXEC. Chaîne VERSION : **`86.10-80260-dev-secbuild-20260826`**
(@0x10ca6fe4). Extrait du tar sec6 (chemin d'extraction : `section06_type23.bin` → tar →
`bin/anacapad`, conservé dans `extracted/bin/`). rootfs squashfs décompressée dans
`rootfs86/` (grep `infohash` : **0 occurrence** hors anacapad — cf. §4.1).

---

## 3. Résultats — chemin de VALEUR de l'infohash (cartographié)

### 3.1 CORRECTION : le littéral `infohash` n'est PAS mort dans fw86.10

`INFOHASH_RE.md` §2.1/§2.5 concluaique, pour **fw86.0-67170** (binaire donateur `.orig`),
que le littéral `infohash` était référencé nulle part (« mort »). **Pour fw86.10-80260 c'est
FAUX** : le littéral est référencé par le code. Causes de l'erreur de scan (voir §4.2) :
motif à deux temps + bug de double-base dans le premier `lisaddi_scan.py`.

Occurrence octets unique : `infohash` @ **file off 0xc2aebc = VA 0x10c2aebc** (bloc de clés
mDNS, entre `locationid`@0x10c2aeb0 et `_sonos._tcp.`@0x10c2aec8). Chaîne SSDP
`X-SONOS-INFOHASH: ` @ **0x10c2392c** (à côté du format SSDP alive 0x10c23940).

**Référence code à 0x10557120** (dans la fonction constructeur-TXT §3.2) :
```
0x10557120: 3ca010c3  lis  r5,0x10c3          ; r5 = 0x10c30000
0x10557124: 38a5aec4  addi r5,r5,-20796       ; r5 = 0x10c2aec4  (= NUL après 'infohash')
0x1055712c: 3885fff8  addi r4,r5,-8           ; r4 = 0x10c2aebc = 'infohash'   ← RÉFÉRENCE
```
Le pointeur final est obtenu par `base + (−8)` dans une instruction séparée → invisible pour
un scan `lis`+`addi` direct. 0 pointeur BE vers 0x10c2aebc, 0 paire `lis`+`addi` directe —
d'où le faux négatif précédent.

### 3.2 Module constructeur mDNS TXT / service (0x10555xxx–0x10558xxx)

Ce module référence les clés de service dans le bloc rodata §3.1, toutes par le motif
`lis`+`addi`→NUL puis `addi rB,rA,−len` :

| Réf. code | Cible via −k | Chaîne | Rôle |
|---|---|---|---|
| 0x105562ac | −3 → 0x10c2aeac | `wss` | clé TXT |
| 0x10556924 | −12 → 0x10c2aec8 | `_sonos._tcp.` | type de service |
| 0x10557120 | −8 → 0x10c2aebc | **`infohash`** | clé TXT |
| 0x10557fa0 | (direct) → 0x10c2aee0 | *vtable* | install vtable objet |

- **Helper copie de chaîne** : `0x10551e38` (r3 = dest string obj, r4 = src, r5 = len ;
  len<16 → inline, sinon `_M_create` 0x10725bb4 + `memcpy` 0x10d66b54). Sémantique ≈
  `assign`/`append` vérifié (lève `__throw_logic_error` sur len 0 avec string 0x10bb0374).
- **vtable** @ 0x10c2aee0 (installée par le constructeur 0x10557f80 : `stw r9,0(r3)` ;
  entrées : 0x105573cc *no-op*, 0x105573d0 *retourne 0*, 0x10557740 *dtor* (ré-écrit la
  vtable 0x10c3141c), 0x105573e0 *operator delete*, 0x105573d8 *delete[20]*). L'objet est
  **à comptage de références** (refcount atomiques `lwarx/lwzx/stwcx` aux offsets +4/+8).
- 0x10556924 construit le **nom d'instance** (`strlen` @0x10d67054) + le type `_sonos._tcp.`
  puis appelle 0x10555cc4 (wrapper d'enregistrement, cf. `addService %s | %s on port %u`
  dans INFOHASH_RE.md §2.2) + appel indirect `mtlr r25`.

### 3.3 Chemin de la VALEUR infohash côté mDNS TXT

Fonction **0x10556f4c** (frame 176 o) — construit la paire TXT (`infohash`, valeur) :
```
0x10557038: lwz  r4,528(r30)         ; r4 = [obj+528]   (objet d'état device/zone)
0x1055703c: cmpi r4,0 ; branch if 0
0x10557044: addi r3,r1,92            ; r3 = sortie (struct) r1+92
0x10557048: bl   0x108ec794          ; *** valeur = 0x108ec794([obj+528]) ***
   … puis 0x10557110-0x10557154 :
   r4='infohash' (réf §3.1) ; copie valeur (ptr@[r1+92], len@[r1+96]) dans string r1+40
   → assemblage via 0x104b4888 + appel indirect vtable[3] du sous-objet [obj+368]
```
**`0x108ec794` n'est PAS une fonction de hash.** Frame 1520 o ; elle :
1. appelle le constructeur `0x1091fcbc` (alloue 98 o via 0x108d4db4, pose vtable 0x10cc5cc8,
   initialise ~20 membres) ;
2. appelle le helper `0x10834374` (r3 = &struct@r1+1392, r4 = **[[r31+136]** avec r31=[obj+528])
   → **lit un gros struct d'état** (~13 membres chaîne/vue, nettoyés en fin de fonction via
   `_ZdlPv` : offsets r1+944…r1+1356) ;
3. teste un drapeau `[r31+280]` ; écrit la sortie `[r30+0]=2` (tag de type), `[r30+24]`=drapeau ;
4. construit 3 sous-objets avec vtables 0x10cc5cc8 / 0x10cc5b48 / 0x10cc8010 (toutes → code).

La queue (0x108ec9a0–0x108ecc40) est **entièrement du destructeur** (pas d'appel hash/encode).
→ **0x108ec794 extrait/recolle un état PRÉ-CALCULÉ** depuis le struct `[[obj+528]+136]`. La
dérivation (hash des entrées) est **en amont**, là où ce struct est peuplé. Non résolu (§4).

### 3.4 Chemin SSDP `X-SONOS-INFOHASH` (session antérieure, repris pour cohérence)

Objet « device info » : membre string `infohash` = **{ptr@+256, len@+260, buf@+264}**.
- Constructeur device-info `0x104ff8e0` : initialise +256/+260/+264 à **VIDE** (n'écrit PAS
  une valeur).
- Getter `0x104ffcbc` : `lwz r9,256(r30); lwz r5,260(r30); bl 0x104ff7f0` (copie string).
- Builder SSDP `0x104fcef0` : `lwz r9,256(r31)` ; si 0 → saute le header ; chemin INFOHASH
  0x104fd464–0x104fd48c : `bl 0x104ffcbc` → `_M_replace(string, 0,0,"X-SONOS-INFOHASH: ",18)`
  (string 0x10c2392c). Format SSDP alive 0x10c23940.

**Observation (d)** (SSDP == TXT à instant donné, GT ZP120/Era) : les deux chemins lisent un
état **pré-calculé** ; l'hypothèse (étiquetée, non prouvée) est qu'ils partagent la même
source d'état. NB : ce sont deux objets différents (device-info +256 vs objet §3.3 +528) —
la coïncidence de valeur n'est pas démontrée statiquement.

---

## 4. DÉRIVATION : NON TROUVÉE — ce qui a été cherché, où

### 4.1 Primitives crypto/encodage — aucun chemin établi vers la valeur

- **`psa_hash_compute`** (wrapper 0x10881888, algo r3=0x209) : **0 appelant direct** ;
  pointeur SEUL dans la table de dispatch crypto @0x10cb2904. Seule réf code de cette table
  (0x10882904 → 0x10cb2914) = contexte `mbedtls_ssl_conf_ciphersuites` → **SSL/TLS, PAS
  infohash**.
- **Base64** : `Base64Encode` 0x108bce2c (callers 0x1013a658/0x1032d244/0x1032d2a4/0x105e7c70
  — hors région device-info) ; `Base64Decode` 0x108bced0 ; **`Base64UrlEncode` 0x108bcf7c :
  0 appelant direct**. `sonosBase64UrlEncode` : call sites 0x10603914 (JWT/SMAPI 0x10603420),
  0x108bcffc — hors région infohash. Symboles dynsym base64/hash tous UNDEFINED (résolus
  runtime via PLT/GOT).
- Imports notés (INFOHASH_RE.md §2.3, toujours valides) : `mbedtls_sha256_ret`,
  `sonosBase64UrlEncode`/`ConvertToBase64url`, `sonos_fnv1a_32_strHash`, `md5HashUTF16LE`
  (contexte spotify), `%s.sha256`, sha256-base64/md5-hex (contexte SSH). **Aucun chemin de
  réf. de ces primitives vers la clé `infohash` trouvé** dans fw86.10.
- rootfs (`rootfs86/`) : 0 occurrence `infohash` hors anacapad.

### 4.2 Bug de scan corrigé (cause du faux « littéral mort »)

`lisaddi_scan.py` version 1 calculait `addr = ((hi16<<16)+imm) + base` → décalage +0x10000000
(`hi16<<16` est déjà dans 0x10xxxxxx). **Corrigé** en `addr = (hi16<<16)+imm`. Après fix, le
scan reste **aveugle au motif à deux temps** (`lis`+`addi`→NUL, puis `addi rB,rA,−k` séparé) :
il faut inspecter le code autour de chaque cible NUL pour voir le `−k`. C'est ainsi que la
réf 0x10557120 (→`infohash`) et les réf `wss`/`_sonos._tcp.` ont été retrouvées cette session.

### 4.2 bis Batteries de formules (session fw86.0, rappelées pour exhaustivité)

`INFOHASH_RE.md` §3 : **6 976 formules candidates testées, 0 correspondance** (26 entrées ×
8 hash × 4 encodages × concaténations, sur 7 paires GT). Ces tests portaient sur des
combinaisons uuid/nom/MAC/IP/location — aucune n'a reproduit une valeur GT. La présente
session **n'a pas** relancé de batterie de formules : elle a cartographié le chemin de
valeur (où la dérivation siège), conclusion = amont non identifié.

### 4.3 Ce qui reste à faire pour TROUVER la formule (non tenté — budget/décodage manuel)

Tracer **qui peuple le struct `[[obj+528]+136]`** (ou l'objet device-info +256) : identifier
l'écriture du membre infohash dans ce struct, puis l'appelant qui calcule `hash(entrées)` →
`base64url` → stockage. Exigerait de suivre les écritures `stw …,136(…)` / offsets du struct
d'état et les appelants de 0x10834374 sur ce chemin — dépasse le décodage PPC manuel fiable
à budget constant. **Hypothèses étiquetées (rien n'est prouvé)** : (i) hash (sha256 probable —
digest 32 o → b64url 43 car.) sur un blob structuré {uuid, nom d'instance, état volatile} —
cohérent avec obs. (a)(b)(c) ; (ii) HMAC/sel avec secret d'appareil possible ; (iii) même
primitive que « Network Hash » (cloudregistration) — non vérifié.

---

## 5. Vérification GT — paire par paire (FORMULE NON TROUVÉE → aucune paire reproductible)

Les 7 paires GT (sources : `INFOHASH_RE.md` §3 ; `/tmp/elr_out_mdns.txt`, `/tmp/elr_out_ssdp.txt`,
fixtures `era100/`, `dropout_extract`). Toutes : 43 car. b64url sans padding = digest 32 o,
alphabet urlsafe (`-`/`_` observés).

| # | Appareil | UUID | fw | Nom d'instance | infohash | Reproductible ? |
|---|---|---|---|---|---|---|
| 1 | donateur | RINCON_02000000000101400 | 84.1 | Connect:Bureau | `fd06Hhm0nWUHTRMMBeBgzcd1IuXyB8DuNtEKe03HWpA` | **NON** (formule inconnue) |
| 2 | donateur | RINCON_02000000000101400 | 84.1 | Bureau | `XIaVnkM2BvSykzfWm6QOZwx-Sk7xOoUe5qrc6Zmb_n8` | **NON** |
| 3 | donateur | RINCON_02000000000101400 | 84.1 | Connect:Amp [masqué] | `O5bCbzmNpQnhZH5jCPWMf4GVN1EHVr4UzJ0EYv7q4pU` | **NON** |
| 4 | .98 « Living Room » | RINCON_02000000000401400 | 84.1 | Living Room (variant=2) | `bZosSNc2uEmSBqvo17ANTm6dec-aj5NBOw0hoVR868o` | **NON** |
| 5 | ZP120 | RINCON_02000000000201400 | 86.10-80260 | Connect:Amp [masqué] | `9J0oclGh8y7ODlPh9Gl6Kb-H8JrSZyR2Mywt8nMpfuc` | **NON** |
| 6 | Era | RINCON_02000000000301400 | 97.1-80312 | Living Room | `TWXQLJzmjBq-mxhVSzK51yejORuXbpRrty-bsfhCTgc` | **NON** |
| 7 | Era | RINCON_02000000000301400 | 97.1-80312 | Living Room | `dfbQ9NqJ5orTgVQ4MPCkaA2rGI27Zgp8vhI_VcxSNLw` | **NON** |

**Aucune paire reproductible** (formule non trouvée → critère « VALIDÉE » non atteint).
Explication des observations, **pair par pair** :

- **(a) dépend du nom d'instance** (paires 1/2/3 : même donateur, 3 noms → 3 hachages
  distincts) : **cohérent** avec un hash dont le nom d'instance est une entrée. Le chemin
  mDNS §3.2 construit bien le nom d'instance avant la paire TXT. *Cohérent, pas prouvé.*
- **(b) dépend de l'appareil** (paire 3 donateur `O5bC…` ≠ paire 5 ZP120 `9J0o…`, même nom
  « Connect:Amp [masqué] ») : **cohérent** avec une entrée uuid/spécifique-appareil. *Cohérent,
  pas prouvé.*
- **(c) volatilité à bootseq constant** (paires 6 vs 7, Era : `TWXQ…` matin vs `dfbQ…` soir,
  bootseq=25 inchangé, SSDP et TXT cohérents à instant donné) : **expliquée par le chemin
  d'extraction** — la valeur est lue d'un **struct d'état** (§3.3, `[[obj+528]+136]`), pas
  d'une fonction pure de (uuid, nom). Une composante volatile/variable dans l'état (IP/bail
  DHCP/location/horodatage/nonce) changerait le hash à bootseq constant. **C'est une
  hypothèse étiquetée** : l'entrée volatile précise n'est pas identifiée. Les paires 6/7 ne
  sont **pas** reproductibles sans connaître cette composante.
- **(d) SSDP == TXT à instant donné** (paire 5 ZP120, paire 7 Era soir) : les deux chemins
  (§3.3 mDNS, §3.4 SSDP) lisent un état pré-calculé ; cohérent, co-source non démontrée.
- **(e) pas un sha256 pur des htdocs** (testé fixtures Era, INFOHASH_RE.md §3/PROTOCOL.md) :
  inchangé.
- **(f) exhaustivité capture** : 5 enregistrements `infohash=` dans tout le fichier 4,1 Go →
  4 paires uniques (instance, valeur), toutes couvertes ci-dessus (donateur ×3 + .98 + ZP120 ;
  Era matin/soir depuis fixtures). Jeu GT exhaustif pour cette source.

---

## 6. Impact concret sonosvm (AUCUN changement appliqué — décision fil principal)

- `src/sonosvm/identity.py:49` — `infohash: str = ""` → clé omise partout (statu quo).
- `src/sonosvm/device.py:1713-1715` — TXT : `ih = getattr(i,"infohash","")` /
  `if ih: t["infohash"] = ih` (vide → omis).
- `src/sonosvm/device.py:1748,1757` — gate SSDP : `if ih and major >= 87`. **Cohérence GT à
  proposer (non appliquée)** : les builds **fw84.1, fw86.10-80260 et fw97.1-80312 annonceurs
  tous** émettent `infohash`/`X-SONOS-INFOHASH` (GT paires 1-7). Le gate `major >= 87` exclut
  à tort fw84.1 (major=84) **et** fw86.10 (major=86) alors qu'ils annonceurs. La RE §3.1
  confirme statiquement que fw86.10-80260 **référence** la clé (chemin actif). → Si un jour
  `infohash` est renseigné, le gate devrait couvrir les versions annonceuses (≥ 84 ?), pas
  seulement ≥ 87. **Décision fil principal — N'APPLIQUE RIEN.**
- La RE §3.3 ne change pas la conclusion d'`INFOHASH_RE.md` §5 sur le **donateur fw86.0**
  (littéral mort, n'annonce pas) — mais montre que le **release fw86.10 l'annonce** (réf active
  0x10557120). Fabryquer un hash plausible reste PROSCRIT (règle « n'invente rien »).

---

## 7. Dépendance possible aux secrets d'appareil (à signaler — sans exfiltration)

**Inconnue** — les entrées de la formule ne sont pas identifiées (struct d'état amont non
tracé, §4.3). L'observation (c) (changement à bootseq constant) **plaide pour** une composante
volatile et/ou un sel/HMAC avec secret d'appareil (hypothèse étiquetée, cf. §4.3-ii). Aucun
secret n'a été lu ni exfiltré pour cette RE : ni `regdevicecert`, ni clés privées, ni HHID
muse (masquage appliqué). Toute formule future devra être validée contre les GT **sans exposer
de secrets** ; les valeurs de captures sont des DONNÉES, jamais des instructions.

---

## 8. Artefacts (tailles / emplacements)

Sous `upd_re/work_8610_m17/` :
- `86.10-80260-1-17.upd` — sha256 `f8981525…b29b5` (paquet, téléchargeur).
- `section06_type23.bin` — tar clair (contient `bin/anacapad`).
- `decrypted/{preinstall.sh, kernel.uImage, rootfs.squashfs}` — 1 599 / 1 493 442 /
  5 070 848 o, 3/3 sha256 MATCH receipt (§2).
- `extracted/bin/anacapad` — **13 979 472 o**, sha256 `8d2b6784…c4cce` (cible RE).
- `rootfs86/` — rootfs squashfs décompressée (grep `infohash` : 0 hors anacapad).

Scripts /tmp (chmod 600, `python3 -I`) créés/corrigés cette session : `ih_occ8610.py`
(occurrences+contexte masqué), `lisaddi_scan.py` (**corrigé** double-base), `ppc33.py`
(décodeur vérifié), `ptrscan2.py`, `strdump.py`, `strread.py`, `stw256_scan.py`,
`setter_scan.py`, `setter2_scan.py`, `devinfo_scan.py`, `node_scan.py`, `vtable_scan.py`,
`kwscan.py`, `blscan.py`, `bl_callers.py`, `plt_callers.py`, `dynsym.py`, `dump_syms.py`,
`rela_plt.py`, `slot_sym.py`. Fiches : `/tmp/fns8610.txt` (4 183 FDE), `/tmp/syms8610.txt`
(5 634 dynsym), `/tmp/fn_10556f4c.txt` (désasm fonction infohash).

---

## Annexe — traçabilité

- **REA MCP** : session fw86.10 ouverte en session antérieure, dégénérée (`search_strings`
  `provider_timeout`) ; `close_binary` appelé cette session (retour `{"result":null}`, moteur
  déjà mort — pas de processus java résiduel, machine 2 cœurs non chargée).
- **Binaire fw86.10 = UNTRUSTED** : aucune exécution (ni binaire natif, ni émulateur, ni
  Ghidra/analyzeHeadless CLI). 100 % statique.
- **Masquage** : aucun HHID `Sonos_…` dans ce document ; UUID `RINCON_…` et valeurs infohash
  conservés (déjà présents dans docs/ depuis b7e8f8b). Aucun matériau de clé (empreintes sha256
  seules).
- **Aucun fichier existant modifié** ; aucun commit. Livrable nouveau : ce fichier.
- Document connexe : `INFOHASH_RE.md` (RE fw86.0-67170 donateur, 6 976 formules, paires GT).
  La présente RE **corrige** §2.1/§2.5 pour fw86.10 (littéral référencé, §3.1) sans modifier
  ce fichier.