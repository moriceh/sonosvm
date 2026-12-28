"""Line-in Connect:Amp — pipe d'injection audio (scaffolding).

Le VM émule un Sonos Connect:Amp : appareil doté d'une entrée line-in native
(capabilities LINE_IN / RCA_LINE_IN déjà publicisées dans la description,
services AudioIn / VirtualLineIn déjà déclarés dans httpd.SVC_TYPES). Ce
module prépare le « pipe » dans lequel n'importe quelle source audio peut
verser du son. À ce stade c'est du SCAFFOLDING D'INJECTION : le pipe ne
décode rien et ne diffuse rien — il attend d'être branché sur un moteur
audio (phases ultérieures, docs/LINE_IN_PIPE.md ; la diffusion sur le
groupe Sonos réel reste GATED USER — règle projet « aucune musique sans
feu vert explicite »).

Design (détail dans docs/LINE_IN_PIPE.md) :
  * FIFO nominé (mkfifo, mode 0600) au chemin choisi ; le répertoire parent
    est créé si besoin ; cleanup() ne supprime que les FIFO créés par ce
    pipe (jamais un fichier/répertoire préexistant) ;
  * injection : feed(data) écrit en O_NONBLOCK — sans lecteur connecté →
    LineInNotConnected (ENXIO) ; lecteur parti en cours d'écriture →
    LineInNotConnected (EPIPE) ; sous backpressure (buffer pipe plein),
    feed attend la writabilité via select (comportement identique à
    `cat fichier > fifo` côté shell), avec garde-fou de timeout ;
  * lecture côté consommateur : open_reader() ouvre en O_RDONLY|O_NONBLOCK
    (l'open ne bloque jamais, même sans writer) ; les read peuvent lever
    BlockingIOError si aucune donnée n'est prête ;
  * http_inject_handler() : helper de handler HTTP agnostique du framework
    (octets en mémoire / itérateur async / itérateur sync / fichier ouvert)
    retournant le triplet (code, headers, corps) attendu par
    httpd.Server._route() — prêt à brancher sur `PUT /line-in/inject`.

Aucun réseau, aucun port : uniquement filesystem + stdlib.
Tests offline : tests/test_linein.py.

Câblage futur (~10 lignes — esquisse DOC, ne rien appliquer depuis ici) :

    # __main__.py — main() :
    ap.add_argument("--linein-pipe", metavar="CHEMIN",
                    help="active le pipe line-in Connect:Amp : crée le FIFO à "
                         "ce chemin et monte PUT /line-in/inject "
                         "(docs/LINE_IN_PIPE.md)")

    # __main__.py — amain() :
    pipe = LineInPipe(args.linein_pipe) if args.linein_pipe else None
    if pipe:
        pipe.ensure_fifo()
    srv = Server(dev, htdocs, events)
    srv.linein = pipe                       # Server.__init__ : self.linein = None
    ...
    finally:
        if pipe:
            pipe.cleanup()

    # httpd.py — Server._route(), avant le fallback 404 :
    if meth == "PUT" and path == "/line-in/inject" and self.linein is not None:
        from .linein import http_inject_handler
        return await http_inject_handler(self.linein, body=body)
"""
from __future__ import annotations

import contextlib
import errno
import os
import select
import stat
import time
from collections.abc import Iterable
from pathlib import Path

DEFAULT_CHUNK = 64 * 1024       # bloc lecture/écriture par défaut (≈ capacité pipe Linux)
_WRITE_TIMEOUT = 30.0           # garde-fou : écriture jamais aboutie → LineInError
_POLL_TICK = 0.05               # tick de select (re-vérifie le deadline proprement)


class LineInError(Exception):
    """Erreur du pipe line-in (chemin invalide, FIFO absent, timeout…)."""


class LineInNotConnected(LineInError):
    """Aucun lecteur connecté : ENXIO à l'open côté écriture, EPIPE en cours
    d'écriture (le reader est parti)."""


