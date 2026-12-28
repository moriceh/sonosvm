# RAPPORT — Nuit du 22 au 23 décembre 2026 : groupement VM ↔ ZP120 ATTEINT

> Rédigé ~00:45 (23/12), **finalisé 07:20 (23/12)** — monitoring nocturne terminé, décompte final au §9.
> Document untracked (décision matin : commit vs laisser). Zéro donnée sensible :
> UUIDs RINCON = identifiants de diffusion publique (précédent PROTOCOL.md) ;
> nom de pièce réel de l'ampli donateur = « Connect:Amp [masqué] » ; aucune clé API,
> aucun JWT, aucun HHID.

## 1. Résumé exécutif

**Objectif du soir atteint.** La VM (sonosvm, « Virtual Room » @ 192.0.2.43)
est **groupe avec le vrai ZP120** (Connect:Amp fw86.10 @ 192.0.2.214) depuis
**00:31–00:32**, convergence **triple confirmée** :

1. **ZGS du ZP120** : groupe `RINCON_02000000000201400:857309520` =
   [ZP120 (coordinateur), VM] — observé à 00:31:40 (t5) et **soutenu** à 00:32:27
   (t6), VanishedDevices vide, l'ancien groupe standalone VM `:1` disparu.
2. **ZGS de l'Era 100** (fw97.1-80312, appareil tiers indépendant) : voit le même
   groupe avec la VM comme membre — confirmation croisée externe.
3. **ZGS de la VM** : propre et cohérent (un seul ZoneGroup, coordinateur ZP120).

**Contraintes respectées** : aucune musique lancée (transports STOPPED des deux
côtés), volume jamais touché, aucune commande PUT sur vrai Sonos. Le groupe est
**toujours en place** sous le martèlement du probe de topologie du ZP120
(§4.3) — re-vérifié à 00:35:41 par le monitor nocturne.

## 2. Chronologie

| Heure (23/12) | Événement |
|---|---|
| 22/12 ~23:57 | Goal user : grouper avec ZP120 cette nuit, pas de musique, IDs/certs du dump autorisés ; user relance « Ajouter un produit » dans l'app |
| ~00:10-00:25 | Cause racine du 806 isolée : description UPnP non conforme au retail (§3) ; alignement codé |
| 00:26:37 | Redéploiement serve (pid 1675822, boot_seq 39) avec le code aligné retail |
| 00:26:47 | **AddMember (retry app .126) → 806 devient SUCCESS** (code log 185) |
| 00:26:51 | ZP120 subscribe GENA RC avec callback `https://<ZP120>:1843/notify` ; notre NOTIFY en clair → ConnectionResetError (fix A codé, non déployé) |
| ~00:27 | ZP120 fetch la description VM via son :1843 (200) + subscribes GENA GM/DP (callback :1400 → NOTIFY 200) |
| 00:28:06 | **TopologyMonitorProbe** : `GET /` martelé sur :1843 VM ~3,4 Hz (947+ req en 4 min) |
| 00:31:27 | **BGCAS synthétique** sur :1400 VM (simulation de l'invitation native, sans RESTART/ResumePlayback) → la VM rejoint le groupe |
| 00:31:2x | VM émet GM seq=1 → **ACK 200 du ZP120 + ACK 200 de l'Era + ACK 200 de MA** |
| 00:31:40 | **ZGS ZP120 convergé** : `:857309520` = [ZP120, VM] (t5) |
| 00:32:27 | Convergence **soutenue** (t6) ; Era (tiers) + VM confirment |
| 00:35:41 | Monitor nocturne : GROUPED toujours vrai, vanished=0, serve vivant |

## 3. Cause racine du refus 806 et alignement retail

Le refus AddMember **806 « incompatible member »** (cartographie RE fw86.10,
`GROUPING_REFUSAL_RE.md` §12 : site 0x1035ecc8, après le contrôle de compatibilité
« node proto compatibility » `bl 10d67490`) venait de la **description UPnP de la
VM**, pas de l'authentification ni des certificats — l'autorisation user
« Tu peux reprendre tous les IDs et certificats depuis le dump » a confirmé que
ce n'était pas un souci de sécurité.

Alignement effectué sur la description fw86.10 d'un vrai ZP120 (fixtures
htdocs8604/htdocs8611, identity.py, templates.py, device.py) :

- `modelNumber="ZP120"` (et non « 17 » — le tag modèle complet)
- `zoneType="3"`, masques `feature1-4` hexadécimaux
- `nsVersion="42"`, versions imbriquées : `audioTxProtocol=3` (« node proto » —
  champ critique du contrôle de compatibilité), `htAudioTxProtocol=7`,
  `controlAPI=1.54.1`, `trueplaySDK=6`
- `hardwareVersion="1.17.3.1-2.1"`, sérial MAC-tirets + `:9`
- `minCompatibleVersion="85.0-00000"`, `legacyCompatibleVersion="58.0-00000"`
- mémoire/flash 64, `flashRepartitioned="0"`, `internalSpeakerSize="-1"`,
  `retailMode=0`, icône `/img/icon-ZP120.png` (9 sites), `extraVersion` OTP,
  `version=6`, `displayVersion="17.2.7"`

