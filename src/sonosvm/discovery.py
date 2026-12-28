"""Discovery: SSDP alerter/responder + minimal mDNS responder.

SSDP wire formats mirror the passive capture of real Sonos speakers in the
same household (docs/PROTOCOL.md): group NOTIFY advertises
GROUPINFO/WEBSOCK/HOUSEHOLD/LOCATION/APIVER/MINAPIVER.SMARTSPEAKER.AUDIO with
LOCATION -> /xml/group_description.xml; device NOTIFY advertises
X-RINCON-HOUSEHOLD/X-RINCON-BOOTSEQ/SECURELOCATION.UPNP.ORG/X-SONOS-HHSECURELOCATION
with LOCATION -> /xml/device_description.xml.

MED-5 (capture 22/12 2026, M-SEARCH multicast ST:ssdp:all — ZP120 fw 86.10
@ .214 + Era fw 97.1 @ .132) : les réels répondent à ssdp:all par leur table
complète de 23 ST (voir _SSDP_* ci-dessous), un en-tête Sonos par ST,
X-SONOS-INFOHASH uniquement sur ZonePlayer:1, EXT: vide, CACHE-CONTROL
« max-age = 1800 » (espaces), PAS de CONFIGID.UPNP.ORG. SpeakerGroup:1 est
absent de la table réelle — shortcut VM pour le groupage (divergence
documentée JOIN_FLOW_RE.md / GROUPING.md).

mDNS SRV port + TXT contents are NOT yet oracle-verified (marked TODO).
"""
from __future__ import annotations

import asyncio
import socket
import struct
from random import uniform

MDNS_GROUP = "224.0.0.251"
SSDP_GROUP = "239.255.255.250"

# --- MED-5 GT : table ST des réels (capture 22/12 2026, même ordre chez
# ZP120 fw 86.10 et Era fw 97.1 — 23 réponses unicast à un seul M-SEARCH
# ssdp:all). USN : services racine `uuid:<uuid>::<st>`, MS `uuid:<uuid>_MS::<st>`,
# MR `uuid:<uuid>_MR::<st>` ; ConnectionManager:1 APPAÎT DEUX FOIS (MS+MR,
# USN différents → deux réponses). QPlay = namespace tencent.
_SSDP_ROOT_SVC = ("AlarmClock", "MusicServices", "AudioIn", "DeviceProperties",
                  "SystemProperties", "ZoneGroupTopology", "GroupManagement")
_SSDP_MS_SVC = ("ContentDirectory", "ConnectionManager")
_SSDP_MR_SVC = ("RenderingControl", "ConnectionManager", "AVTransport")
_SSDP_MR_SVC_TAIL = ("urn:schemas-sonos-com:service:Queue:1",
                     "urn:schemas-upnp-org:service:GroupRenderingControl:1",
                     "urn:schemas-upnp-org:service:VirtualLineIn:1")


def _mcast_egress_ip(sk, ip: str | None) -> None:
    """Force l'interface de sortie multicast vers ``ip`` (best effort).

    Sur une machine multi-interfaces (VPN/Tailscale, plusieurs cartes),
    l'OS peut choisir pour le multicast une interface de sortie DIFFÉRENTE
    de celle qui porte l'IP annoncée — observé sous Windows : M-SEARCH
    émis via l'interface Tailscale (100.x), le LAN ne le voit jamais →
    browse vide alors que le répondeur entrant fonctionne. IP_MULTICAST_IF
    force la bonne interface. Best effort : échec silencieux → comportement
    OS par défaut (inchangé). IP vide/loopback : no-op (rien à forcer).
    """
    if not ip or ip.startswith("127."):
        return
    try:
        sk.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                      socket.inet_aton(ip))
    except OSError:
        pass


