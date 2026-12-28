# Format des conteneurs firmware Sonos `.upd` et méthode de déchiffrement

Date : 2026-12-22. Cible : `Sonos/34.16-37101-1-17.upd` (model 17 = Sonos Connect:Amp,
famille « connectx », PPC MPC8272). Objectif : comprendre le conteneur `.upd`, la méthode
de chiffrement des versions récentes, et extraire le rootfs.

Convention de labels : **[CONFIRMÉ]** = observé/reproduit directement ; **[DÉDUIT]** = inférence
étayée mais non vérifiée de bout en bout ; **[HYPOTHÈSE]** = piste non vérifiée.

**Verdict en une phrase : pour le model 17 (Connect:Amp), on est CAPABLE de déchiffrer
complètement un `.upd` récent chiffré.** La clé RSA-2048 par modèle est récupérable hors ligne
depuis n'importe quel updater `34.16-37101-1-17` en clair ; le déchiffrement de bout en bout a
été reproduit et validé par hash sur un paquet chiffré réel (`55.1-74250-1-17`). Ce doc ne
contient aucune valeur secrète (clé privée, clé AES, mot de passe dérivé) — uniquement le
format, la méthode et des fingerprint publics.

---

## 1. Nature du fichier : conteneur à sections, PAS un flux chiffré unique

**[CONFIRMÉ]** Un `.upd` Sonos est un **conteneur** : une suite de sections consécutives, chacune
précédée d'un en-tête. Il se parse intégralement jusqu'au dernier octet (résiduel = 0) sur les
deux échantillons testés. La « forte entropie (~7.9) » observée dès ~0x6000 dans la recon initiale
n'était **pas** du chiffrement : c'était du code machine PPC (kernel) + un SquashFS contenant des
binaires. Un `.upd` peut être **entièrement en clair** (ancien, ex. 34.16-37101) ou **partiellement
chiffré** (récent : seules les sections preinstall/kernel/rootfs portent le drapeau « chiffré »).

### 1.1 En-tête de section (16 octets) — [CONFIRMÉ]

```
offset +0  : magic (4 o)  = octets 49 7F 16 35   (= 0x35167F49 lu en u32 little-endian)
offset +4  : type         (u32 LE)   voir §1.2
offset +8  : taille       (u32 LE)   taille TOTALE de la section, en-tête inclus
offset +12 : flags        (u32 LE)   bit 0x4 => section CHIFFRÉE (enveloppe Sonos)
payload    : octets [16 : taille]
```