Commit **`c104a3d`** (7 fichiers, +93/−42). La VM conserve
`softwareVersion=86.11-82170` comme identité (décision documentée, à revisitore).

## 4. Comportement observé côté ZP120 (données réelles)

### 4.1 Séquence post-AddMember
1. Fetch `GET /xml/device_description.xml` via le **:1843 de la VM** → 200.
2. Abonnements GENA : GM + DeviceProperties (callback `http://<VM>:1400` →
   NOTIFY 200), puis RC (callback `https://<ZP120>:1843/notify`).
3. Dès ~75 s : probe de topologie (§4.3).

### 4.2 Correctif RE majeur — ingestion du GM NOTIFY
Le verdict RE antérieur (« ZP120 ACK les NOTIFY mais discard les propertysets »,
`GROUPING_REFUSAL_RE.md`) est **nuancé** : ZP120 **ingère bien le NOTIFY
GroupManagement du membre** (valeur `LocalGroupUUID`) dans son ZGS — c'est le
mécanisme empirique de la convergence. Le « discard » s'applique à un chemin
/notify gating spécifique (global 24956), pas au GM porteur d'état de groupe.
Attributs membre ingérés : BootSeq, SSLPort, HHSSLPort, attributs câblés.

### 4.3 TopologyMonitorProbe — hammering GET / non bloquant
Dès ~00:28:06, ZP120 envoie `GET /` sur le :1843 de la VM à **~3,4 Hz**
(nouvelle connexion TCP par requête, SNI = IP du membre) : **947+ requêtes en
~4 min**. Chaînes binaires fw86.10 : `TopologyMonitorProbe` (0xbc7e70/0xbc7e9c/
0xbc7f20), « Probed wrong device (IP mismatch?) for %s » (0xbc7eb3).

**Empreinte racine GT** (ZP120:1400, Era:1443) : `GET /` → **403** + page HTML
97 octets + en-têtes `Cache-Control: no-cache`, `Content-type: text/html`,
`X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`,
`Server: Linux UPnP/1.0 Sonos/<fw> (<model>)`, `Connection: close`. La VM
répondait « 404 nu » → correction B codée (non déployée).

**Le probe ne bloque PAS la convergence** (empirique : groupe convergé et stable
sous hammering) — mais c'est probablement un **critère d'acceptation** du membre
par le coordinateur (question en file à l'agent RE).

## 5. Join côté VM et convergence

- 00:31:27 : **BGCAS synthétique** POSTé sur le :1400 de la VM elle-même —
  simulation de l'invitation native que le ZP120 aurait émise (valeurs
  AddMemberResponse : gid `:857309520`, coordinateur externe ZP120,
  `CurrentURI=x-rincon-queue:<ZP120>#0`, **sans** RESTART/ResumePlayback →
  aucun playback). La branche else de `_become_coordinator` (handoff délégué
  fw86.10, commit `00d1be3`) fait rejoindre la VM.
- La VM émet son GM seq=1 (388 o, `GroupCoordinatorIsLocal=0`) → ACK 200 ZP120
  + Era + MA.
- QueueFollower : polling GetTransportInfo/GetPositionInfo sur :1400 ZP120
  (SOAP OK) ; `member_align` ne joue que si coordinateur PLAYING (ZP120 STOPPED
  → VM STOPPED — sûr) ; auto-promotion standalone (FAIL_LIMIT 5 × 2 s) non
  déclenchée — la convergence soutenue le prouve.

## 6. Note d'honnêteté sur la preuve

- **Côté coordinateur (ZP120) : tout est réel** — acceptation AddMember
  (SUCCESS), fetch description, abonnements GENA, probe, ACK des NOTIFY,
  ingestion du GM dans le ZGS, persistance du groupe. **C'est la preuve
  demandée : la VM peut grouper avec un vrai ZP120.**
- **Côté membre : l'adoption est simulée** — le BGCAS synthétique simule
  l'invitation native. L'invitation native n'a pas abouti ce soir ; hypothèses :
  (a) critère d'acceptation du probe (empreinte racine 403 — correction B),
  (b) gap TLS ClientHello Python vers :1843 réel (§7.3), (c) gating RE en
  attente (agent RE tour, 3 questions en file).
- L'app n'a pas abouti côté cloud (statut inconnu) — l'ajout « Ajouter un
  produit » reste à reprendre le matin avec le code retail déployé (déjà le
  cas pour le serveur tournant).

## 7. Corrections codées mais NON déployées + gap TLS

### 7.1 Correction A — http_notify.py TLS
Notify GENA en TLS si le callback est `https://` (sinon en clair). Livrait le
NOTIFY RC vers `https://<ZP120>:1843/notify` (direction correcte).

### 7.2 Correction B — httpd.py racine 403 GT
`GET /` → 403 Sonos (`_ROOT_403_BODY` 97 o + `_ROOT_403_HDRS`) au lieu du 404 nu.

