# Système de profils modèle — émuler n'importe quel Sonos

**Objectif** (user : « j'aimerais bien pouvoir émuler n'importe quel modèle de
la gamme Sonos ») : décrire n'importe quel haut-parleur Sonos par un **profil
JSON** (`profiles/<name>.json`) qui impose l'identité (modèle, firmware,
matériau) + les constantes rendering/template, indépendamment du fichier
d'identité de base.

## Architecture

- `src/sonosvm/profiles.py` — cœur :
  - `resolve_identity(identity_path=None, profile_arg=None) -> Identity` :
    charge le fichier d'identité, puis **applique le profil par-dessus** ;
    sélection du profil = `profile_arg` (flag `--profile`) sinon clé `profile`
    du fichier d'identité sinon `DEFAULT_PROFILE` (`connect_amp`) quand une
    identité est fournie.
  - `apply_profile(idn, prof, name)` : mutée l'`Identity` avec les champs du
    profil + le bloc `profile` (constantes).
  - `load_profile(name)` / `list_profiles()` / `profile_of(idn)` / `pget(idn, key)`.
  - `resolve_htdocs(htdocs_arg, idn)` : résout le répertoire htdocs/icônes
    (override bloc `profile` sinon dérivation historique).
  - `DEFAULT_CONSTS` : valeurs par défaut des constantes (capabilities,
    device_features, couleurs, speaker_settings, versions proto, icône, htdocs…).
- `profiles/*.json` — un fichier par modèle.
- Câblage : `identity.py` (champs `display_version` + propriété
  `display_version_effective`), `device.py` (`DisplaySoftwareVersion` ←
  `display_version_effective`), `templates.py` (token `DISPLAY_VERSION`),
  `__main__.py` (flag `--profile`).

## Priorité R1 (fusion)

**Champs du profil > fichier d'identité > défauts.** C'est ce qui impose
par ex. `software_version 86.10-80260` / `display_version 17.2.7` du profil
`connect_amp` quels que soient les épingles du fichier d'identité. Les
sentinelles « pas d'override » (`ssdp_tag:""`, `zone_type:""`, `icon_file:""`,
`htdocs:""`) laissent la logique historique s'appliquer (fallback `zp_tag`,
ZONETYPE via `series_id`, dérivation icône).

## Structure d'un profil JSON

```jsonc
{
  // --- méta (non appliquée à l'identité) ---
  "label": "...", "description": "...", "notes": ["..."], "fw_gen": 86,

  // --- champs d'identité (mutés sur Identity) ---
  "model": 17, "submodel": 3, "revision": 1, "series_id": "C100",
  "hw_version": 23553, "hw_version_str": "1.17.3.1-2.1", "hwfeatures": "0x20",
  "zp_tag": "ZP120", "ssdp_tag": "", "display_name": "Connect:Amp",
  "zone_type": "", "features": ["0x05000001", "..."],
  "software_version": "86.10-80260", "display_version": "17.2.7",
  "sw_generation": 2, "min_compatible_version": "85.0-00000",
  "legacy_compatible_version": "58.0-00000", "extra_version": "OTP: ...",
  "ns_version": "42", "amp_on_time": 0, "retail_mode": 0, "variant": 1,

  // --- bloc « profile » : constantes rendering/template ---
  "profile": {
    "capabilities": [...], "device_features": [...], "color": "White",
    "speaker_settings": [...], "audio_input": {...}, "line_in_level": "1",
    "vli_volume": "100", "has_line_in": true, "has_headphone_jack": false,
    "trueplay": true, "wireless": false, "internal_speaker_size": -1,
    "memory_mb": 64, "flash_mb": 64, "flash_repartitioned": 0,
    "node_proto_versions": "3", "hta_frame_versions": "7",
    "trueplay_sdk_versions": "6", "audio_tx_ver": "4", "htaudio_tx_ver": "2",
    "tpsdk_ver": "3.9.0", "zgs": {}, "icon_file": "img/icon-ZP120.png",
    "htdocs": "fixtures/htdocs8611"
  }
}
```

Les clés méta (`label`, `description`, `notes`, `fw_gen`) sont ignorées par
`apply_profile` (`_META_KEYS`). Toute clé du bloc `profile` non présente tombe
sur `DEFAULT_CONSTS`.

## Profils disponibles (29)

