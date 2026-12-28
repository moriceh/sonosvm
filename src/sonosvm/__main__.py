"""sonosvm serve — virtual Sonos zone player (offline, stdlib only)."""
from __future__ import annotations

import argparse
import asyncio
import socket
import sys
from pathlib import Path

from .device import Device
from .httpd import Server
from .discovery import SSDP, MDNS
from .events import EventManager
from .identity import Identity
from .profiles import apply_profile, load_profile, resolve_identity, resolve_htdocs


def default_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


async def amain(args):
    # visibility: asyncioavale les échecs de handshake TLS en silence —
    # on les fait remonter (exception handler + callback SNI + horodatage).
    import logging
    import time
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    _loop = asyncio.get_running_loop()

    def _exc_handler(loop, context):
        print(f"[{time.strftime('%H:%M:%S')}] asyncio-exc: "
              f"{context.get('message')!r} exc={context.get('exception')!r} "
              f"proto={context.get('protocol')!r}", flush=True)
        loop.default_exception_handler(context)

    _loop.set_exception_handler(_exc_handler)
    # Identité + profil modèle (profiles/<name>.json ; --profile > clé
    # « profile » du fichier d'identité > connect_amp si --identity > nu).
    # docs/MODEL_PROFILES.md. NB : le save() ci-dessous réécrit le fichier
    # d'identité avec les constantes [M] fusionnées du profil (comportement
    # existant de réécriture au boot : boot_seq/host — documenté IDENTITY.md).
    if args.fresh and not args.identity:
        idn = Identity.fresh()
        if args.profile:
            apply_profile(idn, load_profile(args.profile), args.profile)
        else:
            apply_profile(idn, {}, None)
    else:
        idn = resolve_identity(args.identity, args.profile)
    if args.name:
        idn.zone_name = args.name
    idn.host = args.ip or default_ip()
    # BOOTID/X-RINCON-BOOTSEQ increments every boot (observed monotonic counters;
    # donor localsettings.txt BootSeq=82, captured peer NOTIFY BOOTID=352).
    if args.identity:
        idn.boot_seq += 1
        idn.save(args.identity)
    events = EventManager()
    htdocs = resolve_htdocs(args.htdocs, idn)
    dev = Device(idn, htdocs)
    srv = Server(dev, htdocs, events)

    # wire: device change -> GENA publish (+ SSDP reannounce on group change)
    async def listener(svc_id, vars_):
        await events.publish({svc_id: vars_})
        if svc_id == "urn:upnp-org:serviceId:ZoneGroupTopology":
            await (ssdp.reannounce() if mdns else asyncio.sleep(0))
        if svc_id == "urn:upnp-org:serviceId:DeviceProperties" and "RoomName" in vars_:
            dev.idn.zone_name = vars_["RoomName"]
            await (ssdp.reannounce() if mdns else asyncio.sleep(0))
        if svc_id == "urn:upnp-org:serviceId:RenderingControl" \
                and ("Volume" in vars_ or "Mute" in vars_):
            # Slider volume app (« Virtual Room » 23/12 07:35 : aucun
            # slider = aucun événement après playerVolume#subscribe) —
            # couvre TOUTES les origines de changement : WS setVolume
            # (_apply_volume), SOAP _set_volume (MA/RC), miroir du
            # coordinateur (follow.py), setMute.
            await srv._ws_broadcast_volume()
    dev.subscribe_changes(listener)

    await srv.serve(args.bind, args.port)
    if args.tls_cert and args.tls_key:
        # mTLS sortant NOTIFY :1843 (GT 23/12 08:45) : fw86 RST le flight 3
        # si Certificate client vide — on présente la même cert device en
        # cert client (ce que font les vrais Sonos). docs/NOTIFY_TLS_1843.md.
        from . import http_notify
        http_notify.configure_client_cert(args.tls_cert, args.tls_key)
        import ssl as _ssl
        ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(args.tls_cert, args.tls_key)

        import time as _t

        def _sni(ssl_obj, server_name, _ctx):
            print(f"[{_t.strftime('%H:%M:%S')}] tls: ClientHello reçu, "
                  f"SNI={server_name!r}", flush=True)

        ctx.sni_callback = _sni
        try:
            ctx.set_alpn_protocols(["http/1.1"])
        except NotImplementedError:
            pass
        for tport in (1443, 1843):     # SECURELOCATION + hhsslport advertised
            try:
                await srv.serve(args.bind, tport, ssl_ctx=ctx)
            except OSError as e:
                print(f"tls: port {tport} indisponible: {e}", flush=True)
        print(f"tls: 1443/1843 servis (cert {args.tls_cert})", flush=True)
    ssdp = mdns = None
    mif = None
    mode = args.discovery
    if mode == "auto":
        mode = "lo" if idn.host.startswith("127.") else "lan"
    if mode == "lo":
        mif = "127.0.0.1"
        print("discovery: LOOPBACK-ONLY multicast (lo-bound; LAN untouched)",
              flush=True)
    elif mode == "lan":
        print("discovery: LAN multicast ENABLED — do not use next to real "
              "Sonos players without approval", flush=True)
    if mode in ("lo", "lan"):
        ssdp = SSDP(dev, idn.host, mcast_if=mif, port=args.ssdp_port)
        mdns = MDNS(dev, idn.host, mcast_if=mif, port=args.mdns_port)
        loop = asyncio.get_running_loop()
        await ssdp.start(loop)
        await mdns.start(loop)
        dev._discovery = ssdp
        dev._mdns = mdns
    else:
        print("discovery: DISABLED", flush=True)
    _prof = f", profile {idn.profile_name}" if getattr(idn, "profile_name", None) else ""
    print(f"sonosvm: {idn.uuid} @ {idn.host}:{args.port} "
          f"(group {dev.group_id}, coordinator={dev.cool_check()}{_prof})",
          flush=True)
    if args.auto_join:
        await dev.auto_join()
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        if ssdp and mdns:
            await ssdp.stop()


