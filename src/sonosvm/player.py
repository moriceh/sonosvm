"""Transport / player engine (v1: local playback via ffplay if present)."""
from __future__ import annotations

import asyncio
import re
import shutil
import time


class Player:
    def __init__(self, idn):
        self.idn = idn
        self.state = "STOPPED"          # STOPPED | PLAYING | TRANSITIONING | PAUSED_PLAYBACK
        self.status = "OK"
        self.uri = ""
        self.uri_meta = ""
        # Piste du coordinateur MIRRORED (GetPositionInfo TrackURI /
        # CurrentTrackURI) — séparée de uri : un membre joined x-rincon garde
        # CurrentURI = x-rincon:<coord> NU (soco snapshot.py:37 ; fix 4 terrain
        # 23/12 14:34 [ZP120,VM] : member_align écrasait le NU avec la piste
        # NRJ retenue du coord STOPPED). Vide hors mimicry de coordinateur.
        self.track_uri = ""
        self.next_uri = ""
        self.next_uri_meta = ""
        self.play_mode = "NORMAL"
        self.crossfade = "0"            # SetCrossfadeMode/GetCrossfadeMode (GT Era: 0)
        self.sleep_timer = ""           # ConfigureSleepTimer (GT Era non armé: "")
        self.volume = 25
        # Balance trims LF/RF (0-100, 100 = plein). GT HA/soco : le CENTRE de
        # balance = (100, 100) — master volume SÉPARÉ (number.py
        # _balance_from_number : 0 → (100,100) ; +100 → (0,100) droit plus fort ;
        # -100 → (100,0)). soco balance = GetVolume/SetVolume Channel LF+RF.
        self.lf = 100
        self.rf = 100
        self.mute = False
        self.bass = 0
        self.treble = 0
        self.loudness = 0
        self.latency = 75               # localsettings AudioInputLatency
        self._proc: asyncio.subprocess.Process | None = None
        self._t0 = 0.0
        self._seeked = 0.0
        self._warned_ffplay = False

    # ---------------------------------------------------------- helpers
    def transport_actions(self) -> str:
        return {
            "PLAYING": "Stop,Pause",
            "PAUSED_PLAYBACK": "Play,Stop",
            "STOPPED": "Play",
            "TRANSITIONING": "",
        }.get(self.state, "")

    def transport_settings(self) -> str:
        return (f"<CurrentTransportSettings><TransportState>{self.state}</TransportState>"
                f"<PlayMode>{self.play_mode}</PlayMode></CurrentTransportSettings>")

    def source(self) -> str:
        return "Line-In" if "linein" in self.uri else "Queue"

    def playback_storage(self) -> str:
        return "NETWORK" if self.uri else "NONE"

    def position_secs(self) -> float:
        if self.state == "PAUSED_PLAYBACK":
            return self._seeked
        if self.state == "PLAYING":
            return time.monotonic() - self._t0
        return self._seeked

    def position_iso(self) -> str:
        return _iso(self.position_secs())

    def position_millis(self) -> int:
        # 23/12 : position live pour playback:1 getPlaybackStatus (MA poll
        # ~15 s) — avant : 0 codé en dur. seconds → ms, jamais négatif.
        return int(max(0.0, self.position_secs()) * 1000)

    def duration_iso(self) -> str:
        if self.state == "PLAYING":
            return _iso(time.monotonic() - self._t0 + 1)
        return "0:00:00"   # GT réel (live review 20:48) : heures NON zéro-paddées

    # ------------------------------------------------------------- verbs
    async def set_uri(self, uri: str, meta: str):
        await self.stop()
        self.uri, self.uri_meta = uri, meta
        self.track_uri = ""       # nouvelle URI : le mirror de piste est périmé
        self.state = "STOPPED"

    async def play(self):
        if self.state == "PLAYING":
            return
        await self._start_proc()
        self.state = "PLAYING"
        self._t0 = time.monotonic() - self._seeked

    async def pause(self):
        if self.state != "PLAYING":
            return
        await self._stop_proc()
        self._seeked = time.monotonic() - self._t0
        self.state = "PAUSED_PLAYBACK"

    async def stop(self):
        await self._stop_proc()
        self.state = "STOPPED"
        self._seeked = 0.0

    async def seek(self, target: str):
        self._seeked = _parse_hms(target)
        if self.state == "PLAYING":
            self._t0 = time.monotonic() - self._seeked

    # ------------------------------------------------------------ audio
    async def _start_proc(self):
        ff = shutil.which("ffplay")
        # Membre joined x-rincon NU : la piste à JOUER est la piste du
        # coordinateur MIRRORED (track_uri — member_align), pas l'URI courant
        # (x-rincon:<coord> nu = forme MEMBRE, non résoluble ; le firmware
        # réel joue le flux du groupe). Standalone / forme queue : track_uri
        # vide → l'URI propre est jouée (inchangé). Mirror sans piste (coord
        # sans track) → repli URI courant → non résoluble → PLAYING simulé
        # (honnête, pas de crash).
        raw = self.track_uri or self.uri
        # Flux « live » (radio mp3radio, TuneIn) : non seekables — voir -ss.
        live = False
        # 23/12 : « x-rincon-mp3radio://<hôte>/<chemin> » = station radio Sonos.
        # GT anacapad.orig : préfixe dans la liste GetProtocolInfo source
        # (« x-rincon-mp3radio:*:*:* »), un <res protocolInfo=…> et le littéral
        # nu — schéma RÉEL du fw. Music Assistant l'emploie pour les flux
        # Radio Browser (observé live 23/12 09:11 : NRJ enveloppé ainsi). Le
        # firmware Sonos retire le préfixe et lit le flux HTTP ; ici idem
        # (http:// préfixé si absent) → ffplay joue la vraie station.
        if raw.startswith("x-rincon-mp3radio://"):
            rest = raw[len("x-rincon-mp3radio://"):]
            if not rest.startswith(("http://", "https://")):
                rest = "http://" + rest
            raw = rest
            live = True   # station radio live : non seekable (voir -ss)
            print(f"[{time.strftime('%H:%M:%S')}] player: x-rincon-mp3radio "
                  f"déplié → {raw[:72]}", flush=True)
        # 23/12 : TuneIn — résolution via l'OPML PUBLIC TuneIn
        # (opml.radiotime.com), SANS cloud Sonos. Le vrai fw résout via
        # sonar.ws.sonos.com (cloud + credentials ; GT anacapad.orig :
        # « enableTuneInMigration »/« enableTuneInReplacement » = IDs legacy).
        # PROUVÉ 23/12 après-midi : les URI « tunein%3A4371?sid=..&flags=..
        # &sn=.. » (percent-encodées) = FAVORIS du compte Sonos rejoués par
        # l'intégration sonos de HA (home-assistant/core media_player.py
        # _play_favorite → soco.play_uri, meta=DIDL original du cloud) :
        # « tunein:NNNN » = ID TuneIn LEGACY (cloud Sonos), ≠ ID OPML public
        # « sNNNN » (sondés → 400). Cascade de résolution UNIVERSSELLE —
        # aucune carte d'IDs locale (décision user 23/12 : code propre et
        # universel ; « si ça ne peut pas marcher, ça ne marche pas ») :
        #   1. ID déjà en forme OPML (« sNNNN » — ex. ST:sNNNN de l'app
        #      officielle) → Tune.ashx?id=sNNNN direct.
        #   2. Sinon (ID legacy nu ou ID inconnu — JAMAIS de probe aveugle
        #      sNNNN sur un ID legacy : risque de jouer une autre station) →
        #      recherche par le dc:title des métadonnées DIDL (fourni par
        #      l'émetteur) via Search.ashx public → sNNNN. Couvre toute
        #      station dont le nom figure au catalogue public TuneIn.
        # Échec total → log explicite + PLAYING simulé, AUCUN son (pas de
        # crash).
        if raw.startswith(("x-sonosapi-stream:", "x-sonosapi-radio:")):
            sid = _tunein_station_id(raw)
            title = _didl_title(self.uri_meta)
            stream, how = None, ""
            if sid and re.fullmatch(r"s\d+", sid):
                stream = await self._resolve_tunein_stream(sid)
                how = f"OPML public {sid}"
            if not stream and title:
                tsid = await self._resolve_tunein_by_title(title)
                if tsid:
                    stream = await self._resolve_tunein_stream(tsid)
                    how = f"titre « {title} » → {tsid}"
            if stream:
                raw = stream
                live = True   # station TuneIn = live : non seekable (voir -ss)
                print(f"[{time.strftime('%H:%M:%S')}] player: TuneIn résolu "
                      f"({how}) → {raw[:64]}", flush=True)
            else:
                print(f"[{time.strftime('%H:%M:%S')}] player: TuneIn "
                      f"« {sid or '?'} » NON résoluble (ID OPML inconnu / "
                      f"titre « {title or 'inconnu'} » introuvable au "
                      f"catalogue public) — PLAYING simulé, AUCUN son",
                      flush=True)
                return
        playable = raw.startswith(("http://", "https://", "file:", "x-file-cifs"))
        if not ff:
            # Diagnostic MA 22/12 23:45 (ffmpeg absent de la machine). ffplay
            # installé depuis (23/12) ; garde pour robustesse.
            if playable and not self._warned_ffplay:
                self._warned_ffplay = True
                print(f"[{time.strftime('%H:%M:%S')}] player WARN: ffplay absent "
                      f"(ffmpeg non installé) — URI « {self.uri[:48]} » acceptée, "
                      f"état PLAYING simulé mais AUCUN son rendu", flush=True)
            return
        if not playable:
            # 23/12 : scheme Sonos NON résoluble HORS-LIGNE. Les URI
            # « x-sonosapi-stream:tunein:… » / « x-sonosapi-radio:… » sont
            # résolues par le CLOUD Sonos (lower-sslauth.sonos.com /
            # sonar.ws.sonos.com — strings anacapad.orig) : la VM, sans
            # credentials cloud, ne peut obtenir l'URL de flux → état PLAYING
            # simulé (fix playbackState 23/12 → HA/MA affiche « Playing ») mais
            # AUCUN son rendu. Log par tentative Play (visibilité diagnose).
            print(f"[{time.strftime('%H:%M:%S')}] player: URI « {raw[:56]} » — "
                  f"scheme non résoluble hors-ligne (cloud Sonos requis) — "
                  f"PLAYING simulé, AUCUN son", flush=True)
            return
        url = raw.replace("x-file-cifs:", "")
        # Volume : échelle Sonos 0-100 = échelle ffplay -volume (0=min,
        # 100=max — startup volume). La VM rend DONC le son au niveau
        # demandé (avant : volume système de la machine, hors protocole).
        # Borne défensive 0-100 ; la règle ≤30 (règles user) est appliquée
        # aux SETS actifs par httpd._apply_volume — le mirror passif du
        # coordinateur suit le volume réel du groupe (documenté exempt).
        vol = max(0, min(100, int(self.volume)))
        args = [ff, "-nodisp", "-loglevel", "quiet",
                "-volume", str(vol), "-reconnect", "1"]
        if self._seeked > 0 and not live:
            # Group-sync start offset — UNIQUEMENT pour les flux SEEKABLES
            # (VOD http/file/x-file-cifs). Un flux radio/TuneIn résolu est
            # LIVE : -ss y jetterait les paquets jusqu'à la position du
            # coordinateur (potentiellement des heures sur une radio en
            # écoute) → son coupé. Le membre live rejoint le bord live.
            args += ["-ss", f"{self._seeked:.3f}"]
        args.append(url)
        try:
            self._proc = await asyncio.create_subprocess_exec(*args)
        except OSError:
            self._proc = None

    async def _resolve_tunein_stream(self, station_id):
        """Résout un ID station TuneIn en URL de flux via l'OPML PUBLIC
        (opml.radiotime.com/Tune.ashx?id=sNNNN) — SANS cloud Sonos. Renvoie
        l'URL de flux, ou None si non résoluble (ID inconnu / 400 / réseau).

        L'endpoint public renvoie soit une URL nue (Content-Type
        audio/x-mpegurl, ex. NRJ s2339), soit un OPML XML avec
        <outline ... URL="http://..."/>. Timeout court pour ne pas bloquer
        le path lecture ; échec → None (PLAYING simulé, log explicite)."""
        import urllib.request
        sid = station_id if station_id.startswith("s") else "s" + station_id
        url = f"https://opml.radiotime.com/Tune.ashx?id={sid}"

        def _fetch():
            req = urllib.request.Request(url, headers={"User-Agent": "Sonos/9.2"})
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read(8192).decode("utf-8", "replace")

        try:
            body = (await asyncio.to_thread(_fetch)).strip()
        except Exception:
            return None
        if body.startswith("http"):
            return body.splitlines()[0].strip()
        m = re.search(r'URL="(https?://[^"]+)"', body)
        return m.group(1) if m else None

    async def _resolve_tunein_by_title(self, title):
        """Résout une station par SON NOM via la recherche OPML publique
        TuneIn (Search.ashx). Renvoie un ID OPML (« sNNNN ») ou "" —
        correspondance EXACTE (casefold) préférée, sinon première station
        (URL contenant Tune.ashx?id=s…, émissions/podcasts exclus).

        Sert quand l'ID n'est pas en forme OPML (ID cloud legacy « tunein:NNNN »
        — aucun probe aveugle sNNNN : risque de mauvaise station — ou ID OPML
        inconnu) : les métadonnées du favori (dc:title) fournissent le nom.
        Prouvé 23/12 : favori NRJ → dc:title=NRJ → recherche publique →
        s2339. Couvre toute station nommée du catalogue public TuneIn."""
        import urllib.parse
        import urllib.request
        q = urllib.parse.quote(title)
        url = f"https://opml.radiotime.com/Search.ashx?query={q}&feedback=no"

        def _fetch():
            req = urllib.request.Request(url, headers={"User-Agent": "Sonos/9.2"})
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read(16384).decode("utf-8", "replace")

        try:
            body = (await asyncio.to_thread(_fetch))
        except Exception:
            return ""
        import html as _html
        best = ""
        for tag in re.findall(r"<outline\b[^>]*>", body):
            um = re.search(r'URL="([^"]*)"', tag)
            if not um or "Tune.ashx?id=s" not in um.group(1):
                continue                      # émission/podcast/autre : pas une station
            sm = re.search(r"Tune\.ashx\?id=s(\d+)", um.group(1))
            if not sm:
                continue
            tm = re.search(r'text="([^"]*)"', tag)
            text = _html.unescape(tm.group(1)).strip() if tm else ""
            if text.casefold() == title.strip().casefold():
                return "s" + sm.group(1)      # égalité exacte : meilleure candidate
            if not best:
                best = "s" + sm.group(1)
        return best

    async def _stop_proc(self):
        if self._proc:
            try:
                self._proc.terminate()
            except ProcessLookupError:
                pass
            self._proc = None


