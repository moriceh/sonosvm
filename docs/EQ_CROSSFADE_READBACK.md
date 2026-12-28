# EQ / Crossfade — readback WS codé en dur + GENA/RC (fix 23/12)

**Symptôme** (user 23/12 ~08:41, test dans l'app officielle puis HA) : le
toggle crossfade et les sliders aigus/basses/balance « ne semblent pas
fonctionner » — les contrôles rebondissent en arrière.

## Preuves

**Logs** (`/tmp/sonosvm_lan.log`, fenêtre 08:40:49–08:41:23, masqué) :
- `SetCrossfadeMode` ×5 (08:40:49-54) → tous **200**.
- `SetTreble` (08:41:09), `SetBass` (08:41:15), `SetVolume` ×4 (vol
  100→33→52→13) → tous **200**.
- **Aucune commande balance** (ni SOAP ni WS) pendant ce test — le log
  ne contient que les actions ci-dessus dans la fenêtre. (Le test balance
  user est arrivé plus tard, 08:46:48 — cf. section Balance.)

**Sonde live** (lecture seule, VM :1400, 08:45 — GET uniques) :
`GetVolume=13` · `GetTreble=`**`4`** · `GetBass=`**`4`** ·
`GetLoudness=0` · `GetCrossfadeMode=`**`1`**
→ l'état SOAP est **bien mémorisé** (exactement les valeurs posées par
l'user). Le bug n'est pas l'écriture.

## Cause 1 — readback WS codé en dur (CORRIGÉ)

L'app relit l'état par polls WS (~15 s, `playback:1` + `settings:1`),
où la VM renvoyait des valeurs **codées en dur** :
- `getPlaybackStatus` : `playModes.crossfade=False` + `canCrossfade=False`
  (anc. httpd.py:785-793) ;
- `getPlayerSettings` : `eq={treble:0, bass:0, loudness:False}` (anc.
  httpd.py:836-837, commentaire « eq neutre »).

→ Toggle/sliders rebondissent au poll suivant malgré l'état mémorisé.
Le volume fonctionnait parce que `getVolume` était déjà câblé live
(`p.volume`, httpd.py:738/757) — cohérent avec le ressenti user.

**Fix appliqué** (httpd.py, 7 éditions, AST OK) :
- `crossfade` ← `p.crossfade not in ("0", "")` (live) ;
- `eq.treble` / `eq.bass` / `eq.loudness` ← `p.treble` / `p.bass` /
  `bool(p.loudness)` (live) ;
- `canCrossfade` ← **True** — GT ZP120 fw86.10 réel (ENDPOINT_LIVE_REVIEW
  §6.2.3 : `canCrossfade` true chez le vrai ZP ; le false VM miroitait
  l'Era IDLE — profil Connect:Amp = GT ZP).
  *Non touchés* : `canRepeat`/`canRepeatOne`/`canShuffle` (aussi true chez
  le GT ZP réel — à aligner avec le moteur lecture, cf. écart ci-dessous).

## Cause 2 — souscription GENA « dropped » (diagnostic ajouté)

L'app (.2) re-souscrit `ConnectionManager` + `RenderingControl` (timeout
**540**) depuis une connexion neuve **sans Callback exploitable**
(pattern 08:21/08:28/08:29/08:37 — ~toutes les 5-8 min) : la VM retombe
sur `http://127.0.0.1:0/dropped` → tous les NOTIFY de ces souscriptions
échouent en `ConnectionRefusedError` (seq 0..4 @08:37-08:41).
En parallèle, l'**ancienne** souscription RenderingControl (08:33:14, cb
`:1401`) livre encore, mais **l'app répond HTTP 500** aux LastChange de la
VM. *(Correction 23/12 08:55 : le 500 n'était PAS « côté app » — c'était le
payload PLAT de la VM : tag invalide `<EQ (deprecated)>`, `<Volume>` plat
au lieu du triptyque Master/LF/RF, et événements manquants ; corrigé dans
« Fix GENA/RC » ci-dessous.)*
Effet net : aucun événement GENA UPnP n'atteint l'app ; le volume passe
quand même par WS (`ws -> .2: volume event(s) playerVolume`).