class LineInPipe:
    """FIFO nominé d'injection line-in (Connect:Amp).

    Le VM joue le rôle côté ÉCRITURE : feed() / feed_file() /
    http_inject_handler(). Le consommateur (futur moteur audio, ou un test)
    ouvre open_reader(). bytes_fed compte les octets injectés depuis la
    construction du pipe.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._bytes_fed = 0
        self._created = False   # FIFO créé par ensure_fifo() (cleanup n'unlink que celui-là)

    # -- création / nettoyage ---------------------------------------------------

    def ensure_fifo(self) -> Path:
        """Crée le FIFO (mkfifo, répertoire parent inclus). Idempotent ;
        refuse d'écraser un chemin existant qui n'est pas un FIFO
        (LineInError) — on ne remplace jamais un fichier au cas où."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.mkfifo(self.path)
            self._created = True
        except FileExistsError:
            if not self._is_fifo():
                raise LineInError(
                    f"{self.path} existe mais n'est pas un FIFO — refus d'écraser")
        return self.path

    def cleanup(self) -> bool:
        """Supprime le FIFO s'il a été créé par ce pipe et est toujours un
        FIFO. Retourne True si le FIFO était bien présent. Ne touche
        JAMAIS un chemin non-FIFO ni un FIFO préexistant (sécurité
        arrêt du serveur)."""
        if not self._created or not self._is_fifo():
            return False
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        self._created = False
        return True

    def _is_fifo(self) -> bool:
        try:
            return stat.S_ISFIFO(self.path.lstat().st_mode)
        except OSError:
            return False

    # -- écriture (injection) ----------------------------------------------------

    def feed(self, data: bytes) -> int:
        """Injecte `data` dans le FIFO ; retourne le nombre d'octets écrits.

        Open côté écriture en O_NONBLOCK :
          * FIFO absent       → LineInError (ensure_fifo() d'abord) ;
          * aucun lecteur     → LineInNotConnected (ENXIO) ;
          * reader parti     → LineInNotConnected (EPIPE en cours d'écriture) ;
          * buffer pipe plein → backpressure : attente de la writabilité
            (select), garde-fou _WRITE_TIMEOUT sinon LineInError.

        NOTE asyncio : feed est BLOQUANT sous backpressure — pour un gros
        flux HTTP, la route future enveloppera l'appel dans
        asyncio.to_thread() afin de ne pas bloquer la boucle. Le compteur
        bytes_fed n'incrémente qu'en cas de succès complet.
        """
        if isinstance(data, str):
            raise TypeError("feed() attend des octets (bytes), pas une str")
        data = bytes(data)
        if not self._is_fifo():
            raise LineInError(f"FIFO absent: {self.path} (ensure_fifo() d'abord)")
        fd = self._open_writer()
        try:
            self._write_all(fd, data)
        finally:
            os.close(fd)
        self._bytes_fed += len(data)
        return len(data)

    def feed_chunks(self, chunks: Iterable[bytes]) -> int:
        """Injecte un itérateur SYNCHRONÉ de chunks ; retourne le total."""
        n = 0
        for chunk in chunks:
            n += self.feed(chunk)
        return n

    def feed_file(self, path: str | Path, chunk_size: int = DEFAULT_CHUNK) -> int:
        """Injecte un fichier disque par blocs de `chunk_size` octets ;
        retourne le total d'octets."""
        n = 0
        with open(path, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                n += self.feed(chunk)
        return n

    def _open_writer(self) -> int:
        try:
            return os.open(str(self.path), os.O_WRONLY | os.O_NONBLOCK)
        except OSError as e:
            if e.errno == errno.ENXIO:
                raise LineInNotConnected(
                    f"aucun lecteur connecté à {self.path} (ENXIO)") from e
            if e.errno == errno.ENOENT:
                raise LineInError(f"FIFO absent: {self.path}") from e
            raise LineInError(
                f"open écriture impossible sur {self.path}: {e}") from e

    def _write_all(self, fd: int, data: bytes) -> None:
        """Écriture complète avec backpressure (select writabilité) et
        garde-fou de timeout — sémantique FIFO classique (`cat > fifo`)."""
        mv = memoryview(data)
        total = 0
        deadline = time.monotonic() + _WRITE_TIMEOUT
        while total < len(mv):
            _, writable, _ = select.select([], [fd], [], _POLL_TICK)
            if not writable:
                if time.monotonic() >= deadline:
                    raise LineInError(
                        f"timeout {_WRITE_TIMEOUT:g}s d'écriture vers "
                        f"{self.path} (lecteur trop lent ou absent)")
                continue
            try:
                n = os.write(fd, mv[total:])
            except BlockingIOError:
                continue                    # buffer plein entre le select et le write
            except BrokenPipeError as e:
                raise LineInNotConnected(
                    "lecteur parti en cours d'écriture (EPIPE)") from e
            total += n

    # -- lecture (côté consommateur futur) ---------------------------------------

    @contextlib.contextmanager
    def open_reader(self):
        """Contexte ouvrant le côté LECTURE en O_RDONLY|O_NONBLOCK : l'open
        ne bloque jamais, même sans writer. Yield un fichier binaire NON
        bufferisé ; sous O_NONBLOCK, read() peut lever BlockingIOError si
        aucune donnée n'est prête (au consommateur de gérer — cf.
        tests/test_linein.py)."""
        if not self._is_fifo():
            raise LineInError(f"FIFO absent: {self.path}")
        fd = os.open(str(self.path), os.O_RDONLY | os.O_NONBLOCK)
        f = None
        try:
            f = os.fdopen(fd, "rb", buffering=0)
            yield f
        finally:
            if f is not None:
                f.close()
            else:
                os.close(fd)

    # -- état ---------------------------------------------------------------------

    def reader_attached(self) -> bool:
        """Un lecteur est-il connecté ? Probe SANS effet de bord : open côté
        écriture en O_NONBLOCK — réussi uniquement si un reader est branché ;
        fermé sans rien écrire (aucune donnée consommée)."""
        if not self._is_fifo():
            return False
        try:
            fd = os.open(str(self.path), os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            return False
        os.close(fd)
        return True

    @property
    def bytes_fed(self) -> int:
        """Octets injectés depuis la construction du pipe."""
        return self._bytes_fed

    def status(self) -> dict:
        """État pour un futur endpoint (GET /line-in/status) :
        {"fifo": chemin, "exists": bool, "bytes_fed": int, "open": bool}
        — "open" = un lecteur est connecté à l'instant de l'appel."""
        return {
            "fifo": str(self.path),
            "exists": self.path.exists(),
            "bytes_fed": self._bytes_fed,
            "open": self.reader_attached(),
        }

    # -- contexte ------------------------------------------------------------------

    def __enter__(self) -> "LineInPipe":
        self.ensure_fifo()
        return self

    def __exit__(self, *exc) -> None:
        self.cleanup()


# -- handler HTTP (agnostique du framework) -----------------------------------------

_INJECT_HEADERS = {"Content-Type": "text/plain; charset=utf-8"}


async def http_inject_handler(pipe: LineInPipe,
                              body: bytes | None = None,
                              stream=None) -> tuple[int, dict, bytes]:
    """Helper d'injection par stream, prêt à brancher sur une route
    `PUT /line-in/inject` dans httpd.Server._route().

    Source des octets (dans cet ordre, cumulables) :
      * `body`   : octets déjà en mémoire — le PUT complet lu par
                   _read_req() (Content-Length) ; cas nominal du branchage
                   minimal ;
      * `stream` : itérateur ASYNC de chunks, itérateur SYNC de chunks, ou
                   fichier binaire ouvert (lecture par blocs DEFAULT_CHUNK)
                   — pour un branchage ultérieur en chunked streaming.

    Retourne le triplet (code, headers, corps) attendu par _route() :
      200 « line-in: N octets injectés » ;
      503 si aucun lecteur connecté (LineInNotConnected) ;
      500 sur toute autre LineInError (FIFO absent, timeout d'écriture…).

    Agnostique du framework : coroutine appelable depuis n'importe quel
    serveur HTTP. Sous backpressure (lecteur lent), pipe.feed est bloquant
    — pour un gros flux, la route future enveloppera l'appel dans
    asyncio.to_thread() afin de ne pas bloquer la boucle asyncio.
    """
    try:
        n = 0
        if body:
            n += pipe.feed(bytes(body))
        if stream is not None:
            if hasattr(stream, "read"):             # fichier (ou BytesIO) ouvert
                while True:
                    chunk = stream.read(DEFAULT_CHUNK)
                    if not chunk:
                        break
                    n += pipe.feed(chunk)
            elif hasattr(stream, "__aiter__"):      # itérateur async de chunks
                async for chunk in stream:
                    n += pipe.feed(chunk)
            else:                                   # itérateur sync de chunks
                n += pipe.feed_chunks(stream)
    except LineInNotConnected as e:
        return 503, dict(_INJECT_HEADERS), \
            f"503 line-in: aucun lecteur connecté ({e})\n".encode()
    except LineInError as e:
        return 500, dict(_INJECT_HEADERS), f"500 line-in: {e}\n".encode()
    return 200, dict(_INJECT_HEADERS), f"line-in: {n} octets injectés\n".encode()