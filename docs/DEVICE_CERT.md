# Certificat d'appareil & MDP — état (recherche RE du 2026-12-22)

> Répond à « le certificat nécessaire à l'association, retrouvé par RE ? ».
> **Verdict CORRIGÉ 2026-12-22 (contestation user)** : le certificat **courant** du donateur est
> **INTACT et VALIDE dans le dump** (récupéré, §3.2) — le faux verdict « irrécupérable/expiré »
> venait de la confusion avec une **ancienne version périmée et tronquée** (§3.1). Le dump est
> donc **complet**. (Rappel : **MDP1+MDP2 présents**, MDP3 absent — §5 ; grouping local possible
> **sans** certificat si le master est une vraie enceinte Sonos — §6.3.)

## 1. Où vit le certificat (RE `anacapad.orig`, strings)

- Fichier : `regdevicecert/prod/cert.xml`, racine `<sonos-key-and-cert>`.
- Sources firmware : `../anacapa-1.0/oc/zone/common/regdevicecert.cxx` + `certmanager.cxx`.
- Fonctions : **`fetchRegDeviceCert`**, **`refreshRegDeviceCert`** → le certificat est
  **récupéré/rafraîchi depuis le cloud/household Sonos** au provisioning, puis stocké.
- `certmanager.cxx` gère `cert.xml` + `privateKey` + **JWT** (`INPUT_JWT_PRIVATE_KEY_MISSING`,
  `INPUT_JWT_PRIVATE_KEY_INVALID`).
- Racines de confiance : `/certbundles/v4/trusted_roots.rcb` (`libsonos-root-cert-bundle.so.1`,
  `rcb_ver 92.0-68120`, voir `sys/run/rcb/root_certs_metadata.txt`).
- Libs/binaires associés : `libsonos-mdp.so.1` (`sonosGetCertColorVariant`), `libsonos-certval.so.1`,
  `mdputil`.

## 2. Structure de `cert.xml`

`<sonos-key-and-cert>` contient :
- `<certificate>` : certificat X.509 (DER en base64).
- `<encrypted-private-key>` : clé privée RSA **chiffrée** (base64).
- `<metadata>` : `<expiration>` (timestamp ms) + `<encryption-key-type>` (valeur `0`).

## 3. DEUX certificats coexistent dans le dump — le courant est INTACT (correction majeure)

Le GC de JFFS2 conserve les **anciennes** versions des fichiers. Deux `cert.xml` coexistent dans
la flash ; les avoir confondus a produit le faux verdict « irrécupérable / expiré ».

