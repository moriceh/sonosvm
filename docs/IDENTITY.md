# Identité des zone players sonosvm — fichier indépendant

Date : 2026-12-22. Décision user : **utiliser l'identité donateur pour les premiers tests**
(être sûr que ce n'est pas l'authentification le souci), mais **dans un fichier indépendant**,
car de fausses identités seront utilisées par la suite.

## Principe

- Le **code** (`src/sonosvm/identity.py`) ne contient **aucune identité réelle** : les valeurs
  par défaut du dataclass `Identity` sont un **placeholder neutre déterministe** (MAC
  localement administrée `02:00:00:00:00:01`, serial/uuid dérivés, household factice
  `Sonos_000…0`, `zone_name` « SonosVM », host `127.0.0.1`). Les tests unitaires tournent
  donc sans jamais porter d'identité donateur.
- Chaque **identité** (donateur, fausse, future) vit dans un **fichier JSON indépendant**,
  chargé via `Identity.load(path)` ou `sonosvm serve --identity <fichier>`.
- Les paramètres **génériques de modèle** (model/submodel/series_id/zp_tag/version logicielle/
  features) restent des défauts du dataclass : ils décrivent le modèle émulé, pas l'appareil.

## Emplacements

| fichier | contenu | git |
|---|---|---|
| `sonosvm/identities/donor.json` | identité donateur complète (Connect:Amp model 17, household réel) | **ignoré** (gitignore `sonosvm/identities/`), dir 700 / fichier 600 |
| `sonosvm/identities/<autre>.json` | fausses identités (MAC `02:…` localement administrée) | ignoré |
| `/tmp/*.json` | identités jetables des tests loopback (`02:AA…`/`02:BB…`) | hors repo |

⚠️ `sonosvm serve --identity <fichier>` **réécrit** le fichier au démarrage (`boot_seq` + 1,
`host` runtime, `Identity.save` avec chmod 600) ; les clés hors dataclass (`source`/`note`/
`dcofs`) sont **préservées**. Ne pas pointer un fichier en lecture seule.

## Format d'un fichier d'identité

JSON plat = champs du dataclass `Identity` (voir `identity.py`). Les clés inconnues sont
ignorées ; `note`, `source` et `dcofs` sont écartées au chargement. Champs principaux :
`mac`, `serial`, `uuid` (dérivé `RINCON_<MAC-hex-maj>01400` si vide), `model`, `submodel`,
`zone_name`, `display_name`, `household_id`, `muse_household_id`, `location_id`,
`software_version`, `sw_generation`, `zp_tag`, `host`, `port`, `features` (liste → tuple).

Exemple **faux** (aucune identité réelle — celui des tests loopback) :

```json
{"mac": "02:AA:00:00:00:0A", "uuid": "RINCON_02AA0000000A01400",
 "serial": "TESTAA000000A", "zone_name": "Salon VM", "port": 1410}
```

## Utilisation

```sh
# Identité donateur (premiers tests — authentification réelle)
python3 -m sonosvm serve --identity identities/donor.json --discovery lo …

# Fausse identité jetable
python3 -c "import sys; sys.path.insert(0, 'src'); \
from sonosvm.identity import Identity; Identity.fresh().save('/tmp/fake.json')"
```

`Identity.fresh()` génère une identité **fausse** aléatoire (MAC localement administrée,
serial/uuid dérivés) ; `Identity.fresh(zone_name=…, **overrides)` accepte des surcharges
(model, sw_generation, zp_tag…) pour cibler un autre modèle d'appareil.

## Sécurité (règles dures)

- **Jamais committer** un fichier d'identité (mac/serial/hhid/location = identité de
  l'appareil) ; `sonosvm/identities/` est gitignoré, fichiers en 600.
- L'identité donateur comprend le household réel (hhid), le `location_id` et le nom de
  pièce : ils ne doivent apparaître **nulle part** dans les docs commités ni les tests.
- Le certificat X.509 donateur (valide 2026-11-07 → 2027-05-25, clé chiffrée) est une
  **autre** pièce : `cert_recovered/` à la racine du dépôt (gitignoré, 600) — voir
  `docs/DEVICE_CERT.md`.
- Note historique : l'ancien `fixtures/identity.json` (serial/MAC/uuid donateur) était
  tracké par git — supprimé ; le hhid donateur reste présent dans l'**historique** git
  (anciens défauts de `identity.py`, `docs/PROTOCOL.md`) : purge de l'historique =
  décision user distincte.

## Tests

- `test_wire.py` : identité **neutre** par défaut ; l'assertion du nom d'instance mDNS est
  désormais calculée dynamiquement depuis `idn.mac` (plus de MAC donateur codée en dur).
- `test_app_loopback.py` / `test_group_two_instances.py` : fausses identités via fichiers
  JSON jetables (`/tmp`) — inchangé.
- Critère inchangé : 4 tests ALL GREEN (`tests/run_all.sh`).