def main(argv=None):
    ap = argparse.ArgumentParser("sonosvm")
    ap.add_argument("cmd", nargs="?", default="serve")
    ap.add_argument("--identity", type=Path,
                    help="identity JSON file (default: neutral placeholder identity; "
                         "e.g. identities/my_speaker.json, gitignored)")
    ap.add_argument("--fresh", action="store_true",
                    help="mint a fresh random locally-administered MAC/UUID/serial "
                         "in memory when --identity is not given")
    ap.add_argument("--name",
                    help="override zone/room name in memory (no identity file needed)")
    ap.add_argument("--profile",
                    help="model profile (profiles/<name>.json — e.g. era_100, sub, "
                         "zp90; default: identity-file key 'profile', else "
                         "connect_amp when --identity is given, else none). "
                         "docs/MODEL_PROFILES.md")
    ap.add_argument("--htdocs",
                    help="htdocs dir (templates+img; default: profile block "
                         "'htdocs', else fixtures/htdocs8611)")
    ap.add_argument("--ip", help="advertise this IP (default: autodetect)")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=1400)
    ap.add_argument("--ssdp-port", type=int, default=1900)
    ap.add_argument("--mdns-port", type=int, default=5353)
    ap.add_argument("--tls-cert",
                    help="also serve TLS (same routes) on 1443/1843 with this "
                         "cert — real devices advertise https://host:1443 "
                         "(SECURELOCATION) and mDNS SRV port 1443")
    ap.add_argument("--tls-key", help="private key for --tls-cert")
    ap.add_argument("--discovery", choices=["auto", "lo", "lan", "off"],
                    default="auto",
                    help="multicast mode: lo=127.0.0.1-bound tests, lan=real net "
                         "(keep away from real Sonos), off=silent, auto=lo if --ip is loopback")
    ap.add_argument("--auto-join", action="store_true",
                    help="au boot, browse le LAN (urn:...:ZonePlayer:1) et rejoint "
                         "le premier coordinateur Sonos trouvé — lecture seule "
                         "vers le coord (groupe réel inchangé, miroir local) ; "
                         "échec honnête → reste standalone. Nécessite "
                         "--discovery lan/lo. docs/AUTO_JOIN.md")
    args = ap.parse_args(argv)
    if args.cmd != "serve":
        ap.error("only `serve` implemented")
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