### 7.3 Gap TLS (connu, documenté GROUPING.md §9.6)
Les :1843 réels (ZP120 fw86.10 TLSv1.2/AES128-GCM-SHA256 CN=020000000002 ;
Era fw97 TLSv1.3) complètent le handshake **sans cert client** (openssl
s_client passe) mais ne répondent pas aux GET HTTP non authentifiés (0 octet).
**Tous les clients TLS Python se font ConnectionReset au niveau ClientHello**
(OpenSSL 3.x avec PQ key shares vs OpenSSL ancien côté PPC) — déterministe 3/3
sur toutes les variantes ; curl → HTTP 000 (IP-SNI ou ALPN). Conséquence :
même avec la correction A, la livraison NOTIFY vers un :1843 réel échouera au
hello. Options : subprocess openssl, ClientHello custom, tuning ALPN/SNI.

### 7.4 Séquence de déploiement (matin — décision user)
Redéployer = redémarrer = **perte du groupe** (état en mémoire). Séquence :
1. Déployer A+B — les corrections ont été écrites sur disque **après** le
   démarrage de 00:26:37 (post-convergence) et commitées dans `c104a3d`
   (~00:38) → **le serveur tournant 1675822 NE les a PAS** (Python charge les
   modules au démarrage). Déployer = redémarrer serve (perte du groupe, §7.4.2-3).
2. Redémarrer serve → groupe perdu (VM redevient standalone `:1`).
3. Re-join : retry AddMember de l'app (doit encore fonctionner — 806 corrigé).
   **Script prêt** : `sonosvm/tools/rejoin_zp120.py` (untracked, chmod 700,
   testé en dry-run 00:36:36) — lit le gid courant du ZP120 en lecture seule,
   construit le BGCAS synthétique (gabarit prouvé bgc_b4, gid dynamique),
   POSTe sur le :1400 de la VM, vérifie les deux ZGS. `--dry-run` disponible.
   Si l'invitation native du ZP120 aboutit cette fois (empreinte racine 403 GT
   avec le fix B → probe possiblement satisfait), le script est inutile —
   vérifier d'abord un POST BGCAS entrant depuis .214 dans /tmp/sonosvm_lan.log.
4. Re-test « Ajouter un produit » dans l'app (user).

## 8. Décisions attendues le matin

1. **Déployer A+B + re-join** (§7.4) — ou laisser le groupe tel quel cette nuit.
2. **Re-test app** « Ajouter un produit » (le serveur retail-aligned tourne déjà).
3. **Purge historique git** : le nom de pièce réel est dans 3 commits anciens
   (b7e8f8b/ba30436/1895620, docs) — sanitisation du working tree FAITE (0 hit
   hors fixtures gitignorées) ; hunks sanitize device.py:311 + PROTOCOL.md ×3
   **différés** (les committer ajouterait le nom dans les lignes supprimées du
   nouveau diff) → à committer après décision purge (filter-repo, irréversible).
4. Docs untracked (19+ .md dont GROUPING.md §9, INFOHASH_*, RAPPORT_FINAL, ce
   rapport) : commit ou laisser.
5. DEVICE_CERT.md untracked (HHID+AUID réels) : JAMAIS committer en l'état.
6. `donor0_jffs2/app/install/bin/anacapad` (variante patchée 770 o ≠ .orig,
   origine inconnue) : à traiter.
7. Identités inconnues : .116 (POST ContentDirectory → 400 ×65, cycle ~2 min),
   .50 (scans VM), RINCON_02000000000401400 (SettingsReplicationState ZP120).
8. ffmpeg/ffplay absents (lecture MA silencieuse) : installer ffmpeg statique ?
9. `displayVersion` VM : 86.11 (identité) vs 86.10 (alignement ZP120) — revisitore.
10. Groupement via l'app/cloud (orchestration muse) : le chemin local natif
    d'ajout foyer n'existe pas (APP_ADD_FLOW.md §9) — le groupement cloud
    reste à tester une fois l'app ajoutée.

## 9. Monitoring nocturne (décompte final)

Monitor `/tmp/group_monitor.py` (pid 1677155, log `/tmp/group_stability.log`,
sonde ZGS ZP120+VM toutes les 5 min, sortie sécurisée UUID/gid uniquement) :

- 00:35:41/42 — GROUPED gid=:857309520 coord=ZP120 members=2, vanished=0, serve OK.
- Hammering probe TOUJOURS actif à 00:35:58 (404 nu ~3,4 Hz) sans purge — voir
  §10 nuance empirique.
- **01:07 — 8 échantillons GROUPED consécutifs (00:35→01:05, 30 min)**, vanished=0,
  serve 1675822 vivant, 0 traceback. Hammering quantifié (fenêtre 01:06→01:07) :
  **Era .132 ≈ 43 Hz (2579 `GET /`/min) ≫ ZP120 .214 ≈ 3,7 Hz (224/min)** — les
  DEUX appareils réels sondent la racine VM en continu et **tolèrent le 404 nu
  depuis 30+ min sans purge** (renforce la nuance §10 : seuil STRIKE élevé, ou
  toute réponse HTTP remet le compteur à 0). Le log serveur est dominé par ce
  traffic (~8400 lignes/min) → surveiller l'occupation disque.