### 3.1 — Certificat PÉRIMÉ (tronqué) : c'était lui que `donor_jffs2` avait extrait
`donor_jffs2/regdevicecert/prod/cert.xml` (4577 o ; **identique** dans `donor0_jffs2` et `sysroot`) :
- Ancien certificat (serial `<OLD_CERT_SERIAL>`, `<expiration>1783331041000` = **2026-07-06**, donc périmé
  aujourd'hui 2026-12-22).
- **Tronqué** : base64 = 1677 car. (mod 4 = 1 → **invalide**), puis **2331 o NUL** (nœud de données
  partiellement réinitialisé par le GC JFFS2), queue de données repris à 4096+. ~1257 o DER lisibles
  seulement → signature + clé publique incomplètes. **Ce n'est pas le certificat courant.**

### 3.2 — Certificat COURANT : INTACT et VALIDE, récupéré du dump [CONFIRMÉ par openssl]
Localisé dans la partition JFFS2 config/app (**0xD80000–0x317FFFF**), en flux **zlib** (scan de
nœuds JFFS2 — le scan initial 0xe40000–0xf90000 était trop étroit) :
- **HEAD nœud @ 0x2cfcaa4** (4096 o) : XML + `<certificate>` **complet** (2392 car. b64, mod 4 = 0)
  + début de clé. **TAIL nœud @ 0x2cfd640** (481 o) : fin de clé + `</encrypted-private-key>` +
  `<metadata>`. head+tail = `cert.xml` complet **4577 o**, tous tags présents, clé chiffrée
  1912 car. (mod 4 = 0).
- **Certificat X.509 (DER 1794 o)** : `CN=020000000001` (= MAC donateur), émetteur *Sonos Device
  Authentication Root CA*, serial `<CERT_SERIAL>`, **RSA-2048 / sha256WithRSA**,
  validité **2026-11-07 → 2027-05-25** → **valide aujourd'hui** (2026-12-22) ;
  `<expiration>1811238210000` = 2027-05-25. SAN complets (voir §4).
- **Clé privée RSA chiffrée** intacte (1912 car. b64, `encryption-key-type 0`) — non déchiffrée
  (dérivation inconnue) mais **inutile** pour le grouping local (§6.3).
- Sauvegarde locale mode 600 **hors git** : `../../cert_recovered/` (racine du dépôt) (`cert.xml.reconstructed`,
  `certB.der`, `certB.pem`, README). → **le dump est complet** : l'intuition de l'user est confirmée,
  le certificat courant de l'ampli est préservé dans la flash.

## 4. Identité du certificat (confirmée par le cert INTACT B, §3.2)

SAN/URIs — désormais lus intégralement depuis le DER intact (1794 o), format exact d'un cert Sonos S2 :

- `urn:sonos:udn:RINCON_02000000000101400` (UUID donateur = l'ampli disparu)
- `urn:sonos:hhid:[HOUSEHOLD_ID-DONOR]` (household)
- `urn:sonos:serial:02-00-00-00-00-01-G`
- `urn:sonos:model:17.3`, `urn:sonos:generation:2` (**S2**), `urn:sonos:color:1`
- `urn:sonos:environment:prod`, `urn:sonos:revision:1`, `urn:sonos:region:2`, `urn:sonos:idtype:3`
- `urn:sonos:auid:[AUID-DONOR]`, `urn:sonos:user:<USER_ID>`, `urn:sonos:device:020000000001`
- hostnames : `sonos-020000000001.smartspeaker.audio`, `sonos-020000000001.local`

## 5. MDP présent chez le donateur (MDP1 + MDP2) — CORRECTION 2026-12-22

> **Correction** : la version initiale affirmait « pas de MDP chez le donateur ». **Faux** — bug
> d'endianness : les magics avaient été cherchés en little-endian ARM (`7de410ce`, `4a9b98ca`, …)
> alors que le donateur est un **PPC big-endian** qui les stocke en `ce10e47d`, `ca989b4a`, …
> Le MDP **est bien présent** dans `donor_mtd0.bin`. [CONFIRMÉ par hexdump]

- **MDP1** (`manufacturing_data_page`, magic `0xce10e47d` @ **offset 0x0**, big-endian) :
  - `mdp_model` = **17** (0x11 → Connect:Amp), `mdp_submodel` = 3, `mdp_vendor` = 1.
  - zone sérial contient le **MAC donateur `02:00:00:00:00:01`** (@0x014..0x019).
  - `Copyright 2010 Sonos, Inc` (@0x024) ; flags/versions/fusevalue @0x060..0x090.
- **MDP2** (`manufacturing_data_page2`, magic `0xca989b4a` @ **offset 0x200**) :
  - `mdp2_keylen` = 964 (0x3c4) ; matériau de clé = **clés RSA fabrikant** (données brutes/
    obfusquées, **aucune structure ASN.1** → pas un bloc DER standard).
- **MDP3 absent** : magics `0xcba979f0` (MDP3) et `0xfa87b921` (MDP2ENC) **introuvables dans tout
  le dump** ; la zone @0x1200 (où MDP3 serait si mdp2=0x1000) est **effacée en 0xFF** (run jusqu'à
  0x4000). → **pas** de `mdp3_fskey1/2`, **pas** de `mdp3_model_private_key`, **pas** de certificat
  RSA unitaire chez le donateur.
- Layout MDP donateur : MDP1 [0,0x200) + MDP2 [0x200,0x1200) ; MDP3 absent/effacé. Le MDP n'est
  **donc pas** « schéma des appas récents seulement » — le model 17 possède MDP1+MDP2 (pas MDP3).
- Outils MDP du donateur (`extract/rootfs86/bin/mdputil`, `lib/libsonos-mdp.so.1`) :
  `hal_flash_get_mdp`, `hal_flash_get_mdp2`, `hal_flash_read_fsn`, `sonosMdpSerialToString`,
  `sonosGetCertColorVariant` ; champs MODEL/SUBMODEL/FLAGS/UNITSIG/MDPVERSION/MDP2ENCVERSION/MDP3VERSION.
- Référence layout structs : `Connect_amp/sonor/devices/S18-One/MDP.md` (`mdp.h` : MDP1 0x200 o,
  MDP2 0x1000 o, MDP3 0x4000 o). Le `mdp.py` / `key-material/model26` (S18) reste non applicable
  (donateur sans MDP3), mais le MDP1/MDP2 du donateur est bien réel.

## 6. Implications pour l'association (pairing)

1. **Forge un certificat mTLS auto-signé offline = NON** : la signature « Sonos Device
   Authentication Root CA » est requise (infaisable sans la clé CA) et **MDP3 (certificat/clé RSA
   unitaires) est absent** du donateur. **Cependant** le certificat **courant** est intact/valide
   (§3.2) avec sa clé chiffrée — récupérable ; inutile pour le grouping local (§6.3), mais le dump
   ne perd rien.
2. **Flux légitime = provisioning cloud** (`fetchRegDeviceCert`) → c'est le « pairing app officielle »
   : l'app/household provisionne certificat + clé à l'appareil.
3. **Grouping local sans certificat (confirmation user 2026-12-22)** : le provisioning **cloud**
   nécessite des certificats, mais le **grouping local peut passer sans** si le master est une vraie
   enceinte Sonos (des appareils avec MDP cassé fonctionnent en local uniquement). Le refus Era
   (UPnPError 800 en HTTP :1400) est donc probablement un contrôle **applicatif d'appartenance au
   household**, pas un blocage certificat → voie : pairing app officielle (membership), puis
   grouping local avec Era 100 comme master, **sans mTLS**. (La TLS alert 40 observée sur :1843
   concernait le chemin provisioning/proxy cloud, pas le chemin grouping local.)

## 7. Pistes RE ouvertes

- Handshake `fetchRegDeviceCert` / `certmanager` : comment l'appareil demande/reçoit son certificat
  (endpoint cloud, auth, format). Nécessiterait une session RE (REA MCP rétabli) sur
  `regdevicecert.cxx` / `certmanager.cxx`.
- `encryption-key-type 0` : comment la clé privée est chiffrée/déchiffrée (dérivation de clé ?).
- Vérifier si un autre appareil (dump intact) ou le `.upd` fournirait un certificat valide.