def _iso(secs: float) -> str:
    # GT réel (live review 22/12 20:48, GetPositionInfo) : « 0:00:00 » —
    # heures NON zéro-paddées, minutes/seconds oui.
    h, r = divmod(int(secs), 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}"


def _parse_hms(t: str) -> float:
    m = re.match(r"(?:\+?)(\d+):(\d+):(\d+)|(\d+):(\d+)|(\d+)", t or "")
    if not m:
        return 0.0
    g = [int(x) for x in m.groups() if x is not None]
    if len(g) == 3:
        return g[0]*3600 + g[1]*60 + g[2]
    if len(g) == 2:
        return g[0]*60 + g[1]
    return float(g[0])


# 23/12 : « tunein:NNNN » = ID TuneIn LEGACY du cloud Sonos (favoris rejoués
# par l'intégration sonos de HA — home-assistant/core media_player.py
# _play_favorite ; GT anacapad.orig « enableTuneInMigration » /
# « enableTuneInReplacement »), ≠ ID OPML public « sNNNN » (sondés → 400).
# PAS de carte locale d'IDs (décision user 23/12 : code propre et universel)
# — les IDs legacy se résolvent par le dc:title des métadonnées
# (_didl_title + _resolve_tunein_by_title), jamais par un probe aveugle.