Tous les entiers sont en **little-endian**. Le champ « flags » (offset +12) était interprété à
tort comme un « préfixe » de payload dans la recon initiale ; c'est bien un drapeau de section
(`0` = clair, `1` = section signature de l'ancien format, `4` = chiffré). **[CONFIRMÉ]** par
correspondance avec le parseur de référence et l'observation directe.

### 1.2 Types de section — [CONFIRMÉ] (noms) / [DÉDUIT] (sémantique complète)

| type | nom | rôle |
|---|---|---|
| 1 | version | mots `majeur, mineure, build` (ex. `34,16,37101` ; `55,1,74250`) |
| 2 | compatibilité | vendor/model/submodels/révisions/région + masque de features hw |
| 3 | preinstall | script shell (`#!/bin/sh`) exécuté avant flash |
| 4 | rootfs | système de fichiers racine (SquashFS) |
| 6 | kernel | noyau Linux (uImage PPC pour connectx) |
| 9/10 | partition-table | tables de partitions (blob structuré, quasi nul) |
| 13 | device-payload | payload appareil |
| 15 | encrypted-payload | payload chiffré (produits récents) |
| 16 | metadata | métadonnées |
| 17 | application | descripteur application (petit, en clair même dans les paquets chiffrés) |
| 21 | capabilities | drapeaux de capacités (noms de modèles) |
| 22 | signature | signature (format récent) |
| 0xFFFFFFFF | signature (ancien) | `01 00 00 00` (index de clé de signature) + signature RSA |

### 1.3 Carte des records — échantillon clair `34.16-37101-1-17.upd` (5 014 032 o) — [CONFIRMÉ]

Parse intégral, 10 sections, résiduel 0. SHA-256 du fichier : `ccbb884d22a6dccae2c7dcdf9ecacb6a9217a5439a5f9b74a10e2598eb719e42`.

| # | offset | type | taille | flags | contenu |
|---|--------|------|--------|-------|---------|
| 0 | 0x000000 | 1 version | 28 | 0 | mots `0, 0x22(34), 0x10(16), 0x90ED(37101)` = fw 34.16 build 37101 |
| 1 | 0x00001C | 2 compat | 44 | 0 | `vendor=1, model=0x11(17), submodels 2-5, révisions 0..0xFFFFFFFE, région=-1` |
| 2 | 0x000048 | 2 compat | 44 | 0 | masque de features hw `0x30` + jokers `-2` |
| 3 | 0x000074 | 3 preinstall | 3259 | 0 | script shell en clair (`#!/bin/sh`, `kill_attempt`, remount jffs2/ubifs) |
| 4 | 0x000D2F | 6 kernel | 704528 | 0 | code machine PPC en clair (= `34.16-37101-1-17-kernel.uImage`) |
| 5 | 0x0ACD3F | 4 rootfs | 4304912 | 0 | **SquashFS big-endian** v3.0 non compressé (magic `sqsh`) |
| 6 | 0x4C7D4F | 5 (inconnu) | 17 | 0 | payload = 1 octet nul |
| 7 | 0x4C7D60 | 9 part-table | 528 | 0 | blob config structuré (entropie 0.50) |
| 8 | 0x4C7F70 | 10 part-table | 528 | 0 | identique octet pour octet à la section 7 |
| 9 | 0x4C8180 | 0xFFFFFFFF signature | 144 | 1 | `01 00 00 00` (index clé de signature) + 128 o à forte entropie = signature RSA-1024 |

Le nom de fichier encode `<version>-<build>-<X>-<model>.upd` : ici `34.16-37101` + `-1-17`
(model 17). Rôle du `1` : **[HYPOTHÈSE]** probablement un identifiant de canal/branche ; non résolu.

**Extraction du rootfs de cet échantillon (déjà en clair)** — [CONFIRMÉ, reproduit] :
```
python3 -I parse_upd.py 34.16-37101-1-17.upd --extract sections/   # -> section05_..._off00ACD3F.bin
unsquashfs -f -d rootfs_34.16 sections/section05_type4_off00ACD3F.bin
# => 128 fichiers, 38 dossiers, 130 symlinks ; VERSION = "34.16-37101"
```
Le payload de la section rootfs (après l'en-tête 16 o) **est** le SquashFS brut (pas de préfixe
supplémentaire une fois le champ flags retiré). Octet pour octet identique à
`extract/34.16-37101-1-17-rootfs.bin`.

---

## 2. Les versions récentes sont chiffrées (sections `flags=4`)

**[CONFIRMÉ]** Dans un `.upd` récent (ex. `55.1-74250-1-17`, 5 682 418 o, SHA-256
`d9e593b1535dcf12e63bf816c78a476953a1c24004c0f9076dd0f7ec4b1c0975`), les sections
**preinstall (type 3), kernel (type 6), rootfs (type 4)** portent `flags=4` et leur payload est
une **enveloppe Sonos** (magic `88 64 99 ca`). Les sections version/compatibilité/application
restent en clair. Le conteneur se parse toujours intégralement (résiduel 0).

Carte (extrait, 8 sections) :

| # | offset | type | taille | flags | contenu |
|---|--------|------|--------|-------|---------|
| 0 | 0x000000 | 1 version | 28 | 0 | `55, 1, 74250` |
| 1 | 0x00001C | 2 compat | 44 | 0 | idem format que §1.3 |
| 2 | 0x000048 | 2 compat | 148 | 0 | compat étendue |
| 3 | 0x00000DC | 2 compat | 44 | 0 | features hw |
| 4 | 0x0000108 | 3 preinstall | 176026 | **4** | **ENVELOPE** (recipient `f2acc70d…`) |
| 5 | 0x002B0A2 | 6 kernel | 708970 | **4** | **ENVELOPE** |
| 6 | 0x00D820C | 4 rootfs | 4796778 | **4** | **ENVELOPE** |
| 7 | 0x056B376 | 17 application | 380 | 1 | descripteur application (clair) |

---

## 3. Format de l'enveloppe Sonos (chiffrement d'une section)

**[CONFIRMÉ]** (structure lue dans le code de référence + reproduite + validée par hash). Ce
n'est **PAS** du CMS/PKCS#7 standard : c'est une enveloppe **spécifique Sonos**. (Cela affine la
`[HYPOTHÈSE forte]` « CMS envelopedData » du doc précédent `FIRMWARE_ENCRYPTION.md`.)

Layout de l'enveloppe (payload d'une section `flags=4`) :

