# Firmware Sonos Sub — téléchargement, déchiffrement, faisabilité d'émulation

**Date : 2026-12-23 ~08:20.** Demande user : « essaies de télécharger et déchiffrer
un firmware de Sonos Sub (dernière génération de préférence) et voir si lui aussi
on serait capable de l'émuler ou pas ». Résultat : **Sub Gen 3 (dernière gén.) =
conteneur analysé mais déchiffrement BLOQUÉ (aucune matière clé publique)** ;
**Sub Gen 1 (famille modèle 8 FENWAY) = décodé de bout en bout depuis des matières
100 % publiques, y compris l'anacapad PowerPC de la génération 86.12 (déc. 2026)**.

Tous les fichiers travaillés : `upd_re/sub/` (données non fiables — analyse
statique uniquement, jamais exécuté hors oracle QEMU). Outils : `upd_re/`
(`parse_upd.py`, `decrypt_upd.py` étendu, `extract_cramfs.py` nouveau).

---

## 1. Source publique : sonos-firmware-archive

Dépôt GitHub **`BookCatKid/sonos-firmware-archive`** (« reproducible catalog,
preservation metadata, and analysis tooling for Sonos firmware ») — déjà cité
dans la docstring de `recover_model17_key.py`. Contenu utile (public) :

- `data/catalog.json` (13,9 Mo) : 2 024 paquets, URLs CDN d'origine + SHA-256 +
  statut de préservation ;
- `docs/model-map.md` : modèle → codename → produit (MDP h GPL + artefacts) ;
- `docs/key-material.md` : empreintes SHA-1 des destinataires + méthode de
  récupération des clés legacies (modèles 1, 8, 9, 12, 16, 17) ;
- `docs/model26-recovery.md` + `docs/modern-key-feasibility-2026-09-15.md` :
  voie Amlogic MDP3+OTP (modèle 26) et analyse de faisabilité des modèles modernes ;
- `data/upd/*.json` : manifests section par section (récipient, magic, tailles) ;
- miroirs GitHub Releases des paquets préservés.

Le dépôt ne contient PAS les clés privées (coffre `recovery-work/` privé, git-ignoré)
mais publie les **empreintes** (fingerprint SHA-1 du SubjectPublicKeyInfo) et les
**recettes** de récupération depuis des updaters 34.16-37101 en clair.

Carte des Sub (d'après `model-map.md`) :

| Produit | Modèle .upd | Codename | Clé |
|---|---:|---|---|
| Sub Gen 1 (2017) | **8** | FENWAY (famille Play:5 G1/Play:1/Sub) | **récupérée** (recette publique) |
| Sub Gen 3 (dernière gén.) | **32** | VERTIGO (`VERTIGO_Skyhigh_Flash`) | **manquante** |

Pas de « Sub Gen 2 » ni « Sub mini » nommés dans l'archive.

## 2. Sub Gen 3 — modèle 32 VERTIGO : analysé, déchiffrement bloqué

Téléchargé (autorisé : « tu es autorisé à télécharger/émuler tout ce dont tu as
besoin ») : **`98.1-83231-1-32.upd`** (dernière version au 23/12), URL famille
« player » cep25 :
`https://update-firmware.sonos.com/firmware/products/players/cep25/prod/98.1-83231-5436DF1B5D79FDCA-RC-2/98.1-83231-1-32.upd`
— 30 344 019 o, **SHA-256 `c1157b0a…8c45a` = catalogue ✓**. Règle du token cep25
confirmée localement : `SHA256("98.1-83231-RC-2")[:16].upper() == 5436DF1B5D79FDCA`.

Parse (`parse_upd.py`) : 11 sections, résidu 0 — corroboré section par section
par le manifest publique du dépôt (`data/upd/98.1-83231-1-32.json`) :

| # | type | taille | chiff. | notes |
|--:|---|---:|---|---|
| 0 | 1 version | 28 | non | `62 00 00 00 | 01 00 00 00 | 1f 45 01 00` = 98.1-83231 |
| 1 | 21 capabilities | 184 | non | voir ci-dessous |
| 2-4 | 2 compat ×3 | 44/148/44 | non | |
| 5 | 22 signature | 172 303 | non | SS_MAGIC `621da74d` (bundle racines X.509) |
| 6 | 3 preinstall | 3 114 | **OUI** | enveloppe |
| 7 | 6 kernel | 5 676 890 | **OUI** | flags 0x20 |
| 8 | 4 rootfs | 23 839 082 | **OUI** | |
| 9 | 15 enc-payload | 651 802 | **OUI** | flags 0x20 |
| 10 | 17 application | 380 | non | descripteur signé SS_MAGIC, PAS un exécutable |

Capabilities (clair) : `2021_11_PATCHES, 2022_02_PATCHES, UBI_RED_KEY_WITH_NONCE,
2023_01_PATCHES, MAX_MDP_VERSION_6, 2023_12_PATCHES, 2024_12_PATCHES,
VERTIGO_Skyhigh_Flash`.

**Les 4 sections chiffrées partagent le même destinataire
`8e78af6201f25586cb8b605e677f44080a835d6b`** (enveloppe Sonos identique :
magic `886499ca`, header_len 314, cipher_id 1).

Pourquoi le déchiffrement est bloqué :

- cette empreinte ∉ les 7 clés récupérées publiquement :
  m1 `21e7b8c8…`, m8 `346ce6e3…`, m9 `12e82a18…`, m12 `e35f7c21…`,
  m16 `fd88f264…`, m17 `f2acc70d…`, m26 `b271039f…` ;
- VERTIGO (32) n'a aucune recette publiée : ni voie legacy (pas d'updater
  34.16 — génération S2), ni voie Amlogic MDP3+OTP confirmée (Amlogic = DHUEZ 25/
  TUPELO 26/MOJAVE 51 ; « Skyhigh » non identifié), ni CAAM i.MX6 (modèles 13/20) ;
