# Lecture Radio Browser / radio — racine générale « reste inactif » + fixes (23/12)

## Symptôme (user)

> « J'ai tenté de lancer une radio via Radiobrowser via HA, sans succès non plus
> ça reste toujours inactif. Utilise le MCP pour lancer une lecture, et corrige
> ton code, je te laisse faire ça, il faut que ça joue ! »

Lancement d'une radio **Radio Browser** depuis Home Assistant (via Music
Assistant, pair `192.0.2.2`) sur la VM « Virtual Room »
(`media_player.connect_amp_bureau_connect_amp_bureau`, UUID
`RINCON_02000000000101400`) : l'entité reste **Inactif/idle** alors que la VM
passe bien à `PLAYING` côté SOAP.

Deux racines **distinctes** ont été trouvées et corrigées.

---

## Racine 1 — schéma `x-rincon-mp3radio://` non déplié (`player.py`)

Music Assistant enveloppe les flux **Radio Browser** (URL directes
`http://<hôte>/<chemin>`) dans le schéma Sonos `x-rincon-mp3radio://`. Observé
en live 23/12 09:11 : NRJ envoyé ainsi à la VM.

**GT firmware** (`anacapad.orig`, Connect:Amp fw86.10) — 8 occurrences :
- liste `GetProtocolInfo` source : `x-rincon-mp3radio:*:*:*` ;
- `<res protocolInfo="x-rincon-mp3radio:*:*:*">` ;
- littéraux nus.

Le firmware Sonos **retire le préfixe** et lit le flux HTTP sous-jacent. La VM
passait l'URI brute à `ffplay` → schéma non résoluble → aucune lecture.

**Fix** (`player.py::_start_proc`, ~l.112-125) : si l'URI commence par
`x-rincon-mp3radio://`, retirer le préfixe, préfixer `http://` si absent, puis
lecture normale. Log de traçabilité : `player: x-rincon-mp3radio déplié → …`.

```python
if raw.startswith("x-rincon-mp3radio://"):
    rest = raw[len("x-rincon-mp3radio://"):]
    if not rest.startswith(("http://", "https://")):
        rest = "http://" + rest
    raw = rest
```

---

## Racine 2 — événements GENA AVT incomplets (`device.py`) ← racine « inactif »

C'est **la** cause pour laquelle l'entité HA reste figée sur « Inactif » même
quand la VM est `PLAYING` et que les NOTIFY partent en 200.

L'intégration Sonos de HA (`/tmp/ha_sonos_core`, source untrusted — lecture
statique) : `media.py::update_media_from_event(evars)` (l.143-181) fait un
**accès par crochets** sur des clés obligatoires :

```python
new_status   = evars["transport_state"]              # obligatoire
self.play_mode = evars["current_play_mode"]          # obligatoire
track_uri = evars["enqueued_transport_uri"] or evars["current_track_uri"]  # les DEUX
if ct_md := evars["current_track_meta_data"]:        # obligatoire
et_uri_md = evars["enqueued_transport_uri_meta_data"]  # obligatoire
if queue_size := evars.get("number_of_tracks", 0):   # optionnel (.get)
```

Or les événements AVT de la VM n'émettaient qu'un sous-ensemble :
- `_play`/`_stop`/`_pause` : `{TransportState, CurrentTransportActions}` ;
- `_set_uri` : `{CurrentTransportSettings, AVTransportURI, AVTransportURIMetaData, TransportState}`.

Clés **absentes** : `current_play_mode`, `enqueued_transport_uri`,
`current_track_meta_data`, `enqueued_transport_uri_meta_data`. → **KeyError**
dans `update_media_from_event` → mise à jour média **avortée** → entité figée.

Piège de nommage : `AVTransportURI` **≠** `enqueued_transport_uri`. Le Sonos
réel émet `EnqueuedTransportURI` dans ses events AVT (pas `AVTransportURI`).

**Fix** (`device.py`) :
1. `_props_avt` (état complet du NOTIFY initial + deltas) : ajout de
   **`EnqueuedTransportURI`** (= `p.uri`). `EnqueuedTransportURIMetaData`
   conservé à `""` (voir « Limites »).
2. **Tous** les deltas AVT portant `TransportState` émettent désormais
   `self._props_avt()` (jeu complet) au lieu d'un sous-ensemble :
   `_set_uri`, `_play`, `_stop`, `_pause`, `_join_remote`,
   `_become_standalone`, `_become_coordinator`, follower.
3. L'émission **crossfade seul** (`{CurrentCrossfadeMode}`, sans
   `transport_state`) est **inchangée** : `speaker.py:593` fait
   `event.variables.get("transport_state")` → `None` → retour anticipé (pas de
   `update_media_from_event`), et le crossfade est lu séparément via `.get()`
   (`speaker.py:587`). Pas de KeyError possible.

`EnqueuedTransportURIMetaData=""` est volontairement vide : voir « Limites ».

---

## Vérification (23/12 09:18 → 09:20, via MCP ha-mcp)