```
[0x00]  magic (4 o)            = 88 64 99 ca
[0x04]  header_len (u32 BE)    = longueur de l'en-tête d'enveloppe (ex. 0x13a = 314)
[0x08]  … champs réservés …    (12 o, non parsés : ex. version/drapeaux — [HYPOTHÈSE])
[0x14]  recipient_len (u8)     = 20 (0x14)
[0x15]  … octet réservé …      ([HYPOTHÈSE] : id d'algo/version de clé)
[0x16]  recipient (20 o)       = SHA-1 du SubjectPublicKeyInfo DER de la clé publique RSA du
                                 destinataire  -> identifiant du « recipient » (fingerprint modèle)
[0x2A]  … 4 o réservés …       (avant rsa_len ; [HYPOTHÈSE] : tag d'algorithme de clé)
[...]   rsa_len (u32 BE)       = 256 pour RSA-2048
[...]   rsa_ciphertext (256 o) = clé de contenu AES (CEK) wrappée avec la clé PUBLIQUE RSA du
                                 destinataire, chiffrement RSA-OAEP (MGF1-SHA1, SHA-1)
[...]   cipher_id (u32 BE)     = 1 (doit valoir 1)
[...]   data_len (u32 BE)      = longueur des données chiffrées
[header_len]  donnees          = AES-128-CBC + padding PKCS#7 ; les 16 premiers octets = IV CBC
```

