"""GENA client — la VM comme abonnée d'événements (ingestion topologie pairs).

La VM était serveur GENA uniquement (events.py : registre d'abonnements +
livraison NOTIFY) : elle PUBLIAIT son état mais n'écoutait jamais personne.
Les vrais players tournent en maillage GENA — chaque device s'abonne au GENA
des autres et ingère les payloads :

* terrain 23/12 00:31 (GROUPING.md §9, GROUPING_LOCAL_FW_RE §3) : après
  groupement, ZP120 (coordinateur) fetch la description de la VM via :1843,
  s'abonne au GENA de la VM (GM+DP), martèle TopologyMonitorProbe GET / à
  ~3,4 Hz sur :1843, et ingère le GM NOTIFY du membre (LocalGroupUUID) dans
  son ZGS.
* RE firmware (GROUPING_LOCAL_FW_RE §2.3) : propagation coordinateur =
  maillage GENA, PAS de push SOAP B→A ; le builder d'état GM sérialise
  {GroupCoordinatorIsLocal, LocalGroupUUID, VirtualLineInGroupID,
  SourceAreaIds} en XML ZoneGroupTopology → NOTIFY.

Sans ingestion, la VM ne peut pas apprendre la topologie complète d'un pair :
rejoindre un groupe réel multi-membres laissait la VM rapporter seulement
[coord, soi] (GROUPING_LOCAL_RE #9/#10 — « ZGS stale on join initiator »).
Ce module fournit :

* ``GenaClient`` — SUBSCRIBE/renew/unsubscribe vers les eventSubURL des pairs
  (``<peer>/<Service>/Event``, motif eventSubURL du device_description) +
  dispatch des NOTIFY entrants (route httpd ``NOTIFY /notify``).
* ``parse_zone_group_state`` — parseur tolérant du XML ZoneGroupState (les
  DEUX formats wire : S1 ``<ZonePlayer>`` et S2 ``<ZoneGroupMember>``).

Gaps honnêtes (émulation virtuelle) :
* URL de callback : les vrais annoncent ``https://<ip>:1843/notify`` (mTLS
  household — GROUPING.md:552/614) ; la VM annonce son http clair
  ``http://<host>:<port>/notify``. Livraison VM↔VM prouvée par les tests ;
  livraison vers un VRAI device sur callback http clair NON prouvée (gap —
  le fw réel exige peut-être la variante :1843 mTLS).
* Renouvellement : re-SUBSCRIBE complet (avec CALLBACK ; header SID aussi
  envoyé pour le renew UPnP standard). Sémantique de renew du fw réel non RE.
* Ingestion best-effort : un pair injoignable/sans GENA ne fait juste pas
  d'abonnement (loggé, jamais raise).
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from html import unescape as _unescape
from urllib.parse import urlparse

RENEW_CHECK = 15.0        # secondes entre balayages d'expiration
HTTP_TIMEOUT = 3.0        # timeout requête HTTP (connexion + réponse)


def parse_zone_group_state(zgs: str):
    """``[(coordinator, gid, [(uuid, zone_name), ...]), ...]`` depuis un doc
    ZoneGroupState. Parse tolérant par regex (pas de parser XML — même
    philosophie que soap.parse_request) ; gère les DEUX formats wire :

    * S1 : ``<ZonePlayer uuid="..." isCoordinator="...">`` + ``<ZoneName
      xml:lang="x-default">NAME</ZoneName>`` (texte) ;
    * S2 : ``<ZoneGroupMember UUID="..." ... ZoneName="..." .../>``
      (attributs) — templates.zone_group_state_xml{,_v2}."""
    out = []
    for zg in re.finditer(r"<ZoneGroup\b[^>]*>.*?</ZoneGroup>", zgs or "", re.S):
        block = zg.group(0)
        head = block[:block.index(">") + 1]
        cm = re.search(r'Coordinator="([^"]*)"', head)
        im = re.search(r'\bID="([^"]*)"', head)
        mems = []
        for m in re.finditer(r"<ZoneGroupMember\b([^>]*?)/?>", block):
            um = re.search(r'\bUUID="([^"]*)"', m.group(1))
            if not um:
                continue
            nm = re.search(r'\bZoneName="([^"]*)"', m.group(1))
            mems.append((um.group(1), _unescape(nm.group(1)) if nm else ""))
        if not mems:                      # format S1
            for m in re.finditer(r"<ZonePlayer\b([^>]*)>(.*?)</ZonePlayer>",
                                 block, re.S):
                um = re.search(r'\buuid="([^"]*)"', m.group(1))
                if not um:
                    continue
                nm = re.search(r"<ZoneName[^>]*>(.*?)</ZoneName>", m.group(2),
                               re.S)
                mems.append((um.group(1), _unescape(nm.group(1)) if nm else ""))
        out.append((cm.group(1) if cm else "", im.group(1) if im else "", mems))
    return out


def parse_propertyset(body) -> dict:
    """``{var: value}`` depuis un corps NOTIFY propertyset (forme UPnP plate ;
    valeurs dé-échappées UNE fois — ZoneGroupState arrive échappé dans le
    propertyset, events._body_xml / format réel)."""
    if isinstance(body, (bytes, bytearray)):
        txt = body.decode("latin1", "replace")
    else:
        txt = str(body or "")
    out: dict[str, str] = {}
    for m in re.finditer(
            r"<(?:[A-Za-z][\w.-]*:)?property>\s*<([A-Za-z_][\w.-]*)>(.*?)</\1>",
            txt, re.S):
        out[m.group(1)] = _unescape(m.group(2))
    return out


@dataclass
class _Sub:
    sid: str
    peer_base: str
    service: str          # nom court : "ZoneGroupTopology" / "GroupManagement"
    handler: object       # async (service: str, props: dict) -> None
    timeout: float
    expires: float        # time.monotonic()


class GenaClient:
    """Abonnée GENA vers les pairs. Une instance par Device ; le httpd route
    les NOTIFY entrants (``NOTIFY /notify``) vers :meth:`dispatch_notify`."""

    def __init__(self, dev, callback_base: str):
        self.dev = dev
        self.callback_base = (callback_base or "").rstrip("/")
        self._subs: dict[str, _Sub] = {}
        self._renew_task = None
        self._bg: set = set()          # réf. fortes (asyncio ne rétient que des
        self._stopping = False         # réf. faibles aux tasks — pattern emit_sync)

    # ------------------------------------------------------------ subscribe
    async def subscribe(self, peer_base: str, service: str, handler) -> str | None:
        """SUBSCRIBE vers ``<peer_base>/<service>/Event`` avec notre callback
        NOTIFY. Remplace tout abonnement existant vers le même pair+service.
        Best-effort : None si pair injoignable/refus (loggé, jamais raise)."""
        peer_base = (peer_base or "").rstrip("/")
        if not peer_base or not service:
            return None
        for sid in [k for k, s in self._subs.items()
                    if s.peer_base == peer_base and s.service == service]:
            await self._drop(sid, notify_peer=True)
        sid, timeout = await self._subscribe_http(peer_base, service)
        if not sid:
            print(f"[{time.strftime('%H:%M:%S')}] gena client: SUBSCRIBE "
                  f"{service} vers {peer_base} impossible (best-effort)",
                  flush=True)
            return None
        self._subs[sid] = _Sub(sid=sid, peer_base=peer_base, service=service,
                               handler=handler, timeout=timeout,
                               expires=time.monotonic() + timeout)
        self._ensure_renew_loop()
        return sid

    async def _subscribe_http(self, peer_base: str, service: str,
                              sid: str = ""):
        """SUBSCRIBE brut (motif soap.post_soap : asyncio + stdlib). Retour
        (sid, timeout) — ("", 0) si échec. Le header SID (renew UPnP standard)
        est envoyé si fourni ; notre propre httpd émet toujours un SID neuf."""
        u = urlparse(f"{peer_base}/{service}/Event")
        cb = f"{self.callback_base}/notify"
        lines = [f"SUBSCRIBE {u.path} HTTP/1.1",
                 f"HOST: {u.netloc}",
                 "NT: upnp:event",
                 f"CALLBACK: <{cb}>",
                 "TIMEOUT: Second-1800"]
        if sid:
            lines.append(f"SID: {sid}")
        lines.append("CONNECTION: close")
        req = ("\r\n".join(lines) + "\r\n\r\n").encode()
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(u.hostname, u.port or 80), HTTP_TIMEOUT)
        except (OSError, asyncio.TimeoutError, ValueError):
            return "", 0
        try:
            writer.write(req)
            await writer.drain()
            data = await asyncio.wait_for(reader.read(65536), HTTP_TIMEOUT)
        except (OSError, asyncio.TimeoutError):
            return "", 0
        finally:
            writer.close()
        text = data.decode("latin1", "replace")
        status = 0
        headers: dict[str, str] = {}
        rl = text.split("\r\n")
        if rl and rl[0].startswith("HTTP/"):
            parts = rl[0].split(" ", 2)
            status = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        for ln in rl[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        rsid = headers.get("sid", "").strip().strip("<>").strip('"')
        if status != 200 or not rsid:
            return "", 0
        m = re.search(r"(\d+)", headers.get("timeout", ""))
        timeout = float(m.group(1)) if m else 1800.0
        return rsid, max(30.0, timeout)

    # -------------------------------------------------------------- renewing
    def _ensure_renew_loop(self):
        if self._renew_task is not None and not self._renew_task.done():
            return
        self._stopping = False
        t = asyncio.ensure_future(self._renew_loop())
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)
        self._renew_task = t

    async def _renew_loop(self):
        while not self._stopping and self._subs:
            await asyncio.sleep(RENEW_CHECK)
            now = time.monotonic()
            for sid in [k for k, s in self._subs.items()
                        if s.expires - now < s.timeout * 0.25]:
                s = self._subs.get(sid)
                if s is None:
                    continue
                new_sid, timeout = await self._subscribe_http(
                    s.peer_base, s.service, sid=s.sid)
                if not new_sid:
                    continue          # retry au prochain balayage (best-effort)
                if new_sid != sid:
                    self._subs.pop(sid, None)
                s.sid = new_sid
                s.timeout = timeout
                s.expires = time.monotonic() + timeout
                self._subs[new_sid] = s

    # ---------------------------------------------------------- unsubscribe
    async def unsubscribe_all(self):
        for sid in list(self._subs):
            await self._drop(sid, notify_peer=True)
        self._subs.clear()
        self._stopping = True

    async def _drop(self, sid: str, notify_peer: bool):
        s = self._subs.pop(sid, None)
        if s is None or not notify_peer:
            return
        try:
            u = urlparse(f"{s.peer_base}/{s.service}/Event")
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(u.hostname, u.port or 80), 2.0)
            req = (f"UNSUBSCRIBE {u.path} HTTP/1.1\r\nHOST: {u.netloc}\r\n"
                   f"SID: {sid}\r\nCONNECTION: close\r\n\r\n").encode()
            writer.write(req)
            await writer.drain()
            writer.close()
        except (OSError, asyncio.TimeoutError, ValueError):
            pass

    # ------------------------------------------------------------- dispatch
    async def dispatch_notify(self, headers: dict, body) -> bool:
        """Hook httpd pour ``NOTIFY /notify`` entrant. True → 200 (abonnement
        matché), False → 412 (SID inconnu — précondition GENA échouée)."""
        sid = (headers.get("sid") or "").strip().strip("<>").strip('"')
        sub = self._subs.get(sid)
        if sub is None:
            return False
        props = parse_propertyset(body)
        # Un NOTIFY reçu prouve que l'abonnement est vivant.
        sub.expires = time.monotonic() + sub.timeout
        try:
            await sub.handler(sub.service, props)
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] gena ingest handler error "
                  f"({sub.service} vers {sub.peer_base}): {type(e).__name__}: {e}",
                  flush=True)
        return True

    def __repr__(self):
        return f"<GenaClient subs={len(self._subs)} cb={self.callback_base}>"