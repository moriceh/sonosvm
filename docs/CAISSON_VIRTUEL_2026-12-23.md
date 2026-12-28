# Virtual Sub — Sonos Sub simulé SANS certificat, join ZP120 réel, et du SON

**Date** : 2026-12-23, nuit (après le test terrain [ZP120, VM] de 14:34→14:41).
**Demande user (verbatim)** : « Tu me simules un Sonos sub qui s'appelle
"Virtual Sub" et qui join le ZP120 ? Donc sans certificat etc, juste en
local, et je veux voir s'il reçoit bien du son :) » + « continue, tu as toute
la nuit :) ».

**Règles permanentes respectées** : volume ≤30 % ; AUCUNE musique sur vrais
Sonos (le ZP120 reste INTACT — sa radio ne sera JAMAIS relancée par moi) ;
sondes ZP120 lecture seule ; rien committé sans décision user (HEAD c104a3d) ;
code universel (aucune carte locale — la preuve audio passe par les chemins
génériques mp3radio/TuneIn déjà en place).

---

## 1. Fix nuit — le chemin audio d'un membre joined (`player.py`)

Bug structurel attrapé en préparant la démo : un membre joined `x-rincon:`
NU **reportait** la piste du coordinateur (mirror `track_uri`, fix terrain
14:34) mais `_start_proc()` jouait `self.uri` = le NU `x-rincon:<coord>` →
« scheme non résoluble — PLAYING simulé, AUCUN son ». Le membre Sonos réel
joue le flux du groupe ; la VM doit faire pareil.

Trois changements dans `Player._start_proc()` (universaux, schéma-based,
aucune constante user-specific) :

1. **Piste mirrorée jouée** : `raw = self.track_uri or self.uri`.
   - Membre joined NU avec piste mirrorée → joue la piste du coord ;
   - standalone / forme queue / mirror vide → comportement inchangé
     (repli `uri` ; NU non résoluble → PLAYING simulé honnête, pas de crash).
2. **Volume rendu** : `ffplay -volume <0-100>` — échelle ffplay
   (0=min, 100=max, startup volume) = échelle Sonos 0-100. Avant : son au
   volume SYSTÈME de la machine, hors protocole. Borne défensive 0-100.
   La règle ≤30 reste appliquée aux SETS actifs (`httpd._apply_volume`) ;
   le mirror passif suit le volume réel du groupe (documenté exempt).
   Limite connue : `-volume` est un volume de DÉMARRAGE — un changement de
   volume en cours de lecture ne retouche pas le ffplay déjà lancé (backlog
   IPC/fifo).
3. **Pas de `-ss` sur flux live** : le group-sync utilisait `-ss <position
   coord>` — correct pour de la VOD seekable, DISASTREUX pour une radio live
   (position potentially des heures de flux écoulé → ffplay jetterait les
   paquets / se bloquerait). Drapeau `live` posé aux deux résoluteurs de
   flux radio (`x-rincon-mp3radio://` déplié, TuneIn résolu) → `-ss` sauté,
   le membre rejoint le bord live. VOD http/file : `-ss` conservé.

