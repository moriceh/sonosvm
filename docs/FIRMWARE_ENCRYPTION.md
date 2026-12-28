# Chiffrement des mises à jour firmware Sonos (.upd) — enquête

Date : 2026-12-22. Matériaux : `Sonos/34.16-37101-1-17.upd` (échantillon), dump MTD0 donneur
Connect:Amp (`Connect_amp/fwdump/donor_mtd0.bin`), arbre fw 86 extrait
(`extract/rootfs86`, build **86.0-67170**, arch `connectx`, git `pdsw-sonos-controller-player-s2`),
jffs donneur (`donor0_jffs2/`, logs `upgrade.log`, `recovery_prev.log`, `upgrade_sys_report_prev.log`).

Convention : **[PREUVE]** = observé directement dans les fichiers ; **[HYPOTHÈSE]** = inférence non vérifiée.
Aucune valeur secrète (clés, tokens, certificats, identifiants) n'est recopiée ici — uniquement des chemins et rôles.

---

## 1. L'échantillon `34.16-37101-1-17.upd` : format du conteneur

**[PREUVE]** Ce n'est PAS un fichier chiffré : c'est un conteneur à sections en clair, consécutives,
parse intégralement (5 014 032 octets, 10 sections, aucune donnée résiduelle).

En-tête de section (12 octets) : `magic(4) | type(u32 LE) | taille_totale(u32 LE, en-tête incluse) | payload`.
Magic : octets `49 7F 16 35` (= 0x35167F49 en lecture LE). Les payloads de sections de données
commencent par 4 octets `00 00 00 00` (préfixe de drapeau/compression, toujours nul ici) suivis du
fichier brut — vérifié par correspondance octet à octet avec les extraction déjà présentes dans
`extract/` (kernel.uImage, rootfs.bin, preinstall.sh : chacun = payload de section moins les 4 octets).

| # | offset | type | taille | contenu |
|---|--------|------|--------|---------|
| 0 | 0x000000 | 1 | 28 | Version : mots `0, 0x22(34), 0x10(16), 0x90ED(37101)` = fw 34.16 build 37101 |
| 1 | 0x00001C | 2 | 44 | Compatibilité : `vendor=1, model=0x11(17), submodel 2-5, révisions 0-0xFFFFFFFE, région=-1 (toute)` |
| 2 | 0x000048 | 2 | 44 | Compatibilité matérielle : masque de features hw `0x30` + joker `-2` |
| 3 | 0x000074 | 3 | 3 259 | Script preinstall (shell en clair, `#!/bin/sh`) |
| 4 | 0x000D2F | 6 | 704 528 | Kernel (PPC, code machine en clair ; = `34.16-37101-1-17-kernel.uImage`) |
| 5 | 0x0ACD3F | 4 | 4 304 912 | Rootfs SquashFS **big-endian** (magic `sqsh` en lecture octets = 0x73717368 BE ; = `34.16-37101-1-17-rootfs.bin`) |
| 6 | 0x4C7D4F | 5 | 17 | inconnu (payload : 4 zéros + 1 octet nul) |
| 7 | 0x4C7D60 | 9 | 528 | blob de configuration structuré (majoritairement nul, 18 octets distincts, entropie 0.50) |
| 8 | 0x4C7F70 | 10 | 528 | idem section 9, octet pour octet identique |
| 9 | 0x4C8180 | 0xFFFFFFFF | 144 | **Signature** : `01 00 00 00` + 128 octets à forte entropie = taille d'une signature RSA-1024 |

Lecture croisée avec les logs fw 86 (voir §3) : la section type 2 décode exactement au format de la
ligne de log `Compatible with model %u submodels %u-%u revisions %u-%u (%s)` et du
`compatible with hardware feature set %x` (0x30 → « 30 » en hex) **[PREUVE forte]**.
Le `01 00 00 00` de la section signature correspondrait à un index de clé de signature (« UPD signed
with key 2 » pour les .upd récents ; clé 1 pour cet échantillon de plus vieille génération) **[HYPOTHÈSE]**.