### Profils GT (capture réelle / donateur) — les 4 historiques

| profil | zp_tag | model | firmware | display | icône | note |
|---|---|---|---|---|---|---|
| `connect_amp` | ZP120 | 17 | 86.10-80260 | 17.2.7 | `icon-ZP120.png` **(servie)** | **défaut** — Connect:Amp donateur (GT ZP120 réel .214) |
| `era_100` | S57 | 49 | 97.1-80312 | 18.8 | `icon-S57.png` *(absente)* | Era 100 GRACELAND (GT Era .132 sur le LAN) |
| `sub` | Sub | 8 | 86.12-83150 | *(fallback base)* | `icon-Sub.png` **(servie)** | Sonos Sub Gen 1 (kit SUB_FIRMWARE §7) |
| `zp90` | ZP90 | 17 | 86.12-83150 | *(fallback base)* | `icon-ZP90.png` **(servie)** | Connect (famille 17 CONNECTX) |

`display_version` absent de `sub`/`zp90` (ces deux profils prédatent la
sentinelle) → `display_version_effective` retombe sur **l'identité de base**
(= `17.2.7` du donor), pas sur la troncature. Les profils « catalogue seul »
ci-dessous posent explicitement `display_version: ""` pour éviter cette fuite
inter-modèles (voir « gaps connus »).

### Profils « catalogue seul » (ajout 23/12) — source unique `MODEL_CATALOG.md` §2

Aucun GT réseau pour ces modèles : chaque valeur vient d'une cellule du
tableau maître §2 (package model, codename, modelNumber retail, plage de
firmes) ou de §5 (icônes). **Rien d'inventé** — les champs sans valeur au
catalogue sont omis et déclarés `GAP` dans les `notes` du profil.

`software_version` = **dernière firme archivée** de la plage §2 (même règle que
`sub`/`zp90`) ; `display_version: ""` → troncature (`98.1` / `86.12`).

| profil | zp_tag | model | codename | produit retail | firmware | icône |
|---|---|---|---|---|---|---|
| `play1` | S1 | 8 | FENWAY | Play:1 | 86.12-83150 | `icon-S1.png` *(rootfs m8, non servie)* |
| `playbar` | S9 | 9 | LIMELIGHT | Playbar | 86.12-83150 | — |
| `play3` | S3 | 12 | FILLMORE | Play:3 | 86.12-83150 | `icon-S3.png` *(rootfs m8, non servie)* |
| `play5` | S6 | 13 | ENCORE | Play:5 (Gen 2) | 86.12-83150 | — (`icon-S5.png` non rattachée) |
| `beam` | S14 | 23 | ELREY/ELRAY | Beam | 98.1-83231 | — |
| `amp` | S16 | 24 | HIDEOUT | Amp | 98.1-83231 | — |
| `move` | S17 | 25 | DHUEZ | Move | 98.1-83231 | — |
| `sonos_one_gen2` | S18 | 26 | TUPELO | Sonos One (Gen 2) | 98.1-83231 | — |
| `arc` | S19 | 27 | APOLLO | Arc | 98.1-83231 | — |
| `arc_sl` | S34 | 27 | APOLLO_X | Arc SL | 98.1-83231 | — |
| `arc_ultra` | S45 | 41 | LASSO | Arc Ultra | 98.1-83231 | — |
| `five` | S24 | 30 | DOMINO | Five | 98.1-83231 | — |
| `sub_gen3` | Sub | 32 | VERTIGO | Sub (Gen 3) | 98.1-83231 | `icon-Sub.png` **(servie)** |
| `roam` | S27 | 33 | MONACO | Roam | 98.1-83231 | — |
| `roam_sl` | S35 | 33 | MONACOSL | Roam SL | 98.1-83231 | — |
| `roam_2` | S54 | 33 | MONACO (sidecar) | Roam 2 | 98.1-83231 | — |
| `beam_gen2` | S31 | 35 | BRAVO | Beam (Gen 2) | 98.1-83231 | — |
| `ray` | S36 | 36 | FURY | Ray | 98.1-83231 | — |
| `era_100_optimo` | S39 | 38 | OPTIMO | Era 100 (rév. OPTIMO) | 98.1-83231 | — |
| `era_300` | S41 | 38 | OPTIMO2 | Era 300 | 98.1-83231 | — |
| `era_100_pro` | S48 | 38 | RAVEN | Era 100 Pro | 98.1-83231 | — |
| `move_2` | S44 | 40 | PRIMA | Move 2 | 98.1-83231 | — |
| `era_100_sl` | S62 | 49 | BAMBINO | Era 100 SL | 98.1-83231 | — |
| `play` | S58 | 51 | MOJAVE | Play | 98.1-83231 | — |
| `beam_ultra` | S59 | 52 | GAMBIT | Beam Ultra | 98.1-83231 | — |

