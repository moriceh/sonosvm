# FINAL_REVIEW_SECURITY.md — Audit sécurité & hygiène du dépôt « Sonos RE »

| | |
|---|---|
| Date | 2026-12-22 ~21:35 |
| Dépôt | `<repo>` — branche `master`, HEAD `7e751ef` (89 commits, 114 fichiers trackés) |
| Périmètre | Données sensibles + hygiène (gitignore, permissions, historique, tests) |
| Méthode | `git grep -nIE` sur fichiers trackés ; **comparaison de membership** des valeurs contre `sonosvm/identities/donor.json` (gitignoré) pour distinguer VALEUR RÉELLE vs FAUX NEUTRE — sans jamais afficher la valeur ; scan intégral des 89 arbres (`git rev-list --all` × `git grep -lF`) ; pickaxe `git log -S` / `-G` |
| Contraintes respectées | Lecture seule (seul ce fichier créé) ; aucun commit ; aucun fichier existant modifié (`git status` confirmé) ; serveur LAN (pid 1643172) intact, aucune sonde réseau vers .43/.132/.214/.2/.126 ; `/tmp/sonosvm_lan.log`, `/tmp/logcat_sonos.log`, `/tmp/era_ws_events_raw.json`, `/tmp/elr_out_ssdp.txt` **non lus** (noms seulement) ; binaires anacapad/apk_jadx non exécutés |

> **Toutes les valeurs sensibles sont REDACTÉES** dans ce rapport (positions + noms de motifs uniquement). Jetons : `[HHID-DONOR]`, `[HHID-MUSE-DONOR]`, `[LOCATIONID-DONOR]`, `[AUID]`, `[SERIAL-DONOR]`, `[MAC-DONOR]`, `[APIKEY]`, `[JWT]`.

---

## 1. Verdict global

### ⚠️ RISQUES À LISTER — le dépôt n'est PAS « SÛR »

Le dépôt **contient des secrets réels du donateur dans des fichiers TRACKÉS à HEAD**, et l'**intégralité de l'historique (89/89 commits)** en contient également.

**Critiques (à traiter) :**

1. **`tools/interop/interop4.py` et `tools/interop/it_tls2.py` (TRACKÉS, présents à HEAD)** embarquent les **vraies** valeurs donateur : `household_id` `[HHID-DONOR]`, `muse_household_id` `[HHID-MUSE-DONOR]`, `location_id` `[LOCATIONID-DONOR]`. Ces valeurs sont **identiques** à celles de `sonosvm/identities/donor.json` (gitignoré) — le suivi de ces deux scripts **contourne le gitignore** des identités.
2. **Historique** : valeurs réelles dans **89/89 commits** (voir §5). La purge d'historique est une **décision user EN ATTENTE**.
3. **`sonosvm/docs/DEVICE_CERT.md` (untracked)** : contient le `[HHID-DONOR]` réel (ligne 65) et l'`[AUID]` réel (ligne 69) — **ne jamais committer en l'état**.