def _join_multicast(sk, group: str, ip: str | None) -> None:
    """IP_ADD_MEMBERSHIP : jointure EXPLICITE sur l'interface qui porte
    ``ip`` (l'IP annoncée), puis join INADDR_ANY en bonus best-effort.

    Piège Windows multi-interfaces (Tailscale/OpenVPN) : ANY seul → le OS
    joint la PREMIÈRE interface qu'il choisit. Observé 24/12 @ 192.0.2.10 :
    le groupe atterrissait sur Tailscale, la VM ne recevait JAMAIS les
    M-SEARCH du LAN (invisible aux contrôleurs) tout en répondant à ceux du
    côté Tailscale — alors que le TX était déjà forcé sur la bonne interface
    (cf. _mcast_egress_ip). La jointure explicite rend le LAN déterministe ;
    ANY conservé en bonus (autres interfaces, ex. VM sœurs côté Tailscale).

    ⚠️ Packing « 4s4s » (octets bruts) : l'idiome classique
    ``pack("4sI", ..., unpack("!I", inet_aton(ip)))`` INVERSE les octets en
    little-endian → WSAEINVAL 10049 sous Windows (mesuré 24/12 ; idem sur
    tout stack exigeant l'ordre réseau). IP invalide/loopback → ANY direct.
    """
    if ip and not ip.startswith("127."):
        try:
            sk.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                          struct.pack("4s4s", socket.inet_aton(group),
                                      socket.inet_aton(ip)))
        except OSError as e:
            print(f"[discovery] join {group} sur {ip} échoué ({e!r}) — "
                  f"repli INADDR_ANY", flush=True)
    try:
        sk.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                      struct.pack("4sI", socket.inet_aton(group),
                                  socket.INADDR_ANY))
    except OSError:
        pass