**[PREUVE]** Le nom de fichier encode `<version fw>-<build>-<X>-<model>.upd` : ici 34.16-37101 + `-1-17`
(model 17 = famille Connect:Amp, cf. `urn:sonos:model:17.3` du cert appareil donneur). Rôle du `1` : inconnu.

Génération d'appareil : cet échantillon cible le model 17 (Connect:Amp, PPC MPC8272) mais une version
de fw très ancienne (34.16) — il ne reflète PAS le format à l'ère fw 86, qui conserve le même conteneur
à sections mais ajoute signature RCB et (pour d'autres produits) chiffrement.

## 2. Chaîne de mise à jour fw 86 (Connect:Amp, « connectx »)

**[PREUVE]** (logs `upgrade.log`, `recovery*.log`, `upgrade_sys_report_prev.log`, script `opt/bin/update`,
binaires `bin/upgrade`, `bin/upgrade_mgr`) :

- Récupération : `http://update-firmware.sonos.com/firmware/Prod/<version>-v<model>.<sub>-<id>-GA-1/<version>-1-17.upd?cmaj=..&cmin=..&cbld=..&subm=..&rev=..&reg=..&serial=<serial>&sonosid=<id>&householdid=<hhid>`
  — le **serial de l'appareil et les identifiants household sont envoyés en clair en query** (HTTP, pas HTTPS, sur ce chemin) ; le serveur sélectionne le .upd par appareil.
  Existe aussi en variante `%supdate.upm?...` (canal `.upm`, rôle inconnu).
- Mode client-serveur : `upgrade` écoute sur le **port TCP 4444**, reçoit `HELLO?version=...`, `DOWNLOAD`, `FLASHWRITE` de la part d'un controller (MDP) ; `upgrade_mgr` orchestre les mises à jour multi-appareils (rapport JSON `UpdateID`, `NumUpdateZPs`, `Updated %zu/%zu devices`).
- Vérification : `UPD signed with key 2` → `Sonos signature verification succeeded` (bibliothèque RCB, §4).
  Contrôle d'intégrité transport : `upgrade file corrupt data (MD5 signature mis-match)` (MD5, pas SHA).
- Écriture : flash dual-bank (`hal_flash_get_bootgeneration`, « Destination section 0 generation 77 »,
  `Writing kernel to partition 1 / rootfs to partition 2`, FCB/uboot : `bad fcbs`, `no available slot to upgrade uboot`).
- Garde-fous : downgrade bloqué si désactivation (`/jffs/persist/deactivated_state`), check « swgen »
  (génération logicielle) courant/cible, features hw (`My hardware feature set is 20` vs `compatible with hardware feature set 30` → OK si le UPD supporte les features legacy).
- Récupération : `opt/bin/update` est une boucle infinie qui relance `/bin/upgrade -b` (mode recovery) toutes les 30 s vers l'URL `JFFS_Static_Link/connectx.upd`.

## 3. Chiffrement : ce que les binaires prouvent

**[PREUVE]** `bin/upgrade` (fw 86.0-67170) et la copie jffs (`donor0_jffs2/upgrade`, autre build, mêmes
chaînes) contiennent une chaîne d'erreurs de déchiffrement complète :

```
Out of space while decrypting section
No decryption key
Encrypted section too small
Malformed enveloped data header
Enveloped data parse failed
Enveloped data decrypt init failed
Malformed enveloped data length
Error getting decrypted data length of %d %u
Not enough space for decryption
Enveloped data decrypt failed
Enveloped data decrypt final failed
encrypted signature section not supported
encrypted upgrades currently unsupported on this product
no encrypted upgrade key available
error decrypting upgrade
```

**[PREUVE Ghidra]** La fonction de déchiffrement `FUN_10003dc0` (des 334 fonctions décompilées de
`bin/upgrade`) a été reconstituée : signature
`int f(int fd, uint capacité, int poignée_clé, uint* scratch, uint* out_len)` et logique :

```
si poignée_clé == 0 :  syslog("No decryption key") ; return 0x30 (= 48)
lit 8 octets : [u32 champ0][u32 longueur_totale]   ← « enveloped data header »
lit (longueur_totale - 8) octets de données enveloppées
ZZ0053(parsed, buf, len)            ← parse l'enveloppe (champs/algorithmes)
ZZ0052(ctx, parsed, 0x10040980, clé, 0)  ← init de déchiffrement avec la clé
ZZ0045(ctx, ...)                    ← longueur de données déchiffrées
boucle de 8 Ko : ZZ0050(ctx, chunk) ← update ; échec → syslog + return 0x31 (= 49)
ZZ0047(ctx, ...)                    ← final ; échec → return 0x31
ZZ0044(ctx)                         ← free
longueurs malformées → return 1 ; « Malformed enveloped data length/parse failed »
```

Le terme « enveloped data » + ce cycle parse/init/update/final plaident pour une structure de type
CMS/RFC 5652 `envelopedData` (clé de contenu wrapée + données chiffrées) **[HYPOTHÈSE forte]** ; le
layout exact du header (où est la CEK wrapée, quel algorithme) reste à confirmer sur un .upd chiffré réel.

**[PREUVE]** Primitives disponibles (imports de `lib/libsonoscrypto.so.2`, wrapper maison sur
`libmbedcrypto.so.7` = mbed TLS, PAS OpenSSL) :

- `mbedtls_aes_crypt_ecb`, `mbedtls_aes_setkey_dec` + API `mbedtls_cipher_*` complète
  (`set_padding_mode`, `update_ad`, `check_tag`, `write_tag`) → **AES-CBC avec padding (PKCS#7 ?) et/ou
  AEAD (GCM/CCM)** ; messages d'erreur correspondants : « bad padding (decryption padding check failed) »,
  « bad tag (decryption AEAD tag check failed) », « full block expected (decryption input length was wrong) ».
- `mbedtls_rsa_pkcs1_encrypt/decrypt` + `rsassa_pkcs1_v15_sign/verify` → **RSA PKCS#1 v1.5** (wrap de clé
  et/ou signature), `mbedtls_rsa_gen_key/import/export`.
- Hash : MD5, SHA-1, SHA-256. RNG : `mbedtls_ctr_drbg_*` + entropy. Base64, ASN.1 (`mbedtls_asn1_get_tag`).
- Pas de courbes elliptiques (aucun symbole `mbedtls_ecp*`/ed25519) → le chiffrement asymétrique est RSA.

**[PREUVE]** Cas réel d'échec (`donor0_jffs2/recovery_prev.log`, déc 2024, appareil en fw 76.2-47270) :

```
Upgrade supports all my legacy hw features
No decryption key
wget: write error: Broken pipe
Read 11900675 bytes   (fichier complet : 19 326 797)
WGET exited with 1
Upgrade failed: (48) no encrypted upgrade key available
```

Le .upd cible (76.2-49097) était donc **chiffré** (ou porte un descripteur de chiffrement) et l'appareil a
abandonné le téléchargement en cours de flux : il détecte le chiffrement tôt (en-tête/premières sections),
ne trouve **aucune clé de déchiffrement**, et échoue avec le code d'erreur 48. À l'inverse, la montée réussie
en 86.0-67170 (août 2025, depuis 84.1-63110) utilise un .upd **signé mais non chiffré** (pas d'erreur de
déchiffrement dans `upgrade.log`).

**[PREUVE Ghidra]** Chaîne de l'erreur 48 entièrement reconstituée dans `bin/upgrade` :

- **Table d'erreurs** : `FUN_10008fd4(code, msg_custom)` indexe une table de 62 pointeurs de chaînes en
  `.rodata` (base VA `0x1001fe80`, entrée 0 = « success ») ; codes > 61 → « unknown upgrade error %d ».
  Les trois entrées crypto sont aux **indices 47/48/49** : « encrypted upgrades currently unsupported on
  this product » / « no encrypted upgrade key available » / « error decrypting upgrade ». Le code 48 du
  log de déc 2024 correspond exactement à `return 0x30` quand `poignée_clé == 0` dans `FUN_10003dc0`.
- **Chemin d'appel** : table de dispatch de sections en `.rodata` (VA `0x1001f6f8`, entrées de 16 o
  `[handler, type_section, flagsA, flagsB]` ; types 2=patches « 2021_11_PATCHES », 3=preinstall,
  4/5/6/0x16/0x17/0xffffffff via le dispatcher, 0x11=vérification, 0x15, + fallback « Unknown section »).
  Le dispatcher `FUN_100046c8` appelle le loader `FUN_1000447c` qui, selon les drapeaux de section :
  bit1=0 → `mmap` simple (bit1=1 → mmap + `memset 0xff`, effacement sécurisé) ;
  `(flags & 4) == 0` → lecture **en clair** ; `(flags & 4) != 0 && (flags & 1) == 0` → **déchiffrement**
  via `FUN_10003dc0` ; sinon → « encrypted signature section not supported ». La clé est passée par le
  dispatcher comme `*(uint *)(ctx + 0xb4)` — champ du contexte de mise à jour.