- **02:09 — 20 échantillons GROUPED consécutifs (00:35→02:05, 1 h 30 de stabilité)**,
  0 ALERT, serve vivant, 0 traceback, hammering à débit constant (Era ~43 Hz,
  ZP120 ~3,7 Hz). tmpfs 754M/3,9G (20 %) — projection 07:15 ≈ 915M, sous le seuil.
- **03:11 — 33 échantillons GROUPED consécutifs (00:35→03:10, 2 h 35 de stabilité)**,
  0 ALERT, serve vivant, 0 traceback, hammering constant, tmpfs 800M/3,9G (21 %,
  trajectoire confirmée < 1G à 07:15).
- **04:13 — 45 échantillons GROUPED consécutifs (00:35→04:10, 3 h 38 de stabilité)**,
  0 ALERT, serve vivant, 0 traceback, hammering constant (Era ~43 Hz / ZP120 ~3,7 Hz),
  tmpfs 843M/3,9G (22 %, trajectoire ~960M à 07:15).
- **05:15 — 57 échantillons GROUPED consécutifs (00:35→05:10, 4 h 40 de stabilité)**,
  0 ALERT, serve vivant, 0 traceback, hammering constant, tmpfs 886M/3,9G (23 %,
  ~1G à 07:15 — bien sous le seuil de 2G).
- **06:17 — 70 échantillons GROUPED consécutifs (00:35→06:15, 5 h 42 de stabilité)**,
  0 ALERT, serve vivant, 0 traceback, hammering constant (Era ~43 Hz / ZP120 ~3,7 Hz),
  tmpfs 930M/3,9G (24 %, ~1,06G à 07:15).
- **07:19 — FINAL : monitoring terminé proprement** (le processus monitor a rendu
  ses 80 itérations + le one-shot initial ; pgrep vide). **Décompte de nuit :
  81 échantillons GROUPED (00:35:41 → 07:10:49 = 6 h 35 de stabilité continue),
  0 ALERT, 0 GROUP-CHANGED, gid `RINCON_02000000000201400:857309520` identique du
  premier au dernier échantillon, vanished=0 partout, serve pid 1675822 vivant
  toute la nuit, 0 traceback dans les 20 000 dernières lignes de log.**
- **Hammering cumulé (compte exact sur le log serveur complet, 20:46 → 07:19,
  3,3 millions de lignes) : 1 094 758 requêtes `GET / -> 404`** dont
  **Era .132 = 1 010 242** (~43 Hz soutenu — le hammering de la .132 couvre la
  quasi-totalité du log) et **ZP120 .214 = 84 832** (~3,7 Hz depuis 00:28:06) ;
  8 hits locaux (tests VM elle-même). Aucune des deux machines n'a purgé la VM ni
  abandonné la sonde en ~7 h — la nuance empirique §10 vaut pour ~1,1 million de
  requêtes, pas seulement 6 h.
- Disques fin de nuit : tmpfs **1,1G/3,9G (26 %)** — trajectoire respectée
  (< 1,1G projetés) ; `/tmp/sonosvm_lan.log` = 206 Mo ; `/tmp/logcat_sonos2.log`
  = 354 Mo. Aucun seuil franchi.

## 10. Références

- `GROUPING.md` §9 (récit complet technique, ~110 lignes) — untracked.
- `GROUPING_REFUSAL_RE.md` (cartographie RE AddMember 806/807, 534 lignes).
- Commits : `c104a3d` (HEAD, nuit) ; chaîne …→`e834ede`→`f85b1e2`→`c104a3d`.
- Agent RE aa1046640f879acca **TERMINÉ 00:40** (Mission 4 →
  `GROUPING_REFUSAL_RE.md` §15, untracked) : **compteur STRIKE `[obj+1448+8020]`
  + gate de convergence `[[obj]+280]` tracés** (probe échoue → purge membre →
  coordinateur seul ; « monitorUUIDMismatch » → code 804) ; **invitation native =
  GC-clone** — en-tête `x-sonos-clone-gc` exactement 2 xrefs : BGCAS `0x102d8918`
  (vtable+212) / BCG `0x102d8df8` (vtable+208), canal :1400 SOAP ; racine :1843 =
  hypothèse **TLS mutuel authentifié** (404 nu non accepté par la sonde → purge).
  Lacunes : seuil STRIKE/période non pinnés, construction requête HTTP partielle.
- **Nuance empirique vs (c)** : le groupe est resté convergé **8+ min sous
  hammering continu en 404 nu** (actif encore à 00:35:58, ~3,4 Hz) — soit seuil
  STRIKE élevé, soit toute réponse HTTP remet le compteur à 0, soit le gate ne
  s'applique pas à ce chemin. Risque de purge différée tracé par le monitor
  (§9). Détail : GROUPING.md §9.8.
- Captures sensibles /tmp (chmod 600, JAMAIS committer) : zp_zgs_t5/t6.xml
  (convergence ZP120), era_zgs_after.xml (confirmation tiers),
  gt_zp1400_root.txt (empreinte 403 GT), group_stability.log.

