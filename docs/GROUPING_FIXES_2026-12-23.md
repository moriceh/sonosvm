# Les 4 fixes groupement — 2026-12-23 (implémentés + testés, en attente de redéploiement)

**Autorisation** : « oui vas-y code les 4 fixes » (user, interactif).
**Contraintes respectées** : 100 % offline (loopback + in-process) — PAS de restart
du serve (pid 1723239 tourne toujours sur l'ancien code), PAS de POST vers de vrais
Sonos, PAS de commit (HEAD `c104a3d`, décision user en attente).

Les 4 fixes visaient la convergence de groupe de la VM (« Virtual Room »,
192.0.2.43) démontrée sur le terrain la nuit du 23/12 (ZP120 coordinateur +
VM membre : voir `GROUPING_LOCAL_RE.md`, `GROUPING_LOCAL_FW_RE.md`,
`RAPPORT_GROUPEMENT_NUIT_2026-12-23.md`). Rappel du cadre PROUVÉ : le
groupement Sonos est **LOCAL** (la VM + soco/HA groupent en 100 % LAN), la
propagation de topologie entre devices se fait par **maillage GENA** (payload
ZoneGroupState / GM), pas par push SOAP coordinateur→membre.

---

## Fix 1 — Ingestion GENA des pairs (convergence topologique)

**Problème** : la VM était serveur GENA uniquement (`events.py` : elle PUBLIAIT
son état mais n'écoutait jamais personne). Rejoindre un groupe réel
multi-membres laissait la VM rapporter seulement `[coord, soi]` (« ZGS stale »
— GROUPING_LOCAL_RE #9/#10). Or les vrais players tournent en maillage :
terrain 23/12 00:31 — ZP120 (coordinateur) a fetché la description VM sur
:1843, s'est abonné à son GENA (GM+DP), et a ingéré son GM NOTIFY
(LocalGroupUUID) dans son ZGS.

**Implémentation** :

* **Nouveau module `src/sonosvm/gena_client.py`** :
  * `GenaClient` — SUBSCRIBE (`NT: upnp:event`, `CALLBACK: <cb>/notify`,
    `TIMEOUT: Second-1800`) vers `<peer>/<Service>/Event`, boucle de renew
    (re-SUBSCRIBE complet avant expiration, SID envoyé aussi), UNSUBSCRIBE
    best-effort, `dispatch_notify(headers, body)` (routage par SID, handler
    async `(service, props)`).
  * `parse_zone_group_state(zgs)` — parseur tolérant des DEUX formats wire :
    S1 `<ZonePlayer uuid=…><ZoneName>…` et S2 `<ZoneGroupMember UUID=…
    ZoneName=…/>` (templates.py). Retour `[(coordinator, gid, [(uuid, name)…])]`.
  * `parse_propertyset(body)` — forme UPnP plate `<e:property><VAR>…</VAR>`
    avec dé-échappement unique (le ZoneGroupState arrive échappé dans le
    propertyset).
* **`httpd.py`** : route `NOTIFY /notify` entrant (méthode NOTIFY — c'est ce
  que `http_notify.py:89` envoie) → dispatch GenaClient par SID ; 412 = SID
  inconnu (précondition GENA échouée), 200 si matché.
* **`device.py`** — câblage du maillage :
  * `_join_remote` (chemin x-rincon, joiner) : adoption **one-shot** de la
    liste COMPLÈTE de membres du coord (GetZoneGroupState lecture seule au
    join, plus seulement `[coord, soi]`) + SUBSCRIBE continu au
    ZoneGroupTopology du coord.
  * `_group_join` (chemin AddMember, coordinateur) : SUBSCRIBE au
    GroupManagement du membre — miroir du comportement réel observé 00:31.
  * `_become_coordinator` (chemin membre) : SUBSCRIBE au ZoneGroupTopology
    du coord (locate via discovery).
  * `_become_standalone` : `unsubscribe_all()` (sortie du maillage).
  * `_ingest_coord_zgt(coord_uuid, …)` — réconciliation membre ← ZGT du coord.
  * `_ingest_member_gm(member_uuid, …)` — côté coordinateur : signal de
    cohérence SEULEMENT (divergence LocalGroupUUID loggée, pas d'action —
    les verbes de renegotiation réels ne sont pas RE ; gap honnête).

**Décision de conception importante — règle des adhésions « confirmées »** :
la première version de `_ingest_coord_zgt` démettait en standalone tout membre
absent du ZGT du coord. Bug de conception attrapé avant les tests : un joiner
`x-rincon:` vers un **coord VM** est invisible pour ce coord (le coord VM
n'apprend jamais les joiners x-rincon — gap #10, PAS de verb joiner→coord dans
le protocole réel : soco n'en envoie pas, le RE fw joiner-side valide
localement + pull l'état du coord — GROUPING_LOCAL_FW_RE §2). Le
`notify_initial` du coord (ZGS sans le joiner) l'aurait démis **immédiatement**
après son join optimiste.

Règle retenue (`Device._coord_confirmed: set`) :

* le ZGT du coord **nous contient** → adoption du roster complet + adhésion
  **confirmée** (`_coord_confirmed.add(coord)`) ;
* on était **confirmé** et le ZGT du coord ne nous contient plus → retiré →
  `_become_standalone()` (sémantique BCOSG) ;
* **jamais confirmé** (joiner x-rincon vers coord VM, gap #10) → la croyance
  joiner-side est **conservée** (pas de dépromotion), mais le roster des
  AUTRES membres suit la vue autoritaire du coord.

Anti-tempête : n'émet ZGT/GM que si la vue change réellement (set d'uuids /
coordinateur / gid). Un NOTIFY reçu rafraîchit l'expiration de l'abonnement.

**Gaps honnêtes (documentés dans gena_client.py)** :
* URL de callback : les vrais annoncent `https://<ip>:1843/notify` (mTLS
  household) ; la VM annonce son `http://<host>:<port>/notify` en clair.
  Livraison **VM↔VM prouvée par les tests** ; livraison vers un VRAI device
  sur callback http clair **NON prouvée** (le fw réel exige peut-être la
  variante :1843 mTLS).
* Renouvellement = re-SUBSCRIBE complet ; sémantique de renew du fw réel non RE.
* Ingestion best-effort : pair injoignable/sans GENA → pas d'abonnement
  (loggé, jamais raise).

---

## Fix 2 — Description conforme retail (vérification + pin de non-régression)

**Statut découvert** : l'alignement retail était DÉJÀ committed dans `c104a3d`
(« description retail ZP120 »). Terrain : AddMember 806 → **807 SUCCESS**
(23/12 00:26:47, log code 185) après cet alignement. Le fix se réduit donc à
une **vérification + pin** : nouveau `tests/test_description.py` (10/10) :

* identité minimale : description parse en XML valide, aucun `#TOKEN#` non
  résolu ;
* identité donor (ZP120 retail) : `<modelNumber>ZP120</modelNumber>`,
  `<zoneType>3</zoneType>` (series C100), `<audioTxProtocol><version>3</version>
  </audioTxProtocol>` (imbriqué, défaut profil `node_proto_versions`),
  `<nsVersion>42</nsVersion>`, hardwareVersion `1.17.3.1-2.1`,
  displayVersion `17.2.7`, XML valide, aucun token non résolu.

⚠️ Le test n'imprime AUCUN secret d'identité — uniquement des valeurs retail
génériques et des noms de tokens.

---

## Fix 3 — `RemoveMember` implémenté

**Avant** : no-op (`return {}`) — `device.py`. **SCPD réel**
(fixtures/htdocs8611/xml/GroupManagement1.xml:94-103) : `RemoveMember(MemberID)`
en entrée, **AUCUNE sortie** → réponse `RemoveMemberResponse` vide.

**Vrai fw** : gm_impl porte RemoveMember/localRemoveMember
(0x10bb6c80 / 0x10bb7028 — JOIN_FLOW_RE §5) + validations 800-séries
(rôle/contexte du membre — non modélisées, gap honnête).

**Émulation virtuelle** (`Device._group_leave`) :
* gardes **716** : MemberID vide, soi-même, le coordinateur (retrait du coord
  non modélisé), membre inconnu du groupe ;
* retrait du membre + coordinateur défensif conservé ;
* best-effort : push `BecomeCoordinatorOfStandaloneGroup` au membre retiré
  (locate via discovery, miroit du motif locate+post de `_group_join`) ; le
  membre retiré converge AUSSI seul via l'ingestion GENA du ZGT (fix 1) ;
* émission ZGT + GM ; dispatch `_ctl_GroupManagement` mis à jour pour
  propager `(out, code)`.

---

## Fix 4 — `CurrentURI` esclave servi NU `x-rincon:<coord>`

**Avant** : `_join_remote` set `CurrentURI = x-rincon-queue:<coord>#0` (forme
conteneur queue). **Réel** : un membre joiné rapporte `CurrentURI =
x-rincon:<coord>` **nu** (soco `snapshot.py:37`). Conséquence côté HA : la
détection précoce de coordinateur (`speaker.py:598-617`) exige
`av_transport_uri == current_track_uri` **et** `startswith("x-rincon:")` —
`x-rincon-queue:…` ne matche PAS (hyphen vs colon) → la VM n'était jamais
détectée comme membre par HA avant le prochain ZGS.

**Implémentation** (`device.py` `_join_remote`) : `p.set_uri(f"x-rincon:{coord_uuid}")`.
Invariants préservés :
* la forme conteneur `x-rincon-queue:<coord>#0` reste l'**ObjectID Browse** de
  la queue du coord (`follow.py fetch_queue`) ;
* le gate `_apply_queue` de `follow.py` (`startswith("x-rincon-queue:")`) est
  laissé **inchangé** — no-op naturel pour un membre joiné (le bootstrap ne
  se déclenche plus) ; les changements de piste sont possédés par
  `member_align` (poll TrackURI du coord) ;
* ordre dans `_join_remote` : `follower.start()` AVANT l'émission AVT →
  l'événement de join émis porte bien l'URI nue → détection HA fire ;
* docstrings `follow.py` (module + `_apply_queue`) mises à jour.

---

## Tests (tous verts, 2026-12-23 ~14:15)

| Test | Résultat | Couverture |
|---|---|---|
| `tests/test_group_ingest.py` (**nouveau**) | 15/15 | parseurs S1/S2 + propertyset, dispatch SID (matché/inconnu→412), adoption roster complet, anti-tempête NOTIFY, dépromotion après adhésion confirmée perdue, joiner fantôme gap #10 (garde + roster suit coord), garde coordinateur, `_ingest_member_gm` signal seul |
| `tests/test_group_mesh.py` (**nouveau**) | 15/15 | 3 VMs loopback : AddMember(B) → [A,B] des deux côtés ; C x-rincon:A → adoption COMPLÈTE [A,B,C] + gid de A + URI nue (fix 4) ; survie du joiner jamais confirmé ; gardes RemoveMember 716 (GHOST, soi-même) ; RemoveMember(B) → A standalone, B standalone (BCOSG+GENA), roster de C suit le coord [A,C] |
| `tests/test_join_legacy.py` (mis à jour) | 11/11 | assertion CurrentURI → forme nue `x-rincon:<coord>` (fix 4) ; le maillage GENA ne casse pas le chemin legacy |
| `tests/test_description.py` (**nouveau**) | 10/10 | pin retail fix 2 (voir ci-dessus) |
| `tests/run_all.sh` (suite complète) | 891 PASS, 0 failures | test_wire, test_tunein, test_profiles, test_hwptp, test_app_loopback, test_group_two_instances |

**Topologie du test mesh** (contrainte discovery lo : chaque device sonde
`(son port ssdp, 1901, 1902)` — la 3e VM sur ssdp 1903 est introuvable par
les autres, mais trouve A et B elle-même, ce qui suffit : le join x-rincon et
les SUBSCRIBE sont côté C ; A n'a jamais besoin de trouver C) :
A http 1430/ssdp 1902, B 1431/1901, C 1432/1903.

**Fix collatéral (test seul)** : `tests/test_app_loopback.py:122` pinait
l'ancienne forme d'instance mDNS « sonos-02… » — or le responder annonce le
format RÉEL capturé 24 fév. : instance = `<uuid>@<room name>` (« Sonos-<MAChex> »
est le hostname du record A, PAS l'instance — discovery.py:347). Échec
démontré **préexistant** (reproduit sur baseline HEAD `c104a3d` propre via
worktree temporaire) — assertion alignée sur le format RE, test-only.

---

## Test terrain 2026-12-23 14:34→14:41 — [ZP120, VM] matériel RÉEL (feu vert user)

> « Oui oui tu peux lancer tes tests aujourd'hui, je t'y autorise, fais tout
> ce dont tu as besoin ! » — restart serve + rejoin autorisés. **Le commit
> reste HORS feu vert** (règle permanente : rien committer sans décision user).
> Question user sur les certificats : les tests loopback tournent SANS
> certificats (http nu) ; la VM LAN garde les certificats donateur récupérés
> (certB.pem CN=020000000002 + donor-key.pem) sur :1843 mTLS.

### Règles respectées
Aucun Play, aucune modification de volume, **aucun POST vers ZP120** (seules
lectures : fetch ZGT + SUBSCRIBE ZGT côté VM dans le flux de join). Radio
ZP120 laissée STOPPED (jamais relancée). Volume VM : aucun SET (le `vol=18`
observé = mirror PASSIF du volume de groupe ZP120 via GetGroupVolume —
comportement documenté follow.py, ≤30 de toute façon).

### Cycle 1 (14:34) — join RÉUSSI, bug member_align attrapé
* Join `SetAVTransportURI(x-rincon:RINCON_02000000000201400)` sur la VM
  elle-même → 200. VM **adopte le roster de ZP120** : coord=ZP120,
  gid `RINCON_02000000000201400:857309522` (gid AUTHORITATIF tiré du ZGT de
  ZP120 — pas fabriqué), members [ZP120 « Connect:Amp Room », VM « Bureau
  Virtuel »]. Branche = **phantom** (gap #10 : ZP120 ne connaît jamais le
  joiner x-rincon — la VM garde sa croyance, le roster des autres suit le
  coord). La VM a émis GM/ZGT/AVT seq=1 → tous abonnés 200.
* **GENA réel↔VM PROUVÉ dans les DEUX sens** : NOTIFY entrants .214→VM
  `/notify` **200** ×2 (SID matché → subscription VM au ZGT de ZP120 établie) ;
  NOTIFY sortants VM→.214:1400/notify **200** (ZP120), VM→.132:1400/notify
  **200** (Era 100), VM→.2:1401 **200** (HA — ZGT/AVT/RC). Les callbacks
  GENA des réels sont en **http nu** (:1400 ou :1401, path `/notify` ou `/`)
  — le mTLS :1843 est le port HH/WS app, PAS GENA. Le « gap honnête
  livraison real→VM » est donc **levé positivement** (direction real→VM et
  VM→real, http).
* Après restart VM : HA (.2) **resubscribe aux 6 services** (ContentDirectory,
  DeviceProperties, AlarmClock, AVTransport, ZoneGroupTopology,
  RenderingControl — timeout=1200, cb :1401) + notify_initial seq=0 ×6 → 200.
* **BUG attrapé au terrain** : `CurrentURI` = `x-rincon-mp3radio://…nrjaudio…`
  (radio NRJ retenue par ZP120 STOPPED) au lieu du NU `x-rincon:` —
  `member_align` (device.py) écrasait `p.uri` avec la TrackURI du coord au
  premier tick du follower (le garde ne protégeait que `x-rincon-queue:`).
  Non-conforme firmware réel (soco snapshot.py:37 : CurrentURI membre réel =
  NU x-rincon).
* Tag réel `GetTransportInfo` = **`CurrentTransportState`** (pas
  `TransportState`) — STOPPED/OK : aucune musique nulle part.
* Cleanup BCOSG cycle 1 : ZGS 1 membre, gid `:1`, GM seq=2 → 200 ×3 ; NOTIFY
  entrant ZP120 APRÈS unsubscribe VM → **412** (SID inconnu = comportement
  correct — route 412 vérifiée face à un réel).
* **Défaut observé** : CurrentURI NU `x-rincon:` **restait** après
  standalone — incohérent (risque que HA relise un membership). Pas de preuve
  RE directe de l'URI post-BCOSG réel → règle DÉDUITE (forme membre uniquement).

### Fix terrain 1 — member_align : CurrentURI NU préservé (mirror piste)
* `player.py` : champ **`track_uri`** NOUVEAU (piste du coord mirrorée —
  GetPositionInfo TrackURI / CurrentTrackURI), séparé de `uri` (CurrentURI).
  `set_uri` le vide (nouvelle URI = mirror périmé).
* `member_align` : `bare_member` (`x-rincon:` et PAS `x-rincon-queue:`) →
  la piste du coord va dans `track_uri`, **CurrentURI jamais écrasé** ;
  chemin non-nu (standalone, forme queue) = comportement hérité inchangé.
* `GetPositionInfo` TrackURI + `_props_avt` CurrentTrackURI =
  `p.track_uri or p.uri`.
* NOUVEAU `tests/test_member_align.py` (14 checks — incl. restart PLAYING sur
  changement de piste, standalone/queue inchangés, BCOSG §6).

### Fix terrain 2 — BCOSG : URI membre effacée (règle précise)
* `_become_standalone` : `if player.uri.startswith(("x-rincon:",
  "x-rincon-queue:"))` → uri/meta/track_uri vidés. **URI de CONTENU
  CONSERVÉES** (`x-rincon-mp3radio:`, `http…`, linein…) — un BCOSG sur device
  standalone avec son propre contenu ne doit rien effacer. [DÉDUIT — règle
  raisonée, pas de capture directe post-BCOSG.]
* Assertions : test_join_legacy (12/12) + test_member_align §6 (14/14).

### Pièges attrapés au passage
* **Wrapper serve** : `$!` après `PYTHONPATH=src nohup … &` = pid du WRAPPER
  bash, pas python — tuer le wrapper laisse python VIVANT avec les ports
  1400/1443/1843 (le « nouveau » serve suivant meurt alors
  `[Errno 98] address already in use` — pas de REUSEPORT sur les listen TCP).
  Remède : `pgrep -f "sonosvm serve --identity"` pour le vrai pid + contrôle
  propriétaire des ports via `ss -tlnp`. (Ancien serve réel = 1745123,
  enfant du wrapper 1745121.)
* `PYTHONPATH=src` OBLIGATOIRE pour `python3 -m sonosvm` (paquet sous src/) —
  premier restart mort « No module named sonosvm ».

### Cycle 2 (14:38) + cycle 3 (14:40) — vérification matériel
* Cycle 2 (code fix 1) : CurrentURI **NU après ticks follower** ✓ ; TrackURI =
  mirror NRJ ✓ ; STOPPED ✓ ; roster ZGS [ZP120 coord, VM] ✓ ; HA resubscribe
  6 services ✓ ; NOTIFY .214→VM 200 ×2 ✓.
* Cycle 3 (code fixes 1+2, définitif) : join → NU ✓ → BCOSG →
  **CurrentURI VIDE** ✓ → ZGS standalone 1 membre coord=VM ✓.
* Suites : **run_all 0 failures ALL GREEN ×2** (après fix 1 puis fix 2) +
  4 fichiers de test ALL PASS (member_align 14, join_legacy 12, group_mesh
  15, group_ingest 15).

### État final (14:41)
* VM = serve **pid 1745966** (`PYTHONPATH=src`), standalone propre, ports
  1400/1443/1843, mTLS :1843 certB.pem donateur.
* **ZP120 NON touché** : phantom (n'a jamais connu le join), standalone de
  son côté, radio STOPPED, zéro POST/Play/volume.
* HA/Era : VM réapparaît comme Sonos standalone (resubscribe auto).
* Device tiers .116 (fond de LAN) : discovery + SUBSCRIBE CD + POST action
  non supportée → 400 — réponse honnête.

### Encore non fait / attente décision user
* **Commit** : HEAD `c104a3d` inchangé — les fixes terrain (player.py,
  device.py ×2, NOUVEAU tests/test_member_align.py, test_join_legacy.py)
  ne sont PAS committés (règle permanente).
* `tests/run_all.sh` **inchangé** : les 4 fichiers de test nouveaux/actualisés
  ne sont PAS dans la suite (ajout possible sur décision user).
* Gaps RE restants : validations 800-séries RemoveMember du fw réel,
  sémantique renew GENA réelle, verbes de renegotiation GM (ingestion = log
  seul), gap #10 (par conception — pas de verb joiner→coord dans le réel),
  URI post-BCOSG réel [DÉDUIT, règle précise]. Levé ce session : livraison
  GENA real↔VM (http nu, les deux sens — prouvé terrain).
* Sortie audio audible VM (backlog, inchangé).