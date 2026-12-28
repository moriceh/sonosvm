# sonosvm

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Dependencies: Zero](https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen)
![Profiles: 29](https://img.shields.io/badge/model%20profiles-29-orange)
![Sonos S2](https://img.shields.io/badge/target-Sonos%20S2%20(fw%2086%E2%80%9398)-black)

A **pure-Python (standard library only)** virtual **Sonos S2** zone player (`swGen=2`, firmware `86.x`–`98.x`) implementing the UPnP / SOAP / GENA / SSDP / mDNS / WebSocket API v1 protocol surface, with **29 Sonos model profiles** and automatic LAN household discovery.

> **S2 vs S1**: `sonosvm` targets **Sonos S2** (`swGen=2`, ZGS v2, S2 `DeviceProperties`, REST/WebSocket API v1, TLS `:1443`/`:1843`). Sonos S1 (`swGen=1`, fw `57.x` max) shares basic UPnP/SOAP verbs but uses different `ZoneGroupState` / `DeviceProperties` payloads and is a separate ecosystem.

---

## Architecture

```mermaid
flowchart LR
    HA["Home Assistant / Music Assistant / soco"] -->|"HTTP :1400 (SOAP / GENA / REST / WS)"| VM["sonosvm"]
    LAN["LAN (SSDP 239.255.255.250:1900 / mDNS 224.0.0.251:5353)"] <-->|"IP_MULTICAST_IF"| VM
    VM -->|"--auto-join (read-only ZGT + GENA SUBSCRIBE)"| Real["Real Sonos Coordinator"]
    Real -->|"GENA NOTIFY /notify"| VM
    VM -->|"HTTP / x-rincon-mp3radio"| FF["ffplay (optional local audio)"]
```

---

## Quick Start

Requires **Python 3.12+** (zero pip dependencies; optional `ffplay` in `PATH` for local audio playback).

```bash
# Generic virtual speaker with a random locally-administered identity
PYTHONPATH=src python3 -m sonosvm serve --discovery lan --fresh --name "Virtual Speaker"

# Virtual Sonos Sub Gen 3: auto-discovers the LAN household (in memory only)
# and joins the first coordinator in local mirror mode
PYTHONPATH=src python3 -m sonosvm serve --discovery lan --profile sub_gen3 --fresh --name "Virtual Sub" --auto-join
```

**Windows (PowerShell):**

```powershell
$env:PYTHONPATH = "src"
python -X utf8 -m sonosvm serve --discovery lan --profile sub_gen3 --fresh --name "Virtual Sub" --auto-join
```

Or install in editable mode:

```bash
pip install -e .
sonosvm serve --discovery lan --profile era_100 --fresh --name "Virtual Era 100"
```

---

## CLI Options

| Option | Default | Description |
|---|---|---|
| `--profile <name>` | *(none / `connect_amp` with `--identity`)* | Model profile from `profiles/<name>.json` (29 built-in models). |
| `--fresh` | off | Mint a random locally-administered MAC/UUID/serial in memory (no identity file). |
| `--name "<room>"` | `SonosVM` | Override the zone/room name in memory. |
| `--identity <file>` | *(none)* | Optional JSON identity file (store privately under `identities/`, gitignored). |
| `--discovery <mode>` | `auto` | `lo` (loopback-only for tests), `lan` (real SSDP/mDNS multicast), `off`, or `auto`. |
| `--ip <ipv4>` | autodetect | Advertised LAN IPv4 (also used for `IP_MULTICAST_IF` and explicit `IP_ADD_MEMBERSHIP`). |
| `--bind <addr>` | `0.0.0.0` | Bind address for HTTP/HTTPS listeners. |
| `--port <port>` | `1400` | HTTP control-plane port. |
| `--ssdp-port <port>` | `1900` | SSDP UDP port. |
| `--mdns-port <port>` | `5353` | mDNS UDP port. |
| `--auto-join` | off | Browse for `ZonePlayer:1`, adopt the household ID in memory (never saved to disk), re-announce SSDP+mDNS, and join the first coordinator in local mirror mode. |
| `--tls-cert` / `--tls-key` | *(none)* | Optional TLS server on `:1443` / `:1843` (user-supplied cert/key only). |

---

## Built-in Model Profiles (29)

Located in [`profiles/`](profiles/) — see [docs/MODEL_PROFILES.md](docs/MODEL_PROFILES.md) and [docs/MODEL_CATALOG.md](docs/MODEL_CATALOG.md):

- **Amplifiers & Components**: `amp`, `connect_amp` (ZP120), `zp90` (Connect)
- **Home Theater**: `arc`, `arc_sl`, `arc_ultra`, `beam`, `beam_gen2`, `beam_ultra`, `playbar`, `ray`
- **Speakers**: `era_100`, `era_100_optimo`, `era_100_pro`, `era_100_sl`, `era_300`, `five`, `play`, `play1`, `play3`, `play5`, `sonos_one_gen2`
- **Portables**: `move`, `move_2`, `roam`, `roam_2`, `roam_sl`
- **Subwoofers**: `sub` (Gen 1, FENWAY), `sub_gen3` (Gen 3, VERTIGO)

---

## Features

| Area | Status | Details |
|---|---|---|
| **SSDP / mDNS discovery** | ✅ | `ssdp:alive`, `ssdp:byebye`, `M-SEARCH` (incl. `ssdp:all` / 23 Sonos STs), mDNS `_sonos._tcp`, `_smartspeaker-audio._tcp`, `_spotify-connect._tcp`. Multi-interface safe (`IP_MULTICAST_IF` + explicit `IP_ADD_MEMBERSHIP` — works alongside Tailscale/VPN on Windows). |
| **UPnP / SOAP / GENA** | ✅ | Token-rendered `device_description.xml` & `group_description.xml`, 17 SCPDs, SOAP control endpoints, GENA server **and** client (SUBSCRIBE / renew / NOTIFY ingestion). |
| **REST & WebSocket API v1** | ✅ | `/api/v1/players/...` and `/websocket/api` (`v1.api.smartspeaker.audio`) with volume/group event push. |
| **Controllers** | ✅ | Works cleanly with **Home Assistant**, **Music Assistant**, and **`soco`** over HTTP `:1400`. |
| **Dynamic `--auto-join`** | ✅ | Zero hardcoded UUIDs/IPs. Adopts LAN household in memory (SSDP headers with SOAP `GetHouseholdID` fallback), mirrors coordinator `TrackURI`, transport state, and group volume (`GetGroupVolume`). |
| **Local mirror audio** | ✅ | Plays `http://`, `https://`, `file:`, `x-file-cifs:`, and `x-rincon-mp3radio://` streams via `ffplay` when available. Cloud-resolved schemes (`x-sonosapi-stream:`, `x-sonosapi-radio:`) are left unresolved offline (no TuneIn OPML workaround). |
| **VM ↔ VM grouping** | ✅ | Full `AddMember`, `RemoveMember`, `x-rincon:`, `BecomeGroupCoordinatorAndSource`, and `BecomeCoordinatorOfStandaloneGroup` flows. |
| **Real Sonos native grouping / Sub bonding** | ❌ | Blocked by firmware TLS certificate verification (`upnpovertls`) — see below. |

---

## Honest Limitations (Real Sonos Hardware & Official App)

Modern Sonos firmware (e.g., fw 98.x) enforces **`upnpovertls`** and validates peer certificates on port **`:1843`**:

| Server certificate presented on `:1843` | Real Sonos alert | Result |
|---|---|---|
| None / self-signed | `TLSV1_ALERT_UNKNOWN_CA` | Quarantined (`QuarantineReason="upnpovertls"`); `AddMember` → `806`, `AddBondedZones` → `1034`, `x-rincon:` → `501`, `DelegateGroupCoordinationTo` → `1034`. |
| Genuine Sonos cert from a **different household** | `TLSV1_ALERT_ACCESS_DENIED` | CA chain passes, but `urn:sonos:hhid` authorization fails; still quarantined (`upnpovertls`). |

Because the **Sonos Device Authentication Root CA** private key is private to Sonos (and extracted `.rcb` bundles only contain public CA certificates):
- A generic certificate-free emulator **cannot** enroll through the official Sonos app, perform native **Sub bonding** (`LF,RF;SW`), or decrypt/play cloud-gated streams (Spotify, Apple Music, etc.).
- Local mirror mode (`--auto-join`) works cleanly for open HTTP / internet-radio streams via `ffplay` (polling sync ~1–2 s, full-spectrum output unless externally filtered).

---

## Project Layout

```text
sonosvm/
├── src/sonosvm/
│   ├── __main__.py        # CLI entry point (serve, --profile, --fresh, --name, --auto-join)
│   ├── device.py          # UPnP state machine, grouping, GENA ingestion, dynamic household adoption
│   ├── discovery.py       # SSDP & mDNS responders + multi-interface multicast helpers
│   ├── events.py          # GENA event server & LastChange XML formatting
│   ├── follow.py          # Coordinator transport/track/volume mirror (QueueFollower)
│   ├── gena_client.py     # GENA subscriber & ZoneGroupState parser (S1/S2)
│   ├── httpd.py           # HTTP/HTTPS server, REST API v1, WebSocket v1
│   ├── http_notify.py     # Outbound GENA NOTIFY client (HTTP + optional mTLS)
│   ├── hwptp.py           # hwptp protobuf codec & topic helpers
│   ├── identity.py        # Identity dataclass & random locally-administered minting
│   ├── linein.py          # Line-in pipe helper (POSIX)
│   ├── player.py          # Transport state machine & ffplay playback
│   ├── profiles.py        # Model profile loader & resolver
│   ├── soap.py            # Lightweight SOAP parser/client
│   └── templates.py       # XML description, /status, and ZoneGroupState renderers
├── profiles/              # 29 model profile JSON files
├── fixtures/htdocs8611/   # XML templates, 17 SCPDs, icons
├── tools/
│   ├── diag_browse.py     # Standalone SSDP M-SEARCH diagnostic
│   └── rejoin.py          # Generic synthetic BGCAS rejoin helper
├── tests/                 # Offline unit & integration tests
└── docs/                  # 50 sanitized guides & reverse-engineering notes (see docs/README.md)
```

---

## Tools

```bash
# Diagnose SSDP discovery & multicast interface selection
python3 tools/diag_browse.py

# Send a generic synthetic BGCAS invite to a running VM (read-only on coordinator)
python3 tools/rejoin.py --coord-ip 192.0.2.10 --vm-ip 192.0.2.20 --dry-run
```

---

## Tests

All tests run offline without modifying real Sonos speakers:

```bash
PYTHONPATH=src python3 tests/test_auto_join.py
PYTHONPATH=src python3 tests/test_discovery_egress.py
PYTHONPATH=src python3 tests/test_profiles.py
PYTHONPATH=src python3 tests/test_description.py
PYTHONPATH=src python3 tests/test_member_align.py
PYTHONPATH=src python3 tests/test_group_ingest.py
PYTHONPATH=src python3 tests/test_hwptp.py
```

Loopback integration tests (use dedicated local ports `1410–1432`):

```bash
PYTHONPATH=src python3 tests/test_join_legacy.py
PYTHONPATH=src python3 tests/test_group_mesh.py
PYTHONPATH=src python3 tests/test_group_two_instances.py
PYTHONPATH=src python3 tests/test_app_loopback.py
```

Known platform/test caveats:
- `test_linein.py` requires POSIX `os.mkfifo` (Linux/macOS only).
- `test_wire.py` requires `tzdata` on Windows for timezone checks.
- `test_websocket.py` contains an older assertion expecting volume `42`, while active volume sets are safety-clamped to `30` in `httpd.py`.

---

## Documentation

Browse the full documentation index in **[docs/README.md](docs/README.md)** — covering setup, multi-interface Windows tips, UPnP/SOAP/GENA/WebSocket protocol details, grouping flows, TLS certificate chain validation, firmware analysis, and model profiles.

---

## Privacy & Disclaimer

- Never commit `identities/`, device certificates (`*.pem`, `*.key`, `*.rcb`), or private packet captures (all covered by `.gitignore`).
- This project is an independent protocol interoperability and research implementation. It is not affiliated with, endorsed by, or sponsored by Sonos, Inc.