**Secondaires (hors motifs mission, à juger par l'user) :** identifiants matériel donateur réels (`[SERIAL-DONOR]`, `[MAC-DONOR]`) dans des fichiers trackés (voir §4).

**Ce qui est CONFORME / propre :** aucune clé API `[APIKEY]`, aucun JWT `eyJ…`, aucune `WEPKey`, aucune clé privée `-----BEGIN … PRIVATE KEY`, aucun email utilisateur dans les fichiers trackés ni dans l'historique ; les valeurs `Sonos_…`/`lc_…` de `identity.py`/`test_websocket.py` sont des **faux neutres** (confirmés ≠ donateur) ; tous les hits « Bearer » sont des chaînes de challenge `wwwAuthenticate` (pas de jeton) ; permissions `identities/` et sondes `/tmp` conformes ; `compileall` OK ; **4 suites de tests vertes** ; aucun fichier sensible tracké par erreur.

---

## 2. Hits par motif — fichiers TRACKÉES à HEAD (`7e751ef`)

Légende qualification : **RÉEL** = identique à une valeur de `donor.json` (secret) · **FAUX** = faux neutre ≠ donateur · **BÉNIN** = faux positif de forme / contexte non sensible.

| Motif (mandat) | Position(s) `fichier:ligne` | Qualification | Note |
|---|---|---|---|
| **HHID muse** `Sonos_[A-Za-z0-9]+\.[A-Za-z0-9]+` | `tools/interop/interop4.py:15` | **RÉEL** `[HHID-MUSE-DONOR]` | `muse_household_id` |
| | `tools/interop/it_tls2.py:27` | **RÉEL** `[HHID-MUSE-DONOR]` | `muse_household_id` |
| | `sonosvm/src/sonosvm/identity.py:42` | FAUX | commentaire « neutral fake — donor: identities/donor.json » |
| | `sonosvm/tests/test_websocket.py:122` | FAUX | `hh` du répondeur de test |
| **HHID nu** `Sonos_[A-Za-z0-9]{20,}` | `tools/interop/interop4.py:14` | **RÉEL** `[HHID-DONOR]` | `household_id` |
| | `tools/interop/interop4.py:15` | **RÉEL** `[HHID-MUSE-DONOR]` | (muse aussi ≥20 car.) |
| | `tools/interop/it_tls2.py:26` | **RÉEL** `[HHID-DONOR]` | `household_id` |
| | `tools/interop/it_tls2.py:27` | **RÉEL** `[HHID-MUSE-DONOR]` | `muse_household_id` |
| | `sonosvm/src/sonosvm/identity.py:41` | FAUX | `household_id` neutre |
| | `sonosvm/src/sonosvm/identity.py:42` | FAUX | `muse_household_id` neutre |
| **locationId** `lc_[0-9a-f]{8,}` | `tools/interop/interop4.py:16` | **RÉEL** `[LOCATIONID-DONOR]` | `location_id` |
| | `tools/interop/it_tls2.py:28` | **RÉEL** `[LOCATIONID-DONOR]` | `location_id` |
| | `sonosvm/src/sonosvm/identity.py:45` | FAUX | `location_id` neutre |
| **clé API foyer** (`[APIKEY]`, préfixe du mandat) | — | **AUCUN hit** | absent des trackés **et** de l'historique (pickaxe `-S` vide) |
| **JWT** `eyJ…` / `Bearer <jeton>` | — | **AUCUN jeton** | sous-chaîne `eyJ` absente (trackés + historique + docs untracked) |
| **`Bearer `** (occurrences) | `sonosvm/tests/test_websocket.py:178` | BÉNIN | commentaire (« challenge Bearer wwwAuthenticate ») |
| | `sonosvm/tests/test_websocket.py:539` | BÉNIN | assertion = chaîne challenge `wwwAuthenticate: "Bearer realm=…,error=…"` (format HTTP standard, **pas de jeton**) |
| | `sonosvm/src/sonosvm/httpd.py:669` | BÉNIN | code VM construisant la même chaîne challenge `wwwAuthenticate` |
| **auid** (`[AUID]`) | — | **AUCUN hit tracké** | présent **uniquement** dans `DEVICE_CERT.md:69` (untracked — voir §3) |
| **WEPKey** (`[WEPKEY]`) | — | **AUCUN hit** | absent (trackés + historique) |
| **clé privée** `-----BEGIN [A-Z ]*PRIVATE KEY` | — | **AUCUN hit tracké** | les `*.pem` réels (donor-key/factory-key/certB) sont dans `cert_recovered/` (gitignoré, 600) |
| **email** | `sonosvm/docs/HWMESSAGELIB.md:16` | BÉNIN | chaîne toolchain `GCC: (crosstool-NG … ) 5.2.0` (section `.comment` du binaire donateur) — **pas** l'email utilisateur |
| **`authorization`** (occurrences) | `fixtures/htdocs8604/xml/SystemProperties1.xml:65,236,238` + `htdocs8611/…:65,236,238` | BÉNIN | noms d'arguments SCPD (`A_ARG_TYPE_AuthorizationCode`, `OAuthDeviceID`…) |
| | `sonosvm/src/sonosvm/device.py:938` | BÉNIN | code (`x.get("AuthorizationCode", "")`) |
| | `sonosvm/src/sonosvm/httpd.py:213,256,689` | BÉNIN | commentaires décrivant le champ `authorization (JWT)` — **aucune valeur** ; « Le JWT authorization n'est PAS validé … et jamais stocké » |
| | `sonosvm/tests/test_websocket.py:693` | BÉNIN | commentaire (« authorization user », sonde ZP120) |
| | `sonosvm/tests/test_wire.py:802` | BÉNIN | valeur de test factice (`"AuthorizationCode": "auth"`) |

> **UUID `RINCON_*`** (ex. `test_websocket.py` FAKE1/FAKE2, `PROTOCOL.md:21`) : **non signalés** — explicitement non-secrets (membres fictifs / UUID donateur déjà documentés), conformément au mandat.

---

## 3. Hits UNTRACKED (docs en attente de décision + dossiers)

### 3.1 Docs `.md` untracked — 10 fichiers (décision user en attente)

| Fichier | Motif | Position | Qualification |
|---|---|---|---|
| **`DEVICE_CERT.md`** | HHID nu | **:65** (`urn:sonos:hhid:Sonos_…`) | **RÉEL** `[HHID-DONOR]` (len 32, identique donateur) — SAN du certificat donateur |
| **`DEVICE_CERT.md`** | auid | **:69** (`urn:sonos:auid:…`) | **RÉEL** `[AUID]` — + `urn:sonos:user:…`, `urn:sonos:device:…`, serial, hostnames donateur |
| `ENDPOINT_LIVE_REVIEW.md` | `Bearer ` | :294, :431 | **FAUX POSITIF** — documentation de la réponse d'erreur `wwwAuthenticate: "Bearer realm=…"` (challenge HTTP, pas de jeton) |
| `API_V1.md`, `APP_ADD_FLOW.md`, `APP_DEVICE_CONTRACT.md`, `ENDPOINT_REVIEW_STATIC.md`, `GROUPING.md`, `JOIN_FLOW_RE.md`, `MED2_SCPD_GAP.md`, `WS_EVENTS_CONFORMANCE.md` | — | — | **aucun motif sensible** (apikey/eyJ/lc_/auid/WEPKey/email/clé : 0 hit) |

### 3.2 Dossiers untracked non ignorés — scan motifs

| Dossier | Taille | Scan motifs sensibles mission |
|---|---|---|
| `upd_re/` | 37 M | **0 hit** (`[APIKEY]`, auid, WEPKey, `Sonos_…{20,}`, `lc_…`, `eyJ…`) — contient rootfs/sections + scripts RE (`decrypt_upd.py`, `parse_upd.py`, `recover_model17_key.py`) non audités au-delà des motifs mission |
| `apk_jadx/` (292 M), `jadx/` (78 M), `apk_work/` (77 M, `base.apk`), `*.apkm` (134 M) | ~481 M | **non scrutés en profondeur** (volumineux + untrusted) — source APK décompilée : contiennent **par nature** la clé API intégrée à l'app (`[APIKEY]`, d'où elle provient) ; à gitignorer (voir §6), pas à committer |

