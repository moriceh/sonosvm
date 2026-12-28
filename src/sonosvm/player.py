"""Transport / player engine (v1: local playback via ffplay if present)."""
from __future__ import annotations

import asyncio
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
        # Flux « live » (radio mp3radio) : non seekables — voir -ss.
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
            # (VOD http/file/x-file-cifs). Un flux radio live est
            # non seekable : -ss y jetterait les paquets jusqu'à la position du
            # coordinateur (potentiellement des heures sur une radio en
            # écoute) → son coupé. Le membre live rejoint le bord live.
            args += ["-ss", f"{self._seeked:.3f}"]
        args.append(url)
        try:
            self._proc = await asyncio.create_subprocess_exec(*args)
        except OSError:
            self._proc = None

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
    import re
    m = re.match(r"(?:\+?)(\d+):(\d+):(\d+)|(\d+):(\d+)|(\d+)", t or "")
    if not m:
        return 0.0
    g = [int(x) for x in m.groups() if x is not None]
    if len(g) == 3:
        return g[0]*3600 + g[1]*60 + g[2]
    if len(g) == 2:
        return g[0]*60 + g[1]
    return float(g[0])