- **Conclusion majeure** : dans la totalité des 334 fonctions décompilées, **aucune écriture vers
  `ctx+0xb4`** (une seule lecture, celle du dispatcher) et **aucun code ne retourne 47**. Sur ce build
  fw 86 Connect:Amp, la clé de déchiffrement n'est **jamais provisionnée** → tout .upd chiffré échoue
  systématiquement en erreur 48 ; le message « unsupported on this product » existe dans la table mais
  n'est jamais levé par `bin/upgrade` (gating probablement côté serveur — le serveur ne devrait envoyer
  un .upd clair qu'à ce modèle — ou dans un build produit différent).
- `bin/upgrade_mgr` (orchestrateur MDP) ne contient **aucune** chaîne crypto/chiffrement ; `opt/bin/update`
  ne fait qu'échoer l'URL `JFFS_Static_Link/connectx.upd`.
- Côté signature : `lib/libsonoscrypto.so.2` (67 Ko) contient « %s signed with key %u » (correspond au
  log « UPD signed with key 2 »), « %s signing key %u is revoked! », « Unknown %s signing key! » →
  vérification par **index de clé de signature** gérée via le bundle RCB, plus des marqueurs PEM RSA
  (`-----BEGIN/END RSA PRIVATE KEY-----`) et la chaîne « JFFS_TARBALL ». Aucune clé de déchiffrement
  d'upgrade dans cette bibliothèque.