Tests : `test_member_align.py** étendu à **23 checks ALL PASS** (spawn
ffplay patché — hermeticité : URL jouée = piste mirrorée, `-volume` =
échelle Sonos, `-ss` présent en VOD / absent en live, mirror vide → aucun
spawn, standalone → propre URI). Régression : join_legacy ALL PASS,
two_instances 0 failures, mesh ALL PASS, run_all (voir §6).

---

## 2. Identité « Virtual Sub » — fraîche, neutre, sans secret

`identities/caisson.json` (répertoire **gitignoré** — jamais committé) minté
via `Identity.fresh(zone_name="Virtual Sub", port=1450)` :

- uuid `RINCON_02000000000601400` dérivé du mac aléatoire
  `02:00:00:00:00:06` (locally administered, unicast) — `mac_to_uuid` ;
- serial `020000000006G` (mac-hex + G, format 13 car.) ;
- champs foyer NEUTRES (fakes dataclass) — **aucun** secret donateur
  (household_id/muse/infohash non copiés, `infohash=""` honnête) ;
- le profil `--profile sub` fusionne au boot (R1 profil > identité) :
  model 8, submodel 2, zp_tag « Sub », display_name « Sub »,
  software_version 86.12-83150 — le fichier d'identité est réécrit par le
  boot avec ces constantes (comportement documenté IDENTITY.md).

⚠ Le fichier d'identité étant réécrit au boot SANS le bloc profil (attribut
hors dataclass — invisible pour `save()`), **toujours repasser
`--profile sub`** au restart.

## 3. Lancement SANS certificat — ports et découverte

```bash
cd "<repo>/sonosvm" && PYTHONPATH=src nohup python3 -m sonosvm serve \
  --identity identities/caisson.json --profile sub \
  --discovery lan --ip 192.0.2.43 \
  --port 1450 --ssdp-port 1900 --mdns-port 5353 \
  >> /tmp/caisson_deploy.log 2>&1 &
```

- **PAS de `--tls-cert/--tls-key`** → `__main__.py` ne monte pas TLS : http
  seul sur 1450, pas de 1443/1843 (« sans certificat etc, juste en local »).
- **SSDP 1900 PARTAGÉ avec la VM principale** (et non 1910) : `locate()`
  envoie son M-SEARCH à `(SSDP_GROUP, self.port)` — un port non standard
  (1910) ne serait JAMAIS vu par les vrais Sonos (écoute 1900) → le join
  échouerait silencieusement. `0.0.0.0:1900` avec SO_REUSEADDR : les deux
  VM recoivent les copies multicast ; `_search_reply` ne répond qu'au ST de
  sa propre identité, les annonces de l'autre sont ignorées (seuls les
  M-SEARCH sont traités). `reannounce()` envoie déjà vers 1900 en dur.
- **mDNS 5353 PARTAGÉ** (SO_REUSEADDR+SO_REUSEPORT — adb et la VM principale
  coexistent déjà sur 5353 sur cette machine, preuve du motif) : l'annonce
  unsolicited de départ part en multicast vers `MDNS_GROUP:5353` (en dur) →
  découverte passive HA ; les requêtes multicast `_sonos._tcp` sont reçues
  par les deux sockets, chacune répond SES propres records (comportement
  multi-device réel).
- HTTP 1450 : pas de conflit (VM principale sur 1400/1443/1843).

### Divergences assumées du sans-certificat (à documenter, pas à cacher)

| Champ annoncé | Réalité du sub sans TLS | Impact |
|---|---|---|
| mDNS SRV port `1443` (codé « TLS port advertised in SRV ») | non servi — le 1443 de la machine est la VM principale | un client suivant SRV→port atterrit sur la MAUVAISE device ; les clients SSDP (LOCATION :1450) et http direct sont corrects. Les vrais Sonos servent tous TLS — un « Sub sans certificat » est une fiction VM. |
| mDNS TXT `sslport=1443`, `hhsslport=1843` | non servis | idem — probe HH/app officielle impossible ; join fantôme + clients http (soco/HA en http) non affectés. |
| App officielle Sonos | API HH sur :1843 en mTLS → échec | assumé (« sans certificat etc ») ; découverte/appareil pairing non visés ce soir. |

### Gaps SUB connus (profil `sub.json`, sans GT — « ne pas inventer »)

- **Filtrage des basses NON implémenté** : `SubCrossover`/`SubGain` sont
  déclarés dans `speaker_settings` mais la VM ne filtre rien dans le flux
  ffplay (pas de valeur GT sourcée — règle universelle : pas de devinette).
  Le « Sub » rend donc le PLEIN spectre pour l'instant. Backlog RE.
- capabilities/device_features/audio_input : fallback Connect:Amp (GAP
  profil documenté).
- Miroir d'un favori TuneIn du coord : la résolution par titre a besoin des
  métadonnées DIDL du coord (`TrackMetaData` non mirroré — pas de GT sur la
  forme membre réelle) → un favori TuneIn mirroré échouera honnêtement
  (« NON résoluble ») tant que le mirror meta n'est pas sourcé. Les flux
  `x-rincon-mp3radio://` (notre NRJ) n'ont PAS besoin de meta → OK.