class SSDP:
    def __init__(self, device, iface_ip: str, mcast_if: str | None = None,
                 port: int = 1900):
        self.dev = device
        self.ip = iface_ip
        self.mcast_if = mcast_if       # bind multicast tx/rx to this IPv4 (e.g. lo)
        self.port = port               # 1900 on real devices; tests use alternates
        self.tp = None
        self._task = None
        self._browse_headers: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------- send
    def _mk(self, nt: str, usn: str, nts: str, location: str, headers: dict,
            cache: int = 1800) -> bytes:
        i = self.dev.idn
        srv = f"Linux UPnP/1.0 Sonos/{i.software_version} ({i.ssdp_tag or i.zp_tag})"
        lines = ["NOTIFY * HTTP/1.1", f"HOST: {SSDP_GROUP}:1900",
                 f"CACHE-CONTROL: max-age = {cache}"]
        if location:
            lines.append(f"LOCATION: {location}")
        lines += [f"NT: {nt}", f"NTS: {nts}", f"SERVER: {srv}", f"USN: {usn}"]
        for k, v in headers.items():
            lines.append(f"{k}: {v}")
        return ("\r\n".join(lines) + "\r\n\r\n").encode()

    # ------------------------------------------------------- ST table (GT)
    def _st_table(self) -> list[tuple[str, str, str, str]]:
        """(nt, usn, location, kind) — table MED-5 des 23 ST réels.

        kind : « dev » (en-têtes device, sans INFOHASH) / « dev_ih »
        (ZonePlayer:1 — seul ST portant X-SONOS-INFOHASH, capture 22/12) /
        « grp » (SpeakerGroup — absent de la table réelle, shortcut VM).
        Ordre = ordre de la capture (irrelevant sur UDP, fidèle quand même).
        """
        i = self.dev.idn
        u = i.uuid
        U = "urn:schemas-upnp-org"
        loc = f"http://{i.host}:{i.port}/xml/device_description.xml"
        t: list[tuple[str, str, str, str]] = [
            # 7 device-level : uuid nu, ZonePlayer:1, rootdevice, UDNs
            # embarqués _MS/_MR, MediaServer:1, MediaRenderer:1
            (f"uuid:{u}", f"uuid:{u}", loc, "dev"),
            (f"{U}:device:ZonePlayer:1",
             f"uuid:{u}::{U}:device:ZonePlayer:1", loc, "dev_ih"),
            ("upnp:rootdevice", f"uuid:{u}::upnp:rootdevice", loc, "dev"),
            (f"uuid:{u}_MS", f"uuid:{u}_MS", loc, "dev"),
            (f"{U}:device:MediaServer:1",
             f"uuid:{u}_MS::{U}:device:MediaServer:1", loc, "dev"),
            (f"uuid:{u}_MR", f"uuid:{u}_MR", loc, "dev"),
            (f"{U}:device:MediaRenderer:1",
             f"uuid:{u}_MR::{U}:device:MediaRenderer:1", loc, "dev"),
        ]
        # 8 services racine (USN uuid::<st>) — QPlay (tencent) en 8e
        for svc in _SSDP_ROOT_SVC:
            st = f"{U}:service:{svc}:1"
            t.append((st, f"uuid:{u}::{st}", loc, "dev"))
        st = "urn:schemas-tencent-com:service:QPlay:1"
        t.append((st, f"uuid:{u}::{st}", loc, "dev"))
        # 2 services MS (USN uuid:_MS::<st>)
        for svc in _SSDP_MS_SVC:
            st = f"{U}:service:{svc}:1"
            t.append((st, f"uuid:{u}_MS::{st}", loc, "dev"))
        # 6 services MR (USN uuid:_MR::<st>) — ConnectionManager 2e fois
        for svc in _SSDP_MR_SVC:
            st = f"{U}:service:{svc}:1"
            t.append((st, f"uuid:{u}_MR::{st}", loc, "dev"))
        for st in _SSDP_MR_SVC_TAIL:
            t.append((st, f"uuid:{u}_MR::{st}", loc, "dev"))
        return t

    def _grp_entry(self) -> tuple[str, str, str, str]:
        """Entrée SpeakerGroup (coordinator uniquement — shortcut VM, la
        table réelle ne contient pas ce ST ; GROUPING.md §6-§7)."""
        i = self.dev.idn
        st = "urn:smartspeaker-audio:service:SpeakerGroup:1"
        return (st, f"uuid:{i.uuid}::{st}",
                f"http://{i.host}:{i.port}/xml/group_description.xml", "grp")

    def alive_packets(self) -> list[bytes]:
        d = self.dev
        base = d.device_alive_headers()
        out = []
        for nt, usn, loc, kind in self._st_table():
            h = dict(base)
            if kind != "dev_ih":
                # GT 22/12 : X-SONOS-INFOHASH uniquement sur ZonePlayer:1
                h.pop("X-SONOS-INFOHASH", None)
            out.append(self._mk(nt, usn, "ssdp:alive", loc, h))
        # SpeakerGroup : coordinateur seulement (comportement VM antérieur,
        # conservé — divergent de la table réelle, documenté)
        if d.cool_check():
            gnt, gusn, gloc, _ = self._grp_entry()
            out.append(self._mk(gnt, gusn, "ssdp:alive", gloc,
                                d.alive_headers(), cache=3600))
        return out

    def byebye_packets(self) -> list[bytes]:
        out = [self._mk(nt, usn, "ssdp:byebye", "", {})
               for nt, usn, _loc, _kind in self._st_table()]
        if self.dev.cool_check():
            gnt, gusn, _gloc, _ = self._grp_entry()
            out.append(self._mk(gnt, gusn, "ssdp:byebye", "", {}))
        return out

    # ------------------------------------------------------ receive/resp
    def _search_reply(self, data: bytes, addr):
        txt = data.decode("latin1", "replace")
        st = ""
        for ln in txt.splitlines():
            if ln.upper().startswith("ST:"):
                st = ln.split(":", 1)[1].strip()
                break
        i, d = self.dev.idn, self.dev
        srv = f"Linux UPnP/1.0 Sonos/{i.software_version} ({i.ssdp_tag or i.zp_tag})"

        # GT 22/12 : ssdp:all -> table complète (23 ST + SpeakerGroup si
        # coordinateur) ; ST précis -> une réponse (ConnectionManager:1 ->
        # deux : MS + MR). Les réels ignorent le unicast M-SEARCH (0 réponse) ;
        # la VM reste permissive (divergence documentée, sans impact app).
        table = self._st_table()
        if st in ("ssdp:all", "*", ""):
            want = list(table)
            if d.cool_check():
                want.append(self._grp_entry())
        elif st == "urn:smartspeaker-audio:service:SpeakerGroup:1":
            want = [self._grp_entry()] if d.cool_check() else []
        else:
            want = [t for t in table if t[0] == st]
        for w, usn, loc, kind in want:
            if kind == "grp":
                h = d.alive_headers()
            else:
                h = d.device_alive_headers()
                if kind != "dev_ih":
                    h.pop("X-SONOS-INFOHASH", None)
            # GT 22/12 : « max-age = 1800 » (espaces), EXT: vide, ordre des
            # en-têtes real, PAS de CONFIGID.UPNP.ORG (absent des 46 réponses
            # Sonos de la capture — uniquement routeur/Synology/VM d'avant MED-5).
            msg = (f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age = 1800\r\nEXT:\r\n"
                   f"LOCATION: {loc}\r\nSERVER: {srv}\r\nST: {w}\r\nUSN: {usn}\r\n"
                   + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n")
            self.tp.sendto(msg.encode(), addr)

    # ------------------------------------------------------------ life
    async def start(self, loop):
        us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        us.bind(("0.0.0.0", self.port))
        tp, _ = await loop.create_datagram_endpoint(
            lambda: self._proto(), sock=us)
        self.tp = tp
        sk = tp.get_extra_info("socket")
        self._unicast = bool(self.mcast_if)   # lo mode: no IGMP, no alive multicast
        if not self._unicast:
            # join sur l'interface qui porte l'IP annoncée (cf. _join_multicast
            # — piège INADDR_ANY Windows multi-interfaces) ; reannounce/byebye
            # sont du multicast : sortie forcée sur la même interface
            # (cf. _mcast_egress_ip).
            _join_multicast(sk, SSDP_GROUP, self.ip)
            _mcast_egress_ip(sk, self.ip)
            await self.reannounce()
            self._task = loop.create_task(self._announcer())

    async def _announcer(self):
        while True:
            await asyncio.sleep(600 + uniform(0, 60))
            await self.reannounce()

    async def locate(self, uuid: str, timeout: float = 1.0) -> str | None:
        """SSDP browse: M-SEARCH ST:uuid:<uuid>; return target's LOCATION.
        In lo-mode the probe is unicasted to 127.0.0.1:1900."""
        import asyncio
        loop = asyncio.get_running_loop()
        futs = {}

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                txt = data.decode("latin1", "replace")
                h = {}
                for ln in txt.split("\r\n")[1:]:
                    k, _, v = ln.partition(":")
                    h[k.strip().upper()] = v.strip()
                if h.get("USN", "").startswith(f"uuid:{uuid}"):
                    # match by responder ip, else by (ip, port) key, else the
                    # single pending future (LAN: replies are unicast from an
                    # ephemeral port that never matches the multicast dest)
                    fut = (futs.get(addr[0]) or futs.get(addr)
                           or (next(iter(futs.values()))
                               if len(futs) == 1 else None))
                    if fut and not fut.done():
                        fut.set_result(h.get("LOCATION"))

        us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if not getattr(self, "_unicast", False):
            # même durcissement que browse_devices (cf. _mcast_egress_ip) :
            # locate() cible le coordinateur pour le join — sans ça, sur une
            # machine multi-interfaces le M-SEARCH peut sortir par la mauvaise
            # interface et le coordinateur ne répond jamais.
            try:
                us.bind((self.ip, 0))
            except OSError:
                pass
            _mcast_egress_ip(us, self.ip)
        tp, _pr = await loop.create_datagram_endpoint(P, sock=us)
        probe = (f"M-SEARCH * HTTP/1.1\r\nHOST: {SSDP_GROUP}:1900\r\n"
                 f"MAN: \"ssdp:discover\"\r\nMX: 1\r\nST: uuid:{uuid}\r\n\r\n").encode()
        if getattr(self, "_unicast", False):
            dests = [("127.0.0.1", p) for p in (self.port, 1901, 1902)]
        else:
            dests = [(SSDP_GROUP, self.port)]
        try:
            tasks = []
            for dest in dests:
                fut = loop.create_future()
                futs[dest[0]] = fut
                tp.sendto(probe, dest)
                tasks.append(asyncio.ensure_future(
                    asyncio.wait_for(fut, timeout)))
            done, pending = await asyncio.wait(tasks, timeout=timeout + 0.2)
            for t in done:
                try:
                    r = t.result()
                except Exception:
                    continue
                if r:
                    return r
        finally:
            tp.close()
        return None

    async def browse_devices(self, st: str, timeout: float = 2.5) -> list[tuple[str, str]]:
        """SSDP browse LARGE : M-SEARCH ``ST:<st>`` ; collecte
        ``(uuid, LOCATION)`` de TOUS les Sonos répondants dans la fenêtre
        ``timeout`` (USN ``uuid:<u>::<st>`` ou ``uuid:<u>`` nu). Contrairement
        à locate() (cible un uuid précis, UNE réponse), ici plusieurs
        réponses sont attendues — brique d'auto-join (trouver des Sonos sans
        connaître leur uuid). lo-mode : unicast 127.0.0.1. L'appelant filtre
        son propre uuid. Zéro uuid codé en dur."""
        import asyncio
        loop = asyncio.get_running_loop()
        found: dict[str, str] = {}
        headers_by_uuid: dict[str, dict[str, str]] = {}

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                txt = data.decode("latin1", "replace")
                h = {}
                for ln in txt.split("\r\n")[1:]:
                    k, _, v = ln.partition(":")
                    h[k.strip().upper()] = v.strip()
                usn, loc = h.get("USN", ""), h.get("LOCATION", "")
                if not usn.startswith("uuid:") or not loc:
                    return
                u = usn[len("uuid:"):].split("::", 1)[0]
                if u:
                    found.setdefault(u, loc)
                    headers_by_uuid.setdefault(u, dict(h))

        us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if not getattr(self, "_unicast", False):
            # multi-interfaces (VPN/Tailscale) : sortie multicast forcée sur
            # l'IP annoncée, sinon l'OS peut l'émettre par une autre interface
            # (le LAN ne voit jamais le M-SEARCH — cf. _mcast_egress_ip).
            try:
                us.bind((self.ip, 0))
            except OSError:
                pass
            _mcast_egress_ip(us, self.ip)
        tp, _pr = await loop.create_datagram_endpoint(P, sock=us)
        probe = (f"M-SEARCH * HTTP/1.1\r\nHOST: {SSDP_GROUP}:1900\r\n"
                 f"MAN: \"ssdp:discover\"\r\nMX: 2\r\nST: {st}\r\n\r\n").encode()
        try:
            if getattr(self, "_unicast", False):
                dests = [("127.0.0.1", p) for p in (self.port, 1901, 1902)]
            else:
                dests = [(SSDP_GROUP, self.port)]
            for dest in dests:
                tp.sendto(probe, dest)
            await asyncio.sleep(timeout)
        finally:
            tp.close()
        self._browse_headers.update(headers_by_uuid)
        return list(found.items())

    def browse_headers(self, uuid: str) -> dict[str, str]:
        """En-têtes SSDP bruts mémorisés lors du dernier browse pour ``uuid``."""
        return dict(self._browse_headers.get(uuid, {}))

    async def reannounce(self):
        if self.tp is None or getattr(self, "_unicast", False):
            return
        for p in self.alive_packets():
            self.tp.sendto(p, (SSDP_GROUP, 1900))

    async def stop(self):
        if self._task:
            self._task.cancel()
        if self.tp:
            for p in self.byebye_packets():
                try:
                    self.tp.sendto(p, (SSDP_GROUP, 1900))
                except OSError:
                    pass
            self.tp.close()

    def _proto(self):
        outer = self

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                if data[:8].upper() == b"M-SEARCH":
                    outer._search_reply(data, addr)
        return P()


# ---------------------------------------------------------------------------
def _name(n: str) -> bytes:
    out = b""
    for part in n.rstrip(".").split("."):
        b = part.encode("utf-8", "replace")
        out += bytes([len(b)]) + b
    return out + b"\x00"


def _decode_name(data: bytes, off: int) -> tuple[str, int]:
    parts = []
    jumped = False
    end = off
    while off < len(data):
        ln = data[off]
        if ln & 0xC0 == 0xC0:
            if not jumped:
                end = off + 2
            ptr = struct.unpack("!H", data[off:off+2])[0] & 0x3FFF
            p2, _ = _decode_name(data, ptr)
            parts.append(p2)
            return ".".join(parts), end
        if ln == 0:
            return ".".join(parts), off + 1
        parts.append(data[off+1:off+1+ln].decode("latin1"))
        off += 1 + ln
        jumped = True
    return ".".join(parts), end


class MDNS:
    """Answers PTR/SRV/TXT/A for the device's service types.

    `_sonos._tcp.` : instance = `<uuid>@<room name>`, hostname A =
    `Sonos-<MAChex maj>.local`, TXT 15 clés — capture RÉELLE du fil donateur
    24 fév. (donor0_jffs2/dropout_triggered.xml → /opt/log/mdnsd.log) ;
    clés confirmées aussi par mdns_device_service.cxx. `_smartspeaker-audio._tcp`
    mirrors the SpeakerGroup SSDP NT (S2 browsing); SRV port/TXT for that type
    are TODO-oracle-confirm. `_spotify-connect._tcp` (MED-4) : GT binaire
    fw34.16-37101 (4,1 Mo — mdns_spotify_service.cxx) + strings fw86.0
    parallèles + live Era fw97 (voir _instance/_srv_port/_records)."""
    SERVICES = ["_sonos._tcp", "_smartspeaker-audio._tcp",
                "_spotify-connect._tcp"]
    SPOTIFY_SVC = "_spotify-connect._tcp"

    def __init__(self, device, iface_ip: str, mcast_if: str | None = None,
                 port: int = 5353):
        self.dev = device
        self.ip = iface_ip
        self.port = port
        self.mcast_if = mcast_if
        # Capture 24 fév. : instance = `<uuid>@<room name>` (PTR _sonos._tcp.local :
        # « RINCON_02000000000101400@Living\032Room._sonos._tcp.local. »).
        # « Sonos-<MAChex> » = hostname (record A), PAS l'instance.
        self.instance = f"{device.idn.uuid}@{device.idn.zone_name}"
        self.srv_port = 1443        # TLS port advertised in SRV
        self.tp = None

    def _instance(self, svc: str) -> str:
        """Nom d'instance par type de service (MED-4)."""
        if svc == self.SPOTIFY_SVC:
            # GT binaire fw34.16-37101 (4,1 Mo — mdns_spotify_service.cxx,
            # FUN_100578d0 add @0x100578d0 / FUN_100573f0 del @0x100573f0) :
            #   snprintf("sonos%02X%02X%02X%02X%02X%02X", <6 octets MAC>)
            # les 6 octets viennent de FUN_10254dcc(&"eth0", buf, 6) =
            # socket+ioctl SIOCGIFHWADDR (0x8927) → MAC de eth0 en hexa MAJ.
            # ⚠️ ce binaire = ancienne cible RE étiquetée à tort « fw86.11 »
            # (correction 19:15, cf. httpd.py) ; le donateur réel tournait
            # fw86.0-67170 (.orig 13,7 Mo, MAJ 30/08 upgrade.log).
            # Divergence fw97 : l'Era (sonde 22 déc.) annonce
            # « sonosRINCON_<uuid> » — GT binaire fw34.16 prioritaire
            # (notre lignée) ; fw86.0 .orig : strings assemblées au runtime
            # « CPath » @0xbd55b0 + « /spotifyzc » @0xb5f5e0 (pas de littéral).
            return "sonos" + self.dev.idn.mac.replace(":", "").upper()
        return self.instance

    def _srv_port(self, svc: str) -> int:
        if svc == self.SPOTIFY_SVC:
            # GT binaire fw34.16 : le message IPC mdnsd porte le port en
            # contexte+0x48 (u16 BE, FUN_100578d0 « local_108 ») ; le MÊME
            # champ est lu par FUN_10057c00 pour « http://%s:%d
            # /xml/group_description.xml » (int*+0x12 = octet 0x48) = port
            # SOAP 1400. Corrélation Era fw97 live : SRV port=1400.
            return 1400
        return self.srv_port

    async def start(self, loop):
        us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            # SO_REUSEPORT n'existe pas sous Windows (winsock) : détection de
            # capacité, pas de test de plateforme codé en dur. SO_REUSEADDR seul
            # y donne déjà le co-binding multicast nécessaire au partage 5353.
            us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        us.bind(("0.0.0.0", self.port))
        tp, _ = await loop.create_datagram_endpoint(
            lambda: self._proto(), sock=us)
        self.tp = tp
        sk = tp.get_extra_info("socket")
        self._unicast = bool(self.mcast_if)   # "lo" mode: unicast replies only, no IGMP
        if not self._unicast:
            # même join durci que SSDP (cf. _join_multicast — piège
            # INADDR_ANY Windows multi-interfaces) ; annonces mDNS en
            # multicast : sortie forcée sur l'interface annoncée (cf.
            # _mcast_egress_ip) — sinon elles partent par une interface VPN
            # et le LAN ne les voit jamais.
            _join_multicast(sk, MDNS_GROUP, self.ip)
            _mcast_egress_ip(sk, self.ip)
            # unsolicited announce once — envoyé DIRECT : _respond jette les
            # paquets à flag QR (0x80 dans data[2]) et ne parse que des
            # requêtes ; le passer par _respond faisait parser notre propre
            # annonce comme requête (qdcount aberrant → qname poubelle).
            self.tp.sendto(self._announce_bytes(), (MDNS_GROUP, 5353))

    def _rr(self, name_off: int | None, nm: bytes, qt: int, rdata: bytes,
            ttl=120, qc=1) -> bytes:
        head = struct.pack("!H", 0xC000 | name_off) if name_off is not None else nm
        return head + struct.pack("!HHIH", qt, qc, ttl, len(rdata)) + rdata

    def _records(self, svc_wire_off: int | None, qname: str, qt: int) -> list[bytes]:
        i = self.dev.idn
        low = qname.lower().rstrip(".")
        out = []
        # Capture 24 fév. : A record `Sonos-020000000001.local → <ip device>`
        target = f"Sonos-{i.mac.replace(':', '').upper()}.local"
        for svc in self.SERVICES:
            if low in (svc, svc + ".local") or low.endswith(svc + ".local"):
                inst = self._instance(svc)
                if qt in (12, 255):     # PTR -> instance
                    # rdata = instance FQDN AVEC .local (capture donateur :
                    # « RINCON_...@Connect:Amp\032Bureau._sonos._tcp.local. »).
                    # Bug corrigé 22 déc. : le .local manquait → un client qui
                    # suit PTR→SRV interrogeait « instance._sonos._tcp. » et
                    # ne recevait aucune réponse SRV (chaîne cassée).
                    out.append(self._rr(svc_wire_off, _name(svc + ".local"), 12,
                                        _name(f"{inst}.{svc}.local")))
                if qt in (33, 255):     # SRV
                    rdata = struct.pack("!HHH", 0, 0, self._srv_port(svc)) + _name(target)
                    out.append(self._rr(None, _name(f"{inst}.{svc}.local"),
                                        33, rdata))
                    out.append(self._rr(None, _name(svc + ".local"), 33, rdata))
                if qt in (16, 255) and svc == "_sonos._tcp":  # TXT, clés capture réelle
                    items = b""
                    for tk, tv in self.dev.mdns_txt().items():
                        kv = f"{tk}={tv}".encode("utf-8", "replace")
                        items += bytes([len(kv)]) + kv
                    # RFC 6763 : rdata = séquence de character-strings (longueur par
                    # chaîne), PAS de préfixe de longueur totale (bug : corrompait le
                    # TXT + crash >255 o ; capture donateur « TXT 466 » = rdlength seul).
                    out.append(self._rr(None, _name(f"{inst}.{svc}.local"),
                                        16, items))
                elif qt in (16, 255) and svc == self.SPOTIFY_SVC:
                    # MED-4 GT binaire fw34.16 (FUN_100578d0) : 2 character-
                    # strings « VERSION=1.0 » (@0x10323e60, premier lu par la
                    # boucle local_38+0) + « CPath=/spotifyzc » (@0x10323e6c).
                    # fw86.0 .orig : mêmes données en strings séparées
                    # (« CPath » + « /spotifyzc », assemblage runtime).
                    # Era fw97 live : « CPath=/spotifyzc » + « VERSION=1 »
                    # (ordre et version divergents — fw97, GT binaire prioritaire).
                    # Gating réel FUN_10057820 (6 conditions état interne réseau/
                    # module spotify) non modélisé hors-ligne ; annonce
                    # inconditionnelle = comportement live Era observé 22 déc.
                    items = b""
                    for kv in (b"VERSION=1.0", b"CPath=/spotifyzc"):
                        items += bytes([len(kv)]) + kv
                    out.append(self._rr(None, _name(f"{inst}.{svc}.local"),
                                        16, items))
                if qt in (1, 255):      # A (additional record)
                    out.append(self._rr(None, _name(target), 1,
                                        socket.inet_aton(self.ip)))
        # Bug corrigé 22 déc. : `low` est mis en minuscules mais `target`
        # contient le MAC en MAJUSCULES → comparaison jamais vraie, la requête
        # A directe du hostname (Sonos-<MAChex>.local, capture donateur) ne
        # recevait JAMAIS de réponse → chaîne SRV→A cassée pour les clients.
        if low == target.lower() and qt in (1, 255):
            out.append(self._rr(None, _name(target), 1,
                                socket.inet_aton(self.ip)))
        return out

    def _announce_bytes(self) -> bytes:
        ans = []
        for svc in self.SERVICES:
            ans += self._records(None, svc + ".local", 255)
        # En-tête DNS correct (12 o) : ID=0, FLAGS=QR|AA=0x8400, QD=0, AN,
        # NS=0, AR=0. L'ancien "!HHHHH" (5 valeurs) produisait 10 o —
        # en-tête malformé qui crashait le boot (IndexError sur qname
        # poubelle) et ne partait jamais correctement.
        return struct.pack("!HHHHHH", 0, 0x8400, 0, len(ans), 0, 0) + b"".join(ans)

    async def reannounce(self):
        if self.tp is None or getattr(self, "_unicast", False):
            return
        self.instance = f"{self.dev.idn.uuid}@{self.dev.idn.zone_name}"
        self.tp.sendto(self._announce_bytes(), (MDNS_GROUP, 5353))

    def _respond(self, data: bytes, addr):
        if len(data) < 12 or (data[2] & 0x80):
            return
        qd = struct.unpack("!H", data[4:6])[0]
        off = 12
        qs = []
        for _ in range(qd):
            n0 = off
            qname, off = _decode_name(data, n0)
            if off + 4 > len(data):
                return
            qt, qc = struct.unpack("!HH", data[off:off+4])
            qs.append((n0, qname, qt))
            off += 4
        ans = []
        for n0, qname, qt in qs:
            # PTR answers need a pointer to the question name at n0
            for r in self._records(n0, qname, qt):
                ans.append(r)
        if not ans:
            return
        header = data[:2] + struct.pack("!HHHHH", 0x8400, qd, len(ans), 0, 0)
        # Réponse TOUJOURS en unicast au requêteur — comportement réel observé
        # (l'ampli .214 répond en unicast même aux requêtes multicast ; en
        # multicast les clients non-abonnés au groupe manquent la réponse).
        dst = addr
        self.tp.sendto(header + data[12:off] + b"".join(ans), dst)

    def _proto(self):
        outer = self

        class P(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                try:
                    outer._respond(data, addr)
                except Exception:
                    pass
        return P()
