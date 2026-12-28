"""Test offline du pipe line-in (FIFO + handler HTTP) — sans réseau ni port.

Roundtrip mkfifo → feed() → open_reader(), comptage d'octets, état « connecté »
(reader_attached / status), handler http_inject_handler avec faux streams
in-memory (body octets, chunks async, chunks sync, fichier ouvert), 503/500,
backpressure → timeout, feed_file, refus str, cleanup, contexte.
Filesystem tmpdir uniquement : aucun bind, aucun paquet, aucun processus.
Run: python3 tests/test_linein.py   (ou : python3 -I tests/test_linein.py)
Référence : sonosvm/docs/LINE_IN_PIPE.md ; src/sonosvm/linein.py
"""
import asyncio
import io
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sonosvm.linein as linein
from sonosvm.linein import (
    DEFAULT_CHUNK, LineInError, LineInNotConnected, LineInPipe,
    http_inject_handler,
)

FAIL = []


def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


with tempfile.TemporaryDirectory() as td:
    # -- 1. création du FIFO (parent à créer) -------------------------------------
    fifo = Path(td) / "sous-dir" / "line-in.fifo"
    pipe = LineInPipe(fifo)
    pipe.ensure_fifo()
    ck(stat.S_ISFIFO(fifo.lstat().st_mode),
       "ensure_fifo crée un vrai FIFO (répertoire parent inclus)")
    pipe.ensure_fifo()                                   # idempotent
    ck(pipe.status()["exists"], "ensure_fifo idempotent + status().exists")

    # -- 2. feed sans lecteur -------------------------------------------------------
    try:
        pipe.feed(b"x")
        ck(False, "feed sans lecteur → LineInNotConnected")
    except LineInNotConnected:
        ck(True, "feed sans lecteur → LineInNotConnected (ENXIO)")
    ck(pipe.bytes_fed == 0, "feed échoué n'incrémente pas le compteur")

    # -- 3. roundtrip écriture/lecture + comptage -----------------------------------
    with pipe.open_reader() as r:
        n = pipe.feed(b"hello fifo")
        ck(n == 10 and pipe.bytes_fed == 10, "feed retourne et compte 10 octets")
        ck(r.read(1024) == b"hello fifo", "roundtrip FIFO : lu == écrit")
        pipe.feed(b" suite")
        ck(r.read(1024) == b" suite", "second feed roundtrip")
        ck(pipe.bytes_fed == 16, "compteur cumulé = 16 octets")
        ck(pipe.reader_attached(), "reader_attached True pendant open_reader")

    st = pipe.status()
    ck(st == {"fifo": str(fifo), "exists": True, "bytes_fed": 16, "open": False},
       f"status() hors reader : {st}")
    ck(not pipe.reader_attached(), "reader_attached False sans lecteur")

    # -- 4. feed_file (fichier disque → FIFO) ----------------------------------------
    src = Path(td) / "source.bin"
    payload = bytes(range(256)) * 40                     # 10240 octets
    src.write_bytes(payload)
    with pipe.open_reader() as r:
        n = pipe.feed_file(src, chunk_size=DEFAULT_CHUNK)
        ck(n == len(payload), f"feed_file total = {n} octets")
        ck(r.read(DEFAULT_CHUNK) == payload, "feed_file roundtrip intégral")

    # -- 5. handler HTTP : body octets (PUT complet, format _read_req) ---------------
    async def case_body():
        with pipe.open_reader() as r:
            code, hdrs, resp = await http_inject_handler(pipe, body=b"PUT-BODY-123")
            return code, hdrs, resp, r.read(64)

    code, hdrs, resp, got = asyncio.run(case_body())
    ck(code == 200, "handler body → 200")
    ck(got == b"PUT-BODY-123", "handler body → données reçues par le reader")
    ck(resp.startswith(b"line-in: 12 octets"),
       f"handler répond avec le compte d'octets ({resp!r})")
    ck(hdrs.get("Content-Type", "").startswith("text/plain"), "headers handler OK")

    # -- 6. handler : itérateur async de chunks (streaming chunked futur) -------------
    async def chunks_agen():
        for part in (b"chunk1|", b"chunk2|", b"chunk3"):
            yield part

    async def case_async():
        with pipe.open_reader() as r:
            code, _, _ = await http_inject_handler(pipe, stream=chunks_agen())
            return code, r.read(64)

    code, got = asyncio.run(case_async())
    ck(code == 200 and got == b"chunk1|chunk2|chunk3",
       "handler stream async → 200 + roundtrip chunks")

    # -- 7. handler : itérateur sync + fichier ouvert ---------------------------------
    async def case_sync():
        with pipe.open_reader() as r:
            code, _, _ = await http_inject_handler(
                pipe, stream=(bytes([i]) for i in range(5)))
            return code, r.read(64)

    code, got = asyncio.run(case_sync())
    ck(code == 200 and got == b"\x00\x01\x02\x03\x04",
       "handler stream sync → 200 + roundtrip")

    async def case_fileobj():
        with pipe.open_reader() as r:
            code, _, _ = await http_inject_handler(
                pipe, stream=io.BytesIO(b"FICHIER-OUVERT"))
            return code, r.read(64)

    code, got = asyncio.run(case_fileobj())
    ck(code == 200 and got == b"FICHIER-OUVERT",
       "handler fichier ouvert (.read par blocs) → 200 + roundtrip")

    # -- 8. handler : erreurs -----------------------------------------------------------
    fed_avant = pipe.bytes_fed
    code, _, _ = asyncio.run(http_inject_handler(pipe, body=b"personne"))
    ck(code == 503, "handler sans lecteur → 503")
    ck(pipe.bytes_fed == fed_avant, "503 n'incrémente pas le compteur")

    pipe_absent = LineInPipe(Path(td) / "jamais-cree.fifo")
    code, _, _ = asyncio.run(http_inject_handler(pipe_absent, body=b"x"))
    ck(code == 500, "handler FIFO absent → 500")

    # -- 9. backpressure : reader qui ne lit jamais → timeout d'écriture ----------------
    old_timeout = linein._WRITE_TIMEOUT
    linein._WRITE_TIMEOUT = 0.2
    try:
        try:
            # capacité max possible du pipe (Linux) : big la dépasse toujours
            cap = int(Path("/proc/sys/fs/pipe-max-size").read_text())
        except (OSError, ValueError):
            cap = DEFAULT_CHUNK * 4                      # repli : > capacité par défaut (64 Kio)
        big = b"Z" * (cap + 4096)
        with pipe.open_reader() as r:                    # reader qui ne lit JAMAIS
            try:
                pipe.feed(big)
                ck(False, "backpressure : buffer plein sans lecture → timeout")
            except LineInError as e:
                ck("timeout" in str(e),
                   f"backpressure → timeout d'écriture ({str(e)[:70]}…)")
    finally:
        linein._WRITE_TIMEOUT = old_timeout

    # -- 10. feed refuse une str ----------------------------------------------------------
    try:
        pipe.feed("chaîne")
        ck(False, "feed refuse une str")
    except TypeError:
        ck(True, "feed refuse une str (TypeError)")

    # -- 11. cleanup -------------------------------------------------------------------------
    ck(pipe.cleanup() is True, "cleanup supprime le FIFO créé")
    ck(not fifo.exists(), "cleanup : le chemin FIFO n'existe plus")
    ck(pipe.cleanup() is False, "cleanup idempotent (2e appel → False)")

    reg = Path(td) / "regular.txt"
    reg.write_text("ne pas supprimer")
    pipe_reg = LineInPipe(reg)
    ck(pipe_reg.cleanup() is False and reg.exists(),
       "cleanup ne touche jamais un chemin non-FIFO")
    try:
        pipe_reg.ensure_fifo()
        ck(False, "ensure_fifo refuse d'écraser un fichier existant")
    except LineInError:
        ck(True, "ensure_fifo refuse un chemin non-FIFO existant (LineInError)")

    # -- 12. contexte (with … as pipe) ---------------------------------------------------------
    f2 = Path(td) / "ctx.fifo"
    with LineInPipe(f2) as p:
        ck(stat.S_ISFIFO(f2.lstat().st_mode), "contexte : FIFO créé à l'entrée")
        with p.open_reader() as r:
            p.feed(b"ctx")
            ck(r.read(8) == b"ctx", "contexte : roundtrip")
    ck(not f2.exists(), "contexte : cleanup à la sortie")

print()
if FAIL:
    print(f"{len(FAIL)} ÉCHEC(S): " + "; ".join(FAIL))
    sys.exit(1)
print("TEST LINEIN OK — pipe line-in : FIFO roundtrip, comptage, état, "
      "handler HTTP (body/async/sync/fichier), 503/500, backpressure, cleanup "
      "(offline, sans réseau ni port)")