## 4. Infrastructure de signature : RCB (Root Cert Bundle)

**[PREUVE]** `bin/upgrade` importe `sonosRcbInit/ParseHeader/ParseManifest/ParseCerts/VerifySig/
VerifyDevSig/StatusToString/Free` de `lib/libsonos-root-cert-bundle.so.1` (sur mbed x509 :
`mbedtls_x509_crt_parse_der[_nocopy]`). États : « bad magic number », « tampered bundle », « too many
certs », « incompatible bundle version », « bad bundle format », « no signature », « (rcbundleokay ».
`sonosRcbVerifyDevSig` existe en plus de `sonosRcbVerifySig` → vérification de signature **appareil**
distincte de la vérification de bundle **[HYPOTHÈSE : liée au cert appareil, §5]**.

Format binaire du bundle `etc/fallback_trusted_roots.rcb` (33 272 o, version « 78.1-47150 ») — décodage
complet **[PREUVE]** :

```
@0x00  magic "rcbundle" (8 o)
@0x08  u8 = 0x04 (version de format ?) puis string version NUL-terminée ("78.1-47150")
@0x4A  blob 32 o (hash de taille SHA-256 ? préimage non identifiée — aucune plage testée ne correspond)
@0x6A  u16 BE = 30 (nombre de certificats)
@0x6C  table de 30 enregistrements de 8 o : [u32 champA][u16 offset][u16 taille]
       — offsets chaînés, le dernier cert se termine exactement à la fin du fichier (0x81F8) ;
       champA ≈ 0x07C1 (1985) pour la plupart, variantes (0x6A0, 0x120, 0x7C3...) : rôle inconnu
@0x15C certificats X.509 DER (SEQUENCE 30 82 ..) contigus
```

Le bundle téléchargé par le donneur (`donor0_jffs2/sys/run/rcb/92.0-68120-<sha256>.rcb`, 172 287 o,
version 92.0-68120) ajoute un **wrapper externe** : magic `62 1D A7 4D`, u32 = 0x16C (offset du contenu
interne), champs additionnels dont un blob 32 o, et le format `rcbundle` interne (même version 4,
version string « 92.0-68120 ») à partir de 0x16C **[PREUVE structurelle]**. Le `<sha256>` du nom de
fichier n'est le sha256 d'aucune plage testée du fichier — sans doute un hash calculé côté serveur sur
une forme canonique **[HYPOTHÈSE]**.

Emplacements **[PREUVE]** : `/jffs/sys/run/rcb/<version>-<id>.rcb` (bundles téléchargés),
`/jffs/sys/run/rcb/upd_cert_bundle.rcb` (bundle sauvé si parse échoué), `/etc/fallback_trusted_roots.rcb`
(fourni dans le fw), métadonnées `/jffs/sys/run/rcb/root_certs_metadata.txt` (curr/prev version+id, etag).
`libsonosutils.so.1` référence aussi `msdevicecert` et `regdevicecert` (voir §5).

## 5. Source de clé : l'impasse actuelle

**[PREUVE]** Aucun fichier de clé de mise à jour dans l'arbre : pas de `.pem/.der/.key`, aucune chaîne
« upgrade key » hors `bin/upgrade`, rien dans `/jffs/persist` (vide). Le seul élément de clé PAR
APPAREIL trouvé :

- `donor0_jffs2/regdevicecert/prod/cert.xml` (4 577 o, mode 600) : XML `<sonos-key-and-cert>` contenant
  - `<certificate>` : X.509 DER base64 — **certificat d'identité appareil**, CN = serial appareil,
    émis par « Sonos Device Authentication Root CA » (Sonos, Inc — Santa Barbara), RSA-2048, validité
    ~13 mois, SAN riches : `urn:sonos:serial`, `urn:sonos:model:17.3`, `urn:sonos:generation:2`,
    `urn:sonos:region:2`, `urn:sonos:udn:RINCON_...`, `urn:sonos:hhid`, DNS `sonos-<serial>.smartspeaker.audio`,
    AIA/OCSP `ocspresponder.ws.sonos.com` → c'est la clé du **cloud Sonos (device authentication / MTP)**.
  - `<encrypted-private-key>` : **clé privée RSA de l'appareil, chiffrée elle-même** (blob base64).
  - `<metadata>` : `<expiration>` (epoch ms, aligné sur la fin de validité du cert) et
    **`<encryption-key-type>0</encryption-key-type>`** → il existe plusieurs types/schémas de wrap de la
    clé privée ; type 0 ici.
- `donor0_jffs2/regdevicecert/prod/metadata.txt` : version + etag (téléchargé/ynchronisé depuis le cloud ?).

**[PREUVE]** Qui consomme `cert.xml` : c'est **`anacapad`** (démon cloud/gestion appareil, livré par la
mise à jour dans `/jffs/app/install/bin/` et vérifié par `opt/bin/anacapad.sha256` ; copies présentes à
la racine du jffs donneur) — ses chaînes : `RegDeviceCertManager`, `fetchRegDeviceCert`,
`refreshRegDeviceCert`, `O_MSDEVICECERT_URL`, `getDeviceAuthToken` / `refreshDeviceOAuthAccessToken` /
« Refresh OAuth access token », `mbedtls_ssl_conf_authmode`, et le parseur du XML (`sonos-key-and-cert`,
`certificate`, `encrypted-private-key`, `expiration`, `encryption-key-type`). Le cert appareil sert donc
à l'**authentification cloud (OAuth)** de l'appareil — `anacapad` ne contient en revanche aucune chaîne
« enveloped » ni « upgrade key ». Nuance : `bin/upgrade` lie `libsonosutils.so.1`, qui référence les
chemins `regdevicecert`/`msdevicecert` — probablement pour l'identification appareil (serial dans l'URL
de update), pas forcément pour une clé.