Paramètres de chiffrement de section — **[CONFIRMÉ]** :
- **Clé de contenu (CEK)** : **AES-128** (16 octets), wrappée par **RSA-2048 OAEP(SHA-1)**.
- **Données de section** : **AES-128-CBC**, **padding PKCS#7**, **IV = 16 premiers octets** du
  bloc chiffré (pour le model 17 ; le model 8 utilise un IV tout-zéro + un préfixe aléatoire de
  16 o à retirer — cas particulier documenté par l'archive).
- Le `recipient` de l'enveloppe doit correspondre au fingerprint de la clé privée utilisée
  (SHA-1 du DER de la clé publique) — sinon rejet.

---

## 4. Source de la clé de déchiffrement : clé RSA-2048 PAR MODÈLE, dans l'updater

**[CONFIRMÉ par reproduction]** Point central : pour les modèles « legacy » (1, 8, 9, 12, 16, 17),
la clé de déchiffrement OTA n'est **pas** un secret par appareil — c'est une **clé RSA-2048 par
modèle**, stockée **chiffrée** dans le binaire `/bin/upgrade` des paquets `34.16-37101` **en
clair**, et récupérable **hors ligne** par une dérivation déterministe (aucune donnée appareil
requise). C'est pour cela que la même clé déchiffre **tous** les paquets chiffrés d'un modèle.

### 4.1 Récupération de la clé modèle 17 (Connect:Amp) — [CONFIRMÉ, reproduit]

Le binaire `/bin/upgrade` (ELF 32 bits MSB PowerPC, 123 792 o) du rootfs `34.16-37101-1-17`
contient, juste après la chaîne `Detected /jffs/VERSION, perfoming no-op update\n\0`
(faute d'ortho « perfoming » = marqueur), un **wrapper de 1264 octets (0x4F0)** à l'offset
**`0x18F98`** (modèle 17 ; `0x19118` pour le modèle 16). Dérivation :

1. **Graine 32 octets** construite à partir de constantes **fixes** + le numéro de modèle + un
   « system word » (pas de secret appareil) :
   ```
   seed  = "20"                      (octets [0:2], extrait de la chaîne "Copyright 2016 Sonos, Inc.")
         + MDP2_MAGIC BE (ca989b4a)  ([2:6])
         + 00 00                     ([6:8])
         + MDP1_MAGIC BE (ce10e47d)  ([8:12])
         + model LE/BE (17 = 00000011) ([12:16])
         + "Copyright "              ([16:26])
         + 00 00                     ([26:28])
         + XOR system_word 0x1996    ([26:30], octet par octet)
         + 01 00 01                  ([29:32], exponent publique RSA 65537)
   ```
   Le **system word** vaut `0x1996` pour les modèles 16/17 (et `0x0000` pour les modèles 1/12).
2. La graine alimente un **CTR-DRBG AES-256** (construction `block_cipher_df` + CBC-MAC,
   reproduite) dont on tire : **IV (16 o)**, **clé AES (16 o)**, et un **mot de passe de 31 octets**
   (octets 0 et 10 exclus).
3. **AES-128-CBC** de cette (clé, IV) déchiffre le wrapper de 1264 o + dépadding PKCS#7 →
   un `EncryptedPrivateKeyInfo` DER (**PKCS#12 `pbeWithSHA1And128BitRC4`**, OID
   `2a864886f70d010c0101`, salt + itérations=2048).
4. KDF **PKCS#12** (mot de passe, salt, itérations) → clé RC4 → **RC4** déchiffre → **DER d'une
   clé privée RSA-2048**.
5. Le **fingerprint** (SHA-1 du `SubjectPublicKeyInfo` DER) de cette clé privée vaut
   **`f2acc70d8db3ee388c534d99d4bff64d9dab8154`** = exactement le `recipient` des enveloppes
   modèle 17. **[CONFIRMÉ]** (reproduction indépendante, cf. §6).

**[DÉDUIT]** La graine n'emprunte aucune valeur à l'appareil (que des constantes + le modèle) →
la clé est **par modèle**, identique pour tous les Connect:Amp. (À l'inverse, le modèle 26/Tupelo
utilise un MDP3/OTP **par appareil** — voie distincte, cf. §8.)

### 4.2 Ce que ça change vs. `FIRMWARE_ENCRYPTION.md`

Le doc précédent établissait (juste) que l'appareil fw 86 connectx ne **provisionne jamais** de
clé au runtime (`ctx+0xb4` jamais écrit → erreur 48 « no encrypted upgrade key available » pour
tout `.upd` chiffré). Les deux conclusions coexistent :
- **Au runtime**, l'appareil legacy ne sait pas déchiffrer un `.upd` chiffré (pas de clé).
- **Hors ligne (RE)**, on peut récupérer la clé modèle depuis l'updater `34.16-37101` en clair et
  déchiffrer les `.upd` chiffrés — c'est la voie utilisée ici et par l'archive de référence.

---

## 5. Procédure de déchiffrement pas à pas (model 17)

Prérequis : un `.upd` chiffré modèle 17 + un updater `34.16-37101-1-17` en clair (dont on extrait
`bin/upgrade`). Outils : `python3` (lib `cryptography`), `unsquashfs`.

```
1. Récupérer la clé (mémoire, ne pas persister) :
     python3 -I recover_model17_key.py <rootfs_34.16>/bin/upgrade 17 0x1996
     -> fingerprint doit valoir f2acc70d8db3ee388c534d99d4bff64d9dab8154

2. Déchiffrer + extraire les composants :
     python3 -I decrypt_upd.py <enc.upd> <rootfs_34.16>/bin/upgrade [receipt.json]
     -> parse le conteneur, déchiffre les sections flags=4 (enveloppe Sonos),
        écrit preinstall.sh / kernel.uImage / rootfs.squashfs dans decrypted/

3. Extraire le rootfs :
     unsquashfs -f -d rootfs_55.1 decrypted/rootfs.squashfs
     -> arborescence Sonos ; VERSION / build.properties donnent version + arch
```

Détail de l'étape 2 (cœur du déchiffrement d'une section) :
```
payload = section[16:]                       # après l'en-tête 16 o
assert payload[:4] == 88 64 99 ca
header_len   = BE32(payload[4:8])
recipient    = payload[0x16 : 0x16+payload[0x14]]          # SHA-1 20 o ; == fingerprint clé
rsa_len      = BE32(payload[0x16+rec_len+4 : +4])          # = 256
rsa_ct       = payload[rsa_off : rsa_off+rsa_len]
cipher_id    = BE32(...)  == 1
data_len     = BE32(...)
aes_key      = RSA-OAEP(SHA1).decrypt(rsa_ct, cle_privee)  # 16 o  (CEK)
iv, ct       = data[:16], data[16:]
plaintext    = AES-128-CBC.decrypt(aes_key, iv, ct)  puis dépadding PKCS#7
```

---

## 6. Preuve de bout en bout (validation par hash) — [CONFIRMÉ]

Paquet chiffré réel téléchargé depuis l'archive de référence : `55.1-74250-1-17` (5 682 418 o,
SHA-256 `d9e593b1…` vérifié). Déchiffré avec la clé modèle 17 récupérée à l'étape 1 ; les trois
composants correspondent **octet pour octet** aux hachages attendus (receipt de l'archive) :

| composant | taille | SHA-256 déchiffré | attendu |
|---|---|---|---|
| preinstall | 175 675 | `a217dd41d5870140a8aeee8bc24b41478d05edf9cc2f3c37964a9ca18c615b1d` | identique |
| kernel | 708 608 | `9d1927a25e26eed7fd93eb55f13fc86e2cba1c17a9b5562a19d036be89afd904` | identique |
| rootfs | 4 796 416 | `96cf55caa6cbfd270b2d235d725038f119e61e2d8e114aeae8fb662ca8aa5994` | identique |

Le rootfs déchiffré est un **SquashFS big-endian v3.0** valide qui s'extrait proprement :
`VERSION = 55.1-74250`, `build.arch.type = connectx`, `build.version = 55.1-74250`, date 2020-02-25.
Le kernel débute par du code machine PPC ; le preinstall est un script shell valide.

**Conclusion : le déchiffrement complet d'un `.upd` modèle 17 chiffré est une capacité prouvée.**

---

## 7. Portée : quels modèles sont déchiffrables

D'après la dérivation (§4) et l'archive de référence (sources citées §9) :

| famille | modèles | voie de clé | état |
|---|---|---|---|
| legacy updater | 1, 8, 9, 12, 16, **17** | wrapper 1264 o dans l'updater `34.16-37101`, system word `0x0000` (1/12) ou `0x1996` (16/17) | **récupérée** (17 reproduit ici ; 1/8/9/12/16 par l'archive) |
| legacy flash | 5 (ZoneBridge) | seed = SHA-256 des 16 premiers Ko de `/dev/mtd/0` | **bloquée** : il faut le préfixe boot exact d'un ZoneBridge autorisé |
| Amlogic MDP3/OTP | 25 (Dhuez), 26 (Tupelo/One) | MDP3 + OTP appareil (`SHA256(OTP[0xD0:0xE0])[:16]`) | 26 récupérée (champ MDP3 + OTP publics) ; 25 candidate non confirmée |
| i.MX6 CAAM | 13 (Encore), 20 (Royale), 22 | unwrap CAAM sur unité autorisée | **bloquée** : nécessite l'appareil |
| pre-envelope | 27 (Apollo) | fichier `upgradekey.priv` appareil | **bloquée** : fingerprint appareil requis |
| haut-parleurs modernes 97.1 | 21, 23-38, 40-52… | 23 recipients distincts, stockage clé non résolu | **bloquée** : matériel appareil spécifique par modèle |