Icônes **servies** = présentes dans `fixtures/htdocs8611/img/` (S5, Sub, ZP120,
ZP90 — MODEL_CATALOG §5). Toutes les autres → `/img/icon-<zp_tag>.png` = 404
jusqu'à pose de l'icône (recette §8 étape 2).

### Modèles du catalogue volontairement NON profilés

| ligne §2 | produit | raison du skip |
|---|---|---|
| 1 `ZP` | ZonePlayer ZP80/ZP100 | modelNumber retail « n.c. » → pas de `zp_tag` GT |
| 5 `LINK` | ZoneBridge ZB100 / Bridge BR100 | pont réseau, pas un lecteur/enceinte ; tag ambigu (`BR200`/`BR100` vs `ZB100`) ; `icon-ZB100.png` non sur disque |
| 8 `FENWAY` | Play:5 Gen 1 | modelNumber « n.c. » (seul S1 = Play:1 est énoncé) |
| 16 `WEMBLEY` | Connect:Amp Gen 1 (ZP120) | identité retail **doublon** de `connect_amp` (même zp_tag/display) ; §9 marque le rattachement archive 16↔17 comme « family-observation » peu fiable, le donateur réel portant 17 |
| 20 `ROYALE` | IKEA SYMFONISK | ligne contradictoire en son interne : le codename ROYALE est à la fois « SYMFONISK Bookshelf G1 (S21) » et, via l'énum app, « Play:1 » ; 3 produits (Play:1 / Table lamp / Bookshelf) partagent le package 20, aucune icône, `display_name` unique non déterminable |
| 21 `BOOTLEG` | Sonos One (Gen 1) | modelNumber « n.c. (S13 ? — non corrélé) » |
| 22 `PARAMOUNT` | Connect | modelNumber « n.c. » ; le produit « Connect » est déjà couvert par `zp90` (ZP90) |
| 28 `CHAPLIN`/`KAPITAL` | One SL | modelNumber « n.c. (S22/S23 ?) » |
| 29 `NEPTUNE` | Port | modelNumber « n.c. (S26 ?) » |
| 31 `TRIDENT`, 34, 37, 42, 46 `PALLAS` | — | produit « n.c. » / flags génériques / non identifié |
| 2, 3, 4, 6, 7, 10, 11, 15 | CR100, contrôleurs era, desktop `.exe`/`.dmg`, iOS/Android, image usine | contrôleurs et outils — hors périmètre « enceinte/lecteur retail » |
| 0, 18/19, 39, 43, 44, 45, 47/48, 50, 53, 54-80 | — | sondes synthétiques, réservés, ou manifests sans paquet firmware préservé |
| §4 (`GOLDENEYE`, `WOW*`, `GRAVITY`, `LOTUS`, `DUKE`, `PLUS`, `ROUND_HOUSE`) | One SL, SYMFONISK refresh, Sub Mini, Sub 4, Ace, Amp Multi, Ace Ultra | **aucun `package_model`** ni modelNumber au catalogue (« aucun firmware archivé sous ce nom ») → `model` (int) non déterminable |
| 35 `BRAVO` | Beam SL | aucun modelNumber énoncé (seul S31 l'est) |

## Utilisation

```sh
# profil explicite (écrase la clé 'profile' du fichier d'identité)
PYTHONPATH=src python3 -m sonosvm serve --identity identities/donor.json --profile era_100 ...
# ou via la clé "profile" du JSON d'identité ; défaut = connect_amp
PYTHONPATH=src python3 -m sonosvm serve --identity identities/donor.json ...   # → connect_amp
```

## Ajouter un modèle

1. Copier `profiles/connect_amp.json` → `profiles/<nouveau>.json`.
2. Renseigner les champs d'identité **depuis une GT réelle** (capture d'un vrai
   Sonos de ce modèle). Le squelette des ~35 champs d'identité + ~15
   constantes par modèle est documenté dans **`MODEL_CATALOG.md` §6.3**
   (54 n° de modèle 0-53, 31 identifiés retail, 37 firmes préservées, 6 icônes).
   **Sans GT réseau**, la source autorisée est la seule ligne §2 du tableau
   maître : `model` (package model), `zp_tag` (modelNumber retail),
   `display_name` (produit), `software_version` (dernière firme archivée de la
   plage), `fw_gen` (major de cette firme), `icon_file` (§5) — c'est la recette
   appliquée aux 25 profils « catalogue seul » (voir plus haut).