---

## 4. Hits SECONDAIRES hors motifs mission — identifiants donateur réels (TRACKÉS)

Découverts via comparaison membership des autres champs de `donor.json` (hors liste de motifs du mandat — **à juger par l'user**) :

| Champ donateur | Position(s) | Contexte |
|---|---|---|
| `[SERIAL-DONOR]` (len 13) | `sonosvm/docs/PROTOCOL.md:21` ; `sonosvm/src/sonosvm/httpd.py:935` | doc protocole (netstartd/MDP) + commentaire code (« serial identité donateur = … → suffixe G ») |
| `[MAC-DONOR]` (len 17) | `sonosvm/docs/PROTOCOL.md:21` ; `PROTOCOL.md:390` ; `sonosvm/docs/UPD_FORMAT.md:285` | doc protocole + doc format UPD (« MDP1 model=17, MAC … ») |
| `infohash` | — | `donor.json` → champ **vide** ; aucune fuite |

> `UPD_FORMAT.md` évoque la « clé de déchiffrement par modèle » **mais ne contient aucune valeur de clé** (renvoie vers `upd_re/recover_model17_key.py`) — conforme. Chaînes hex ≥24 car. présentes dans docs RE (`ANACAPAD_RUNTIME.md`, `REA_FINDINGS.md`, `HWPTP_*.md`, `PROTOCOL.md:598`) : **aucune** ne correspond aux motifs secrets mission (WEPKey/clés absents) — présumées CRC/hashes/adresses, non auditées une à une.

---

## 5. Historique git — quantification (purge = décision user EN ATTENTE)

Commandes du mandat :
- `git log --oneline -25` → HEAD `7e751ef` … `53367d0` (89 commits au total).
- `git log -S "<préfixe clé API [APIKEY]>" --oneline` → **VIDE** (clé API jamais dans l'historique).
- `git log -G "Sonos_[A-Za-z0-9]{25}" --oneline` → `b7e8f8b`, `64be117`, `8637ce9`, `1895620`, `10ee158` (commits ayant **modifié** des lignes à ce motif).
- `git log -G "lc_[0-9a-f]{8,}" --oneline` → mêmes 5 commits.
- Pickaxe complémentaire : `git log -S "eyJ"`, `-S "<auid>"`, `-S "<WEPKey>"` → **tous VIDES** (jamais dans l'historique).

**Scan intégral des arbres** (`git grep -lF` des 3 valeurs réelles donateur sur `git rev-list --all`) :

| Métrique | Valeur |
|---|---|
| Commits contenant une valeur RÉELLE donateur | **89 / 89** |
| Entrées `rev:path` | 638 |
| Plus récent concerné | `7e751ef` (HEAD) |
| Plus ancien concerné | `10ee158` (commit initial sonosvm) |

**Par fichier (entrées = commits × valeurs) :**

| Fichier | Entrées | Commits | Statut à HEAD |
|---|---|---|---|
| `tools/interop/interop4.py` | 195 | 65 (depuis `8637ce9`) | **RÉEL — encore présent** |
| `tools/interop/it_tls2.py` | 195 | 65 (depuis `8637ce9`) | **RÉEL — encore présent** |
| `sonosvm/src/sonosvm/identity.py` | 162 | 54 (`10ee158`→`64be117^`) | **FAUX** depuis le refactor `64be117` (« identité donateur → fichier indépendant gitignoré ») |
| `sonosvm/docs/PROTOCOL.md` | 86 | 43 (historique) | HHID/muse/locationId **retirés** à HEAD ; mais `[SERIAL-DONOR]`/`[MAC-DONOR]` **encore présents** (§4) |

**Lecture :** les valeurs réelles ont été introduites au commit initial `10ee158` (identity.py) puis archivées dans `tools/interop/` (`8637ce9`). Le refactor `64be117` a remplacé identity.py par des **faux neutres** + déplacé le réel vers `donor.json` (gitignoré), **mais n'a pas sanitisé `tools/interop/*` ni `PROTOCOL.md`**. Une purge d'historique (`git filter-repo` / `filter-branch`) serait nécessaire pour retirer définitivement `[HHID-DONOR]`/`[HHID-MUSE-DONOR]`/`[LOCATIONID-DONOR]` (+ serial/MAC) des 89 commits.

---

## 6. Couverture `.gitignore` + untracked

`.gitignore` (racine, 22 lignes) — **confirmé IGNORED** via `git check-ignore -v` :

`sonosvm/identities/` · `cert_recovered/` · `donor_jffs2/` · `donor0_jffs2/` · `Connect_amp/` (couvre `Connect_amp/fwdump/`) · `extract/` · `Sonos/` · `tools/qemu/` · `tools/vendor/` · `secrets/` · `*.pem` · `*.bin` · `*.orig` · `*.upd` · `*.squashfs` · `__pycache__/` · `*.pyc` · `.DS_Store` · `sonosvm/fixtures/era100/` · `sonosvm/fixtures/oracle_fw86/`

### ⚠️ NON IGNORÉS (manquants — `git add -A les committerait) :

| Chemin | Taille | Nature |
|---|---|---|
| `apk_jadx/` | 292 M | app décompilée (untrusted) |
| `jadx/` | 78 M | app décompilée (untrusted) |
| `apk_work/` | 77 M | `base.apk` |
| `upd_re/` | 37 M | RE firmware (rootfs, sections, scripts) |
| `com.sonos.acr2_…apkmirror.com.apkm` | 134 M | package app |
| **Total** | **~618 M** | |

→ **Recommandation** : ajouter `apk_jadx/`, `jadx/`, `apk_work/`, `upd_re/`, `*.apkm` au `.gitignore`.

### 6.1 Classification des untracked restants

- **(a) sans risque (docs `.md`, décision user en attente)** : `API_V1.md`, `APP_ADD_FLOW.md`, `APP_DEVICE_CONTRACT.md`, `ENDPOINT_REVIEW_STATIC.md`, `GROUPING.md`, `JOIN_FLOW_RE.md`, `MED2_SCPD_GAP.md`, `WS_EVENTS_CONFORMANCE.md`, `ENDPOINT_LIVE_REVIEW.md` (hits Bearer = faux positifs).
- **(b) CONTIENT DES SECRETS — ne jamais committer** : **`DEVICE_CERT.md`** (`[HHID-DONOR]` réel :65, `[AUID]` réel :69, + identifiants certificat donateur).
- **(c) lourd / volumineux / untrusted** : `apk_jadx/`, `jadx/`, `apk_work/`, `upd_re/`, `*.apkm` (voir §6 — non ignorés).

---

## 7. Permissions (`stat -c "%a %n"`)

| Cible | Attendu | Obtenu | Statut |
|---|---|---|---|
| `sonosvm/identities/` | 700 | **700** | ✅ |
| `sonosvm/identities/donor.json` | 600 | **600** | ✅ |
| `cert_recovered/` (dir) | 700 | **700** | ✅ |
| `cert_recovered/` clés & fichiers sensibles (`donor-key.pem`, `factory-key.pem`, `certB.pem`, `certB.der`, `cert.xml.reconstructed`, `README.md`, `experiment/*` ×8) | 600 | **600** | ✅ |
| `cert_recovered/KEY_RECOVERY.md` | 600 | **664** | ⚠️ écart (group/world-readable) |
| `cert_recovered/tools/` (dir) | 700 | **775** | ⚠️ écart |
| `cert_recovered/tools/extract_xml.py`, `tools/recover_key.py` | 600 | **664** | ⚠️ écart |
| `cert_recovered/experiment/` (dir) | 700 | **775** | ⚠️ écart |
| Sondes `/tmp` — `era_*.py` (17), `zp120_*.py` (2), `grouping_*.py` (2), `elr_*` (30 : scripts `.py` + sorties `.txt`/`.xml` + status) | 600 | **600 (tous)** | ✅ **aucun écart** |

> Sondes `/tmp` listées **sans lecture** (contrainte). Fichiers `/tmp` contenant JWT/email/tokens (`sonosvm_lan.log`, `logcat_sonos.log`, `era_ws_events_raw.json`, `elr_out_ssdp.txt`) : **non lus**, noms seulement.
> → **Recommandation** : `chmod 600 cert_recovered/KEY_RECOVERY.md cert_recovered/tools/*.py` + `chmod 700 cert_recovered/tools cert_recovered/experiment` (écarts mineurs ; `cert_recovered/` est gitignoré, exposition locale seule).

---

## 8. Fichiers sensibles trackés par erreur (mandat §6)

`git ls-files | grep -iE "donor|identit|cert_recovered|fwdump|\.pem$|\.apkm$|logcat"` → **2 résultats** :

- `sonosvm/docs/IDENTITY.md` et `sonosvm/src/sonosvm/identity.py`

**Faux positifs de nom** (collision sur « identit ») : il s'agit du **code et de la doc de GÉNÉRATION d'identité** (valeurs **FAUSSes neutres** à HEAD, voir §2), **pas** du répertoire secrets `sonosvm/identities/` (gitignoré, non tracké).

→ **Aucun fichier sensible réel tracké par erreur** : `donor*`, `cert_recovered*`, `fwdump*`, `*.pem`, `*.apkm`, `logcat*` = tous gitignorés / non trackés. ✅ **CONFORME**.

---

## 9. Hygiène code & tests

- `python3 -m compileall -q sonosvm/src sonosvm/tests` → **exit 0** (syntaxe OK). (`PYTHONPYCACHEPREFIX` redirigé ; `__pycache__/` de toute façon gitignoré.)

| Suite | Lancée depuis `sonosvm/` | Résultat |
|---|---|---|
| `tests/test_wire.py` | `python3 tests/test_wire.py` | **EXIT 0 — « 0 failures »** ✅ |
| `tests/test_hwptp.py` | idem | **EXIT 0 — « TEST HWPTP OK »** (codec protobuf conforme §2.7/§3) ✅ |
| `tests/test_websocket.py` | idem | **EXIT 0 — « ALL OK »** (REST v1, SOAP fw86, GENA) ✅ |
| `tests/test_group_two_instances.py` | idem | **EXIT 0 — « 0 failures »** (groupage 2 instances, ports dynamiques) ✅ |
| `tests/test_app_loopback.py` | **NON LANCÉ** | **interdit** (conflit de ports avec le serve LAN vivant pid 1643172) |

> Les 4 suites sont **vertes** ; aucune n'a sondé le LAN ni n'a impacté le serveur en cours (1400/1443/1843/1900/5353 @ 192.0.2.43 — intacts). `test_group_two_instances` utilise des ports dynamiques localhost.

---

## 10. Recommandations (décisions user en attente)

1. **[CRITIQUE] Sanitiser `tools/interop/interop4.py` + `tools/interop/it_tls2.py`** : remplacer `[HHID-DONOR]`/`[HHID-MUSE-DONOR]`/`[LOCATIONID-DONOR]` réels par des faux neutres (comme `identity.py`), **ou** cesser de les tracker / les gitignorer. Ils sont trackés à HEAD + exposés dans 65 commits.
2. **[DÉCISION USER — EN ATTENTE] Purge d'historique** (`git filter-repo` / `filter-branch`) : **89/89 commits** contiennent valeurs réelles (HHID/muse/locationId + serial/MAC). Le refactor `64be117` a nettoyé `identity.py` mais **pas** `tools/interop/*` ni `PROTOCOL.md`. Sans purge, le secret persiste dans les blobs historiques même si HEAD est corrigé.
3. **[GITIGNORE] Compléter `.gitignore`** : `apk_jadx/`, `jadx/`, `apk_work/`, `upd_re/`, `*.apkm` (~618 M actuellement non ignorés).
4. **[UNTRACKED] `DEVICE_CERT.md`** contient `[HHID-DONOR]` réel + `[AUID]` réel : **ne jamais committer en l'état** — sanitiser ou gitignorer. Les **9 autres docs untracked** (§6.1a) : décision user (commit vs gitignore).
5. **[PERMISSIONS] `cert_recovered/`** : passer `KEY_RECOVERY.md` + `tools/*.py` en 600, `tools/` + `experiment/` en 700 (écarts 664/775 — exposition locale seule, dir gitignoré).
6. **[HORS MOTIFS MISSION] `[SERIAL-DONOR]` / `[MAC-DONOR]`** dans `PROTOCOL.md`, `httpd.py`, `UPD_FORMAT.md` : identifiants matériel donateur réels — l'user juge s'ils doivent être sanitisés (non listés comme secrets par le mandat, à distinguer des UUID `RINCON_*` explicitement non-secrets).
7. **[INFO] Chaînes hex ≥24 car.** dans docs RE (`ANACAPAD_RUNTIME.md`, `REA_FINDINGS.md`, `HWPTP_*.md`, `PROTOCOL.md:598`) : aucune ne matche les motifs secrets mission (WEPKey/clés/HHID absents) — présumées CRC/hashes/adresses, non auditées une à une.

---

*Rapport généré en lecture seule — seul `sonosvm/docs/FINAL_REVIEW_SECURITY.md` a été créé ; aucun fichier existant modifié, aucun commit, serveur LAN intact.*