def _didl_title(meta):
    """Extrait <dc:title> des métadonnées DIDL (brutes ou échappées XML).

    L'émetteur des favoris (intégration sonos HA → soco.play_uri meta=)
    fournit le DIDL original du cloud Sonos. Le parseur SOAP de la VM
    (soap.parse_request, regex) stocke le texte BRUT sans déséchapper les
    entités → meta contient le plus souvent « &lt;dc:title&gt; ».
    html.unescape couvre les deux cas ; renvoie "" si pas de titre."""
    import html as _html
    if not meta:
        return ""
    m = re.search(r"<dc:title>([^<]*)</dc:title>", _html.unescape(meta))
    return _html.unescape(m.group(1)).strip() if m else ""


def _tunein_station_id(uri):
    """Extrait l'ID station d'une URI radio Sonos (ou "" si non reconnu).

    Formats gérés (GT anacapad.orig + favoris Sonos observés 23/12 via HA) :
      « x-sonosapi-stream:tunein%3A4371?sid=303&amp;flags=8292&amp;sn=1 »
                                             → 4371  (favori cloud Sonos :
                                                      percent-encodé, ID legacy)
      « x-sonosapi-stream:tunein:NNNN »     → NNNN
      « x-sonosapi-radio:ST:sNNNN?sid=.. »  → sNNNN  (Sonos réel → OPML ✓)
      « x-sonosapi-stream:sNNNN?.. »        → sNNNN
      « tunein:sNNNN »                      → sNNNN
    Préfixe de schéma et marqueurs « tunein: » / « ST: » retirés ; la tête
    avant « ? » est percent-décodée (« tunein%3A » → « tunein: »), la query
    est coupée. ⚠ IDs cloud legacy (NNNN) ≠ IDs OPML (sNNNN) : les IDs
    legacy ne sont JAMAIS sondés en sNNNN (risque de mauvaise station) —
    résolution par titre uniquement (_didl_title +
    _resolve_tunein_by_title)."""
    import urllib.parse
    body = uri
    for pre in ("x-sonosapi-stream:", "x-sonosapi-radio:"):
        if body.startswith(pre):
            body = body[len(pre):]
            break
    head, _sep, _tail = body.partition("?")
    if "%" in head:
        head = urllib.parse.unquote(head)     # « tunein%3A4371 » → « tunein:4371 »
    body = head
    for marker in ("tunein:", "ST:"):
        if body.startswith(marker):
            body = body[len(marker):]
            break
    body = body.split("&", 1)[0].strip()
    return body

