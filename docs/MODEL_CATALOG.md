# Catalogue des modèles Sonos — base pour émuler n'importe quel modèle dans sonosvm

**Date : 2026-12-23.** Objectif : catalogue modèle ↔ produit ↔ icône ↔ firmware, et liste des
champs qu'un « profil modèle » doit porter pour qu'un modèle arbitraire fonctionne dans
sonosvm en changeant uniquement la config (JSON d'identité + htdocs).

Méthode : **analyse statique uniquement** (curl vers le dépôt public, `grep`/`file`/`ls` sur les
rootfs et l'arbre jadx de l'APK). Aucun binaire firmware/APK exécuté. Aucun secret (HHID/JWT/clés)
dans ce document ; les captures citées avec identité factice de test sont explicitement signalées.

---

## 1. Sources

| Source | Contenu exploité |
|---|---|
| `BookCatKid/sonos-firmware-archive` (GitHub public, branch `main`, récupéré 23/12) — `docs/model-map.md`, `config/models.json`, `data/catalog.json` (13,9 Mo, 2 024 paquets), `docs/key-material.md` | mapping `package_model` ↔ codename ↔ produit ; firmwares préservés par modèle (comptes + plages de versions) ; empreintes des clés récupérées |
| Clone local **périmé** du même dépôt : `Connect_amp/sonos-firmware-archive` (HEAD `2f3076c`) | recoupement — le `model-map.md` distant est plus récent que la copie locale |
| APK officielle Sonos 92.01.7 décompilée : `apk_jadx/sources/defpackage/o6f.java` (énum des familles produit), `defpackage/xlf.java` (table « nouveaux produits » : codename ↔ modelNumber ↔ package_model ↔ nom ↔ versions min), `defpackage/cki.java` + `xgi.java` (jeux de modelNumber connus de l'app), `com/sonos/sdk/core/Device.java` | noms produits retail par famille/codename ; modelNumber retail (S14, S16, S19, S24, S27, S31, S34, S35, S36, S39, S41, S44, S45, S48, S54, S57, S58, S59, S62…) |
| Rootfs sur disque — famille modèle 17 (`upd_re/work_8610_m17/rootfs86`, `extract/rootfs`, `extract/rootfs86`, `upd_re/rootfs_34.16`, `upd_re/rootfs_55.1`) et famille modèle 8 (`upd_re/sub/m8/rootfs_3416`, `rootfs_8612`) | inventaire réel des icônes `opt/htdocs/img/icon-*.png` |
| Fixtures sonosvm : `fixtures/htdocs8611/` (templates fw 86.11 + img), `fixtures/htdocs8604/`, `fixtures/era100/` (capture **réelle** Era 100 fw 97.1), `fixtures/oracle_fw86/` (capture de **notre VM** avec identité de test factice — PAS un appareil réel) | convention `#MODEL#`/icône ; GT Era (modelNumber `S57`, SeriesID `A200`) |
| Code sonosvm : `identity.py`, `templates.py`, `device.py`, `httpd.py`, `discovery.py`, `__main__.py` | champs réellement consommés + constantes codées en dur Connect:Amp |
| Docs existantes : `SUB_FIRMWARE.md` (§1 source publique, §7 kit émulation Sub), `FIRMWARE_ENCRYPTION.md` (cert donateur `urn:sonos:model:17.3`), `IDENTITY.md`, `ENDPOINT_LIVE_REVIEW.md` (format feature1-4) | corroborations |

---

## 2. Tableau maître : package model ↔ produit ↔ firmware ↔ icône

« Firmes arch. » = versions `.upd` **préservées** dans `data/catalog.json` (comptage 23/12) ;
plage = plus ancienne → plus récente. « Clé » = destinataire RSA récupéré (`key-material.md`).
Codenames : `model-map.md` (mdp.h GPL + flags de capacités des `.upd`). Produits : uniquement là
où **indépendamment évidencés** (archive, énum de l'app, captures) — « n.c. » = non catégorisé
dans les sources analysées.

| Modèle | Codename | Produit (évidence) | modelNumber retail | Icône locale | Capacités notables (évidence) | Firmes arch. | Clé |
|---:|---|---|---|---|---|---|---|
| 0 | — | famille de base legacy (sondes synthétiques) | n.c. | MANQUANTE | — | 0 (7 probes `missing-cdn`) | — |
| 1 | `ZP` | ZonePlayer ZP80/ZP100 (family-observation) ; submodèles ES2/TS1/TS2/REDROCKS | n.c. (ZP80/ZP100 d'après produit) | MANQUANTE | zoneplayer amplify (famille historique) | 18 — 28.1-83040 → 57.23-83121 | **récupérée** `21e7b8c8…` |
| 2 | `HH` | CR100 (contrôleur handheld) | n.c. | n/a (contrôleur) | contrôleur | 6 — 24.1-75101 → 36.4-41270 | n/a (pas de groupe chiffré) |
| 3 | `WDCR` | contrôleur desktop Windows (`.exe`) | n/a | n/a | contrôleur | 49 (`.exe`) | n/a |
| 4 | `MDCR` | contrôleur desktop Mac (`.dmg`) | n/a | n/a | contrôleur | 50 (`.dmg`) | n/a |
| 5 | `LINK` | ZoneBridge ZB100 / Bridge BR100 | BR200/BR100 (app : `cki.d`={BR200}) | `icon-ZB100.png` dans rootfs modèle 5 — **non sur disque local** | pont réseau | 18 — 28.1-83040 → 57.23-83121 | manquante (voie établie) |
| 6 | `WOODSTOCK` | famille era CR200 | n.c. | n/a | contrôleur era | 7 — 28.1 → 36.5-50160 | n.c. |
| 7 | `CASBAH` | famille era contrôleur | n.c. | n/a | contrôleur era | 3 — 28.1 → 45.1-56150 | n.c. |
| 8 | `FENWAY` | **Play:5 Gen 1 + Sub Gen 1 + Play:1 (S1)** — famille (submodèles FENWAY/ANVIL/AMOEBA/LP) | `S1` (Play:1), `Sub`, (Play:5 G1 : n.c.) | **`icon-S1.png`, `icon-S3.png`, `icon-Sub.png`** (`upd_re/sub/m8/rootfs_{3416,8612}`) | Sub = satellite bonded (cf. SUB_FIRMWARE.md §4) ; Play:1 compact | 51 — 28.1-83040 → **86.12-83150** (+ 96.x/97.1 legacy S2) | **récupérée** `346ce6e3…` |
| 9 | `LIMELIGHT` | **Playbar** | `S9` (models.json) | MANQUANTE | soundbar TV (optique/HDMI d'après fiche — non vérifié ici) | 48 — 28.1 → 86.12-83150 | **récupérée** `12e82a18…` |
| 10 | `ICR` | era contrôleur iOS | n/a | n/a | contrôleur | 1 préservée | n/a |
| 11 | `ACR` | era contrôleur Android | n/a | n/a | contrôleur | 1 préservée | n/a |
| 12 | `FILLMORE` | **Play:3** | `S3` (models.json) | **`icon-S3.png`** (rootfs m8) | compact | 48 — 28.1 → 86.12-83150 | **récupérée** `e35f7c21…` |
| 13 | `ENCORE` | **Play:5 Gen 2 (S6)** | `S6` (models.json) | MANQUANTE (⚠️ `icon-S5.png` du rootfs m17 = Play:5, gén. non tranchée) | amplify | 46 — 34.16 → 86.12-83150 | manquante |
| 14 | `SOLBASE` | famille i.MX6 SoloX (`SOLBASE_IMX6SX_REVC`) | n.c. | MANQUANTE | n.c. | 45 — 36.4 → 86.12-83150 | manquante (22 bloqués) |
| 15 | `TEST_CONTROLLER` | image usine/test | n/a | n/a | — | 0 (probes seules) | — |
| 16 | `WEMBLEY` | **ZP120 Connect:Amp Gen 1** (log console publique « Sonos Wembley » MPC8272) ; app : `CONNECT_AMP_WEMBLEY` → « Connect:Amp » | `ZP120` (GT) | **`icon-ZP120.png`** (rootfs m17) | amp externe, line-in RCA, sub out (cf. deviceFeatures GT .214 §6.2) | 17 — 28.1 → 57.23-83121 | **récupérée** `fd88f264…` |
| 17 | `CONNECTX` | **famille Connect / Connect:Amp** — app : `CONNECT_AMP_CONNECTX` → « Connect:Amp », `CONNECT_EDEN(_17)`/`CONNECT_PARAMOUNT`/`CONNECT_REDROCKS` → « Connect ». **Donateur sonosvm = ici** (cert `urn:sonos:model:17.3`, ZP120) | `ZP120` (donateur), `ZP90` (Connect — icône rootfs m17) | **`icon-ZP120.png`, `icon-ZP90.png`, `icon-S5.png`** (rootfs m17) | line-in, amp externe (ZP120) ; Connect = line-in sans amp (n.c. fiche) | 49 — 28.1 → **86.12-83150** | **récupérée** `f2acc70d…` |
| 18/19 | RESERVED1/2 | réservés | — | — | — | 0 | — |
| 20 | `ROYALE` | **IKEA SYMFONISK Bookshelf G1 (S21)** ; famille submodèles ROYALE/MARQUEE/LARGO (app : `PLAY1_ROYALE`→Play:1, `TABLE_LAMP_MARQUEE`→Table lamp, `BOOKSHELF_LARGO`→Bookshelf) | `S21` (models.json) | MANQUANTE | IKEA ( wifi ), i.MX6 SoloX | 46 — 34.16 → 86.12-83150 | manquante |
| 21 | `BOOTLEG` | **Sonos One** (app : `ONE_BOOTLEG` → « One ») | n.c. (S13 ? — `vag.a` contient S13, non corrélé) | MANQUANTE | voix | 47 — 55.1 → 98.1-83231 | manquante |
| 22 | `PARAMOUNT` | **Connect** (i.MX6 SoloX `PARAMOUNT_MP_SOLOX`) | n.c. | MANQUANTE | line-in | 45 — 36.4 → 86.12-83150 | manquante |
| 23 | `ELREY`/`ELRAY` | **Beam** (app xlf : `ELRAY`→S14 ; énum : `BEAM_ELREY`→« Beam ») | `S14` (xlf) | MANQUANTE | soundbar compacte, voix | 47 — 55.1 → 98.1-83231 | manquante |
| 24 | `HIDEOUT` | **Amp** (app : `AMP_HIDEOUT`→« Amp », xlf S16) | `S16` (xlf) | MANQUANTE | amp externe (MERUS-like), n.c. CANAL | 47 — 55.1 → 98.1-83231 | manquante |
| 25 | `DHUEZ` | **Move** (S17) — portable | `S17` (models.json) | MANQUANTE | batterie, BT/WiFi, voix | 47 — 55.1 → 98.1-83231 | manquante |
| 26 | `TUPELO` | **Sonos One Gen 2 (S18)** | `S18` (models.json) | MANQUANTE | voix | 47 — 55.1 → 98.1-83231 | **récupérée** `b271039f…` (voie MDP3+OTP) |
| 27 | `APOLLO` | **Arc (S19) / Arc SL (S34)** — app xlf `APOLLO`+`APOLLO_X`, énum `ARC_APOLLO`/`ARC_SL_APOLLOX` | `S19`, `S34` (xlf) | MANQUANTE | soundbar 3.1×, voix | 34 — 10.20(probe) → 98.1-83231 | manquante |
| 28 | `CHAPLIN`/`KAPITAL` | **One SL** (app : `ONE_SL_CHAPLIN`/`ONE_SL_KAPITAL` → « One SL ») | n.c. (S22/S23 ? — `cki.b` contient S22,S23) | MANQUANTE | voix désactivée (SL) | 48 — 55.1 → 98.1-83231 | manquante (25 bloqués) |
| 29 | `NEPTUNE` | **Port** (app : `PORT_NEPTUNE` → « Port » ; capacités `CS43198_DAC_support`+`PSOC_4128`) | n.c. (S26 ? — `cki.b`) | MANQUANTE | DAC Cirrus ; in/out analogiques (fiche produit — non vérifié ici) | 47 — 55.1 → 98.1-83231 | manquante |
| 30 | `DOMINO` | **Five (S24)** (app : `FIVE_DOMINO` → « Five ») | `S24` (xlf) | MANQUANTE | amplify (Play:5 ère) | 33 — 62.1 → 98.1-83231 | manquante |
| 31 | `TRIDENT` | n.c. (clé manquante) | n.c. | MANQUANTE | n.c. | 0 (probes seules) | manquante |
| 32 | `VERTIGO` | **Sub Gen 3** (`VERTIGO_Skyhigh_Flash` ; manifest systemcrash public) | `Sub` (énum `SUB_VERTIGO`) | **`icon-Sub.png`** (rootfs m8, famille Sub) | subwoofer sans fil (bonding) | 33 — 62.1 → 98.1-83231 | **manquante** (destinataire `8e78af62…` ∉ 7 clés ; SUB_FIRMWARE.md §2) |
| 33 | `MONACO` | **Roam (S27) / Roam SL (S35) / Roam 2 (S54, sidecar Qi)** — énum `ROAM_MONACO`/`ROAM_SL_MONACOSL`/`ROAM_2_SIDECAR` ; `MONACO_SUPPORTS_SIDECAR`+`SIDECAR_SUPPORTS_NEW_QI_CHG` | `S27`, `S35`, `S54` (xlf) | MANQUANTE | portable batterie ; sidecar Qi (Roam 2) | 35 — 62.1 → 98.1-83231 | manquante |
| 34 | — | flags génériques seulement | n.c. | n.c. | n.c. | 34 — 62.1 → 98.1-83231 | manquante |
| 35 | `BRAVO` | **Beam Gen 2 (S31) / Beam SL** — énum `BEAM_BRAVO`/`BEAM_SL_BRAVOSL` ; xlf « Beam - gen 2 » | `S31` (xlf) | MANQUANTE | soundbar, voix | 32 — 63.2 → 98.1-83231 | manquante |
| 36 | `FURY` | **Ray (S36)** — énum `RAY_FURY` → « Ray » ; `FURY_MA12070P` (Infineon MERUS class-D) + `FURY_MULTI_LED_AMP` | `S36` (xlf) | MANQUANTE | amp class-D externe | 27 — 70.1 → 98.1-83231 | manquante |
| 37 | — | flags génériques seulement | n.c. | n.c. | n.c. | 27 — 70.1 → 98.1-83231 | manquante |
| 38 | `OPTIMO`/`RAVEN` | **Era 100 (S39) / Era 300 (S41) / Era 100 Pro (S48)** — xlf + énum `ERA_100_OPTIMO1`/`ERA_300_OPTIMO2`/`ERA_100_PRO_RAVEN` ; UPD porte `OPTIMO_SUPPORTS_*` + `RAVEN_SUPPORTS_ETHERNET/P2C` | `S39`, `S41`, `S48` (xlf) | MANQUANTE | voix, WiFi+Eth (Pro) | 25 — 73.0 → 98.1-83231 | manquante |
| 39 | — | probe synthétique seule | — | — | — | 0 | — |
| 40 | `PRIMA` | **Move 2 (S44)** — énum `MOVE_2_PRIMA` ; `PRIMA_SUPPORTS_P2B`, `!PRIMA_SUPPORTS_BOOTSOUND` | `S44` (xlf) | MANQUANTE | portable | 23 — 75.1 → 98.1-83231 | manquante |
| 41 | (archive : flags génériques) | **Arc Ultra (S45)** d'après l'app (xlf package 41 ; énum `ARC_ULTRA_LASSO` → « Arc Ultra ») | `S45` (xlf) | MANQUANTE | soundbar haut de gamme | 16 — 81.1 → 98.1-83231 | manquante |
| 42 | — | archive : générique ; app : `cki.b` contient S42 (produit non identifié) | S42 ? | n.c. | n.c. | 16 — 81.1 → 98.1-83231 | manquante |
| 43 | — | probe synthétique seule | — | — | — | 0 | — |
| 44 | — | manifests sans paquet préservé (versions app `2.x/3.x` mélangées au catalogue) | n.c. | n.c. | n.c. | 7 (types non-upd) | — |
| 45/50 | — | probe synthétique seule | — | — | — | 0 | — |
| 46 | `PALLAS` | n.c. (`PALLAS_SUPPORTS_P2B/EVT/DVT/DVT3`) | n.c. | MANQUANTE | n.c. | 6 — 96.0 → 98.1-83231 | manquante |
| 47/48 | — | manifests sans paquet préservé | n.c. | n.c. | n.c. | 0 | — |
| 49 | (archive : générique) | **Era 100 refresh (S57) / Era 100 SL (S62)** d'après l'app (xlf `GRACELAND`/`BAMBINO`, package 49 ; énum `ERA_100_GRACELAND`/`ERA_100_SL_BAMBINO`) | **`S57`** = GT capture Era 100 réelle (fixtures/era100) | MANQUANTE | voix | 17 — 81.1 → 98.1-83231 | manquante |
| 51 | `MOJAVE` | **« Play »** d'après l'app (énum `PLAY_MOJAVE` → « Play » ; xlf nom placeholder « Mojave », S58) ; SoC Amlogic A113X2 (famille DHUEZ/TUPELO) | `S58` (xlf) | MANQUANTE | portable (SoC Amlogic) | 6 — 96.0 → 98.1-83231 | manquante |
| 52 | `GAMBIT` | **« Beam Ultra »** d'après l'app (énum `BEAM_ULTRA_GAMBIT` ; xlf placeholder « Sonos Gambit », S59) ; `GAMBIT_SUPPORTS_P2A/P2B` | `S59` (xlf) | MANQUANTE | soundbar | 4 — 97.1 → 98.1-83231 | manquante |
| 53 | — | manifests sans paquet préservé | n.c. | n.c. | n.c. | 5 (types non-upd) | — |
| 54-80 | — | **sondes synthétiques uniquement** (7 entrées `missing-cdn` chacune — expansion bornée de l'URI de base, pas des modèles réels) | — | — | — | 0 | — |

Comptes : **54 numéros de modèle listés (0-53)**, dont **31 identifiés à un produit retail**,
**37 avec firmware préservé** dans l'archive. Le catalogue contient aussi 218 paquets
sans `package_model` (applications desktop `.exe`/`.dmg` + APK — archives d'app, pas firmware).

---

## 3. Nomenclature retail (modelNumber SSDP / `#MODEL#`) — trois conventions observées

1. **fw 86 (notre lignée donateur)** : le vrai ZP120 fw 86.10 (.214, GT 23/12) annonce la
   **chaîne produit complète** « ZP120 » dans `<modelNumber>`/description/modelURL/icône —
   PAS l'id interne 17 (commentaires GT `identity.py:98-106`, `httpd.py:1096-1131` ;
   `deviceInfo.model` = tag COMPLET « ZP120 »). L'Era fw 97 épingle « S57 » (même commentaire).
   ⚠️ La capture `fixtures/oracle_fw86/device_description.xml` (`modelNumber 17`, `icon-17.png`)
   est un artefact de **notre VM** (identité de test factice `02:AA:00:00:00:0A`/`TESTAA000000A`,
   capt. 22/12 08:52) — PAS un GT appareil réel ; ne pas s'en servir comme référence.
2. **fw 97 (S2 moderne)** : modelNumber = chaîne retail « S » (`S57` pour l'Era 100 — capture
   réelle `fixtures/era100/`, icône `/img/icon-S57.png`).
3. **id interne `.upd`** (`package_model`, ex. 17) : sert aux manifests/firmwares et au champ
   `model` du `/status` (legacy) / ZGS — jamais à l'icône ni au modelNumber retail.

Jeux de modelNumber connus de l'app 92.01.7 (`cki.java`, `xgi.java`) : legacy =
`{BR200, Sub, ZP90, ZP120, S1, S3, S6, S9, S11, S15, S12, S20, S21}` ; S2 =
`{S22, S23, S26, S28, S29, S30, S33, S37, S38, S42}` ; + `{S65, S68}`, `{BR200}`, `{S51}`.
(S11/S12/S15/S20/S51/S65/S68 : produit non identifié dans les sources analysées.)

---

## 4. Produits connus de l'app mais HORS archive (lignes 2025-2026, package_model non établi)

Énum `o6f.java` (familles) croisé avec `model-map.md` (qui s'arrête à 52 GAMBIT) :

| Codename | Produit (énum app) | Note |
|---|---|---|
| `GOLDENEYE` | One SL | `ONE_SL_GOLDENEYE` |
| `WOWP` / `WOWT` / `WOWB` / `WOWG` | Picture frame / Table lamp / Bookshelf / Floor lamp | refresh SYMFONISK (IKEA) |
| `GRAVITY` | Sub Mini | `SUB_MINI_GRAVITY` |
| `LOTUS` | Sub 4 | `SUB_4_LOTUS` |
| `DUKE` | Ace | `ACE_DUKE` |
| `PLUS` | Amp Multi | `AMP_MULTI_PLUS` |
| `ROUND_HOUSE` | Ace Ultra | `ACE_ULTRA_ROUND_HOUSE` |

Pour ces produits : icône à récupérer (CDN app ou rootfs à venir) + profil à déduire de
l'énum uniquement ; aucun firmware archivé sous ce nom.

---

## 5. Inventaire des icônes

Toutes les icônes trouvées sont des **PNG 48×48 RGBA non entrelacés** (vérifié `file`) ;
les copies multiples sont identiques (sha256 préfixe ci-dessous). Convention de service :
`identity.icon_url` = `/img/icon-<product_model>.png` ; `httpd.py:1349` sert `/img/*` depuis
le répertoire htdocs configuré → **le fichier doit exister dans le htdocs actif**.

| Icône | sha256 (16 car.) | Emplacements (chemins absolus relatifs au dépôt) | Statut |
|---|---|---|---|
| `icon-ZP120.png` | `cdb83290a7015ed1` | `sonosvm/fixtures/htdocs8611/img/`, `sonosvm/fixtures/htdocs8604/img/`, `upd_re/work_8610_m17/rootfs86/opt/htdocs/img/`, `extract/rootfs/opt/htdocs/img/`, `extract/rootfs86/opt/htdocs/img/`, `upd_re/rootfs_34.16/opt/htdocs/img/`, `upd_re/rootfs_55.1/opt/htdocs/img/` | DISPONIBLE (servie) |
| `icon-S5.png` (Play:5) | `40ee07c34ab25da5` | mêmes 4 emplacements fixtures/rootfs m17 (htdocs8611, htdocs8604, work_8610_m17, extract×2, rootfs_34.16, rootfs_55.1) | DISPONIBLE |
| `icon-ZP90.png` (Connect) | `4523cd267da4bcc8` | mêmes emplacements rootfs m17 | DISPONIBLE |
| `icon-Sub.png` | `7be371dd17d72732` | `sonosvm/fixtures/htdocs8611/img/` (copié 23/12 depuis rootfs fenway — SUB_FIRMWARE.md §7), `upd_re/sub/m8/rootfs_3416/opt/htdocs/img/`, `upd_re/sub/m8/rootfs_8612/opt/htdocs/img/` | DISPONIBLE (servie) |
| `icon-S1.png` (Play:1) | `10c0444680dfa295` | `upd_re/sub/m8/rootfs_3416/`, `rootfs_8612/opt/htdocs/img/` | DISPONIBLE (non servie — pas dans fixtures) |
| `icon-S3.png` (Play:3) | `c6692f602b9e4063` | idem rootfs m8 | DISPONIBLE (non servie) |
| `icon-ZB100.png` | — | rootfs modèle 5 (ZoneBridge) selon `model-map.md` | **non sur disque local** |
| `icon-17.png` | — | référencée par la capture VM `oracle_fw86` — artefact VM, pas un GT | à ignorer |

**APK (92.01.7)** : aucune icône par produit dans les assets. `flutter_assets/images/` ne
contient que des visuels génériques : `generic_product_assets/{aio,component,ht,sub,accessory}/hero_image.png`
+ tuiles de setup (`setup_tiles/`, `bonding/`, `indicators/`, `button_press/`). Les images
produits réelles sont téléchargées au runtime (CDN) — l'AssetManifest ne liste pas de
catalogue produit. **Conclusion : la source locale d'icônes par modèle = les rootfs firmware
seuls** (3 icônes par famille : m17 → ZP120/S5/ZP90 ; m8 → S1/S3/Sub).

---

## 6. Champs d'un « profil modèle »

### 6.1 Champs déjà portés par le JSON d'identité (`identity.py`, dataclass `Identity` — 35 champs)

Le JSON plat = champs du dataclass ; clés inconnues ignorées au chargement ; `note`/`source`/
`dcofs` écartées (`Identity.load`). Marqueurs : **[M]** = dépend du modèle, **[A]** = identité
d'appareil (à garder du donateur ou factice), **[G]** = global/transport.

| Champ | Défaut donateur (Connect:Amp) | Rôle / consommateur | Marq. |
|---|---|---|---|
| `model` (int) | 17 | id interne package : champ `model=` du `/status` legacy (templates.py:133), gating compat update, famille `.upd` | **[M]** |
| `submodel` | 3 | compatibilité update (FIRMWARE_ENCRYPTION.md §1) | **[M]** |
| `revision` | 1 | gating update | [M] |
| `variant` | 1 | `#VARIANT#` dd + ZPInfo | [M] |
| `series_id` | `C100` | `#SERIESID#` ; **`ZONETYPE=3` seulement si `C100`** (templates.py:52) ; GT Era = `A200` | **[M]** |
| `hw_version` (int) | `0x5c01` | `#HW_VERSION#` (rendu hex) + `hwversion=` /status | **[M]** |
| `hw_version_str` | "" | forme retail « 1.17.3.1-2.1 » (GT ZP120) — Era : « 1.49.1.4-2.1 » | **[M]** |
| `region` | 2 | state `Region` | [A] |
| `hwfeatures` | `0x20` | dd | [M] |
| `zp_tag` | `ZP120` | **pilote tout** : `product_model` → `#MODEL#` (modelNumber), `icon_url`, tag SSDP SERVER (discovery.py:58,156 ; httpd.py:122), `deviceInfo.model` (httpd.py:1131) | **[M] critique** |
| `display_name` | `Connect:Amp` | `#DISPLAY_NAME#`, `modeldisplayname=`, `deviceInfo.modelDisplayName` | **[M]** |
| `features` (tuple 4) | `("74:90:150:178:180", "200:211:212:213:214", "215:…:222", "223:224")` | `#FEATURE1-4#` dd — **format décimal `:` sur fw86 ZP120 vs hex `0x…` sur Era** (ENDPOINT_LIVE_REVIEW.md:164) | **[M] critique** |
| `software_version` | `86.11-82170` | `#SW_VERSION#`, `/status`, ZPInfo, tag SSDP | [M] |
| `sw_generation` | 2 | **bascule le format filaire** : 1 = legacy (status_xml printf), ≥2 = S2 (`/status/zp`, ZGS v2 attrs Era) ; gate infohash SSDP | **[M] critique** |
| `display_version` (prop) | dérivé | `#DISPLAY_VERSION#` + GetZoneInfo (égales chez les réels) | [M] |
| `min_compatible_version` / `legacy_compatible_version` | `80.0` / `58.1` | dd + update gating | [M] |
| `api_version` / `min_api_version` | `1.54.1` / `1.1.0` | dd, group_description, `MUSE_API_VERSIONS` | [G] |
| `extra_version` | `OTP: 1.1.1(1-17-3-2.1)` (GT ZP120) | `#EXTRA_VERSION#` — dérivé modèle+submodel+revision | **[M]** |
| `ns_version` | `42` (GT fw86.10) | `#NS_VERSION#` | [M] |
| `amp_on_time` | 0 | `#AMP_ONTIME#` | [M] |
| `retail_mode` | 1 | `#RETAIL_MODE#` | [M] |
| `mac` / `serial` / `uuid` | donateur | `RINCON_<MAC-hex>01400` dérivé ; dd, mDNS, ZGS, certificats | [A] |
| `zone_name` | `SonosVM` | `#NAME#`, instance mDNS `<uuid>@<zone>`, ZGS | [A] |
| `host` / `port` | runtime / 1400 | LOCATION, mDNS SRV (1443), TLS 1443/1843 | [G] |
| `household_id` / `muse_household_id` / `household_name` / `location_id` | donateur | GENA/ws headers, ZPInfo HouseholdControlID/LocationId | [A] |
| `vendor_name` | `Sonos` | `#VENDOR_NAME#` | [G] |
| `boot_seq` | 1 (incrémenté au boot) | X-RINCON-BOOTSEQ | [G] |
| `infohash` | "" | mDNS TXT `infohash=` + SSDP X-SONOS-INFOHASH (ZonePlayer:1) — formule inconnue ; réel fw86 ZP120 l'émet (GT) | [M] |

### 6.2 Constantes de modèle CODÉES EN DUR aujourd'hui (Connect:Amp) — à profiliser

Ce que `device.py` / `httpd.py` / `templates.py`supposent du Connect:Amp et qui faux pour un
autre modèle (relevé 23/12 ; compléments SUB_FIRMWARE.md §7) :

| Constante | Emplacement | Valeur actuelle (Connect:Amp) | Dépendance modèle |
|---|---|---|---|
| `capabilities` deviceInfo | `httpd.py` (~1136) | `["PLAYBACK","CLOUD","LINE_IN","AUDIO_CLIP"]` (GT .214 fw86.10) | produits sans line-in (Sub, One, Era…) |
| `deviceFeatures` (18) | `httpd.py` (~1140) | `SUB_OUT, RCA_LINE_IN, SPEAKER_OUT, BUTTON_MUTE, BUTTON_VOL_ROCKER, WIFI_2GHZ, 2PORT_SWITCH, ETHERNET, WIFI, EXTENDER, EQ_BALANCE, CUSTOM_SATELLITE, LED_STATUS, WIRELESS_SONOSNET, LED_MUTE, MUST_PAUSE_FOR_AUDIOCLIP, TUNABLE_CROSSOVER, LACKS_HI_RES_MUSIC` (re-sonde .214 22/12 21:00) | intégralement par modèle |
| `color` deviceInfo | `httpd.py` | « White » (hardcodé ; donateur `color` non mappé) | per-device |
| `eq_ext` (réglages HP) | `device.py:89` | `{SpeakerSize, SubGain, SubCrossover, SubPolarity, SubEnable, BondedState}` (lookup binaire fw86 REA ; quirk SetEQ SpeakerSize→SubGain=0) | Sub/amp vs player simple |
| `audio_input_name/icon` | `device.py:136-137` | « Audio Component » / « AudioComponent » (GT Era supposé transverse) | produits sans AudioIn |
| `line_in_level_left/right` | `device.py:138-139` | `1`/`1` (GT Era 21:10) | line-in uniquement |
| `GetHeadphoneConnected` | `device.py:608-612` | `0` — « Connect:Amp n'a PAS de jack casque » | produits à jack (Era/One/Move : 1 quand branché) |
| `vli_volume` | `device.py:94` | `100` (hypothèse, aucun GT) | VirtualLineIn |
| `TRUEPLAY_SDK_VERSIONS` / `tpsdkver` | `templates.py:50,135` | `6` / `3.9.0` hardcodés | per-produit (Era/One vs ZP120) |
| `NODE_PROTO_VERSIONS` / `HTA_FRAME_VERSIONS` / `audiotxver` / `htaudiotxver` | `templates.py:47-48,135` | `3` / `7` / `4` / `2` hardcodés | génération fw |
| `INT_SPEAKER_SIZE` | `templates.py:57` | `-1` (« Connect:Amp sans HP interne ») | players avec HP (taille réelle) |
| `MEMORY` / `FLASH` / `FLASH_REPARTITIONED` | `templates.py:58-60` | `64` / `64` / `0` (GT ZP120) | per-modèle |
| `WirelessMode`/`ConnectionType`/`ChannelFreq` ZGS | `templates.py:184-186` | défauts câblés/ampli (GT ZP120) | portables (Move/Roam) = wifi |
| htdocs (templates + SCPD) | `__main__.py:133` (`--htdocs` → `fixtures/htdocs8611`) | templates fw 86.11 (S1-legacy) | **S2 moderne = autre jeu de templates/SCPD** (fixtures/era100 montre la forme Era) |
| format feature1-4 | `identity.features` | décimal fw86 | hex sur fw97 (ENDPOINT_LIVE_REVIEW.md:164) |

### 6.3 Profil modèle proposé (squelette JSON)

Un « profil modèle » = **sous-ensemble stable du JSON d'identité** (champs [M] de §6.1) +
les capacités de §6.2. `Identity.load` filtre déjà les clés inconnues → un profil peut vivre
dans le même JSON ou à côté (lecture par `serve --identity`). Champs à ajouter au profil :

```json
{
  "model": 8, "submodel": 2, "series_id": "...", "hw_version": "...", "hw_version_str": "...",
  "zp_tag": "Sub", "display_name": "Sub",
  "features": ["...", "...", "...", "..."],
  "software_version": "86.12-83150", "sw_generation": 2,
  "min_compatible_version": "...", "legacy_compatible_version": "...",
  "extra_version": "OTP: ...", "ns_version": "...",
  "amp_on_time": 0, "retail_mode": 1, "variant": 1,
  "profile": {
    "capabilities": ["PLAYBACK", "..."],
    "device_features": ["...", "..."],
    "color": "Black",
    "has_line_in": false, "audio_input": {"name": "...", "icon": "..."},
    "has_headphone_jack": false,
    "speaker_settings": ["SubGain", "SubCrossover", "SubPolarity", "SubEnable", "BondedState"],
    "internal_speaker_size": -1, "memory_mb": 64, "flash_mb": 64,
    "trueplay": true, "wireless": false,
    "icon_file": "img/icon-Sub.png",
    "htdocs": "fixtures/htdocs8611"
  }
}
```

(Le bloc `profile` n'est pas encore consommé par le code — c'est la liste des constantes de
§6.2 à débrancher du hardcodage ; tant qu'il n'existe pas, le durcissement actuel vaut pour
Connect:Amp et tout autre modèle hérite des défauts Connect:Amp.)

---

## 7. Firmware : disponibilité archive + clés

- **Paquets préservés** : voir colonne « Firmes arch. » du tableau §2 (catalog.json 23/12 :
  2 024 paquets, dont 218 sans model = apps desktop/mobile).
- **Clés récupérées (7)** : modèles 1 (`21e7b8c8…`), 8 (`346ce6e3…`), 9 (`12e82a18…`),
  12 (`e35f7c21…`), 16 (`fd88f264…`), 17 (`f2acc70d…`), 26 (`b271039f…`, voie MDP3+OTP).
  Empreintes SHA-1 publiques (SubjectPublicKeyInfo) — `docs/key-material.md`.
- **Voies connues manquantes** : modèle 5 (voie établie, clé toujours manquante), 13/14/20
  (i.MX6 CAAM, 22 bloqués pour 14), modèles S2 modernes (matière clé liée à l'appareil —
  MDP3/OTP ou CAAM spécifique ; `modern-key-feasibility-2026-09-15.md`).
- **Conséquence émulation** : le déchiffrement firmware ne bloque PAS l'émulation protocole
  (templates + icônes + SCPD suffisent — SUB_FIRMWARE.md §4) ; il ne bloque que l'exécution
  binaire sous QEMU (oracle), qui exige un rootfs en clair.
- **Distribution CDN** : familles `cep20` (modèles 8, 9, 12, 13, 14, 17, 20, 22 sur 86.12-83150)
  et `cep25` (25 sur 98.1-83231) observées le 7/12 — étiquettes de distribution, pas des
  appartenances permanentes (`model-map.md`, `player-campaign-discovery.md`).

---

## 8. Recette « émuler le modèle X » (existant, validé pour Sub)

1. Copier `identities/donor.json` (gitignoré, 600) → overrides : `model`, `zp_tag`,
   `display_name`, `features`, versions logicielles de la génération cible, `sw_generation`,
   `series_id`, `hw_version*` (SUB_FIRMWARE.md §7 — `load()` ignore les clés inconnues).
2. Poser `icon-<zp_tag>.png` dans `fixtures/htdocs8611/img/` (service à chaud vérifié,
   sans restart — httpd lit les htdocs à la requête).
3. `sonosvm serve --identity <fichier>` (restart = perte du groupe → re-join après).
4. Gaps connus par modèle : bloc `profile` §6.2 non profilé (capabilities/deviceFeatures/
   line-in/headphone/eq) + htdocs fw86 uniquement + sémantique bonding Sub non RE
   (SUB_FIRMWARE.md §4/§7).

---

## 9. Pièges et divergences relevés

- **16 vs 17** : l'archive attribue « Connect:Amp » au modèle 16 (WEMBLEY) et « Connect » au
  17 (CONNECTX) — mais l'énum app donne « Connect:Amp » AUX DEUX familles WEMBLEY et
  CONNECTX, et le donateur réel (cert `urn:sonos:model:17.3`, ZP120) porte le **17**.
  Mapping archive = « family-observation », à traiter avec précaution.
- **41/49/51/52** : l'archive les dit « generic patch flags only » alors que l'app les nomme
  (Arc Ultra / Era 100 refresh+SL / Play / Beam Ultra) — l'app (92.01.7, déc. 2026) est plus
  récente que le `model-map.md`.
- **S57** : notre Era 100 réelle (.132) annonce `S57` = GRACELAND (package 49), pas S39
  (ERA_100/OPTIMO, package 38) — deux révisions matérielles d'Era 100 coexistent.
- **`fixtures/oracle_fw86`** = capture de la VM elle-même (identité de test factice), pas un
  GT réel — ne pas l'utiliser comme référence de format appareil.
- Le catalogue contient des versions « app » (2.x/3.x) mélangées aux firmwares sur certains
  modèles (44/53) — filtrer `artifact_type == "upd"` pour le firmware.
- `WebSearch` ne renvoie rien dans cet environnement : tout est passé par
  `curl raw.githubusercontent.com` / `api.github.com`.