**[HYPOTHÈSES]** sur la chaîne de déchiffrement d'un .upd chiffré (points 1-2 non vérifiés ; point 3
désormais confirmé par Ghidra) :

1. Le serveur (connaissant le certificat public de l'appareil, cf. le serial dans l'URL de mise à jour)
   chiffre la **clé de contenu** (CEK) avec la clé publique RSA de l'appareil (« enveloped data » =
   structure de type CMS), puis chiffre les sections avec cette CEK (AES-CBC/PKCS#7 ou AEAD, IV en tête
   de section).
2. Pour déchiffrer, l'appareil doit d'abord déchiffrer sa `<encrypted-private-key>` via une clé dérivée
   de quelque chose de unique à l'appareil (serial/MAC « MDP », secret d'usine en flash hors du dump MTD0,
   ou clé fournie par le cloud lors de l'appairage) — `encryption-key-type` indique que ce wrap a évolué.
3. **[PREUVE Ghidra]** Sur ce produit PPC legacy, la clé n'est jamais provisionnée : le champ du contexte
   où le dispatcher va la chercher (`ctx+0xb4`) n'est écrit nulle part dans `bin/upgrade`, et la clé est
   donc toujours NULL → « No decryption key » / erreur 48 « no encrypted upgrade key available » pour tout
   .upd chiffré. Le provisionnement de clé (s'il existe) se fait donc soit dans un build produit différent
   (produits ARM/S2 ?), soit via une bibliothèque/mécanisme absent de ce firmware — pas dans `cert.xml`,
   ni `anacapad`, ni `libsonoscrypto` (vérifié par chaînes).

`hal_flash_get_mdp/_mdp2/_mdp_wrapper` (importés par `upgrade`) concernent le nommage MDP
(serial = MAC + lettre de contrôle, format `%02X%02X%02X%02X%02X%02X%c` vu dans `libsonos-mdp.so.1`)
plutôt que des clés **[HYPOTHÈSE : le « wrapper » MDP pourrait pourtant être la clé de wrap des secrets —
à vérifier]**.

## 6. Question ouverte du projet : `content_encryption_key`

`sonosvm/docs/PROTOCOL.md:321` documente une clé `content_encryption_key` qui transite via le bus hwptp
(`%s/content_encryption_key/%s`) — c'est la clé de **contenu audio** (DRM streaming), sujet distinct du
chiffrement de firmware. Pour le .upd, les preuves ci-dessus esquissent le schéma classique
*envelope encryption* : CEK symétrique (AES) par .upd ou par section, wrapée RSA vers la clé appareil ;
la CEK elle-même ne vit jamais en clair sur l'appareil legacy (pas de clé du tout). **Schéma complet
non bouclé** : (b) est tranché par Ghidra — il n'existe **aucune fonction de lookup de clé** dans
`bin/upgrade` fw 86 (le champ `ctx+0xb4` n'est jamais écrit, §3) ; sur ce produit la CEK n'a simplement
pas de voie d'approvisionnement. Restent (a) un échantillon de .upd chiffré réel pour parser l'« enveloped
data header » (layout exact, algo), et (c) la source de la clé de wrap de `<encrypted-private-key>`
(côté anacapad/cloud).

## 7. Emplacements des secrets (chemins uniquement — aucune valeur recopiée)

| Chemin (donneur) | Rôle |
|---|---|
| `/jffs/regdevicecert/prod/cert.xml` | cert identité appareil + **clé privée RSA wrapée** (`encryption-key-type:0`) |
| `/jffs/regdevicecert/prod/metadata.txt` | métadonnées (version, etag) du cert |
| `/jffs/settings/accounts.xml` | comptes services musique (`<Token>`, `<Key>`, `<Hash>`, `<UN>`) |
| `/jffs/settings/musicservices.xml` | credentials services de streaming (mode 600) |
| `/jffs/settings/securesettings.xml` | SecureSettings (quasi vide ici, mode 600) |
| `/jffs/netsettings.txt` | config réseau : WEPKey, HouseholdID, mots de passe AirPlay/NFW |
| `/jffs/sys/run/rcb/*.rcb` | racines de confiance (publiques — pas des secrets) |
| `/jffs/debug/devmode.bin` | référencé par `upgrade` ; lié au mécanisme device-unlock/devmode d'anacapad (cf. §8.3), absent du dump |

## 8. Inconnues restantes

1. Format exact de l'« enveloped data header » (champs, offset de la CEK wrapée, algorithme choisi :
   CBC vs AEAD, taille de clé).
2. Source de la clé de déchiffrement sur un produit qui la supporte (S2 ARM ?) et signification de
   `encryption-key-type`. Ghidra a établi que ce build fw 86 connectx ne provisionne aucune clé
   (`ctx+0xb4` jamais écrit) ; il reste à identifier le mécanisme des produits qui le supportent.
   NB : le code d'erreur 47 (« encrypted upgrades currently unsupported on this product ») n'est levé
   par **aucune** fonction de `bin/upgrade` — chaîne probablement héritée/partagée entre builds produits.
3. Rôle du `/jffs/debug/devmode.bin` : partiellement élucidé — `anacapad` contient un mécanisme
   **device unlock / devmode** (HTML verrouillé dans `/opt/htdocs_locked`, formulaire POST `/unlock`
   avec « Challenge: »/« Code: », « Fuse Value: », « Too Many Unlocks », `/tmp/device_unlocked_flag`,
   `mdp_write failed`, `RDevMode`, `RdeviceUnlockInit`) : déverrouillage par challenge/réponse,
   probablement lié au provisionnement de secrets ; à creuser.
4. Sections type 5, 9, 10 du .upd ancient ; `champA` de la table RCB ; blob 32 o de `rcbundle` ;
   wrapper externe des bundles 92.0 (magic `621DA74D`) ; rôle du `1` dans `<version>-1-<model>.upd`.
5. Le canal `.upm` (`update.upm?...`) : jamais observé dans les logs du donneur.
6. Quelle génération de produits reçoit des .upd chiffrés (le serveur en a envoyé un à la cible
   `connectx.upd` en déc 2024 alors que ce produit le refuse — peut-être un routage par erreur
   (ciblage swgen), ou un .upd universel chiffré).

## Outils produits (dans `/tmp/decrypt_work/`, jetables)

`parse_upd.py` (conteneur .upd), `parse_rcb.py` + `rcb_table.py` (bundle RCB), `xref_scan.py`
(recherche addis/addi PPC — abandonnée, trop de bruit), `decomp_all.java` (postScript **Java** Ghidra
headless — Jython est retiré de Ghidra 12 ; décompilation complète des 334 fonctions de `bin/upgrade`
vers `ghidra_decomp.txt`, résultats intégrés aux §3/§5/§6/§8).

## 9. Statut 23/12 08:10 — outils persistés + preuves de déchiffrement

La section « Outils produits » ci-dessus (chemins /tmp) est obsolète : les outils sont
persistés dans **`upd_re/`** à la racine du workspace — `parse_upd.py` (conteneur + drapeaux
de section), `recover_model17_key.py` (récupération déterministe de la clé RSA-2048
modèle-17 depuis `/bin/upgrade` 34.16-37101 — la clé n'est jamais imprimée ni persistée,
seul le fingerprint SHA-1 public du SubjectPublicKeyInfo est comparé au recipient attendu),
`decrypt_upd.py` (enveloppe Sonos par section : magic `886499ca` | recipient SHA-1 |
rsa_len | ciphertext 256 o = **clé AES wrapée RSA-OAEP-SHA1** | cipher_id=1 | data_len |
AES-128-CBC IV en tête + PKCS#7).

**Preuve 1 — 55.1** : `upd_re/downloaded/55.1-74250-1-17.enc.upd` (5,7 Mo) →
`downloaded/decrypted/{kernel.uImage 708 Ko, rootfs.squashfs 4,8 Mo, preinstall.sh 175 Ko}`
(22/12 15:02).

**Preuve 2 — fw donneur 86.10** : `upd_re/work_8610_m17/86.10-80260-1-17.upd` (20 705 129 o)
→ parse complet **11 sections, 0 résiduel** : type 1 version (clair), 21 capabilities (clair,
liste de patches « 2021_11_PATCHES… »), 2 compat ×3 (clair), 22 signature (149 527 o clair),
23 (13 987 856 o clair, entropie 5,25 — rôle inconnu, le plus gros blob), 3 preinstall +
6 kernel + 4 rootfs = **chiffrées (flags 0x4, enveloppe Sonos)**, 10 application (clair).
Déchiffrement abouti 22/12 21:55 → `work_8610_m17/decrypted/{kernel.uImage 1 493 442 o,
rootfs.squashfs 5 070 848 o, preinstall.sh 1 599 o}` (tailles = sections chiffrées − overhead
d'enveloppe, cohérent) + `extracted/bin/`.

**Rappel Ghidra (§3)** : le `bin/upgrade` fw 86 connectx ne provisionne AUCUNE clé de
déchiffrement (`ctx+0xb4` jamais écrit) → le vrai ampli refuse tout .upd chiffré (erreur 48) ;
le gating est probablement côté serveur. Pour nous le déchiffrement modèle-17 est acquis
de bout en bout ; les inconnues §8 restent ouvertes (layout enveloppe d'autres variantes,
source de clé des produits qui la supportent, `.upm`, `devmode.bin`) — **sauf le type 23,
résolu le 23/12 : voir §10**.

## 10. Statut 23/12 08:20 — type 23 résolu + firmware Sub (renvoi)

**Type 23 = bundle applicatif /jffs (tar clair)** : prouvé sur la famille modèle 8
(Sub gen 1, `86.12-83150-1-8.upd`) — la section type 23 est un tar contenant
`bin/anacapad` (14 310 468 o, SHA-256 `f3f91171…fa36`) qui correspond exactement à la
référence de `opt/bin/anacapad.sha256` du rootfs (`f3f91171… /jffs/app/install/bin/anacapad`).
Le « rôle inconnu » du type 23 du donateur fw 86 modèle-17 (13 987 856 o, entropie 5,25)
est très probablement le même mécanisme (même type, même Clair, même entropie).

Ensemble complet Sub (Gen 3 modèle 32 VERTIGO analysé/déchiffrement bloqué ; Gen 1
modèle 8 FENWAY décodé de bout en bout avec hashes publiés vérifiés ; anacapad Sub-era
= PowerPC ; verdict d'émulation) : **`SUB_FIRMWARE.md`**.