3. **Ne rien inventer** : les champs inconnus restent vides/`null` (fallback
   sur l'identité de base ou `DEFAULT_CONSTS`) — mieux vaut un trou assumé qu'une
   fausse valeur (cf. notes `connect_amp.json` : GAP `amp_on_time`, GAP
   `infohash`). Chaque GAP est listé dans les `notes` du profil avec la ligne
   §2 citée.
4. Ajouter/ajuster le bloc `profile` (icône, device_features, capabilities).
5. Pinner dans `tests/test_profiles.py` (entrée `EXPECTED`) — `test_no_untested_profile`
   échoue si un JSON de `profiles/` n'y est pas.

## displayVersion

`identity.display_version` (champ explicite) sinon `display_version_effective`
(troncature/dérivation). Rendu dans le device description (`<displayVersion>`,
forme COURTE — ex. Connect:Amp « 17.2.7 », pas le fw complet « 86.10-80260 »)
et via le token `DISPLAY_VERSION` des templates. C'est le champ que la app /
HA affiche comme « Micrologiciel » court.

**Sentinelle `""`** : un profil sans GT court posé `"display_version": ""`
force la troncature de `software_version` (`98.1-83231` → `98.1`) au lieu de
laisser passer la valeur du fichier d'identité. Utile parce que `resolve_identity`
ne remplace que les champs **définis** par le profil : sans cette sentinelle, un
profil « Beam » lancé sur `identities/donor.json` annoncerait le `17.2.7` du
Connect:Amp. `sub`/`zp90` (antérieurs) ne la posent pas.

⚠️ La troncature n'est pas la formule réelle : l'Era GT annonce `18.8` pour un
fw `97.1-80312`. C'est un repli documenté, pas une valeur correcte.

## Tests

`tests/test_profiles.py` (offline, `python3 tests/test_profiles.py`) — pinné :
- `list_profiles()` ⊇ les 29 profils d'`EXPECTED` + `DEFAULT_PROFILE` ;
- **aucun profil orphelin** : tout JSON de `profiles/` doit être pinné ;
- champs clés par profil (zp_tag, model, software_version, display quand
  explicite) ;
- **priorité R1** : `era_100` imposé sur une base donor connect_amp → S57/49/97.1
  (override prouvé) ;
- `Device` se construit pour chaque profil ;
- méta `label` + `fw_gen` présentes ;
- **garde-fous « n'invente rien »** (`test_profile_shape`) : aucune clé de haut
  niveau hors champs `Identity`/méta/`profile` (une faute de frappe serait
  sinon ignorée en silence par `apply_profile`) ; `fw_gen` == major de
  `software_version` ; chaque profil cite `MODEL_CATALOG` dans ses `notes` ;
  `display_version: ""` → troncature effective.

Inclus dans `run_all.sh`.

## gaps connus (assumés, pas des bugs)

- **Profils « catalogue seul » (25)** : capabilities / device_features / color /
  speaker_settings / audio_input / ZGS / mémoire-flash restent au fallback
  `DEFAULT_CONSTS` (Connect:Amp) — §6.2 les dit « intégralement par modèle » et
  le catalogue ne les donne pas par modèle. `submodel`, `revision`, `series_id`,
  `hw_version(+str)`, `features`, `extra_version`, `ns_version`, versions
  mini/legacy, `sw_generation`, `amp_on_time`, `retail_mode`, `variant` : idem.
- **Icônes** : seule `icon-Sub.png` est servie parmi les nouveaux profils
  (`sub_gen3`) ; `icon-S1.png`/`icon-S3.png` existent dans les rootfs m8 mais
  pas dans `fixtures/htdocs8611/img` ; les 21 autres modèles n'ont **aucune**
  icône au catalogue (§5) → 404 jusqu'à pose.
- **`sub`/`zp90`** : `display_version` non posé → reprise de la valeur du
  fichier d'identité (donor `17.2.7`), contrairement aux profils catalogue.
- **`infohash`** : pas de formule connue → identité donateur/vide (cf.
  INFOHASH_*.md).
- **`connect_amp`** : `amp_on_time=0` (donor) alors que le GT .214 annonce 425 —
  compteur runtime, byte-identité des épingles préservée (note du profil).
- **Clés RSA** : récupérées pour les packages 1, 8, 9, 12, 16, 17, 26 ; manquantes
  pour les autres (§7) — n'affecte que l'oracle QEMU, pas l'émulation protocole.

---

## Refactor prévu (23/12, suggestion user) : endpoints pilotés par le profil JSON

**Idée user** : « Pour les chemins spécifiques [Connect:Amp], il faudrait pas qu'ils
soient intégrés dans le profil JSON plutôt ? Comme ça juste la config dit quels
endpoints sont dispo ou pas. »

### Constat actuel (hardcodé dans `device.py`)

Certains endpoints/champs sont spécifiques Connect:Amp et **non pilotés par le profil**
(`SUB_FIRMWARE.md` §7, lignes indicatives) :
- `audio_input_name` / `audio_input_icon` (:136-137) ;
- `line_in_level_*` (:138-139) ;
- `eq_ext` (:74) — `{SpeakerSize, SubGain, SubCrossover, SubPolarity, SubEnable, BondedState}` ;
- `GetHeadphoneConnected` (:608-612).

Un Sub (ou tout produit sans line-in / EQ avancé / jack) n'a rien de tout ça → ces
chemins doivent **disparaître ou se taire** selon le modèle.

### Cible du refactor

Le bloc `profile` du JSON d'identité déclare **quels endpoints/constantes sont dispo** ;
`device.py` les lit via `pget(idn, …)` au lieu de hardcoder. `DEFAULT_CONSTS`
(`profiles.py`) contient déjà des clés utiles : `has_line_in`, `has_headphone_jack`,
`audio_input` (`{name, icon}`), `line_in_level`, `vli_volume` → le refactor consiste
surtout à **câbler `device.py` sur ces clés** + poser les valeurs par modèle
(`connect_amp` : line-in/EQ/jack oui ; `sub`/`sub_gen3`/players simples : non).

### Esquisse du schéma JSON

```jsonc
"profile": {
  "has_line_in": true,            // → endpoints line_in_level_* + AudioIn/VLI
  "has_headphone_jack": false,    // → GetHeadphoneConnected
  "audio_input": {"name": "Audio Component", "icon": "AudioComponent"},
  "line_in_level": "1",
  "eq_ext": true,                 // → SpeakerSize/SubGain/… (amp) vs vide (Sub)
  "bonded_sub": false             // sémantique bonding Sub (SUB_FIRMWARE §7 — inconnu)
}
```

Champs absents → fallback `DEFAULT_CONSTS` (priorité R1 inchangée : profil > identité > défaut).

### Avantage

- « juste la config dit quels endpoints sont dispo » → ajouter un modèle = poser son
  profil JSON, zéro modif `device.py` ;
- supprime les chemins Connect:Amp qui fuient sur les autres modèles (ex. un Sub qui
  annoncerait line-in/EQ/jack) ;
- cohérent avec « n'invente rien » : un modèle sans GT pose `has_*: false` / omet les
  clés (trou assumé) plutôt que d'hériter des défauts Connect:Amp.

### Contraintes / blocages

- **Tests offline** : `test_profiles.py` construit `Device` par profil → vérifier que
  chaque profil rend les bons endpoints (line-in absent pour `sub`, etc.).
- **PAS de restart serve** sans feu vert user (pid 1723239 tourne ; perte du groupe) →
  refactor testé offline, déploiement différé.
- **Sémantique bonding Sub** (`SUB_FIRMWARE.md` §7) = inconnue → ne pas inventer ;
  poser un trou déclaré si le profil Sub doit refléter le bonding.
- Chantier distinct du RE TuneIn / local-association (fichiers `device.py`/`profiles.py`/
  `tests` — pas de conflit).