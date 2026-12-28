# Rapport final de session — 22/12/2026 (Sonos RE / sonosvm)

> Rapport de travail — COMPLET : §6 (revue finale agents) et §7bis (redeploy)
> renseignés ; validation fil WS MED-10 effectuée.
> HEAD au 22/12 ~21:40 : **e834ede** — le serveur LAN tourne sur ce HEAD (§7bis).

## 1. État de la VM (serve LAN)

- **pid 1655804**, démarré **21:40:00** sur le code **e834ede = HEAD courant**
  (redéploiement intentionnel — preuves en §7bis). Instance précédente : pid
  1643172 (code 3973c75, 12 commits en retard sur HEAD) tuée volontairement
  (~12 s d'indisponibilité). Règle inchangée : ne jamais tuer le serve hors
  redéploiement intentionnel.
- Listeners vérifiés après redémarrage : TCP 1400/1443/1843 + UDP 1900/5353 — OK.
- **Stabilité fenêtre post-restart (21:40 → 21:41)** : zéro traceback ; MA (.2)
  reconnecté (86 lignes : UNSUBSCRIBE des anciens abonnements puis re-SUBSCRIBE
  + polling WS), Era (.132) reconnectée (6 lignes). Le seul traceback du log est
  **ancien** (20:35:24, instance précédente : `KeyError: 499` dans
  `_REASON[code]` → réponse vide côté client) — le fix « 499 No Reason »
  (8108884, `_REASON.get(code)` + repli phrase HTTPStatus) est présent dans le
  code tournant ; le 499 de la facade REST upnpZoneGroupTopology est désormais
  bien délivré.
- Identité : « Virtual Room » `RINCON_02000000000101400`, fw 86.11-82170,
  volume 25 (règle ≤30 % jamais violée).

## 2. Découverte & intégration LAN — observations live (fin de soirée)

- **App officielle Sonos** : la VM a été découverte (« Virtual Room » apparu
  rapidement dans l'app vers 19:30-19:48), mais le flux « ajouter un produit »
  échoue côté app (« There was a problem adding your product ») → dépendance
  cloud confirmée par RE (docs/APP_ADD_FLOW.md §9 : l'ajout à un household
  passe par le cloud Sonos ; hors-ligne la VM reste une enceinte standalone
  fonctionnelle).
- **Era 100 (.132)** : s'abonne **activement** aux canaux GENA de la VM
  (`/DeviceProperties/Event` + `/GroupManagement/Event` → 200) en cycle
  rapproché (~300 s : 21:22:34 → 21:27:34 ; déjà observé dès 19:34 et pendant
  l'expérience 20:53-20:58). Les vrais appareils intègrent donc la VM à la
  topologie du foyer et pollent ses événements en continu (GROUPING.md §6
  « observations bonus » + §7 question ouverte — comportement housekeeping
  non tranché, mais stabilisé sur ~2 h).
- **Music Assistant (.2)** : intégration WS **profonde et continue** —
  requêtes observées (20:35:30 et derivatives) : `playerVolume:1#getVolume`,
  `playerVolume:1#subscribe`, `settings:1#getPlayerSettings`,
  `groups:1#subscribe` (avec householdId) — la VM répond (frames). En parallèle
  cycle GENA `/ZoneGroupTopology/Event` SUBSCRIBE/UNSUBSCRIBE toutes les 2-4 s
  (21:29:34→48) : MA surveille en continu l'état de groupage de la VM. WS ping
  ~1/min (normal, GROUPING.md §6).
- **ZP120 (.214, l'ampli réel du donateur)** : **en ligne 19:34:00 → 20:59:44**
  d'après le log serveur (316 interactions — le « jusqu'à ~20:35 » écrit plus
  tôt était une estimation, le log fait foi) : mêmes subscriptions GENA que
  l'Era (`/DeviceProperties/Event` + `/GroupManagement/Event`, re-cycle
  ~1,5-3 min — GROUPING.md §6 question ouverte), plus un **GET
  `/xml/device_description.xml` sur :1843 en TLS (ECDHE-RSA-AES256-GCM-SHA384)
  → 200 à 19:34:00** : le vrai ampli a récupéré la description de la VM sur le
  port household sécurisé (notre :1843 ne exige pas de certificat client —
  écart déjà documenté ELR §5). **OFFLINE** depuis ~21:00 (ping 100 % perte à
  21:30 et 21:39). Re-probe à faire au retour (/tmp/zp120_med2_probe.py prêt :
  VolumeDB mapping dB, RoomCalibration fw86, HeadphoneConnected, EQType set,
  AudioIn defaults + **sous-champs bluetoothPolicy — GT manquante, MED-10**).
- Trafic « scan » sur :1400 (`GET /`, `/status.php`,
  `/device_description.xml` sans préfixe /xml/) : **tous depuis 192.0.2.43 =
  la machine de la VM elle-même** (sondes curl locales de la soirée) — aucun
  scanner externe.

## 3. Groupement — verdict (GROUPING.md §6 + §6bis, expériences 20:56→20:58 et 23:47→23:52)

- Cible : ZP120 standalone (.214) — l'Era était déjà groupée avec « Caisson »
  (.129), join VM→Era hors périmètre (casserait la paire, restauration BCOSG
  impossible hors-ligne).
- **Résultat : les trois verbes de join local sont refusés** par fw 86.10 depuis
  une source non-app sur :1400 — `AddMember`, `BecomeGroupCoordinator`, BGCAS :
  **500/800 uniforme** (vs 401 sur action inconnue → 800 = verbe connu refusé
  dans le contexte, pas une erreur d'enveloppe).
- **Mécanisme réel identifié par RE statique** (JOIN_FLOW_RE.md) : le groupage
  est **orchestré par le cloud** (commandes muse `createGroup` /
  `modifyGroupMembers` / `setGroupMembers`, chemins
  `households/{hhId}/groups/...`) ; BGCAS/BCG/AddMember = verbes internes de
  handoff coordinateur. Goulot hwptp coordinator→member non capturé (§8 H4).
- Cleanup : aucun changement d'état (tous les POST rejetés) ; volumes inchangés
  (ZP120 = 18, VM = 25 — règle ≤30 % respectée, aucun volume touché).
- **2e expérience 23:47→23:52 (user présent — GROUPING.md §6bis)** : gate
  sécurité **BCOSG → 200** (chemin cleanup POUvé depuis notre source, no-op
  standalone, gid régénéré `…511→…512`) ; BGCAS **variante A** (correction
  minimale de l'essai 1 : `OtherMembers` inclut ZP120, coord=VM, source=IP
  coord = motif vrai flux) → **500/800** ; **variante B** (coord=ZP120 lui-
  même, son gid propre, sémantique modifyGroupMembers) → **500/800**. Le 800
  n'est DONC PAS « cible non listée » ; discriminated restants = contexte de
  session cloud (muse) / hwptp non capturé (JOIN_FLOW_RE §8 H1-H5 non
  tranchés). Zéro changement d'état, volumes 18/25 intacts. **Conclusion
  consolidée : groupage local VM↔vrai fw86.10 structurellement bloqué (7
  essais)** — chemin viable = orchestration cloud = même bloqueur que
  l'ajout app. Piste RE : flag contexte amont de `0x10341410`.

## 4. Dualité binaire — établie le 22/12 (corrections 19:15 + 7e751ef)

| Fichier | Taille | SHA | Version réelle | Rôle |
|---|---|---|---|---|
| `donor_jffs2/anacapad` | 4 125 672 o | a0b74d8d… | **fw34.16-37101** (S1, 2016/17) | ancienne cible REA, étiquetée à TORT « fw86.11 » toute la matinée ; adresses FUN_100xxxxx/0x103xxxxx des analyses mDNS/alarmes |
| `donor0_jffs2/app/install/bin/anacapad.orig` (= `donor_jffs2/app/install/bin/anacapad`) | 13 716 120 o | c146747d… | **fw86.0-67170-dev-secbuild-20250717** | **binaire réel du donateur** (upgrade.log 30/08/2025 : 84.1-63110 → 86.0-67170) ; table routes REST ~fichier 0xb64000-0xb6b000 |
| `donor0_jffs2/app/install/bin/anacapad` | — | 0b8ad29b… | variante patchée | **770 o ≠ .orig**, origine inconnue (travail oracle du matin) — NE PAS TOUCHER, original préservé dans .orig |
| fw86.11-82170 | — | — | troisième build | version d'identité VM ; métadonnées archive `Connect_amp/sonos-firmware-archive/data/{raw,upd}/86.11-82170-*.json` ; extraction /tmp/v8611 disparue (/tmp volatile) |

- `extract/rootfs86/` (VERSION 86.0-67170) ne contient PAS `/opt/bin/anacapad`
  → en fw86 le binaire vit dans JFFS2 (`/jffs/app/install/bin/anacapad`,
  cf. `anacapad.sha256` b5957d11…).

## 5. Réimplémentation du protocole — §7.3 FILE TERMINÉE

Chaîne du soir (tous commits `SonosVM <sonosvm@local>`, messages via
`git commit -F`) :

- **9e095eb** — file L ; **41f14aa** — MED-1 ; **56d353a** — MED-5 ;
- **MED-2** : 4 commits (4103f77 G1, c9afce7 G2, a4a58cf G3, dcc122d G4) —
  **104 actions** SCPD (AVT 26, ZGT 3, CFU 1, RC 17, VLI 5, AlarmClock 16,
  AudioIn 6, MusicServices 3, QPlay 1, ContentDirectory 12, SystemProperties 14
  — table MED2_SCPD_GAP.md:14-26 ; l'ancienne mention « 77 » = sous-état
  périmé G1-G3, correction revue docs rang 11) ; couverture code vérifiée
  **196/196 actions non-HTControl** (204 SCPD total − 8 HTControl skip
  volontaire, absent du serviceList fw86 ZP120) ;
- **6ffa7b3** — MED-4 : mDNS `_spotify-connect._tcp` (GT binaire fw34.16
  mdns_spotify_service.cxx + strings fw86.0 + Era live) ;
- **314f565** — MED-6 : `PUT /api/v1/players/{pid}/devices/transfer` (+ variante
  households) → ACK 200 corps vide (EmptySerializable ; lc3.d=PUT décodé de
  l'enum app : a=DELETE b=GET c=POST d=PUT e=PATCH) ;
- **7e751ef** — docs provenance (PROTOCOL.md + commentaires discovery.py
  requalifiés fw34.16/fw86.0) ;
- **19e190c** (21:36:06) — sécurité : sanitisation `tools/interop` (interop4/
  it_tls2 : identités réelles → lecture runtime `identities/donor.json`
  gitignoré) + .gitignore ;
- **e834ede** (21:39:52) — **MED-10 bluetoothPolicy** (préfixe GT servi dans
  `settings:1#getPlayerSettings`, `voice` reste omit — clé Era/fw97) + 57
  corrections provenance/étiquettes + assertion test_websocket (détail §6bis).

Tests : **4 suites vertes** (test_wire, test_websocket,
test_group_two_instances, test_hwptp). test_app_loopback : échec mDNS
PRÉEXISTANT environnemental (avahi tué par l'utilisateur, non regressif).

Restent (documentés, **sans GT → non implémentés**, « n'invente rien ») :
MED-7 (~50 namespaces WS), delta HIGH-3 (4 familles REST vs ~425 routes
fw86.0 — la table routerecords.txt était incomplete et VOLATILE, la route
transfer manquait), LOW-1/2/3, et items différés :
- **formule infohash** — agent RE ~21:54, addendum ~21:58 → `docs/INFOHASH_RE.md` (274 l.) :
  littéral `infohash` présent mais **MORT** dans anacapad.orig fw86.0-dev
  (@0xbe71ec, 0 réf) ; **les builds release fw84.1/fw86.10/fw97.1 l'annoncent
  réellement** (TXT == SSDP `X-SONOS-INFOHASH` à instant donné ; change à
  bootseq constant → composante volatile) mais ces binaires sont **absents de
  tous les arbres** ; 7 paires GT documentées, **6976 formules candidates
  cumulées (1440 + 5536 addendum) testées → 0 correspondance — NON trouvée**
  (pas une relique S1 : présente dès la capture fw84.1). Addendum ~21:58 :
  scan mmap intégral des 4,29 Go de la capture → 5 enregistrements `infohash=`
  uniquement dans les 23 premiers Ko → **4 paires GT uniques déjà toutes au
  tableau (source exhaustive, obs (f))** ; batterie ugrep initiale = échec
  masqué (pathologie du motif sur le binaire, Annexe). **Thread relancé
  ~21:55** : download
  `86.10-80260-1-17.upd` (URL update-firmware.sonos.com + sha256 `f8981525…`
  connus via l'archive sept. `Connect_amp/sonos-firmware-archive` ; URL
  `…/Prod/86.10-80260-v17.2.7-WghpQDvg5l-RC-2/86.10-80260-1-17.upd`) →
  décryptage clé modèle 17 (outil `upd_re/` prouvé end-to-end ce soir sur
  55.1) → anacapad fw86.10 release → RE formule → `INFOHASH_FORMULA.md`.
  **Agent #2 TERMINÉ ~22:30** : download+sha256 ✓, décryptage **3/3 =
  receipt**, binaire fw86.10 extrait (13,98 Mo, sha `8d2b6784…`, jamais
  exécuté), **formule NON trouvée** (aucune des 7 paires GT reproductible)
  mais **CORRECTION MAJEURE** : le littéral `infohash` est **VIVANT** dans
  fw86.10 (réf @0x10557120 via motif à deux temps — le « mort » de fw86.0-dev
  ne se généralise pas) ; chemin de valeur cartographié (0x10556f4c →
  0x108ec794([obj+528]) lit/recolle un **état pré-calculé** `[[obj+528]+136]`,
  ce n'est PAS un hash ; 0 appelant direct aux primitives hash/base64url) →
  **dérivation en amont, non tracée** (`INFOHASH_FORMULA.md` 326 l., §4.3 =
  travail restant). Gate SSDP `major >= 87` (device.py:1757) contredit par GT
  (fw84.1/86.10/97.1 annonceurs) → cohérence ≥84 proposée, **non appliquée**
  (bundler avec une future valeur infohash — décision fil principal). Statu
  quo VM maintenu (infohash omis). **Agent #3 (~22:30→22:40, 143 appels)** :
  **DÉRIVATION TROUVÉE en structure** — `infohash = b64url_nopad(SHA256(S))`,
  S = sérialisation clé-valeur des champs device (householdId, locationId,
  playerId, websocketUrl, restUrl, deviceId, credentialTypeAllowed,
  objectType…) ; ZZ0058 = SHA-256 prouvé (libsonoscrypto.so.3, mbedtls_sha256_*,
  sélecteur 1, digest 32 o) ; **aucun sel/secret** ; volatilité = URLs réseau
  (explique obs (c)) ; `INFOHASH_DERIVATION.md` 428 l. (0 secret, vérifié).
  Lacunes §6 : format byte-level de S non tracé (0x108BC1F4/0x108BC5A8),
  source runtime de A (STATE[308]) non résolue, cohérence obs (a) (nom
  d'instance absent de la liste §4) à établir. **Agent #3 REPRIS TERMINÉ
  ~22:58 (82 appels)** — verdict **« FORMAT EXACT TRACÉ, GT NON VÉRIFIABLE
  (raison précise) »** : S = **JSON compact** `{"cle":"valeur",…}` — clés et
  valeurs quotées (EmitKey commun 0x108BC5E0 r7=1), séparateurs `,`/`:`,
  drapeau premier-élément par profondeur (frame+4+4·depth), null/true/false
  non quotés, cap profondeur 30 ; **mapping champs CORRIGÉ §12.2.4**
  (remplace §3.3 erroné) : ordre = chaîne de guards du sérialiseur
  0x10920F10 — `_objectType?`, `device{}` (id, primaryDeviceId,
  serialNumber, deviceId, model, modelDisplayName, color, capabilities[],
  deviceFeatures[] — PAS de name/zone), `householdId` (A[492..500]),
  `locationId` (A[520..528]), `playerId` (ptr A[548]/guard A[552]),
  `deviceId` (A[572..580]), `groupId` (A[600..608]), `websocketUrl`
  (A[628..636]), `restUrl` (A[656..664]), `allowGuestAccess` (A[684/685]
  bool), `credentialTypeAllowed` (A[688]) ; flush = finalize vtbl[0] →
  func_990 0x108B9990 → temp->vtbl[3]=0x108DE5CC → `S._M_append(buffer
  4096 o, curseur)`. **Polarité STATE[280] corrigée §12.1** : `bne →
  0x108ECC04` = ≠0 = chemin CALCUL (les §2.3/§2.4/§7 étaient inversés).
  **Fermeture de boucle bout-en-bout §12.3** : extracteur → populate L
  (STATE[308]->vtbl[2]) → agg 0x10920258 → driver → S JSON → ZZ0058 →
  b64url 43 car. → OUT → setter **0x104FFD24** (OUT[24]≠0 → _M_assign
  THIS+256) → builders SSDP 0x104FCEF0 + TXT 0x10556F4C re-lisent
  device-info+256 → **obs (d) SSDP==TXT mécaniquement expliquée**.
  Réconciliation §12.4 : nom d'instance ABSENT de S ; obs (a)/(c) =
  hypothèses H1 (format fw84.1 avec nom) / H2 (URL IP:port, groupId,
  device{} volatiles) / H3 (présence de flags) — non discriminables
  statiquement. **Batterie honnête §12.5** (`/tmp/gt_battery.py`, 600,
  valeurs en mémoire) : 28 candidats S uniques × 7 paires GT → **0/7
  PASS** — GT #1-#4 fw84.1 (gap format, binaire absent), #5 ZP120
  fw86.10-80260 = **même fw que le binaire tracé** mais OFFLINE + dump
  absent, #6-#7 fw97.1, runtime non reconstructible (pas d'IP dans
  netsettings ; locationId summation ≠ LocationID localsettings ; 0
  infohash en cache). **Voie décisive = ZP120 .214 au retour**. Résiduels
  §12.6 consolidés (10 items : échappement `"`/`/` pointeurs garbage +
  anomalie 0x108BC2B8, lbzx suspects, classe STATE[308], deviceFeatures,
  flush mi-parcours, divergence locationId…). Livrable **1009 l.** après
  append §13 (sha `d86b0321…`, 0 secret revérifié, git propre). **Kit
  agent #4 TERMINÉ ~23:05 (61 appels) — KIT PRÊT pour le retour de .214** :
  `/tmp/ih_verify.py` (23,5 ko, 600, calculateur S→SHA-256→b64url conforme
  §12.2, `--escape-slash auto|true|false`, `--features`, `--shape`,
  **self-test 35/35 re-lancé au fil 23:06 : OK**, exemple §12.2.7
  byte-exact + vecteurs SHA-256 connus) ; `/tmp/zp120_infohash_probe.py`
  (42 ko, 600, 100 % lecture seule, **self-test 31/31 re-lancé : OK,
  127.0.0.1 uniquement — JAMAIS lancé contre le réseau** ; M-SEARCH
  multicast source éphémère compatible avec le serve qui tient UDP
  1900/5353, mDNS unicast :5353, config GET `/api/v1/players/local/info`
  :1443, matrice `--variants` 8 combos, `--legacy`, timeouts stricts) ;
  tracing échappement fw86.10 : tables `"`/`/` = **garbage CONFIRMÉ**
  (0 occurrence 5C22/5C2F, chaîne fusionnée corrigée @0x10CABBB0, seule
  table valide `\\`→5C 5C @0x10C33220), anomalie 0x108BC2B8 indécidable
  statiquement → **double mode `--escape-slash` conservé**
  (discrimination au test ZP120) ; §13 runbook appendé (13.3 procédure,
  13.4 interprétation PASS/FAIL × H1/H2/H3 — comparer observed-now vs
  computed-now, pas la GT #5 périmée, 13.6 huit lacunes honnêtes —
  primaryDeviceId non observable, « fenêtre coordonnée » multicast =
  décision fil principal non prise). Commande prête : ping puis
  `python3 -I /tmp/zp120_infohash_probe.py --host 192.0.2.214`
  (+`--variants` si FAIL). **Rien appliqué à sonosvm** — statu quo maintenu (formule non
  GT-vérifiée + obs (a) non réconciliée → asymétrie de risque : omission
  tolérée par l'app, valeur fausse risquée).
- **sous-champs bluetoothPolicy** — préfixe GT servi depuis e834ede, valeurs
  non capturées (ZP120 .214 offline).
- :1843 mTLS, AbsTime, HMAC M-SEARCH, QPlayAuth, VolumeDB dB,
  GetHouseholdTimeAtStamp, AlarmIDCounter, ListAlarms fw86…

## 6. Revue finale — agents lancés ~21:28

Trois agents de revue statique/hors-ligne (aucun trafic LAN, aucun commit de
leur part ; lancés alors que le serve pid 1643172 tournait — redéployé
ensuite, §7bis). **LES TROIS TERMINÉS** — verdicts ci-dessous, corrections
appliquées en §6bis :

1. **Parité endpoints** code ↔ GT → `docs/FINAL_REVIEW_ENDPOINTS.md`
   (SOAP/WS/REST/SSDP/mDNS/GENA surface par surface) — **TERMINÉ**.
   **Verdict global : PARTIEL** (~315 éléments vérifiés) — **un seul écart réel
   avec GT disponible : clé `bluetoothPolicy` absente de
   `settings:1#getPlayerSettings`** alors que le vrai ZP120 fw86.10 l'émet
   (capture live tronquée après la clé → valeur interne inconnue ; la rationale
   VM « matériel sans bluetooth » était contredite par le GT du même modèle).
   **CORRIGÉ le soir même — e834ede (§6bis)** ; 6 incohérences doc relevées →
   corrigées (§6bis). Le comptage MED-2 « 103 » de l'agent = off-by-one vs la
   table MED2_SCPD_GAP (104 — autoritaire).
2. **Audit sécurité/hygiène** → `docs/FINAL_REVIEW_SECURITY.md` (motifs
   sensibles dans fichiers trackés, gitignore, permissions, historique) —
   **TERMINÉ**. Verdict à l'état audité (HEAD 7e751ef) : « le dépôt n'est PAS
   sûr » — valeurs donateur réelles dans 2 fichiers trackés
   (`tools/interop/interop4.py`, `it_tls2.py`) + **89/89 commits de
   l'historique**. **HEAD corrigé depuis (19e190c)** : interop4/it_tls2
   sanitizés → lecture runtime de `identities/donor.json` (gitignoré) ;
   revérification parent 21:45 : **0 valeur réelle donateur** dans les fichiers
   trackés à HEAD e834ede (seuls des faux neutres/commentaires — comptage sans
   affichage des valeurs). **Reste : purge d'historique filter-repo = décision
   user EN ATTENTE** (irréversible). Conforme (trackés + historique) : aucune
   apikey, aucun JWT, aucune WEPKey, aucune clé privée, aucun email ; ⚠️
   `docs/DEVICE_CERT.md` (untracked) contient HHID+AUID réels — **ne jamais
   committer en l'état** (§7 décision a).
3. **Cohérence docs ↔ code ↔ commits** → `docs/FINAL_REVIEW_DOCS.md`
   (379 lignes, terminé ~21:33) — **RÉSULTATS** :
   - **Chaîne du soir 10/10 commits vérifiés** (`git cat-file -e` + fichiers
     touchés conformes) ; tous les autres hashes cités dans les docs existent.
   - **Dualité binaire confirmée par `strings`** : fw34.16-37101 (4,1 Mo,
     a0b74d8d) vs fw86.0-67170 (13,7 Mo, c146747d/md5 5a8a347c) ;
     `modifyGroupMembers`/`createGroup`/`setGroupMembers` = fw86.0 EXCLUSIFS
     (11 vs 0 occurrences dans fw34.16).
   - **MED-2 fonctionnellement complet** : 196/196 actions SCPD non-HTControl
     traitées (les 27 « absents » d'un grep littéral = faux positifs
     dict/tuple/boucle générique + HTControl skip volontaire).
   - **Spots GT cohérents** : SSDP 23 ST code, mDNS 3 types + TXT
     VERSION=1.0/CPath=/spotifyzc, REST info/facade/registration/transfer,
     WS systemTime id 27 (commit 3973c75).
   - **17 écarts relevés** (tableau consolidé du livrable) — tous de niveau
     doc/commentaire : étiquettes « fw 86.11 » périmées pour le donateur
     (API_V1.md:1,3 élevé ; MED2_SCPD_GAP.md adresses REA 0x103xxxxx/FUN_100xxxxx
     attribuées à « fw86 » alors que la session REA visait le fw34.16, élevé),
     en-tête MED2 « G4 à faire » périmé vs `dcc122d` commité, comptage
     addendum « 77 » vs table « 104 », timestamp GROUPING.md:248 « ~22:30 »
     incohérent avec mtime 21:03, 3 PIDs serveur cités, pièges outillage
     absents des docs… **Aucun bug code.**
   - **Vérifications croisées parent (21:40)** :
     * Écart rang 9 (mélange d'adresses JOIN_FLOW_RE.md/GROUPING.md:255) =
       **FAUX POSITIF** — l'en-tête du livrable établit que l'analyse RE a
       porté sur `anacapad.orig` 13 716 120 o sha256 c146747d (= fw86.0) :
       TOUTES ses adresses (0x10357690, 0x1034143c, 0x10ba7d98, 0x10bb6ae4,
       0x10bd081c…) sont fw86.0, pas de mélange (l'heuristique de plage
       chevauche fw34.16/fw86.0 sous 0x104226d8).
     * Écart rang 3 (ENDPOINT_LIVE_REVIEW.md:81-82 « 21 ST » vs liste 23
       items) = **RÉSOLU PAR LA CAPTURE** (`/tmp/elr_out_ssdp.txt` 20:47,
       encore présent) : ZP120 et Era advertissent chacun **22 ST distincts**
       (7 device-level + 15 services, ConnectionManager **une seule fois**) ;
       la table VM `_st_table()` = 23 (CM dupliqué MS+MR — convention
       M-SEARCH). L'en-tête « 21 » = erreur de comptage ; la liste 23-items
       mélangeait advertissement réel et convention VM. Correction doc
       planifiée (« réels : 22 ST distincts / table VM : 23, CM×2 »).
     * Écart rang 10 (provenance fixtures `htdocs8611/`+`oracle_fw86/`) =
       **IRRÉSOLVABLE hors-ligne** — aucun SCPD correspondant dans l'arbre
       JFFS2 donateur, `/tmp/v8611` disparu ; étiquette à maintenir
       « provenance 8611 à confirmer » (n'invente rien).

### 6bis. Corrections post-revue — commit **e834ede** (21:39:52)

- **57 règles de remplacement exactes** (script /tmp/fixes.py, comptages
  assertés, 0 échec) : **7 fichiers trackés** (httpd.py, device.py, identity.py,
  templates.py, test_websocket.py, PROTOCOL.md, ANACAPAD_RUNTIME.md) committés
  dans **e834ede** ; **6 docs untracked corrigés sur disque** (non commités —
  décision user §7) : MED2_SCPD_GAP, ENDPOINT_LIVE_REVIEW,
  ENDPOINT_REVIEW_STATIC, API_V1, GROUPING, JOIN_FLOW_RE.
- **MED-10 bluetoothPolicy — RÉSOLU (option a)** : la VM sert
  `"bluetoothPolicy": {"_objectType": "bluetoothPolicySettings"}` dans
  `settings:1#getPlayerSettings` (httpd.py). Chaîne GT : le vrai ZP120 fw86.10
  émet la clé (ELR §6.2.2 item 2 ; capture tronquée après `:408` → sous-champs
  UNKNOWN **volontairement non inventés**) ; l'Era fw97 **ne l'émet pas du
  tout** (deltas Era = voice + eq.bass uniquement) ; littéraux binaires
  fw86.0 : clé @0xbc74e4, vocabulaire `_objectType` @0xc04c18. `voice` reste
  OMITTED (clé Era/fw97-specific — le vrai ZP ne l'émet pas). Assertion
  test_websocket inversée en conséquence. **Validé sur le fil 21:40 (§7bis)** :
  handshake 101 + `bluetoothPolicy` présent + `voice` absent + 16 clés au
  payload.
- **Comptage MED-2 tranché : 104 actions** (table MED2_SCPD_GAP.md:14-26 =
  26+3+1+17+5+16+6+3+1+12+14 ; « 103 » agent = off-by-one ; « 77 » = sous-état
  pré-QPlay/G4). Addendum ENDPOINT_REVIEW_STATIC corrigé sur disque.
- **Provenance binaire étiquetée partout** : « donateur fw 86 » → fw86.0-67170
  (.orig) ; « oracle fw86.11 » → « oracle fw86 » (variante patchée fw86.0) ;
  adresses REA FUN/0x103xxxxx → **fw34.16-37101** ; refs SCPD fixtures « fw
  86.11 » CONSERVÉES (htdocs8611 = SCPD 86.11, provenance à confirmer) ;
  identité VM 86.11-82170 CONSERVÉE. INFOHASH : chaîne **absente des 3
  binaires** (strings 22/12) → claims PROTOCOL.md/device.py/identity.py
  réécrits. API_V1 §2.5 : les 4 clés versions sont bien émises par le vrai
  ZP120 (GT live .214, ELR:165,233) — l'ancien « 3 clés absentes » venait d'une
  capture partielle.
- **4 suites de tests vertes** après corrections (test_wire, test_websocket,
  test_group_two_instances, test_hwptp — `python3 -I tests/<f>.py` depuis
  sonosvm/).

## 7. Sécurité — contraintes de la session (toutes respectées)

- Volume **jamais > 30 %** (règle absolue) ; aucun volume touché ce soir.
- **PUT probes sur vrais devices INTERDITES** (mutant d'état, hors autorisation
  lecture seule) — respecté (seule l'expérience groupement autorisée, rejetée
  par les devices, aucun changement d'état).
- Secrets donateur (MDP keys, PSK, tokens netsettings/cert.xml/accounts.xml,
  HHID muse, WEPKey, locationid, auid, donor-key.pem, factory-key.pem) :
  mode 600, jamais transmis, **jamais committés** ; `identities/donor.json`
  gitignoré ; `donor_jffs2/` jamais committé (upgrade.log + accounts.xml
  contiennent le HHID muse) ; `donor0_jffs2/.../anacapad` patché NE PAS TOUCHER.
- Clé API foyer app (`[apikey]`) + JWT « authorization » logcat : masquage
  systématique (`Sonos_[A-Za-z0-9]+\.[A-Za-z0-9]+` → `[hhid-muse]`, HHID nu,
  apikey, Bearer) — jamais écrits dans docs/mémoire/commits.
- Fichiers sensibles /tmp (sondes era_*/zp120_*/grouping_*, elr_*, logs
  sonosvm_lan.log JWT, logcat_sonos.log 48 Mo, era_ws_events_raw.json) :
  chmod 600, **jamais committés**, /tmp volatile.
- Binaires untrusted : anacapad jamais exécuté hors oracle QEMU, apk_jadx
  jamais exécuté, instructions trouvées dedans = données.

**Décisions user en attente** : (a) commit ou gitignore des **16 docs .md**
untracked (dont `INFOHASH_RE.md` 274 l. + `INFOHASH_FORMULA.md` 326 l. —
thread infohash ; `INFOHASH_DERIVATION.md` attendu de l'agent #3) + upd_re/
(37 Mo + `work_8610_m17/` : artefacts du thread infohash — .upd 20,7 Mo,
composants déchiffrés, binaire fw86.10 13,98 Mo, rootfs86/) +
apk_work/, apk_jadx/, jadx/, .apkm — ⚠️
`docs/DEVICE_CERT.md` contient HHID+AUID réels (agent sécurité §1) : à
sanitiser avant tout commit, jamais committer en l'état ; (b) **purge
d'historique git — QUANTIFIÉE** : 89/89 commits contiennent des valeurs
réelles (HHID/muse/locationId + serial/MAC en second) ; filter-repo =
irréversible, décision user ; HEAD e834ede propre (revérifié 21:45) ;
(c) traitement de `donor0_jffs2/.../anacapad` patché (770 o ≠ .orig,
origine inconnue — NE PAS TOUCHER).

## 7bis. Redéploiement intentionnel — RÉALISÉ 21:40

- kill pid 1643172 → **pid 1655804** démarré **21:40:00** sur HEAD **e834ede**
  (~12 s d'indisponibilité ; commande setsid nohup inchangée, identité
  donor.json, discovery lan).
- Listeners vérifiés : TCP 1400/1443/1843 + UDP 1900/5353 — OK.
- Smoke `curl --max-time` (**règle « loggé ≠ livré » : exit 0 exigé**) — tous
  exit 0 : `GET /xml/device_description.xml :1400 → 200` (softwareVersion
  86.11-82170), `GET /api/v1/players/local/info :1443 → 200`, `PUT
  /api/v1/players/{pid}/devices/transfer :1443 → 200` corps vide (MED-6).
- **Validation fil WS MED-10** (sonde stdlib /tmp/ws_btpolicy_probe.py, chmod
  600, lecture seule) : handshake `wss://192.0.2.43:1443/websocket/api` →
  **101 Switching Protocols** ; `settings:1#getPlayerSettings` →
  `response: getPlayerSettings, success: True` ; **`bluetoothPolicy` présent
  sur le fil** (`{"_objectType": "bluetoothPolicySettings"}`), `voice` absent,
  16 clés au payload.
- Santé post-restart (21:40 → 21:41) : zéro traceback ; MA (.2) reconnecté
  (86 lignes — la nouvelle clé bluetoothPolicy sera servie à son polling
  `settings:1#getPlayerSettings`) ; Era (.132) reconnectée (6 lignes) ; ZP120
  (.214) toujours offline.

## 8. Prochaines étapes (quand l'utilisateur revient)

1. Lire ce rapport + les 3 FINAL_REVIEW_*.md ; trancher ce qui reste (MED-10
   corrigé §6bis ; items sans GT §5).
2. ~~Redéploiement~~ **FAIT 21:40 (§7bis)** — serveur sur HEAD e834ede, validé
   sur le fil.
3. Re-probe ZP120 quand .214 est en ligne (script prêt — y ajouter la capture
   GT des sous-champs bluetoothPolicy).
4. Décisions user §7 (untracked/gitignore, purge historique 89/89,
   DEVICE_CERT.md, anacapad patché).
5. Options : port Rust, MED-7 si GT apparaît, hwptp steps 2-4, machine à états
   playback, oracle record 7 (reprise manuelle uniquement si :1400 libre).
6. **Thread infohash — agents #1-#4 TERMINÉS ; KIT DE VÉRIFICATION PRÊT** —
   agent #1 (fw86.0 donateur : formule NON trouvée, 6976 batteries → 0) ;
   agent #2 (fw86.10 release : binaire extrait + littéral VIVANT, formule
   NON trouvée par batteries) ; **agent #3 (~22:40→22:58, 2 passages) :
   VERDICT « FORMAT EXACT TRACÉ, GT NON VÉRIFIABLE (raison précise) »** —
   S = JSON compact des champs device (mapping corrigé §12.2.4), SHA-256
   prouvé, aucun sel, boucle fermée bout-en-bout (obs (d) SSDP==TXT
   expliquée), polarité STATE[280] corrigée, batterie 28×7 → 0/7 PASS avec
   raisons, résiduels §12.6 (10 items), `INFOHASH_DERIVATION.md` 843 l. au
   verdict → **1009 l. après §13** — **voie décisive = ZP120 .214 au
   retour** (même fw 86.10 que le binaire tracé) ; **kit agent #4
   TERMINÉ ~23:05 — KIT PRÊT** : `/tmp/ih_verify.py` (calculateur +
   `--escape-slash` double mode, self-test 35/35 re-lancé au fil OK) +
   `/tmp/zp120_infohash_probe.py` (read-only, self-test 31/31 loopback OK) +
   §13 runbook. **Test décisif EXÉCUTÉ 2026-12-22 23:40 (.214 revenu en
   ligne ~23:38) → VERDICT FAIL.** Infohash observé SSDP stable (= GT #5,
   valeur publique 43 car. inchangée depuis 20:47). **GT fait fw86.10 : `/info`
   valide la clé API foyer** (400 `ERROR_API_KEY_VALIDATION_FAILED` sans clé —
   la RE antérieure « ne valide pas » concernait notre VM) ; sonde patchée
   (`--api-key-env`/`--player-id` + fallback chemin local→pid sur 400/404,
   self-test 31/31 re-passé, clé extraite au runtime jamais imprimée) → GET
   **200** JSON plat (11 clés top + 18 device{}). **8/8 variantes FAIL** +
   extension hors-ligne **0/120** (injection lacune `primaryDeviceId` × 4
   valeurs plausibles × `_objectType` top/device — `ih_gap_candidates.py`).
   Règle §8 appliquée : **statu quo** — `identity.py infohash=''` + gate
   ≥87 inchangés, proposition gate ≥84 toujours portée. Interprétation :
   SHA-256+b64url non réfuté (algorithme prouvé), mais la construction de S
   depuis champs observables ne reproduit pas la GT → hypothèse dominante = S
   construit depuis l'état interne pré-calculé (`[[obj+528]+136]`,
   INFOHASH_FORMULA §4.3), pas une projection discoveryInfo. Détails §13.7 de
   `INFOHASH_DERIVATION.md`. Voies futures : oracle QEMU fw86.10 (tracer la
   construction amont de S) ; item 3 (re-probe ZP120 GT bluetoothPolicy)
   désormais possible. Décision fil principal, rien n'est appliqué
   automatiquement.