## 11. Matin (~07:20–07:40) — détection app confirmée + Era au groupe + radio (actions user)

- **~07:2x — user : « Il semble détecté dans l'app Sonos ! »** → la VM est visible
  côté app officielle. Première confirmation app-side réelle, en sus du AddMember
  SUCCESS 00:26:47 (§2).
- **Groupe élargi** : ZGS ZP120 à ~07:3x = gid `:857309520` **[ZP120 coord, Era 100,
  VM] (3 membres)** — l'Era (.132) a rejoint **après 07:10** (dernier échantillon
  monitor 07:10:49 encore à 2 membres). Le ZGS de la VM ne connaît toujours que
  [ZP120, VM] (connaissance topologique de la VM périmée sur l'Era — cosmétique,
  la VM n'est pas coord). Origine probable : action user via l'app (à confirmer).
- **Lecture (action user, user réveillé)** : ZP120 = **PLAYING**
  `x-rincon-mp3radio://…` (radio internet), volume **18** ; la VM **miroir** l'état
  coordinator (member_align) = PLAYING même URI, volume **25**. Les deux ≤ 30 ✓.
  **La VM ne produit PAS de son réel** (ffmpeg/ffplay absents de la machine =
  simulation d'état uniquement) ; le son réel sort de ZP120 + Era. Règle « aucune
  musique » de la nuit levée (user réveillé) — musique lancée par le user, pas par nous.
- **Détail GT nouveau** : chemin nu `/AVTransport/Control` sur ZP120 → **405 « Method
  Not Allowed » (Allow: GET, HEAD) + page HTML GT** (même fingerprint que la racine
  403 : X-Frame-Options DENY, CSP frame-ancestors none, Server Sonos/86.10-80260) ;
  le vrai chemin de contrôle = **`/MediaRenderer/AVTransport/Control`**. → à répliquer
  côté VM httpd (405 + page GT sur POST de chemin inconnu) — backlog mineur.
- Monitoring clos 07:11 (§9 décompte final). Serve pid 1675822 sain, 0 traceback.
  Veille légère lecture seule programmée (~07:51).

## 12. Déploiement matin (feu vert user ~07:26) : patchs A+B + re-join — RÉUSSI

- **User** : « Dans une pièce Virtual Room oui, essaie de lancer avec tes
  patchs :) » → VM détectée dans l'app en **pièce séparée « Virtual Room »**
  (détection app-side complète) + feu vert déploiement.
- **Script re-join adapté multi-membres** (`tools/rejoin_zp120.py`) :
  `OtherMembers` = TOUS les membres courants hors coord/VM (séparés par des
  virgules) — **préserve l'Era** ; le short-circuit « déjà groupé » vérifie
  désormais le ZGS de la VM elle-même (celui du ZP120 peut être périmé après
  restart).
- **Restart 07:27:0x** : kill 1675822 → **nouveau pid 1704767**. Piège lancement :
  le paquet n'est pas pip-installé — `python3 -m sonosvm` exige
  `PYTHONPATH=src` depuis cwd `sonosvm/` (première tentative échouée « No module
  named sonosvm » ; `-I` ignore PYTHONPATH → tester l'import sans `-I`).
- **Fix B vérifié** : racine `GET /` → **403 + HTML GT 97 o** (X-Frame-Options
  DENY, CSP frame-ancestors none, Cache-Control no-cache) sur **:1400 ET :1843**
  (en TLS — `curl -k https://` ; :1843 est un listener TLS, mes tests curl en
  clair étaient donc hors sujet). dd `/xml/device_description.xml` → 200 (rappel :
  le chemin réel est sous `/xml/`). ZP120 l'a fetché dès 07:27:09.
- **Convergence rapide de ZP120 SANS VM** : GM NOTIFY seq=0 standalone de la VM →
  ACK 200 → ZGS `[ZP120, Era]` en ~26 s ; radio PLAYING préservée.
- **Re-join 07:27:35** : BGCAS (coord=ZP120, gid `:857309520`,
  **OtherMembers=Era**, ResumePlayback=0) → POST 200 → **convergence < 3 s**
  (vs 10-15 s la nuit) : ZGS ZP120 = ZGS VM = [ZP120 coord, Era, VM] ; **Era fw97
  (tiers) confirme aussi**. Livraison : GM seq=1 (388 o) → ZP120 200 + Era 200 ;
  ZGT seq=1 (2 812 o) → MA 200 ; AVT seq=1/2 → MA 200.
- **Radio intacte** : ZP120 PLAYING mp3radio vol **18**, VM miroir PLAYING vol
  **25** (≤30 ✓). La VM ne produit pas de son réel (pas de ffmpeg).
- **Observations nouvelles** :
  (a) **hammering `GET /` ARRÊTÉ après restart** — 0 ligne depuis .132/.214 après
  07:27:32 (vs ~47 Hz cumulés la nuit) ;
  (b) **l'Era (.132) sonde désormais la VM en API v1 WebSocket** — :1843 TLS →
  `/websocket/api` ver=13 proto `v1.api.smartspeaker.audio` → `getInfo`
  playerId=VM, householdId=local, + pings 5 s (cycles de connexion) — comportement
  fw97 à analyser (remplace-t-il le TopologyMonitorProbe fw86 ?) ;
  (c) **.116 toujours actif** (SUBSCRIBE ContentDirectory + NOTIFY 200) ;
  (d) **1 097 225 connexions TLS sur :1843 durant la nuit** — ZP120/Era martelaient
  en TLS (pile réelle), jamais en clair.
- **Fix A** : déployé ; la livraison https://…/notify n'a pas été sollicitée dans
  cette fenêtre (ZP120 a re-subcrit GM/DP en clair sur :1400) ; le gap ClientHello
  Python → :1843 réel reste connu (livraison RC https encore bloquée côté VM).
- **Monitor relancé** (pid 1704886, 8 × 150 s ≈ jusqu'à ~07:48) : 1re ligne
  07:27:52 GROUPED gid=:857309520 members=3, serve=1704767.

## 13. Slider volume « Virtual Room » — diagnostic + correctif (07:31 → 07:36)

- **Symptôme (user ~07:30)** : groupe OK dans l'app, mais **aucun slider de
  volume** pour la pièce « Virtual Room » (VM).
- **Diagnostic** (log 07:27–07:29 + source + aiosonos v0.5.2 + GT sonde 22/12
  20:55 `elr_out_ws.txt`) :
  - l'app (.126) envoie `playerVolume#subscribe` {playerId VM, durationSecs
    3600} — et **jamais** de getVolume (ni WS ni REST ; seul MA poll) → l'UI
    volume de l'app est **totalement pilotée par événements** ;
  - la VM ACKait génériquement `type:"none"` + `{}` (fallback) puis se taisait
    → aucune valeur de volume → **pas de slider** ; l'app restait connectée
    (pings ~30 s) sans événement.
- **Correctif** (`httpd.py` + `__main__.py` + `follow.py`), déployé **07:33:50**
  (restart → pid **1707086**) :
  1. `playerVolume/groupVolume#subscribe` → ACK type none (accepté par l'app,
     APP_DEVICE_CONTRACT §3.1) + **événement d'état immédiat**
     `{_objectType, volume, muted, fixed}` — forme aiosonos (event_type =
     namespace, event_key = playerId|groupId) ;
  2. **registre `_ws_subs` par connexion** + `_ws_broadcast_volume()` :
     diffusion à tout changement de volume (WS setVolume, SOAP `_set_volume`,
     miroir follow.py, setMute) via hook du listener GENA RC (`__main__.py`) ;
  3. **miroir du volume de groupe** (`QueueFollower._sync_loop`, tick 2 s) :
     `GetGroupVolume` au coordinateur sur `/MediaRenderer/GroupRenderingControl/
     Control` — chemin RÉEL existant sur ZP120 fw86.10 (vérifié live) → la VM
     partage le volume du groupe comme le firmware réel (passif : pas de borne
     ≤30, la règle borne les sets actifs) ;
  4. **forwarding setVolume WS** → `SetGroupVolume` coordinateur si membre du
     groupe (best-effort ; sans ça le miroir 2 s reverrait la valeur), borné
     **≤30 ABSOLU** (règle user) ;
  5. `getVolume` : ordre de clés `{volume, muted, fixed}` = GT réel
     (l'ancien `{fixed, muted, volume}` venait d'aiosonos — cosmétique).
- **Test hors-ligne** (mock device, `/tmp/test_vol_ws.py` — 600) : subscribe →
  ACK+événement ✓ ; unsubscribe → retrait registre ✓ ; getVolume ordre GT ✓ ;
  setVolume 55 → clamp 30 ✓ ; broadcast playerVolume+groupVolume ✓.
- **Déploiement** : restart 07:33:50 + re-join `tools/rejoin_zp120.py`
  07:33:54 — convergence **<1 s** [ZP120 coord, Era, VM] (Era préservé,
  OtherMembers=Era), ZGS VM+ZP120 à +3 s et +12 s, monitor **07:35:22
  GROUPED members=3 serve=1707086**. Radio ZP120 **jamais coupée** (PLAYING
  vérifié pendant le restart).
- **Observations live post-déploiement** :
  - MA (.2) `playerVolume:1#subscribe` 07:34:01 → **2 frames** (ACK +
    événement) = mécanisme prouvé en conditions réelles ;
  - volume groupe ZP120 = **14** (18 à 07:10 — action user probable ?), la VM
    le **miroir** (GetVolume VM → 14) ✓ ;
  - app reconnexion 07:34:04 + ré-énumération (hardwareStatus/trueplay/timers/
    effectiveSettings/upnpDeviceProperties ×8/upnpAudioIn) mais `playerVolume`
    pas encore re-abonné → **l'utilisateur doit rouvrir la pièce « Bureau
    Virtuel »** dans l'app pour déclencher le subscribe (et voir le slider).
- **Reste en cours** : agent RE statique APK (ce qui pilote le slider, ACKs
  upnp* attendus, `playbackExtended`) — affinage possible ensuite ; gid périmé
  `VM:1` (playbackExtended#subscribe de l'app) non traité — événement
  `groupCoordinatorChanged` différé (valeurs de statut non GT).

**Addendum 07:37 — agent RE APK + correctif ACK `upnp*` + redéploiement + reconfiguration réelle du ZP120.**

- **Agent RE statique APK (terminé)** : le slider de volume de l'app est 100 % piloté par
  événements — `RoomVolumeRepo` souscrit `playerVolume` (bind sur la vue pièce), l'UI lit un
  Float qui reste `null` sans événement (`cf7.g` → tag « groupVolumeSlider ») ; volume hors
  0-100 ignoré ; l'app n'appelle **jamais** `getVolume` pour le slider (seule MA le fait).
  Les subscribes `upnp*` passent par la machine à états q6j/k5j : le body ACK est désérialisé
  en `UpnpResponse {result, logicalSID, subscriptionDurationSecs}` — `result≠0` = échec dur,
  SID/durée ≤0 = « unexpected response », timeout subscribe **10 224 ms** (`ec3.n`).
  Corrélation observée : `upnpQueue#subscribe` unsubscribes exactement 10 s plus tard
  (07:29:14→24) = timeout dû à l'ACK générique `type:"none"` + `{}`.
- **Correctif `upnp*` (httpd.py)** : tout `upnp*#subscribe` avec `playerId` (sauf
  `upnpAlarmClock`, qui garde son événement initial GT Era 20:17) → ACK `type:"upnpResponse"`
  `{_objectType:"upnpResponse", parameters:[], logicalSID:_next_sid(pid), result:0,
  subscriptionDurationSecs:écho}` — PAS d'événement initial (forme par namespace non GT :
  « rien d'inventé »). Test hors-ligne `/tmp/test_vol_ws.py` étendu → **10/10 OK**
  (ACK seul, écho durée 1800/3600, non-régression alarmClock, repli sûr sans playerId).
- **Redéploiement 07:37:02** (pid 1708176) + re-join <1 s → monitor 07:37:52
  **GROUPED gid=…857309521 coord=ZP120 members=2**.
- ⚠️ **Reconfiguration du vrai ZP120 observée** (~2 s après le kill de la VM, **avant** notre
  BGCAS synthétique — la lecture outil 07:37:03 montrait déjà le nouveau gid sans Era) :
  groupe `[ZP120 coord, VM]` = nouveau gid `857309521` ; **Era standalone** (propre groupe
  `gid=857309520 coord=Era`) ; **radio ZP120 STOPPED** (GetTransportInfo ~07:38, URI vide).
  Cause indéterminée — de notre côté : sondes lecture seule + BGCAS posté à la VM uniquement
  (le re-join 07:33 avait laissé la radio PLAYING) ; hypothèses : re-coordination fw86 réelle
  sur perte de membre (Era sondait la VM à ~43 Hz — pourrait ne pas avoir répondu à temps),
  ou action user dans l'app. Volume : groupe ZP120 = **18** = miroir VM **18** ✓
  ( était 14 à 07:33 — changement 07:33-07:37, probablement user dans l'app). Radio :
  à relancer par l'user (aucune opération playback sur le vrai Sonos de notre côté).
- **Preuve live du fix slider** : app .126 reconnectée 07:37:02 → `playerVolume#subscribe` →
  **2 frames (ACK + événement immédiat)** → événement volume `vol=18` poussé 07:37:05 ;
  MA .2 idem (07:37:12). Slider attendu dans la pièce « Virtual Room » (volume 18).
- Note : logs bruts VM (`/tmp/sonosvm_lan.log`) = JWT en clair dans les lignes
  `ws TEXT … authorization` — jamais committer/recopier (règle active ; mask AVANT extrait).

## Matin 23/12 — post patch B : 403 vérifié + ZP120 hors ligne (relevé 08:20)

- **`GET /` → 403 déployé depuis 07:27, vérifié** : 68 876 × 403 depuis
  (dernier 404 : 07:19:42) ; sondes :1400/:1443/:1843 + boucle locale →
  403/97 o ; l'**Era réel** (:1443) rend un 403/97 o **identique au byte près**
  = empreinte conforme (httpd.py:91-97 + route :1318).
- **Hammering continue, Era seul** : 23 053 × `GET / -> 403` sur 08:10-08:19
  (~38 Hz vs ~46 Hz la nuit où ZP120 martelait aussi) = TopologyMonitorProbe
  périodique normal, zéro impact (nuit : 1 096 279 × 404 encaissés sans purge).
- ⚠️ **ZP120 réel hors ligne ~07:56** : dernière activité 07:55:31 (`GET /`
  → 403) + NOTIFY FAIL TimeoutError VM→ZP120 07:56:42 ; depuis ARP `FAILED`,
  ping/curl KO (le `HTTP=000` de la sonde `GET /` :1400 = déjà hors ligne).
  Groupe dissous : **VM standalone** (GetZoneGroupState 08:19 : `gid=…:1
  coord=VM members=[VM]`), Era en ligne standalone (ARP REACHABLE, martèle
  encore). Cause indéterminée (alim/WiFi/reboot). Re-join à son retour :
  `tools/rejoin_zp120.py` (BGCAS synthétique) ou l'app.
- Annexes : `.191` inconnu (OUI 18:0b:1b) fetch nos `device_description.xml`
  + `group_description.xml` toutes les ~2 h (22:15→08:15, toujours 200) — hors
  catalogue, inoffensif. Kit Sub préparé (icône `icon-Sub.png` → htdocs, servi
  à chaud 200/2 276 o) : voir SUB_FIRMWARE.md §7 — non déployé (restart = perte
  de groupe ; VM de toute façon standalone).
- **08:22 — ZP120 de retour** (~08:21) : ARP REACHABLE (même uuid
  `RINCON_020000000002…`), ZGS en lecture seule = `gid=…857309522
  coord=ZP120 members=[ZP120]` → **reboot confirmé** (gid incrémenté depuis
  857309521), standalone. VM toujours standalone (`gid=…:1`). Re-join
  `[ZP120, VM]` outillé (`tools/rejoin_zp120.py` s'adapte au gid courant) mais
  **en attente feu vert user** (règle veille : rejoin seulement si autorisé ;
  user informé). Radio ZP120 non sondée (sonde unique ZGS) — présumée STOPPED.
- **08:33-08:35 — fix RST NOTIFY :1843 (mTLS) + re-join + conformité HA.** Cause
  racine identifiée (détail complet `docs/NOTIFY_TLS_1843.md`) : PAS le
  ClientHello — le :1843 fw86 y répond en ENTIER (ServerHello+Certificate+
  CertificateRequest[CA « Sonos Device Authentication Root CA »]+ServerHelloDone)
  puis **RST le flight 3 client si le Certificate est vide** (le serveur choisit
  le chemin RSA 0x009c pour Python/replay ; openssl « passait » parce qu'il
  négociait ECDHE-GCM 0xC02C qui tolère le cert vide). Sélection de cipher non
  déterministe par le hello (hellos byte-identiques, OpenSSL 3.5.5 des deux
  côtés) — quirk non résolu, sans impact. **Fix = mTLS avec la cert device**
  (certB.pem/donor-key.pem en cert client — ce que font les vrais Sonos) :
  `http_notify.configure_client_cert()` + `_client_ssl_ctx()`, câblé dans
  `__main__.py`. Vérifié : Python+cert **5/5** (0xC02C) + **3/3** (0x009c forcé),
  Era fw97 **2/2** (non-régression), contrôle sans cert KO ×3 ; **bout en bout
  `notify()` → ZP120:1843/notify → HTTP 200 du vrai fw86** (08:33:51).
  serve redémarré **08:33:05 (pid 1714025)** ; **re-join [ZP120 coord, VM]
  08:33:10** (feu vert = « J'ai rallumé le ZP120 si tu as besoin ») —
  GroupManagement seq=1 → NOTIFY **200** vers ZP120 ET Era : ils s'abonnent à
  la VM avec **cb=http://<ip>:1400/notify (clair)** — la livraison :1400
  marchait déjà ; :1843 est désormais opérationnel aussi. NOTIFY
  RenderingControl → 500 rendu par l'app (.2:1401) — côté app, noté.
  Conformité HA (constat user) : description VM = **format exact du GT ZP120
  réel** (GET unique en ligne) : modelNumber ZP120, modelName « Sonos
  Connect:Amp », serialNum « …:9 », MACAddress colonnes, hardwareVersion
  identique ; soco 0.32.6 (chemin HA) extrait `mac_address` de
  `serialNum.split(":")[0]` et `model_name` = modelName nu → **« (17) » dans HA
  = device registry périmée d'avant le fix 00:25** (supprimer/re-ajouter
  l'appareil Virtual Room dans HA). Écart noté non corrigé : softwareVersion
  VM 86.11-82170 vs ZP120 réel 86.10-80260. MODEL_CATALOG.md complété (54
  modèles, 31 identifiés retail, squelette profils any-model §6.3).
- **08:34 — activité app/Era post-fix (logs) + HA confirmé.** À 08:34:02 l'app
  (.2) appelle `AVTransport/BecomeCoordinatorOfStandaloneGroup` sur la VM → la
  VM redevient coordinatrice standalone (**groupe [ZP120, VM] dissous** ; ZGS :
  gid `…E1E201400:1`), GroupManagement seq=2 → NOTIFY 200 vers Era+ZP120 ; puis
  08:34:08 `SetAVTransportURI x-sonosapi-stream:tunein%3A4371` + `Play` sur la
  VM → état transport VM = PLAYING (sans moteur audio → **aucun son produit,
  aucun HP réel dans le groupe**). Probablement action user dans l'app (à
  confirmer). Era (.132) sonde la VM en v1 API WS toutes les ~15 s depuis
  08:33:46 (ClientHello :1843 → 101 → `getInfo` householdId « local » → close
  ~10 s) — inoffensif, signal RE. 08:33:10-12 : premiers NOTIFY app → 500 sur
  AVTransport/RenderingControl seq=0 puis 200 ensuite (listener app). **HA :
  user confirme la conformité après redémarrage** (« C'est OK dans HA, j'ai
  redémarré et c'est conforme »).
