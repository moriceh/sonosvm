# FINAL_REVIEW_DOCS — Revue de cohérence documentation ↔ code ↔ commits

> Agent de revue **lecture seule**. HEAD analysé : `7e751ef` (master), 22/12/2026 ~21:30 CET.
> Périmètre : `sonosvm/docs/*.md` vs `sonosvm/src/sonosvm/*.py` vs `git log`.
> Méthode : `git cat-file -e` / `git show --stat` sur chaque hash cité ; comptage des actions
> SCPD (`fixtures/htdocs8611/xml/*1.xml`, `<actionList>`) vs dispatchers `device.py` ;
> `strings` (lecture seule, **jamais d'exécution**) sur les deux binaires donateurs ;
> grep/correspondance de branches `httpd.py`. **Aucun réseau** (serveur LAN pid 1643172
> non touché, aucune IP 192.168.1.x sondée). Aucun secret recopié (HHID/clé/JWT/lc_/auid
> masqués par les docs eux-mêmes). Toute affirmation non vérifiable hors-ligne = **À VÉRIFIER**.
>
> **Constat transversal** : la dualité binaire établie ce soir (voir §1) n'est **pas encore
> répercutée** dans la majorité des docs et commentaires — seul le « bloc-cible » PROTOCOL.md,
> la section MED-4, `discovery.py`, l'addendum `ENDPOINT_REVIEW_STATIC.md` et le bloc
> `httpd.py` ~19:15/`1228` sont corrigés. Le reste porte encore des étiquettes `fw 86.11`
> périmées ou ambigües, et attribue à « fw86 » des adresses REA qui viennent du binaire
> **fw34.16-37101** (4,1 Mo).

---

## 0. Références binaires vérifiées (socle de tout le rapport)

`strings -a` (lecture seule) + `sha256sum`/`md5sum`/`ls -la` :

| Fichier | Taille | sha256 (préfixe) | md5 | Version embarquée (strings) | Rôle établi |
|---|---|---|---|---|---|
| `donor_jffs2/anacapad` | 4 125 672 o | `a0b74d8d…` | — | **`34.16-37101`** | ancienne cible REA/Ghidra, étiquetée **à tort** « fw86.11 ». Routes **legacy** uniquement. Porte `mdns_spotify_service.cxx` (littéral unique `CPath=/spotifyzc`) + templates alarmes `0x103xxxxx`. |
| `donor_jffs2/app/install/bin/anacapad` = `donor0_jffs2/app/install/bin/anacapad.orig` | 13 716 120 o | `c146747d…` | `5a8a347c…` | **`86.0-67170-dev-secbuild-20250717`** | **binaire réel du donateur** (upgrade.log : MAJ 30/08/2025, 84.1-63110 → 86.0-67170). Table de routes REST modernes (fichier ~0xb64000-0xb6b000) ; `modifyGroupMembers`/`createGroup`/`setGroupMembers` **exclusifs** ici (0 occurrence dans fw34.16). |
| identité VM | — | — | — | `86.11-82170` | `identity.py:47` `software_version="86.11-82170"` ; extraction éphémère `/tmp/v8611` **disparue** ; métadonnées archivées `sonos-firmware-archive/data/{raw,upd}/86.11-82170-*.json`. |

Vérifications croisées effectuées :
- `transferDeviceRegistration`, `players/{playerId}/info`, `playerId,info,getInfo`,
  `households/{householdId}/players/{playerId}/info` : **présents dans fw86.0 .orig, ABSENTS
  de fw34.16** → la table de routes moderne de `API_V1.md` vient bien du .orig (fw86.0),
  mais `API_V1.md` l'étiquette `fw 86.11-82170` (voir §2, écart A1).
- `CPath=/spotifyzc` : littéral **unique** dans fw34.16 ; dans fw86.0 .orig ce sont deux
  strings **séparées** `CPath` + `/spotifyzc` → cohérent avec la correction `7e751ef` /
  addendum `ENDPOINT_REVIEW_STATIC.md:327`.
- `BecomeGroupCoordinatorAndSource` : présent dans **les deux** binaires (7 occurrences chacun).
  `modifyGroupMembers`/`createGroup`/`setGroupMembers` : **fw86.0 uniquement** (11 vs 0).

**Heuristique de plage d'adresses** (déduite des tailles + confirmation `7e751ef`) : binaire
chargé ~`0x1000000`. fw34.16 (4,1 Mo ≈ 0x400000) → `0x1000000`-`0x1400000` : `FUN_100xxxxx`
et `0x103xxxxx`. fw86.0 (13,7 Mo ≈ 0xD0A000) → jusqu'à ~`0x1D0A000` : `0x105xxxxx`,
`0x10axxxxx`, `0x10bxxxxx`. **Conséquence** : les adresses `0x103xxxxx` / `FUN_100xxxxx`-
`FUN_103xxxxx` citées comme « binaire fw86 » dans les docs viennent en réalité du **fw34.16**.

---

## (a) Références de commits

### Chaîne du soir — **TOUTES EXISTENT** (10/10 confirmées `git cat-file -e`)

| Hash | Date commit | Sujet | Fichiers touchés (vérifiés) |
|---|---|---|---|
| `9e095eb` | 21:02:46 | file L correctifs live (GENA/WS/headers/versions/deviceFeatures) | httpd, device, events |
| `41f14aa` | 21:05:50 | MED-1 `call` upnp* unifié WS+REST → SOAP :1400 | `httpd.py`, `test_websocket.py` |
| `56d353a` | 21:08:39 | MED-5 table SSDP 23 ST + format M-SEARCH | `discovery.py`, `identity.py`, `test_wire.py` |
| `4103f77` | 21:11:57 | MED-2 G1 AVT 26 + ZGT 3 + CheckForUpdate SOAP | `device.py`, `test_wire.py` |
| `c9afce7` | 21:14:47 | MED-2 G2 RC 17 + VLI 5 | `device.py`, `test_wire.py` |
| `a4a58cf` | 21:18:40 | MED-2 G3 AC 16 + AI 6 + MS 3 + QPlay 1 | `device.py`, `test_wire.py` |
| `dcc122d` | 21:20:54 | MED-2 G4 CD 12 + SystemProperties 14 | `device.py`, `test_wire.py` |
| `6ffa7b3` | 21:23:25 | MED-4 mDNS `_spotify-connect._tcp` | `PROTOCOL.md`, `discovery.py`, `test_wire.py` |
| `314f565` | 21:27:13 | MED-6 PUT `players/{pid}/devices/transfer` | `httpd.py` |
| `7e751ef` | 21:27:51 | docs : correction provenance binaire + section MED-6 | `PROTOCOL.md`, `discovery.py` |

**Confirmation demandée** : les 10 commits de la chaîne du soir existent tous et touchent les
fichiers revendiqués par les docs. ✓

### Autres hashes cités dans les docs — **tous existent**

`d6a3e20`, `1ea7cbb`, `3973c75`, `13f7371`, `8108884`, `a4c730b`, `4754c4c`, `0bf6772`,
`8dda69b`, `3079aa0`, `8670f45` (PROTOCOL.md:270), `63c4094` (PROTOCOL.md:490), `03a7532`
(PROTOCOL.md:619), `4c4c6dd` (PROTOCOL.md:620), `c6bf52b` (PROTOCOL.md:620), `924d7c5`
(PROTOCOL.md:796/808), `ae6dbea` (PROTOCOL.md:806), `b104193` (PROTOCOL.md:807), `8743c28`
(PROTOCOL.md:875/877/919), `5da435d` (HWPTP_SCHEMA.md:480), `2153cf7`
(HWPTP_TRANSPORT_VERIFY.md:4) — **chacun vérifié `git cat-file -e` OK** et cohérent avec
l'affirmation du doc (sujets de commit concordants).

### Hash **manquant** / non-git

- `a2fa41fccbcb226a6` : cité dans **MEMORY.md** (« REA join-flow a2fa41fccbcb226a6 »), **absent
  de tout `sonosvm/docs/*.md`** (grep : 0 occurrence). Ce n'est **pas** un hash git (`git
  cat-file -e` → MISSING) ; c'est un **identifiant de session/artefact REA**. → Pas un écart
  doc, mais à ne pas confondre avec un commit.
- Faux positifs (ceilures/offsets **décimaux**, pas des hashes) : `4304912`, `4796778`
  (offsets UPD_FORMAT.md:72/111), `1631876`/`1643172` (pid serveur), `1032191` (constante
  `swGen` APP_DEVICE_CONTRACT.md:300), `9801400` (port :1400), `3600000` (valeur). Aucun n'est
  référencé comme commit.

### Écarts de référence (a)

| # | file:line | Doc affirme | Réalité git/code | Gravité |
|---|---|---|---|---|
| A1 | `docs/API_V1.md:472` | « MEMORY.md — état session sonosvm (HEAD `3079aa0`…) » comme HEAD courant | HEAD courant = `7e751ef` ; `3079aa0` est un commit ancien (répondeur WS). Marker historique acceptable mais trompeur sans date. | Faible |
| A2 | message de commit `6ffa7b3` | « mdns_spotify_service.cxx (anacapad **fw86.11**) » | Le module vient du binaire **fw34.16-37101** (4,1 Mo) ; l'addendum `ENDPOINT_REVIEW_STATIC.md:327` corrige, mais le **message de commit immuable** propage `fw86.11`. | Faible (historique non modifiable ; la correction vit dans les docs) |

---

## (b) Étiquettes binaires périmées / ambiguës

`grep -rEn '86\.11|fw ?34|34\.16|fw86\.0|86\.0-67170'` sur `docs/` + `src/`.
**Exceptions (déjà corrigées ce soir — NON signalées)** : `httpd.py:129-135` (bloc 19:15,
reconnait explicitement la dualité), `httpd.py:1228` (`fw86.0 .orig c146747d` — correct),
`discovery.py:334-368` et `:439-443` (requalifiés fw34.16/fw86.0 par `7e751ef`),
`PROTOCOL.md` bloc-cible + section MED-4 (`7e751ef`), `ENDPOINT_REVIEW_STATIC.md:327/329/336`
(addendum). Uses **corrects** (identité VM / appareils réels) : `identity.py:47`,
`ENDPOINT_LIVE_REVIEW.md:9` (VM 86.11-82170), `:10` (ZP120 86.10-80260), `PROTOCOL.md:919`
(.214 fw 86.10), `MED2_SCPD_GAP.md:270` (ZP120 fw86.10), `FIRMWARE_ENCRYPTION.md:3/5/47/69/137`
(distingue échantillon 34.16 vs rootfs 86.0-67170).

### B1 — « donateur / anacapad.orig = fw 86.11 » (périmé : c'est fw86.0-67170)

| # | file:line | Texte actuel | Correction suggérée (SANS l'appliquer) | Gravité |
|---|---|---|---|---|
| B1 | `docs/API_V1.md:1` | « Schéma REST `/api/v1` et protocole WS du **donateur fw 86.11** » | « … du donateur **fw86.0-67170** (`anacapad.orig`) » | **Élevée** (titre du doc de référence REST) |
| B2 | `docs/API_V1.md:3` | « analyse statique de `anacapad.orig` (13,7 Mo, md5 `5a8a347c`, **fw 86.11-82170**) » | md5 `5a8a347c` + 13,7 Mo == `anacapad.orig` == **fw86.0-67170-dev-secbuild-20250717** (strings). Remplacer « fw 86.11-82170 » → « fw86.0-67170 ». | **Élevée** |
| B3 | `docs/API_V1.md:92,212,330,366-367,394` | « résolution fw 86.11 », « manques confirmés pour fw 86.11 », « donateur fw 86.11 antérieur », « dérivation à confirmer fw 86.11 », « n'a pas à l'inclure pour fw 86.11 » | → « fw86.0-67170 » (le donateur analysé). NB `:211`/`:4` disent « sonosvm `.214` » alors que .214 = ZP120 **fw86.10-80260** : distinguer identité VM (86.11) vs sonde .214 (86.10). | **Élevée** |
| B4 | `src/sonosvm/device.py:52` | « dans le **vrai fw 86.11 (anacapad.orig 13,7 Mo)** » | `anacapad.orig` = **fw86.0-67170**, pas 86.11. Requalifier. | Moyenne |
| B5 | `src/sonosvm/device.py:1746` | « le **fw 86.11 (donateur)** n'émet PAS X-SONOS-INFOHASH en SSDP » | donateur = fw86.0-67170. (Le fait INFOHASH=ZonePlayer:1 seul est corroboré `56d353a`/`ENDPOINT_LIVE_REVIEW.md:495`.) | Moyenne |
| B6 | `src/sonosvm/device.py:1706` | « TXT **donateur de fév. (fw 86.11)** » | donateur = fw86.0-67170 ; « de fév. » incohérent avec upgrade.log (MAJ **30/08/2025**). | Moyenne |
| B7 | `src/sonosvm/httpd.py:13` | « anacapad.orig **fw 86.11**, grep 19:25 » | → fw86.0-67170. (L.129, dans le bloc corrigé 19:15, dit aussi « .orig fw 86.11 » avant de rectifier — ambiguë mais le bloc se corrige lui-même.) | Moyenne |
| B8 | `src/sonosvm/httpd.py:838,915,1194,1196-1197` | « même famille que le **donateur 86.11** », « **donateur fw 86.11** », « **agent RE anacapad 86.11** », « fw 86.11 — capabilities… » | → fw86.0-67170 pour le donateur ; « agent RE anacapad » sans version, ou fw34.16 si la session RE visait le 4,1 Mo. | Moyenne |
| B9 | `src/sonosvm/identity.py:53,84-85` | « le **donateur fw 86.11** non — binaire », « GT **donateur** (capture oracle dd) : **86.11** = préfixe… la VM (identité donateur) aligne les deux sur 86.11 » | Confläte **identité VM** (86.11-82170, correct, `identity.py:47`) et **binaire donateur** (fw86.0-67170). « identité donateur » ≠ version du binaire donateur. | Moyenne |
| B10 | `src/sonosvm/templates.py:5` | « to **firmware 86.11** ), so the token vocabulary below is ground truth » | → préciser fw34.16 (templates) ou fw86.0-67170 (donateur) selon la source réelle des tokens. | Moyenne |
| B11 | `docs/PROTOCOL.md:353` | « X-SONOS-INFOHASH — ABSENT chez **fw 86.11 donateur** » | Hors bloc-cible/MED-4 corrigés → donateur = fw86.0-67170. | Moyenne |
| B12 | `docs/GROUPING.md:79` | « AVTransport **86.11** » | → fw86.0-67170 (ou fw34.16 si l'adresse AVT citée vient du 4,1 Mo — À VÉRIFIER, voir B15). | Moyenne |
| B13 | `docs/ENDPOINT_LIVE_REVIEW.md:122,177,396,434` | « fw **donateur 86.11** », « capture **donateur fw 86.11** », « donateur fw 86.11 « modèle 17 » », « « 86.11 » donateur » | Ici « donateur » désigne la **provenance des fixtures** (oracle_fw86/htdocs8611). Cohérent avec l'identité VM 86.11 utilisé ailleurs dans le même doc, mais la provenance *fixtures* est elle-même ambigüe (voir B14). | Moyenne |
| B14 | `docs/ANACAPAD_RUNTIME.md:4` | « anacapad, PPC32 MPC8272, **fw 86.11** » | Quel binaire ? Si runtime oracle = rootfs86 (86.0-67170) → « fw86.0-67170 ». À VÉRIFIER. | Moyenne |

### B2 — adresses REA `0x103xxxxx` / `FUN_100xxxxx`-`FUN_103xxxxx` attribued à « fw86 » alors que来源 = fw34.16

| # | file:line | Addresses citées comme « binaire fw86 » | Réalité | Gravité |
|---|---|---|---|---|
| B15 | `docs/MED2_SCPD_GAP.md:35-37` | « Binaire **fw86.11** (REA/Ghidra, session anacapad) … EQ : `FUN_10017e78`/`FUN_10019974` ; alarmes : fragments `0x10326ccc-0x10326ed8` ; temps : `0x1034b494`/`0x10390af8` » | Ces plages (`FUN_100xxxxx`, `0x103xxxxx`) = **fw34.16-37101** (4,1 Mo), pas fw86. La session REA/Ghidra « anacapad » a porté sur le 4,1 Mo (étiqueté à tort fw86.11). | **Élevée** |
| B16 | `docs/MED2_SCPD_GAP.md:80-81,117-119,126-128,146,177-180,210-211,232` | « GT binaire **fw86** : GetEQ `FUN_10017e78`… », « champs exacts du binaire **fw86** (REA `0x10326ccc`… `0x10326ed8`) », « strings binaire **fw86** `%04d…` (`0x1034b494`) / `0x10390af8` », « wrapper binaire **fw86** `FUN_101f7664` », « template binaire **fw86** `<Services…>` (REA `0x1031c1cc` ; `<Playmode>` `0x1031af1c`, `<Radio>` `0x103303b0`, `<SavedQueues>` `0x1033bf20`, `<Shares>` `0x1031f5cc`, `<AlarmClock>` `0x10326f90`) », « Strings **fw86** : `LastIndexChange="` `@0x1031f168` », « Strings **fw86** : GetRDM `@0x1034968c`, WebCode `@0x103496a0/0x103497d0` » | Toutes ces adresses sont en `0x103xxxxx`/`FUN_101-103xxxxx` = **fw34.16**. Le *contenu* des strings (ex. `<Alarms>`, `<Recurrence>%s</Recurrence>`) existe **aussi** dans fw86.0 .orig (vérifié `strings`), donc la donnée est corroborée, mais **l'adresse** citée est fw34.16. Requalifier « binaire fw86 » → « binaire fw34.16 (4,1 Mo) » ou « REA session fw34.16 ». | **Élevée** |
| B17 | `src/sonosvm/device.py:96,99,682,822,850,879,1189,1520,1522` | « GT oracle **fw86.11** », « SCPD **fw86.11** déclare », « SCPD GroupRenderingControl1.xml (**fw 86.11**) », « actions SCPD **fw 86.11** », « fw **86.11** SCPD », « SCPD SystemProperties1.xml (**fw 86.11**…) », « GT oracle **fw86.11** runtime », « oracle **fw86.11** POSTs BGCAS », « AVTransport SCPD **86.11** » | Ces commentaires désignent les **fixtures** `htdocs8611/`+`oracle_fw86/` (voir B18) et/ou la session RE fw34.16. L'étiquette « fw86.11 » pour le SCPD/fixtures est **ambigüe** : voir B18. | Moyenne (liée à B18) |
| B18 | `docs/MED2_SCPD_GAP.md:9,33,106,108` + fixtures `htdocs8611/`, `oracle_fw86/` | « fixtures/htdocs8611/xml/*.xml (**fw 86.11 donateur**) », « Oracle **fw86.11** », « SCPD **fw86.11** déclare », « runtime oracle **fw86.11** émet… » | **À VÉRIFIER** : `/tmp/v8611` est **disparu** ; on ne peut pas confirmer hors-ligne si les SCPD `htdocs8611/` proviennent d'une image **86.11-82170** ou du donateur **fw86.0-67170** (arborescence `app/install` du dump). Le *nom* du dossier (`8611`)+persistence de l'étiquette dans device.py propagent un label possiblement faux. | Moyenne (À VÉRIFIER) |
| B19 | `docs/JOIN_FLOW_RE.md:114,167,239,256,283,300,319` + `docs/GROUPING.md:255-256` | BGCAS `0x10357690` (`JOIN_FLOW_RE.md:114`), `0x1052884c`/BCG `0x10bd081c`/BGCAS `0x10bd0858` (`:167`), avt_impl `0x10341400`-`0x103414f0` (`:239`), table AVT `0x10ba7d98` (`:256`), « 800 (`0x1034143c`) » (`GROUPING.md:255`) | **Mélange de plages** : `0x103xxxxx` (0x10357690, 0x10341400, 0x1034143c) = fw34.16 ; `0x105xxxxx`/`0x10axxxxx`/`0x10bxxxxx` (0x1052884c, 0x10bd081c, 0x10ba7d98, 0x10bb6ae4, 0x10ba5c50) = fw86.0. Or l'analyse groupage (createGroup/modifyGroupMembers cloud) est **fw86.0-exclusive**. **À VÉRIFIER** : les adresses `0x103xxxxx` BGCAS ciblent-elles le fw34.16 (BGCAS y existe) ou sont-elles mal étiquetées ? Pas de label binaire par adresse. | Moyenne (À VÉRIFIER) |

---

## (c) Listes d'actions / routes vs code

### c.1 MED2_SCPD_GAP.md — actions revendiquées (G1-G4) vs `device.py`

**Total SCPD vérifié** : parsing `<actionList>` des 16 fixtures `htdocs8611/xml/*1.xml` →
**204 actions** (AVTransport 42, DeviceProperties 27, RenderingControl 27, Queue 11,
AlarmClock 17, SystemProperties 17, ContentDirectory 16, HTControl 8, ZoneGroupTopology 8,
AudioIn 6, GroupRenderingControl 6, VirtualLineIn 8, ConnectionManager 3, MusicServices 3,
GroupManagement 4, QPlay 1). **Concordance exacte** avec `MED2_SCPD_GAP.md:1,10` (« 204
actions déclarées »). ✓

**Couverture code actuelle** (recherche du nom d'action dans le corps `_ctl_<Service>` +
patterns génériques/dict) : **196/196 actions non-HTControl sont traitées**. Les 27 « absents »
d'un grep littéral sont des **faux positifs** :
- DeviceProperties 13 (SetLEDState, GetLEDState, GetZoneInfo, Get/SetAutoplay*, Get/SetUseAutoplayVolume,
  Get/SetButtonLockState) → traités via `_DP_GET_OUT` (`device.py:774-784`) + `_dp_set`
  (`device.py:793-806`), **hors** du corps `_ctl_DeviceProperties` ;
- RenderingControl 6 (GetBass/SetBass/GetTreble/SetTreble/GetLoudness/SetLoudness) → boucle
  générique `device.py:557-561` (`for nm in ("Bass","Treble","Loudness"): if a == f"Get{nm}"…`) ;
- HTControl 8 → **SKIPPÉ** volontaire (`MED2_SCPD_GAP.md:28` : absent du serviceList fw86 ZP120). ✓

**Compte par groupe (commit vs table doc)** : les messages de commit `4103f77`/`c9afce7`/
`a4a58cf`/`dcc122d` reprennent **exactement** les compteurs de la table `MED2_SCPD_GAP.md:14-26`
(AVT 26+ZGT 3+CFU 1 ; RC 17+VLI 5 ; AC 16+AI 6+MS 3+QP 1 ; CD 12+SP 14). Delta mesuré par
commit (méthode loose, noms génériques Play/Stop/Next bruités) : AVT +25, ZGT +3, RC +17,
VLI +2, AC +15, AI +6, MS +3, QP +1, CD +12, SP +14 → globalement cohérent avec la table
(écarts ±1 sur AVT/ZGT/VLI/AC expliqués par les noms d'actions génériques partagés entre
services ; la couverture finale 196/196 est le invariant fiable). ✓

**Écarts MED-2** :

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| C1 | `docs/MED2_SCPD_GAP.md:3-4` | « G1 `4103f77`, G2 `c9afce7`, **G3 (ce document, commit suivant)**. **G4 … : à faire**. » | **Périmé/contradictoire** : G3 = `a4a58cf` (commité 21:18:40) et G4 = `dcc122d` (commité 21:20:54) **existent** et touchent `device.py`+`test_wire.py`. Le **même doc** `:269` dit « MED-2 **terminé** (G1+G2+G3+G4) ». mtime du doc = 21:20 (≈ `dcc122d`) mais l'en-tête n'a pas été mis à jour. | **Moyenne** |
| C2 | `docs/MED2_SCPD_GAP.md:21-24` | Lignes G3 : Commit = « **(ce commit)** » | Devrait être `a4a58cf`. | Moyenne |
| C3 | `docs/MED2_SCPD_GAP.md:25-26` | Lignes G4 : Commit = « **à faire** » | Devrait être `dcc122d` (commité). | Moyenne |
| C4 | `docs/ENDPOINT_REVIEW_STATIC.md:325` | addendum MED-2 « `4103f77` + `c9afce7` + `a4a58cf` + `dcc122d` (**77 actions**) » | **Incohérence numérique** : la table `MED2_SCPD_GAP.md:14-26` somme à **104** manquants (26+3+1+17+5+16+6+3+1+12+14). « 77 » = sous-total cumulé jusqu'à MusicServices (26+3+1+17+5+16+6+3=77), **omettant** QPlay+CD+SP. Les 4 commits cités claiment 104. | Faible |
| C5 | `docs/ENDPOINT_REVIEW_STATIC.md:321` | addendum HIGH-1 « `_ctl_DeviceProperties` : 27 actions SCPD … — **MED-2 G1-G4 + file L** » | **Attribution imprécise** : les 27 actions DeviceProperties ont été complétées par **`1ea7cbb`** (« DeviceProperties fw86 SCPD complet », avant MED-2) ; G1-G4 portent sur d'autres services (AVT/RC/VLI/AC/AI/MS/QP/CD/SP). Le code `device.py:820-877` confirme la couverture 27/27. À VÉRIFIER si « file L » (`9e095eb`) a aussi touché DeviceProperties. | Faible |

### c.2 API_V1.md (routes) vs branches `httpd.py`

**Branches `/api/v1` réellement implémentées dans `httpd.py`** (vérifiées) :
1. `GET …/info` → `discoveryInfo` (`httpd.py:1184-1213`) ;
2. **facade** REST v1 = UPnP-over-JSON `POST /api/v1/players/{pid}/{namespace}` → 200 UpnpResponse / 499 upnpError (`httpd.py:1216-1330`) ;
3. `GET …/devices/registration` → `RegistrationState` (`httpd.py:1331-1342`) ;
4. `PUT …/devices/transfer` (+ variante `households/...`) → ACK 200 corps vide — **MED-6 `314f565`** (`httpd.py:1244-1271`) ;
5. repli `404` (`httpd.py:1343-1344`).

**Routes documentées par `API_V1.md`** : table complète **425 entrées** (`:29,87,462`) ;
extrait §1.5 (`:75-85`) ≈ 10 routes donateur (`info`, `history`, `playback`,
`settings/protected`, `settings/protectedAdmin`, `settings/public`, `players/{PID}/settings/player`
GET/PUT, `homeTheater`, `management/factoryReset`). **Recouvrement VM** : seule `info` a une
branche dédiée ; `history`/`playback`/`settings/*`/`homeTheater`/`factoryReset` **retombent
en 404** (pas de branche). `API_V1.md` est présenté comme **schéma donateur** (titre `:1`),
donc ce n'est pas une contradiction directe, mais **aucune note « la VM n'implémente que
info/facade/registration/transfer ; le reste → 404 »** n'est donnée → risque de confusion
schéma donateur ↔ couverture VM.

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| C6 | `docs/API_V1.md:87,462,474-475` | « La table complète (425 entrées) est dans `/tmp/anacapad_re/routerecords.txt` » ; « `/tmp/anacapad_re/routes.txt` — 521 chaînes » presented comme source **authoritative** | **Source volatile + incomplète** : `/tmp` est volatil ; et l'addendum `ENDPOINT_REVIEW_STATIC.md:329` (MED-6) établit que `routerecords.txt` (425 routes) **avait MANQUÉ** la route `transfer` (« fenêtre de scan insuffisante »). Source autoritaire réelle = table binaire **fw86.0 .orig** fichier ~0xb64000-0xb6b000 (route transfer à fichier `0xb65be4`). | Moyenne |
| C7 | `docs/API_V1.md:75-85` (extrait routes) vs `httpd.py:1177-1344` | Table routes donateur ≈10 entrées §1.5 | VM ne branche que `info` (+facade/registration/transfer non listées dans l'extrait §1.5). Pas de mapping « couvert VM vs 404 ». | Faible |

### c.3 ENDPOINT_REVIEW_STATIC.md addendum — chaque « TRAITÉ » → commit existe + touche les fichiers

Vérifié commit par commit (`git show --name-only`) :

| Ligne addendum | Commit(s) | Existe | Fichiers touchés (réels) | Verdict |
|---|---|---|---|---|
| `:324` MED-1 | `41f14aa` | ✓ | `httpd.py`, `test_websocket.py` | ✓ cohérent |
| `:325` MED-2 | `4103f77`+`c9afce7`+`a4a58cf`+`dcc122d` | ✓✓✓✓ | `device.py`+`test_wire.py` ×4 | ✓ (count « 77 » = écart C4) |
| `:326` MED-3 | (actions legacy présentes) | — | `device.py:1048` (AudioIn GetProperties), `:1051` (SetFormat/SetSource), `:692/694` (GRC GetGroupMute/SetGroupMute), `:1020` (MusicServices GetServiceList) | ✓ tous présents |
| `:327` MED-4 | `6ffa7b3` | ✓ | `PROTOCOL.md`, `discovery.py`, `test_wire.py` | ✓ + correction provenance fw34.16 présente |
| `:328` MED-5 | `56d353a` | ✓ | `discovery.py`, `identity.py`, `test_wire.py` | ✓ cohérent |
| `:329` MED-6 | `314f565` | ✓ | `httpd.py` | ✓ + correction premisse fw86.0 présente |
| `:321` HIGH-1 | « MED-2 G1-G4 + file L » | — | DeviceProperties 27/27 dans `device.py` | ✓ couverture, mais attribution = écart C5 |
| `:322` HIGH-2 | « présents device.py » | — | `device.py:862-870` (tuple EnterConfigMode/ExitConfigMode/…) | ✓ présents |

**Conclusion (c)** : tous les commits « TRAITÉ » de l'addendum existent et touchent les
fichiers revendiqués. ✓ écarts = comptage C4 + attribution C5 (faibles).

---

## (d) Spots GT clés PROTOCOL.md / docs vs code

### d.1 Table SSDP 23 ST — `discovery.py:_st_table` vs docs

**Code (`discovery.py:69-110`)** : `_st_table()` construit **23 entrées** =
7 device-level (`uuid:{u}`, `ZonePlayer:1` [seul `dev_ih`/INFOHASH], `upnp:rootdevice`,
`uuid:{u}_MS`, `MediaServer:1`, `uuid:{u}_MR`, `MediaRenderer:1`)
+ **8** services racine (`_SSDP_ROOT_SVC` = AlarmClock, MusicServices, AudioIn,
DeviceProperties, SystemProperties, ZoneGroupTopology, GroupManagement → 7, + QPlay tencent
`urn:schemas-tencent-com:service:QPlay:1` → 8e, `discovery.py:35-36,95-98`)
+ **2** MS (`_SSDP_MS_SVC` = ContentDirectory, ConnectionManager, `:37`)
+ **6** MR (`_SSDP_MR_SVC` = RenderingControl, ConnectionManager, AVTransport `:38`
+ `_SSDP_MR_SVC_TAIL` = Queue, GroupRenderingControl, VirtualLineIn `:39-41`).
**ConnectionManager ×2** (MS + MR) ✓. → **23 ST confirmées**.

Corroboration docs : `ENDPOINT_REVIEW_STATIC.md:328` (« table 23 ST complète ») ✓ ;
`ENDPOINT_LIVE_REVIEW.md:495` (« `_st_table()` 23 entrées GT ») ✓ ; `ENDPOINT_LIVE_REVIEW.md:497-505`
(INFOHASH repositionné ZonePlayer:1 seul ; `ssdp:all` → 23 ; ST précis → 1 ; ConnectionManager → 2) ✓.

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| D1 | `docs/ENDPOINT_LIVE_REVIEW.md:81` | « **ZP120 — 21 ST** : [peigne…] » puis énumère **23** items entre backticks (grep `'\`[^\`]+\`'` sur la ligne = **23**) | **Contradiction interne** : l'en-tête dit 21, la liste en énumère 23, et `:495` + `discovery.py` + `ENDPOINT_REVIEW_STATIC.md:328` disent **23**. Soit les réels advertissent 21 (et 2 items listés sont des raccourcis VM — ex. les `uuid:…_MS`/`uuid:…_MR` nus), soit l'en-tête « 21 » est faux. **À VÉRIFIER** contre la capture originale (`elr_ssdp.py`, `/tmp` volatil — **re-sonde interdite**, pas de réseau). | **Moyenne** |
| D2 | `docs/ENDPOINT_LIVE_REVIEW.md:82` | « **ERA — 21 ST** : même peigne que ZP120 » | Même incohérence 21 vs 23 que D1. | Moyenne |

### d.2 mDNS — SERVICES + TXT spotify (`discovery.py`)

**Code** : `SERVICES = ["_sonos._tcp", "_smartspeaker-audio._tcp", "_spotify-connect._tcp"]`
(`discovery.py:337-338`) = **3 types** ✓. `SPOTIFY_SVC = "_spotify-connect._tcp"` (`:339`).
TXT spotify (`:450`) : `for kv in (b"VERSION=1.0", b"CPath=/spotifyzc")` → **VERSION=1.0 +
CPath=/spotifyzc** ✓. Comments GT requalifiés fw34.16/fw86.0 (`:334-335,357-368,439-443`,
correction `7e751ef`) ✓. `PROTOCOL.md:152` (« `_smartspeaker-audio` apparaît uniquement en
namespaces URN, pas comme regtype mDNS littéral (85.0) ») cohérent avec `SERVICES` qui
l'inclut quand même comme type mDNS → **note** : `discovery.py` annonce bien
`_smartspeaker-audio._tcp` en mDNS alors que PROTOCOL.md:152 dit qu'il ne serait pas regtype
mDNS littéral. Tension mineure, À VÉRIFIER (le code l'annonce = choix VM documenté §6-7
GROUPING « shortcut »). Gravité faible.

### d.3 REST `/api/v1` — branches `httpd.py` (MED-6 `314f565`)

Voir §c.2 : info (`:1184`) / facade upnp (`:1216`) / registration GET (`:1331`) /
**transfer PUT** (`:1244`, MED-6 `314f565`) — **toutes présentes** ✓. Le commentaire GT
`httpd.py:1228`cite correctement « anacapad **fw86.0** (.orig c146747d, fichier 0xb65be4) » ✓.

### d.4 WS `systemTime#getTimeZoneInfo` id 27 (`httpd.py`)

**Code** : `httpd.py:683-690` implémente `systemTime.getTimeZoneInfo` avec payload
`{_objectType: timeZoneInfo, id: 27, …}` ✓ (commit `3973c75`, 10 occurrences getTimeZoneInfo).
Docs : `ENDPOINT_LIVE_REVIEW.md:292` (« `{_objectType: timeZoneInfo, id: 27, autoAdjustDST: true}`
aux 3. CONFORME (fix session #4 confirmé live) ») ✓ ; `ENDPOINT_REVIEW_STATIC.md:210`
 (« `systemTime.getTimeZoneInfo` (id:27, commit `3973c75`) ») ✓ ; `MED2_SCPD_GAP.md:132`
 (« GetTimeZone Index 27 ») ✓ ; `WS_EVENTS_CONFORMANCE.md` (namespace systemTime) ✓.
**Cohérent** : id 27 partout, commit `3973c75` existe et touche `httpd.py`. ✓

---

## (e) Cohérence interne entre docs

### e.1 Claims de statut périmés

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| E1 | `docs/MED2_SCPD_GAP.md:4,25-26` vs `:269` | En-tête/table : « G4 … à faire » | `:269` : « MED-2 **terminé** (G1+G2+G3+G4) » ; `dcc122d` commité. **Auto-contradiction** dans le même doc (= écarts C1/C3). | Moyenne |
| E2 | « MED-4 absent » ? | Aucun doc ne dit actuellement « MED-4 absent » | `ENDPOINT_REVIEW_STATIC.md:327` = « MED-4 **TRAITÉ** `6ffa7b3` » ✓. **Pas de contradiction résiduelle** sur ce point. (Seul le *message de commit* `6ffa7b3` contient l'ancienne étiquette fw86.11 — historique immuable, voir A2.) | — (RAS) |
| E3 | `docs/GROUPING.md:248` | « livrable `docs/JOIN_FLOW_RE.md`, **22/12 ~22:30** » | `JOIN_FLOW_RE.md` mtime = **21:03**, et il est ~21:30 maintenant → le timestamp « ~22:30 » est **dans le futur** / incohérent avec le fichier. À VÉRIFIER (estimation vs `date` fait foi). | Faible |
| E4 | `docs/JOIN_FLOW_RE.md:29` (c) + `docs/MED2_SCPD_GAP.md:65-66` | « ajouter une validation de contexte côté membre (`_become_coordinator`) … 800 » / « R1 BGCAS **différée** — critères H1-H5 inconnus » | Cohérent : la validation contexte BGCAS est bien **differée** (critères H1-H5 inconnus), renvoi mutuel GROUPING/JOIN_FLOW/MED2. ✓ Mémoire : « R1 validation contexte BGCAS DIFFÉRÉE ». | — (RAS) |
| E5 | PIDs serveur incohérents entre docs | `WS_EVENTS_CONFORMANCE.md:7` pid **1636185** ; `ENDPOINT_LIVE_REVIEW.md:9` + `GROUPING.md:149` pid **1643172** ; `APP_ADD_FLOW.md:316` pid **1631876** | PID courant (mémoire) = **1643172**. Trois PIDs distincts cités = redémarrages historiques non clarifiés. La consigne « ne pas tuer 1643172 » n'est reprise que dans 2 docs sur 4. | Faible |

### e.2 Docs « untracked » — vérification `git status --porcelain sonosvm/docs/`

**Vrai** : 10 docs untracked (`??`), conformes au snapshot gitStatus :
`API_V1.md`, `APP_ADD_FLOW.md`, `APP_DEVICE_CONTRACT.md`, `DEVICE_CERT.md`,
`ENDPOINT_LIVE_REVIEW.md`, `ENDPOINT_REVIEW_STATIC.md`, `GROUPING.md`, `JOIN_FLOW_RE.md`,
`MED2_SCPD_GAP.md`, `WS_EVENTS_CONFORMANCE.md`. ✓

**PROTOCOL.md est TRACKÉ** (`git ls-files --error-unmatch` → succès ; modifié par `6ffa7b3`
puis `7e751ef`). ✓ 13 docs trackés au total (ANACAPAD_RUNTIME, FIRMWARE_ENCRYPTION,
GHIDRA_ANACAPAD, HWMESSAGELIB, HWPTP_NANOPB, HWPTP_SCHEMA, HWPTP_TRANSPORT,
HWPTP_TRANSPORT_VERIFY, IDENTITY, ORACLE, PROTOCOL, REA_FINDINGS, UPD_FORMAT).

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| E6 | `docs/ENDPOINT_REVIEW_STATIC.md:315-340` (addendum) + `:327/:329` (corrections provenance MED-4/MED-6) | Addendum = locus des corrections de provenance binaire du soir | **Fichier UNTRACKED** → les corrections provenance MED-4/MED-6 n'existent **que** dans un fichier non versionné (pas dans l'historique git). Seul `7e751ef` (tracké) a corrigé PROTOCOL.md+discovery.py. Risque : si l'addendum n'est pas committé, la correction de provenance la plus précise est perdue. | Moyenne |
| E7 | `docs/ENDPOINT_LIVE_REVIEW.md:9-10,156-157,185` | VM 86.11-82170 / ZP120 86.10-80260 / Era 97.1-80312 | **Cohérent** : ce doc distingue correctement identité VM vs FW réels. Les « donateur fw 86.11 » de `:177/396/434` désignent la provenance fixtures (voir B13/B18), pas le FW réel. | — (RAS hors B13) |

### e.3 Claims ENDPOINT_LIVE_REVIEW.md toujours valides ?

Les divergences MED/LOW listées (INFOHASH absent VM `:76`, dd patchwork donateur `:208`,
displayVersion 86.11 vs DisplaySoftwareVersion `:209`, /status/zp fixture Era-like `:210`,
hardwareVersion 3 valeurs `:400`) sont des **observations de sonde**, pas des claims de
statut périmés → toujours valides en l'état (elles décrivent l'écart VM vs réels, non
remédié ce soir). Le seul point numériquement incohérent est **D1/D2 (21 vs 23 ST)**. ✓

---

## (f) Pièges connus documentés

**Section dédiée** : `PROTOCOL.md:512-518` « Pièges connus (à retenir) » = **environnement
oracle** uniquement (troncature `localsettings.txt`, `as` binutils-ppc 2.44 cassé,
`anacapa.conf` 0444→chmod 664, port hôte :1400 pris par l'oracle, `tools/interop/`).
`API_V1.md:430` « Pièges d'analyse (firmware oddities) » = scope firmware.

**Pièges de session/méthode (mémoire) — reflétés dans les docs ?**

| Piège (mémoire/session) | Reflété dans docs ? | Preuve file:line |
|---|---|---|
| « -> 200 » ≠ livré (valider le corps) | **OUI** | `PROTOCOL.md:915` (« Leçon : « -> 200 » dans les logs ne prouve RIEN côté client »), `MED2_SCPD_GAP.md:285-286` |
| `/tmp` volatile (logs/sondes/disparition) | **OUI** | `WS_EVENTS_CONFORMANCE.md:133,136,328,534`, `ENDPOINT_REVIEW_STATIC.md:336` (`/tmp/v8611` absente), `PROTOCOL.md:520` (« Reprise après wipe de /tmp »), `API_V1.md:87` (dépendance `/tmp/anacapad_re` — voir C6) |
| sonde = LECTURE SEULE (jamais Set/volume/groupage sur réels) | **OUI** | `ENDPOINT_LIVE_REVIEW.md` §0.1 (`:18-20`), `MED2_SCPD_GAP.md:283-284`, `WS_EVENTS_CONFORMANCE.md:5-6` |
| `date` fait foi (horodatages réels, pas estimations) | **OUI** | `ENDPOINT_LIVE_REVIEW.md:3` (« `date` fait foi ») + §0.2 (`:25-38`), commit `13f7371` (a corrigé les « 20:40/20:45/20:56/20:57 » = estimations fausses) |
| volume ≤ 30 % absolu (règle utilisateur) | **OUI** | `MED2_SCPD_GAP.md:67-69,281-282`, `GROUPING.md:7-9,161` |
| **ugrep alternation** (pas d'alternation `\|`, utiliser `grep -E`) | **NON** | aucune occurrence dans `docs/*.md` (grep « ugrep » = 0) |
| **heredoc `$(cat<<EOF)` ÉCHOUE → `git commit -F fichier`** | **NON** | aucune occurrence dans `docs/*.md` |
| **race mémoire** | **NON** | aucune occurrence dans `docs/*.md` |

| # | file:line | Doc affirme | Réalité | Gravité |
|---|---|---|---|---|
| F1 | `docs/PROTOCOL.md:512` « Pièges connus (à retenir) » | Liste les pièges oracle | **Ne couvre pas** les pièges toolchain/process (ugrep, heredoc→`git commit -F`, race mémoire) qui, eux, ne vivent **que** dans MEMORY.md. Aucun doc ne **promise** explicitement de les lister → ce n'est pas une promesse rompue, mais la connaissance « pièges » est **scindée** entre PROTOCOL.md (oracle) et MEMORY.md (outillage) sans renvoi croisé. | Faible |

---

## Tableau consolidé des écarts (gravité décroissante)

| Rang | file:line | Doc | Code/commit/Réalité | Gravité | Correction suggérée (NON appliquée) |
|---|---|---|---|---|---|
| 1 | `docs/API_V1.md:1,3` | « donateur fw 86.11 » / « `anacapad.orig` … fw 86.11-82170 » | md5 `5a8a347c`+13,7 Mo = `anacapad.orig` = **fw86.0-67170-dev-secbuild-20250717** (strings) | **Élevée** | Remplacer « fw 86.11-82170 » → « fw86.0-67170 » (titre + source). |
| 2 | `docs/MED2_SCPD_GAP.md:35-37,80-81,117-119,126-128,146,177-180,210-211,232` | Adresses REA `FUN_100xxxxx`/`0x103xxxxx` attribuées « binaire fw86 » | Ces plages = **fw34.16-37101** (4,1 Mo) ; session REA « anacapad » = le 4,1 Mo | **Élevée** | Requalifier « binaire fw86 » → « binaire fw34.16 (4,1 Mo) » / « session RE fw34.16 » (le contenu string est corroboré fw86.0, l'adresse ne l'est pas). |
| 3 | `docs/ENDPOINT_LIVE_REVIEW.md:81-82` | « ZP120/ERA — **21 ST** » + liste énumérant **23** items | `discovery.py:_st_table`=23 ; `:495`=23 ; `ENDPOINT_REVIEW_STATIC.md:328`=23 | **Moyenne** (À VÉRIFIER) | Réconcilier : soit en-tête→23, soit marquer les 2 items excédentaires (probablement `uuid:…_MS`/`uuid:…_MR` nus) comme raccourcis VM. Capture `elr_ssdp.py` en `/tmp` (volatile) ; re-sonde interdite. |
| 4 | `docs/MED2_SCPD_GAP.md:3-4,21-26` vs `:269` | En-tête « G3 commit suivant / G4 à faire » | `a4a58cf` (G3) + `dcc122d` (G4) commités ; `:269` « terminé » | **Moyenne** | Mettre à jour en-tête+table : G3=`a4a58cf`, G4=`dcc122d`, statut « terminé ». |
| 5 | `docs/API_V1.md:87,462,474-475` | `/tmp/anacapad_re/routerecords.txt` (425) = source autoritaire | `/tmp` volatil + `ENDPOINT_REVIEW_STATIC.md:329` : routerecords.txt **avait manqué** `transfer` | **Moyenne** | Noter l'incomplétude/volatilité ; source autoritaire = table binaire fw86.0 .orig fichier ~0xb64000-0xb6b000 (transfer `0xb65be4`). |
| 6 | `src/sonosvm/device.py:52` | « vrai fw 86.11 (anacapad.orig 13,7 Mo) » | .orig = fw86.0-67170 | Moyenne | Requalifier en fw86.0-67170. |
| 7 | `src/sonosvm/device.py:1746,1706` ; `httpd.py:13,838,915,1194,1196-1197` ; `identity.py:53,84-85` ; `templates.py:5` ; `PROTOCOL.md:353` ; `GROUPING.md:79` ; `ANACAPAD_RUNTIME.md:4` | « donateur fw 86.11 » / « fw 86.11 » pour le donateur | donateur = fw86.0-67170 (identity VM 86.11-82170 ≠ version binaire donateur) | Moyenne | Distinguer systématiquement : identité VM (86.11-82170) vs binaire donateur (fw86.0-67170) vs ancienne cible RE (fw34.16). |
| 8 | `docs/ENDPOINT_REVIEW_STATIC.md:315-340` (addendum, untracked) | Addendum = corrections provenance MED-4/MED-6 | Fichier **non versionné** → corrections hors historique git | Moyenne | Commiter l'addendum (ou reporter les corrections de provenance dans un doc tracké, ex. PROTOCOL.md). |
| 9 | `docs/JOIN_FLOW_RE.md:114,167,239` + `GROUPING.md:255` | Adresses BGCAS/avt `0x103xxxxx` mélangées à `0x105/10a/10bxxxxx` | `0x103xxxxx`=fw34.16 ; `0x105+`=fw86.0 ; groupage cloud = fw86.0-exclusive | Moyenne (À VÉRIFIER) | Labeler le binaire pour chaque adresse ; vérifier si les `0x103xxxxx` BGCAS visent fw34.16 ou sont mal étiquetés. |
| 10 | `docs/MED2_SCPD_GAP.md:9,33,106,108` + `device.py:96,99,682,822,850,879,1189,1520,1522` | Fixtures `htdocs8611/`+`oracle_fw86/` = « fw 86.11 » | `/tmp/v8611` disparu ; provenance 86.11-vs-fw86.0 donateur **non vérifiable** hors-ligne | Moyenne (À VÉRIFIER) | Confirmer la source des fixtures ; à défaut, étiqueter « fixtures (provenance 8611 à confirmer) ». |
| 11 | `docs/ENDPOINT_REVIEW_STATIC.md:325` | MED-2 « 77 actions » (4 commits) | Table MED2 somme à **104** ; « 77 » = sous-total G1-G3-minus-QPlay | Faible | Harmoniser le compte (104, ou préciser le sous-ensemble). |
| 12 | `docs/ENDPOINT_REVIEW_STATIC.md:321` | HIGH-1 DeviceProperties 27 actions « MED-2 G1-G4 + file L » | DeviceProperties complété par `1ea7cbb` (avant MED-2) | Faible | Reciter `1ea7cbb` comme commit HIGH-1. |
| 13 | `docs/GROUPING.md:248` | JOIN_FLOW_RE.md « 22/12 ~22:30 » | mtime fichier = 21:03 ; ~21:30 maintenant → timestamp futur | Faible | Corriger l'horodatage (`date` fait foi). |
| 14 | `docs/WS_EVENTS_CONFORMANCE.md:7` ; `APP_ADD_FLOW.md:316` | pid serveur 1636185 / 1631876 | PID courant = 1643172 (mémoire) ; 3 PIDs cités | Faible | Clarifier (historique redémarrages) ou uniformiser sur le pid courant. |
| 15 | `docs/PROTOCOL.md:512` « Pièges connus » | Pièges oracle | ugrep / heredoc→`git commit -F` / race mémoire : **absents** des docs (MEMORY.md seul) | Faible | Ajouter une sous-section « pièges outillage/process » ou un renvoi vers MEMORY.md. |
| 16 | `docs/API_V1.md:75-85` vs `httpd.py:1177-1344` | Extrait routes donateur ~10 | VM ne branche que info/facade/registration/transfer ; reste → 404 | Faible | Ajouter une note « couverture VM » (routes servies vs 404). |
| 17 | `docs/API_V1.md:472` | « HEAD `3079aa0` » | HEAD courant `7e751ef` | Faible | Dater le marker ou le mettre à jour. |

---

## Synthèse

- **Chaîne du soir `9e095eb`→`41f14aa`→`56d353a`→`4103f77`→`c9afce7`→`a4a58cf`→`dcc122d`→`6ffa7b3`→`314f565`→`7e751ef` : 10/10 existent**, touchent les fichiers revendiqués, et leurs messages de commit correspondent aux claims des docs. Tous les autres hashes cités dans `docs/*.md` existent aussi. Seul `a2fa41fccbcb226a6` (MEMORY.md) n'est pas un hash git (id session REA).
- **Dualité binaire confirmée par `strings`** : fw34.16-37101 (4,1 Mo, `a0b74d8d`) vs fw86.0-67170 (13,7 Mo, `c146747d`/md5 `5a8a347c`). La correction `7e751ef`/addendum/`discovery.py`/bloc `httpd.py` 19:15 est **correcte**, mais **non répercutée** dans `API_V1.md`, `MED2_SCPD_GAP.md`, la plupart des commentaires `device.py`/`httpd.py`/`identity.py`/`templates.py`, `GROUPING.md`, `ENDPOINT_LIVE_REVIEW.md` (provenance fixtures), `ANACAPAD_RUNTIME.md` : étiquettes « fw 86.11 » périmées pour le donateur + adresses REA `0x103xxxxx`/`FUN_100xxxxx` attribuées à « fw86 » alors qu'elles viennent du fw34.16.
- **MED-2 fonctionnellement complet dans le code** : 196/196 actions SCPD non-HTControl traitées (les 27 « absents » d'un grep littéral = faux positifs dict/tuple/boucle générique + HTControl skip volontaire). Écart = **statut des docs périmé** (en-tête G3/G4 « à faire » vs commits existants) + comptage addendum « 77 » vs table « 104 ».
- **Spots GT (d)** : table SSDP 23 ST ✓ code ; mDNS 3 types + TXT VERSION=1.0/CPath=/spotifyzc ✓ ; REST info/facade/registration/transfer ✓ ; WS systemTime id 27 ✓ (commit `3973c75`). Seule incohérence : `ENDPOINT_LIVE_REVIEW.md:81-82` « 21 ST » vs liste/code 23 ST.
- **Cohérence interne (e)** : PROTOCOL.md tracké ✓ ; 10 docs untracked ✓ (conformes au snapshot). Risque : l'addendum `ENDPOINT_REVIEW_STATIC.md` (corrections provenance les plus précises) est **untracked**. PIDs serveur incohérents (3 valeurs). Pas de doc disant « MED-4 absent » (RAS).
- **Pièges (f)** : « ->200≠livré », `/tmp` volatile, lecture seule, `date` fait foi, volume ≤30 % → **documentés**. ugrep / heredoc→`git commit -F` / race mémoire → **uniquement MEMORY.md**, absents des docs (pas de promesse explicite de les lister).

*Rapport produit en lecture seule ; aucun fichier existant modifié, aucun commit, aucun réseau.
Seul `sonosvm/docs/FINAL_REVIEW_DOCS.md` a été créé.*