**Fix** : diagnostic `gena cb INVALIDE raw=… sid=… hdrs=…` (header brut +
SID + noms d'en-têtes, httpd.py `_gena`) → le format réel sera identifié
au prochain re-subscribe de l'app (~5-8 min après redémarrage), puis
adaptation. *(Obsolète après le redémarrage 08:55 : l'app .2 a re-souscrit
proprement au rebirth de la VM — cf. Fix GENA/RC.)*

## Balance — RÉSOLU (trim LF/RF, **pas** un casque)

*(Mise à jour 23/12 08:46 — l'user a testé `balance=100` dans HA.)*
L'analyse statique APK initiale (balance = réglage **casque**/accessoire,
famille Ace) était une **piste fausse** pour ce cas : le slider `balance`
de HA (entité `number` -100..100) est la balance **enceinte**, implémentée
par soco en trims `SetVolume` **par canal** :
- getter `balance` = `GetVolume(Channel=LF)` + `GetVolume(Channel=RF)` ;
- setter = `SetVolume(Channel=LF, DesiredVolume=left)` +
  `SetVolume(Channel=RF, DesiredVolume=right)` ;
- **centre = (LF=100, RF=100)**, master volume **séparé**
  (HA `number.py _balance_from_number` : 0 → (100,100) ; +100 → (0,100)
  droit plus fort ; -100 → (100,0)).

Test user (08:46:48) : `balance=100` → 2× `SetVolume` depuis .2
(LF=0, RF=100). **Ancienne VM** ignorait `Channel` → appliquait les deux
au master → master écrasé à 100 (sonde 100/100/100) + NOTIFY seq 5/6 →
`:1401` **500**. L'entité HA reboundait ensuite à 0 (aucun événement).

## Fix GENA/RC (déployé + vérifié 23/12 08:55)

**Racines du 500** (pas côté app — payload VM) :
1. `<Volume>13</Volume>` **plat** → soco renvoie une **string** → HA
   `async_update_volume` fait `int(volume["Master"])` → **TypeError** →
   500. Un event Volume doit porter le **triptyque complet Master+LF+RF**
   (HA `speaker.py:662-668` lit `volume["Master"]` inconditionnellement +
   `balance=(LF,RF)` si présents).
2. `_props_rc` contenait `"EQ (deprecated)"` → le NOTIFY initial émettait
   un **tag XML invalide** `<EQ (deprecated)>` → crash parse soco → 500.
3. **Aucun événement** émis pour `SetMute`/`SetBass`/`SetTreble`/
   `SetLoudness`/`SetCrossfadeMode` → entités HA (event-driven, sans
   polling) rebondissent en arrière (état figé).

**Fix VM** (9 éditions, `py_compile` OK ×12, `test_wire` 0 échec) :
- `player.py` : `self.lf = 100` / `self.rf = 100` (trims balance,
  indépendants du master).
- `events.py` : `_rc_lastchange_xml()` — NOTIFY RC en **LastChange Sonos
  RÉEL** (`<LastChange>` = `<Event RCS>` échappé avec
  `<InstanceID><Volume channel="Master|LF|RF" val=/>…`), conforme à soco
  `parse_event_xml` (events_base.py:66-163 : tag `LastChange` **nu**,
  attribut `channel` → dict imbriqué, `val` attr ou texte) + HA
  `speaker.py`. **Deux niveaux d'échappement** (valeur d'attribut `val=`,
  puis texte `<LastChange>`). Bass/Treble plats ; Mute/Loudness
  `channel="Master"`. Autres services : propertyset plat UPnP standard.
- `device.py` : `_props_rc` nettoyé (`RoomName` + `EQ (deprecated)`
  retirés, `LF`/`RF` ajoutés) ; `GetVolume`/`SetVolume` **channel-aware**
  (LF/RF = trim du canal seul, master inchangé ; sinon master) ;
  `_emit_rc_volume()` (toujours triptyque Master+LF+RF) ; émissions
  Mute/Bass/Treble/Loudness (RC) + `SetCrossfadeMode` (AVT
  `CurrentCrossfadeMode`) ; `_props_avt` += `CurrentCrossfadeMode`.

**Vérification live** (sondes VM :1400 + log `/tmp/sonosvm_deploy.log`,
08:56) :
- Identité rendue correcte (ZP120 / Sonos Connect:Amp / 86.10-80260).
- `GetVolume` Master/LF/RF = 25/100/100 ; `SetVolume LF=0 + RF=100`
  → **master reste 25**, LF=0, RF=100 (channel-aware ✓).
- `SetCrossfadeMode=1` → `GetCrossfadeMode=1` ; `SetBass=10` /
  `SetTreble=8` / `SetMute=1` → Get confirme (10/8/1), puis reset 0.
- **HA (.2) a re-souscrit au redémarrage** (cb `:1401` propre — GENA
  ranimée, résout l'état « sans callback » de 08:50:14).
- **Statuts NOTIFY** : RenderingControl seq 0..8 **tous 200** (LastChange
  accepté par HA de bout en bout) ; delta AVTransport crossfade seq=1
  **200**.

**Écart connexe (bénin)** : le propertyset AVTransport **initial**
(seq=0, 32 variables, 2526 o) → callback HA **500**. Le XML VM est
bien formé (soco parse les 32 variables sans erreur) → le 500 vient du
callback HA sur le set complet (suspect : `current_transport_settings`,
string XML imbriquée), **pas** d'un XML VM invalide. Les événements
**delta** (crossfade) = 200, et HA retrouve l'état initial par polling →
pas d'impact fonctionnel. Conformité secondaire (AVT en LastChange ? à
noter pour plus tard).

## Écart connexe connu (non touché)

`getPlaybackStatus` renvoie `playbackState=IDLE` + `positionMillis=0`
codés en dur, alors que le UPnP `GetTransportInfo` est live (`p.state` =
PLAYING zombie tunein, sans moteur audio). Documenté « futur travail »
(moteur). Même classe de bug que celui-ci — à câbler avec la phase 2 audio
(gated user).

## Déploiement

**Déployé 23/12 08:55:32** — serve redémarré (ancien pid 1714025 → nouveau
**1716954**, log `/tmp/sonosvm_deploy.log`), un seul redémarrage pour
profils + displayVersion + EQ/crossfade/balance. `profile connect_amp`,
`softwareVersion 86.10-80260` (aligné ZP120 réel). VM standalone → pas de
perte de groupe. L'agent profils (Agent A) s'est arrêté en cours
(`Prompt is too long`) mais a laissé un travail **compilable + smoke-testé**
(`profiles.py`, flag `--profile`, identité 86.10-80260) — inclus dans ce
redémarrage.