---

## 4. Preuve terrain — 2026-12-23 23:42→23:46 (nuit, autonomie user)

### 4.1 Lancement + découverte immédiate par les vrais devices

- Sub démarré : **pid réel 1779619** (`pgrep -f "sonosvm serve --identity
  identities/caisson.json"`, count=1 — piège wrapper évité), TCP 1450 possédé
  par ce pid, santé `/status/zp` → 200, bannière
  `RINCON_02000000000601400 @ 192.0.2.43:1450 (coordinator=True, profile sub)`.
- **Découverte en < 2 s par les vrais devices** (ports partagés OK) :
  - HA (`192.0.2.2`) : GET `/xml/device_description.xml` → 200 ;
  - `.116` (third device) : description 200 + **SUBSCRIBE ContentDirectory
    → 200** + NOTIFY seq=0 → 200 (93 o) + POST CD Control → 400 (action non
    supportée — honnête, même comportement que sur la VM principale).
- adb + VM principale + sub coexistent déjà sur UDP 5353 (`ss -ulnp`) — le
  motif REUSEPORT/RREUSEADDR est prouvé sur cette machine.

### 4.2 Burst audio standalone (≤30 — preuve « reçoit du son »)

ZP120 **STOPPED et jamais relancé** (règle permanente) → preuve audio sur la
VM seule, puis BCOSG implicite via le join :