- `modern-key-feasibility-2026-09-15.md` (dépôt) : les modèles modernes exigent
  une analyse architecture + stockage de clé spécifique, et la matière clé est
  **liée à l'appareil** (capture MDP3/OTP d'une unité possédée) ; le dépôt lui-même
  n'a pas réussi à déchiffrer le 97.1 (23 modèles, 23 destinataires distincts) ;
- fait stable utile : le destinataire d'un modèle est identique entre 96.1 et 97.1
  pour 22 modèles (32 inclus) → par modèle, pas par version.

## 3. Sub Gen 1 — famille modèle 8 FENWAY : décodé de bout en bout ✓

### 3.1 Preuve que la famille 8 couvre bien le Sub

- `model-map.md` : modèle 8 = « Hardware family spanning Play:5 Gen 1, **Sub Gen 1**,
  Play:1 (submodels FENWAY/ANVIL/AMOEBA/LP) » ;
- rootfs 34.16-37101-1-8 : **`opt/htdocs/img/icon-Sub.png`** (avec icon-S1/icon-S3) ;
- `build.properties` (86.12) : **`build.arch.type = fenway`** ;
- anacapad 86.12 : 81 strings « Sub » (icônes/références produit).

### 3.2 Récupération de la clé modèle 8 (recette publique reproduite)

Input : **`34.16-37101-1-8.upd`** (clair, `Prod/34.16-37101-v7.1-nzhemz-MS-1/`,
8 306 684 o, SHA-256 `3e1c8270…8482a` ✓). Rootfs = **CramFS big-endian**
(magic `28cd3d45`, « Compressed ROMFS », 6 852 608 o) — extrait par
`extract_cramfs.py` (nouveau, BE/LE, superblock @0/0x200, inode racine @0x40,
blocs zlib à table de fins absolues). Kernel = uImage PPC Linux 2.6.35.

`/bin/upgrade` = **ELF 32-bit MSB PowerPC**, 146 376 o, stripped :

- marqueur `Detected /jffs/VERSION, perfoming no-op update\n\0` **présent @ 0x1CBC4**
  (même adjacence que modèle 17) ;
- wrapper 1 264 o (0x4F0) @ **0x1CBF4** ;
- seed `legacy_seed(model=8, system_word=0x1996)` — **même mot système que le
  modèle 17**, aucune recherche nécessaire (premier essai) ;
- AES-256 CTR-DRBG → IV(16)+clé(16)+password(31) → AES-128-CBC → PKCS#7 (pad 8)
  → EncryptedPrivateKeyInfo `pbeWithSHA1And128BitRC4` (salt `bb842703945a3dde`,
  2 048 itérations) → KDF PKCS#12 → RC4 → **RSA-2048 DER** ;
- **fingerprint `346ce6e38225ca8177024fbebfaad7043344b3bd` = destinataire public
  modèle 8** ✓ (clé jamais imprimée ni persistée — fingerprint uniquement).

### 3.3 Validation sur hashes publiés : 86.8-78270-1-8

`Prod/86.8-78270-v17.2.6-HlGdHczqmy-RC-1/`, 21 290 793 o, SHA-256 `1cb3e84b…932c` ✓.
Décryptage (`decrypt_upd.py … 8 0x1996`) — **les 3 composites == hashes publiés**
(`key-material.md`) :