Serve redémarré (ancien pid 1718065 → **nouveau pid 1719835**, ports
:1400/:1443/:1843) — déploie les deux fixes.

- HA (`.2`) **re-souscrit** aux 6 services GENA après restart (AVTransport,
  RenderingControl, ZGT, DeviceProperties, AlarmClock, ContentDirectory).
- NOTIFY AVT **delta seq=1 (`_set_uri`) / seq=2 (`_play`) / seq=4 → status 200**
  (body ~2767 o = jeu complet). Le NOTIFY **initial** AVT (seq=0) → 500 : écart
  bénin **préexistant** (voir « Limites »), rattrapé par deltas + polling.
- **Loopback** : `SetAVTransportURI x-rincon-mp3radio://streaming.nrjaudio.fm/ou5k6tirv93h`
  + `Play` → log `x-rincon-mp3radio déplié → http://streaming.nrjaudio.fm/…`,
  **ffplay consomme le flux**, état `PLAYING`.
- **Cycle MCP** (`ha_call_service` via `ha_call_write_tool`) :
  - `media_stop` → entité **playing → idle**, VM `AVTransport/Stop` reçu ;
  - `media_play` → entité **idle → playing** (stable, pas de snap-back),
    ffplay NRJ relancé, `TrackURI` préservée par le Stop, `RelTime` qui avance.
- Entité `media_player.connect_amp_bureau_connect_amp_bureau` (« Bureau
  Virtuel ») : **`playing`** ✅ (était « idle/inactif » avant).
- Volume entité `0.25` (25 % ≤ 30 % — contrainte respectée), groupe standalone
  propre (`group_members` = VM seule).

**Flux testé** : NRJ `http://streaming.nrjaudio.fm/ou5k6tirv93h` → 200
`audio/mpeg` (atteignable).

---

## Tests (non-régression)

| Test | Résultat |
|---|---|
| `test_wire` | 0 failure |
| `test_profiles` | 0 failure |
| `test_join_legacy` | ALL PASS (`_join_remote`, follower, BCOSG) |
| `test_group_two_instances` | 0 failure (coordinator/standalone) |

`py_compile` device.py + player.py OK. Rouges **préexistants** non touchés :
`test_websocket:488` (clamp volume ≤30, **ne pas retirer**), `test_app_loopback:122`
(nom instance mDNS).

---

## Limites connues / backlog

1. **Pas de sortie son audible.** La VM n'a pas de carte son (pipewire/wireplumber
   tournent mais aucun device ALSA ; `aplay` : aucune carte). `ffplay` consomme
   le flux (pipeline validé) mais **aucun son**. User : « VM sans sortie son pour
   l'instant, on verra plus tard mais il faut que ce soit implémenté » →
   **implémenter la chaîne audio** (null-sink pipewire → route, ou device
   virtuel) = backlog.

2. **Pas de titre / chaîne radio affiché.** `EnqueuedTransportURIMetaData` est
   gardé à `""`. Si on y mettait la chaîne DIDL (`p.uri_meta`) en **propertyset
   plat**, soco la parserait en `str` (pas en `DidlObject`) → HA ferait
   `et_uri_md.title` sur une `str` = **objet méthode** (chapouillis). Pour afficher
   le nom de station proprement : émettre les events AVT au **format LastChange**
   (`urn:schemas-upnp-org:metadata-1-0/AVT/`, comme `_rc_lastchange_xml` pour RC)
   afin que soco parse le DIDL en `DidlObject` (`.title`, `album_art_uri`,
   `radio_show`). → backlog. Le state `playing` marche déjà sans titre.

3. **NOTIFY AVT initial (seq=0) → 500.** Écart bénin préexistant (32 vars, body
   ~2596 o ; suspect la valeur XML string `CurrentTransportSettings`). Les deltas
   sont en 200 + le polling (`GetPositionInfo` .2) rattrape → **pas d'impact
   fonctionnel** (entité correcte). Documenté dans EQ_CROSSFADE_READBACK / état
   session. À creasser si le 500初始 bloque un client.

---

## GT / références

- `anacapad.orig` (Connect:Amp fw86.10, untrusted — grep statique) :
  `x-rincon-mp3radio:*:*:*`, `<res protocolInfo="x-rincon-mp3radio:*:*:*">`.
- HA Sonos (`/tmp/ha_sonos_core`, untrusted) : `media.py:143-181`
  (`update_media_from_event`, crochets), `speaker.py:403` (subscribe),
  `:587` (crossfade `.get`), `:593` (garde `transport_state`), `:604` (dispatch).
- soco (`/tmp/soco-0.32.6/events_base.py:66-163`) : `parse_event_xml` —
  propertyset plat (`camel_to_underscore`) **et** LastChange (AVT/RCS/Queue,
  DIDL → `DidlObject`).
- MCP ha-mcp `:9584` : `ha_call_service` (catch-all services HA), `ha_search`
  (états entités), `ha_call_write_tool`/`ha_call_read_tool` (exécution).