**Pour la cible de la tâche (model 17 / Connect:Amp) : rien ne bloque.** Les blocages concernent
d'autres modèles.

---

## 8. Remarques / nuances

- **Dump donneur** (`Connect_amp/fwdump/donor_mtd0.bin`, 64 Mo) : c'est le flash **déjà déchiffré**
  d'un model 17 (MDP1 model=17, MAC `02:00:00:00:00:01`). Comme la clé de déchiffrement est
  **par modèle** et récupérable de l'updater, ce dump n'était **pas nécessaire** pour la corrélation
  known-plaintext — voie abandonnée au profit de la récupération de clé (plus directe et vérifiable).
- **Signature vs chiffrement** : la section signature (type 0xFFFFFFFF / 22) est distincte du
  chiffrement. Elle porte un index de clé de signature (`01 00 00 00`) + une signature RSA ; la
  vérification de signature (bundle RCB) est un sujet à part (`FIRMWARE_ENCRYPTION.md` §4).
- **`cipher_id` / champs réservés** de l'enveloppe : quelques octets ([0x08:0x14], [0x15],
  [0x2A:0x2E]) ne sont pas parsés par le code de référence — leur sémantique exacte reste
  **[HYPOTHÈSE]** (version/enveloppe, id d'algo). Sans effet sur le déchiffrement.
- **Model 8** : cas particulier (IV nul + préfixe 16 o aléatoire) — le model 17 n'a pas ce
  préfixe (déchiffrement direct §5).

---

## 9. Sources

- **Analyse indépendante** (ce travail) : parseur `parse_upd.py`, récupération de clé `recover_model17_key.py`,
  déchiffrement `decrypt_upd.py` (dans `<repo>/upd_re/`), reproduits sur
  `34.16-37101-1-17.upd` (clair) et `55.1-74250-1-17` (chiffré, téléchargé).
- **Archive de référence** : `Connect_amp/sonos-firmware-archive` (projet public GitHub
  `BookCatKid/sonos-firmware-archive`) — `docs/key-material.md`, `docs/modern-key-feasibility-*.md`,
  `src/sonos_firmware/{upd,extract,legacy,mdp}.py`, `data/decryption-runs/*`, `data/raw/*`.
  Elle a récupéré les clés legacy (1/8/9/12/16/17) et 26, et validé le déchiffrement sur des
  composants réels. Sert de recoupement indépendant + de receipts de hash.
- **Doc projet précédent** : `sonosvm/docs/FIRMWARE_ENCRYPTION.md` (chaîne de mise à jour fw 86,
  primitives mbed TLS, RCB, cert appareil) — repris et affiné ici (enveloppe Sonos ≠ CMS ;
  clé modèle récupérable hors ligne).
- Pistes externes citées par l'archive (non re-testées ici) : `blasty/sonos` (`sonostool`, MDP3/OTP
  Amlogic), NCC Group CVE-2023-50810 (secure-boot Sonos One/Era), source GPL Sonos (`mdp.h`,
  layout MDP3). Recherches web effectuées le 2026-12-22 (queries sur le format `.upd`, le magic
  `886499ca`, l'archive et blasty/sonos) : **aucun résultat public pertinent** — le format et la
  méthode de déchiffrement ne sont pas documentés publiquement en dehors de cette communauté
  (l'archive `BookCatKid/sonos-firmware-archive` et les travaux blasty/sonos constituent l'essentiel
  de la connaissance publique). D'où le recours à l'analyse indépendante + validation par hash.

---

## 10. Artefacts (chemins absolus)

| artefact | chemin |
|---|---|
| Parseur conteneur `.upd` | `<repo>/upd_re/parse_upd.py` |
| Récupération clé modèle 17 | `<repo>/upd_re/recover_model17_key.py` |
| Déchiffrement bout en bout | `<repo>/upd_re/decrypt_upd.py` |
| Rootfs clair extrait (34.16) | `<repo>/upd_re/rootfs_34.16/` |
| `.upd` chiffré téléchargé (55.1) | `<repo>/upd_re/downloaded/55.1-74250-1-17.enc.upd` |
| Composants déchiffrés (55.1) | `<repo>/upd_re/downloaded/decrypted/` |
| Rootfs déchiffré extrait (55.1) | `<repo>/upd_re/rootfs_55.1/` |

**Aucune clé secrète n'est persistée** : la clé privée modèle 17 n'existe qu'en mémoire pendant le
déchiffrement ; seuls des fingerprint publics (SHA-1) et des hachiers de composants sont écrits.
`upd_re/` (outils, rootfs, paquets téléchargés) est un répertoire sibling de `sonosvm/` dans le
dépôt git racine — **non versionné** (artefacts binaires volumineux). Doc commité sur accord
user 2026-12-22 ; il ne contient aucune valeur secrète (uniquement formats + fingerprints publics).