1. `SetVolume 20` → `GetVolume 20` (clamp ≤30 d'`httpd._apply_volume` OK) ;
2. `SetAVTransportURI` = `x-rincon-mp3radio://streaming.nrjaudio.fm/ou5k6tirv93h`
   (URI NRJ retenue par ZP120 — lue en lecture seule during le test terrain ;
   flux vérifié VIVANT avant : `curl` → HTTP 200 `audio/mpeg`)；
3. `Play` → **PLAYING** ;
4. **ffplay child réel** : `pid 1779666 /usr/bin/ffplay -nodisp -loglevel
   quiet -volume 20 -reconnect 1 http://streaming.nrjaudio.fm/ou5k6tirv93h`
   — `-volume 20` (échelle Sonos ✓), **PAS de `-ss`** (drapeau live ✓), URL
   mp3radio dépliée ✓ ;
5. `RelTime 0:00:14` à t+14 s — position avance ; `TrackURI` reportée en
   forme Sonos (`x-rincon-mp3radio://…`) pendant que ffplay joue la forme
   dépliée (séparation report/lecture correcte).

### 4.3 Join ZP120 — fantôme, mirror silencieux, GENA entrant

`SetAVTransportURI(x-rincon:RINCON_02000000000201400)` POSTÉ **sur le sub
lui-même** (:1450) → 200 :

- burst stoppé (ffplay disparu — `set_uri` → `stop`) ;
- **roster ZGS du sub = 2 membres** : ZP120 coord + `Virtual Sub`
  (UUID `RINCON_02000000000601400`), gid `RINCON_02000000000201400:857309522`
  = **gid réel du groupe ZP120** (adoption one-shot du ZGT coord — pas un
  gid fabricqué) ;
- `CurrentURI` = **NU** `x-rincon:RINCON_02000000000201400` (fix 4 terrain
  conservé) ;
- `TrackURI` mirror = `x-rincon-mp3radio://http://streaming.nrjaudio.fm/ou5k6tirv93h`
  — la NRJ retenue de ZP120, **forme exacte avec préfixe `http://`** (correspond
  à la capture mémoire du 14:34 ; la doc avait une variante normalisée sans
  préfixe — le player gère les deux) ;
- `CurrentTransportState STOPPED`, `RelTime 0:00:00` — **mirror silencieux** :
  ZP120 STOPPED → le sub ne joue pas (règle : sa radio jamais relancée par moi) ;
- `GetVolume` = **18** — miroir PASSIF du `GetGroupVolume` de ZP120 (même
  valeur qu'au terrain, ≤30 ✓)；
- **`192.0.2.214 NOTIFY /notify → 200`** (23:43:27) : GENA **entrant d'un
  vrai device vers le sub en http nu** — le sub est bien abonné (SID valide)
  et ZP120 lui pousse le groupe. Même pattern que le test terrain 14:34
  (callbacks réels = http nu, mTLS :1843 = HH/WS).
- GET ZP120 : uniquement via le mécanisme de join (ZGT one-shot + ticks
  follower GetTransportInfo/GetPositionInfo/GetGroupVolume) — **lecture seule,
  même classe que le test terrain autorisé** ; AUCUN SET/POST vers ZP120.
- VM principale inchangée : :1400 → 200, pid 1745966, ports partagés cohabitent.

**Démo armée pour le user** : lancer NRJ (ou tout flux) sur le ZP120 (app ou
HA) → tick follower ≤ SYNC_PERIOD (~2 s) → `member_align(PLAYING, pos, NRJ)`
→ le sub lance ffplay sur la NRJ mirrorée, **live sans `-ss`**, volume miroir
du groupe (18). ⚠ Si le user monte le volume du groupe > 30, le miroir passif
suit (c'est SON choix — la règle ≤30 borne mes SETS actifs, pas le miroir
documenté exempt).

## 5. État final (nuit)

| Device | Pid | État |
|---|---|---|
| Sub « Virtual Sub » (:1450, SANS TLS) | **1779619** | joined ZP120, STOPPED, vol 18 (miroir), NRJ mirrorée, démo armée |
| VM principale « Virtual Room » (:1400, TLS) | 1745966 | standalone, inchangée |
| ZP120 (.214) | — | **INTACT**, STOPPED, radio jamais relancée |

- Aucun ffplay orphelin (`pgrep` vide après burst/join).
- Restart du sub : commande §3 — **rappel `--profile sub` obligatoire** à
  chaque boot (le bloc profil n'est pas réécrit dans l'identité).
- Logs : `/tmp/caisson_deploy.log` (volatile /tmp — masking JWT/hhid appliqué
  à tout affichage).

## 6bis. Démo live 23:57 — le sub JOUE la NRJ du groupe (réussi) + invisibilité HA par design

### Démo son au terrain (user interactif)

User : « go, là lecture en cours, je ne vois pas le sub dans ha ». Constat 23:58 :

- **ZP120 PLAYING** (l'user a lancé la NRJ **via TuneIn** — pas l'URI retenue
  d'origine ; moi : jamais de POST vers ZP120, règle respectée) ;
- **sub PLAYING en mirror** : `TrackURI` =
  `x-rincon-mp3radio://https://streaming.nrjaudio.fm/oumvmk8fnozc?origine=tuneinradio`
  (le player gère le `https://` : préfixe déjà présent → rien ajouté →
  jouable), `RelTime` avance, **ffplay réel** `-volume 10` (volume du groupe
  au démarrage de la lecture), **pas de `-ss`** (live ✓) ;
- miroir volume actif : le groupe est passé à **4** → le sub REPORTÉ 4 ;
  ffplay reste au 10 de démarrage — **limite documentée** (volume de
  démarrage uniquement ; changement à chaud = backlog IPC/fifo). Un
  stop/play du groupe resynchroniserait le ffplay du sub au volume courant.

### POURQUOI le sub est invisible dans HA — preuve RE source HA (design, pas un bug sub)

Source : `homeassistant/components/sonos` (téléchargement local, lecture
statique). Trois verrous en chaîne :

1. **Découverte** — zeroconf : `async_step_zeroconf` exige un hostname
   `sonos…` (✓ `Sonos-020000000006.local`), `uid = hostname_to_uid(hostname)`,
   puis `async_discovered_player("Zeroconf", properties, host, uid, …)` —
   **`host` = IP seule, le port n'est JAMAIS passé**. SSDP : listener `st`+`nt`
   → `urlparse(info.ssdp_location).hostname` = IP seule (le `:1450` du
   LOCATION est jeté). Le GET `/xml/device_description.xml` vu sur :1450 à
   23:42:50 = couche de vérification zeroconf, PAS l'ajout.
2. **Garde IP** — `_async_handle_discovery_message` : uid inconnu +
   `is_available_speaker_ip(discovered_ip)` = `any(speaker.available and
   speaker.soco.ip_address == ip for speaker in self.data.discovered.values())`
   → **« Ignoring {uid} for {ip}, IP belongs to a known speaker » → return**.
   Les DEUX VM partagent 192.0.2.43 (Virtual Room déjà découvert) → le sub
   est jeté systématiquement (zeroconf ET SSDP).
3. **Port soco** — même sans la garde : `async_subscribe_to_zone_updates`
   construit `SoCo(ip_address)` — **soco `def __init__(self, ip_address,
   port=1400)`** : HA interrogerait :1400 = Virtual Room, pas le sub.
   (soco supporte un paramètre port, HA ne le passe jamais.)

⇒ **Contrainte HA : 1 IP = 1 haut-parleur Sonos.** Deux VM Sonos sur la même
IP : seule la première découvert est visible. (Le flux `hosts` de
configuration.yaml n'y change rien — même `SoCo(ip)` ; et la config HA user
n'est pas modifiable ici.)

### Options pour rendre le sub visible dans HA (décision user)

- **A. Seconde IP** (alias sur `ens3`, **sudo requis — user**) :
  `sudo ip addr add 192.0.2.44/24 dev ens3` (verifier .44 libre) →
  restart VM principale avec `--bind 192.0.2.43` (libère le port 1400 pour
  le sub en bind spécifique — le wildcard 0.0.0.0:1400 de la VM principale
  bloquerait tout bind :1400 concurrent) → restart sub
  `--ip 192.0.2.44 --bind 192.0.2.44 --port 1400` (+ `--profile sub`,
  rejoin ZP120 ensuite) → HA : `SoCo(.44):1400` ✓, garde IP ✓ (nouvelle IP),
  zeroconf/SSDP ✓. **Caveats** : HHID neutre du sub → foyer séparé possible
  dans HA ; si ZP120 n'est pas déjà découvert dans HA, son uid (dans le
  roster mirroré du sub) pourrait créer une entité fantôme pilotée via le sub
  (empirique) ; TXT `hhsslport=1843` annoncée = VM principale (WS foyer
  potentiellement confus). Restart VM principale = perturbatif pour HA
  (resubscribe auto déjà observé, boot_seq +1).
- **B. Statu quo** : le sub joue le groupe (prouvé), invisible dans HA,
  pilotable via son API propre (:1450) — suffisant pour la démo « reçoit du
  son ».

## 6. Régression tests (après fix player nuit)

- `test_member_align.py` : **23/23 ALL PASS** (étendu §2 patch spawn + §7
  chemin audio : URL mirrorée jouée, `-volume` Sonos, `-ss` VOD présent/live
  absent, mirror vide → aucun spawn, standalone → propre URI) ;
- `test_join_legacy.py` : ALL PASS (le ffplay transitoire côté B — né du fix
  — est stoppé par le BCOSG du test ; aucun orphelin) ;
- `test_group_two_instances.py` : 0 failures (forme queue : inchangée) ;
- `test_group_mesh.py` : ALL PASS ;
- `run_all.sh` : **ALL GREEN, 0 failures** (suite complète, code fixé).