| composant | taille | SHA-256 | receipt |
|---|---:|---|---|
| preinstall.sh | 1 599 | `feddb7ad…cbe70` | ✓ |
| kernel.uImage | 1 495 436 | `e7e92b4d…9254` | ✓ |
| rootfs.squashfs | 5 459 968 | `f6fdba22…0b54` | ✓ |

### 3.4 Dernière version legacy : 86.12-83150-1-8 (déc. 2026)

`products/players/cep20/prod/86.12-83150-5436158E388189AB-RC-1/`, 21 423 961 o,
SHA-256 `94424cbc…ed28` ✓. Déchiffré : preinstall identique à 86.8
(`feddb7ad…`), kernel `b8b4c527…` (1 495 486 o), rootfs `8a6458a4…` (squashfs
5 459 968 o — même taille que 86.8, contenu différent).

Structure identique au donateur modèle 17 fw86 : 11 sections, type 23 **clair**
(14 315 536 o, entropie 5,26), preinstall/kernel/rootfs chiffrés, application 380 o.

### 3.5 MYSTÈRE TYPE 23 RÉSOLU : bundle applicatif /jffs (tar)

La section type 23 (clair) est une **archive tar** : 2 entrées — `bin/` (dir) et
**`bin/anacapad`** (14 310 468 o). L'anacapad extrait a pour SHA-256
**`f3f91171…fa36` = la valeur référencée par `opt/bin/anacapad.sha256`** du rootfs
86.12 (`f3f91171… /jffs/app/install/bin/anacapad`) ✓ — la section type 23 est le
mécanisme de livraison du binaire anacapad dans l'overlay /jffs au premier boot.
Cela résout aussi le « rôle inconnu » du type 23 noté pour le donateur modèle 17
fw86 (même type, même taille d'entropie 5,25, même clair) : même bundle applicatif.

### 3.6 anacapad Sub-era : PowerPC, libs présentes

- **anacapad 86.12** : `ELF 32-bit MSB executable, PowerPC, version 1 (GNU/Linux),
  dynamically linked, interpreter /lib/ld.so.1, for GNU/Linux 2.6.32,
  BuildID[sha1]=28e2941b…, stripped`, 14,3 Mo (vs 4,5 Mo en 34.16) ;
- libs requises **présentes dans le rootfs** : `lib/libwifi.so.1`,
  `lib/libsonosutils.so.1` ✓ ;
- anacapad 34.16 (époque Sub gen 1, 2017-01-10) : aussi PPC MSB, 4 503 524 o,
  `/opt/bin/anacapad` ;
- rootfs 86.12 : `/opt/bin` = anacapactl, sonosledmgrd, update, anacapad.sha256 ;
  `/jffs` vide (point de montage overlay).

### 3.7 Artefacts protocole réels (86.12, famille Fenway)

- `opt/htdocs/xml/device_description.xml` : **template réel avec placeholders**
  `#HOST# #VENDOR_NAME# #DISPLAY_NAME# #UUID# #MODEL# #SW_VERSION# #SW_GENERATION#
  #HW_VERSION# #SERIAL_NUM# #MAC_ADDRESS# #SW_MINCOMPATVER# #SW_LEGACYCOMPATVER#
  #API_VERSION# #MIN_API_VERSION# #DISPLAY_VERSION# #EXTRA_VERSION# #NS_VERSION#
  #NODE_PROTO_VERSIONS# #HTA_FRAME_VERSIONS# #MUSE_API_VERSIONS# #TRUEPLAY_SDK_VERSIONS#
  #NAME# #ZONETYPE# #FEATURE1-4# #SERIESID# #VARIANT# #INT_SPEAKER_SIZE# #MEMORY#
  #FLASH# #AMP_ONTIME# #RETAIL_MODE# #SSL_PORT# #HHSSL_PORT#` — notre
  `identities/donor.json` est le miroir exact de ces champs (corroboration) ;
  icône = `/img/icon-#MODEL#.png` → pour un Sub : `icon-Sub.png` ;
- `group_description.xml` : deviceType `urn:smartspeaker-audio:device:SpeakerGroup:1`,
  `#GROUP_NAME#`/`#UUID#`/`#API_VERSION#` (cohérent avec GROUPING.md) ;
- suite SCPD complète : ContentDirectory1, AVTransport1, Queue1, MusicServices1,
  DeviceProperties1, GroupRenderingControl1, GroupManagement1, QPlay1, AudioIn1,
  VirtualLineIn1, AlarmClock…

## 4. Verdict émulation (« lui aussi on serait capable ? »)

1. **Niveau binaire (anacapad sous QEMU) : OUI pour le Sub Gen 1.** anacapad
   Fenway 86.12 = ELF PPC 32 bits MSB — **même ISA que le donateur ZP120** dont
   l'anacapad tourne déjà dans l'oracle QEMU ; libs requises fournies par le
   rootfs. Règles inchangées : exécution uniquement dans l'oracle, jamais sur
   l'hôte (binaire non fiable).
2. **Niveau protocole (enceinte virtuelle « Sub » dans sonosvm) : OUI.** La
   famille Fenway est la même génération protocole 86.x que notre VM (UPnP/GENA
   legacy) ; templates device/group réels + icônes + suite SCPD en main. Un « Sub
   virtuel » = identité sœur du donateur (modèle 8, `#MODEL#` Sub, icon-Sub,
   zoneType/bonding Sub = recherche complémentaire).
3. **Sub Gen 3 (dernière génération) : niveau binaire BLOQUÉ** (destinataire
   `8e78af62…` sans clé publique ni recette — matière liée à l'appareil) ;
   niveau protocole reste faisable (protocole Sonos commun) mais sans aucun
   contenu firmware Gen 3 en clair.

## 5. Outils produits/étendus (upd_re/)

- `extract_cramfs.py` (nouveau) : extraction CRAMFS complète BE/LE (spec
  `include/uapi/linux/cramfs_fs.h`, CRAMFS_MAGIC 0x28cd3d45) ;
- `decrypt_upd.py` (étendu) : args `[receipt] [modele=17] [system_word=0x1996]
  [out_dir]`, receipt à `bytes` optionnel — même pipeline enveloppe RSA-OAEP-SHA1
  + AES-128-CBC + PKCS#7 ;
- `recover_model17_key.py` : inchangé (déjà paramétré `[modele] [system_word]`) ;
- données : `upd_re/sub/98.1-83231-1-32.upd` (Gen 3), `upd_re/sub/m8/`
  (34.16/86.8/86.12 .upd + rootfs extraits + `decrypted_868/` + `decrypted_8612/`
  + `section23_8612.bin` + `app_install_8612/bin_anacapad` + `receipt_868.json`).

## 6. Sécurité appliquée

- clés privées : jamais imprimées ni persistées (fingerprint SHA-1 public seul) ;
- firmwares/extraits = **non fiables** : analyse statique (file/strings/grep/parse),
  aucune exécution hors oracle ; python toujours `-I` ;
- aucun secret (HHID/JWT/apikey) dans ce document ni dans `upd_re/sub/` ;
- téléchargements depuis les CDN Sonos publics + catalogue public du dépôt
  (SHA-256 vérifiés sur les 4 paquets) ;
- PUT/POST sur vrais Sonos : non concerné (aucun appareil touché).

## 7. Kit émulation Sub (préparé 23/12 08:20 — non déployé)

Check-list pratique du « mode Sub » par simple JSON d'identité (déployer = restart
serve = perte du groupe ; à ne faire que sur feu vert user) :

- **Leviers JSON** (`identities/`, gitignoré) : `model`→8, `zp_tag`→`"Sub"` —
  `product_model` = `zp_tag` pilote le `modelNumber` SSDP, le `#MODEL#` du
  device_description et `icon_url` = `/img/icon-Sub.png` ; plus `display_name`,
  `features`, versions fenway (86.x). `load()` filtre les clés JSON inconnues →
  une copie de `donor.json` avec overrides suffit.
- **Icône** : le vrai `icon-Sub.png` (2 276 o) du rootfs fenway déchiffré
  (`upd_re/sub/m8/rootfs_8612/opt/htdocs/img/`) est copié dans
  `fixtures/htdocs8611/img/` — servi à chaud vérifié (200 / 2 276 o, htdocs lu
  à la requête, **sans restart**).
- **device.py** : chemins spécifiques Connect:Amp à revoir pour un Sub —
  `audio_input_name/icon` (:136-137), `line_in_level_*` (:138-139), `eq_ext`
  (:74), `GetHeadphoneConnected` (:608-612) : un Sub n'a rien de tout ça.
- **Sémantique bonding Sub = la vraie inconnue** : l'app traite un Sub comme un
  satellite **bonded** à un player (réglages du player), pas comme une pièce
  indépendante (cf. §4). Découverte/description : JSON + icône suffisent ;
  « Sub fonctionnel dans l'app » (flux de bonding) = chantier RE complémentaire.