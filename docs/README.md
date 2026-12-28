# Documentation Index

This directory contains technical guides and sanitized reverse-engineering notes for **sonosvm**.

> **Privacy note**: All personal identifiers (UUIDs, MAC addresses, household IDs, location IDs, AUIDs, cert serials, LAN/VPN IPs, room names, and local user paths) have been replaced with generic placeholders (`192.0.2.x`, `100.64.0.1`, `02:00:00:...`, `<HOUSEHOLD_ID>`, etc.).

---

## Getting Started & Usage

| Document | Description |
|---|---|
| [AUTO_JOIN.md](AUTO_JOIN.md) | `--auto-join` LAN discovery, dynamic household adoption, and Windows multicast egress fix (`IP_MULTICAST_IF`) |
| [MODEL_PROFILES.md](MODEL_PROFILES.md) | How the 29 model profiles (`profiles/*.json`) work and merge with identity files |
| [MODEL_CATALOG.md](MODEL_CATALOG.md) | Master catalog mapping package models, codenames, retail `modelNumber`, firmware versions, and icons |
| [IDENTITY.md](IDENTITY.md) | Identity JSON schema, neutral defaults, and `Identity.fresh()` |
| [WINDOWS_11_TEST.md](WINDOWS_11_TEST.md) | Running and troubleshooting `sonosvm` on Windows 11 (firewall, multi-interface/VPN, `diag_browse.py`) |
| [APP_VPN_TAILSCALE.md](APP_VPN_TAILSCALE.md) | Notes on multi-interface / VPN (Tailscale) behavior with SSDP/mDNS |

---

## Protocol, Discovery & Control Plane

| Document | Description |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) | Core Sonos UPnP/SSDP/mDNS/GENA/SOAP wire formats and device description tokens |
| [API_V1.md](API_V1.md) | REST `/api/v1/...` and WebSocket `/websocket/api` endpoint inventory |
| [APP_DEVICE_CONTRACT.md](APP_DEVICE_CONTRACT.md) | Contract expected by the official Sonos app (`v1.api.smartspeaker.audio`) |
| [APP_ADD_FLOW.md](APP_ADD_FLOW.md) | Static RE of the official app's "Add a product" wizard and cloud dependencies |
| [WS_EVENTS_CONFORMANCE.md](WS_EVENTS_CONFORMANCE.md) | WebSocket event shapes and namespace conformance notes |
| [EQ_CROSSFADE_READBACK.md](EQ_CROSSFADE_READBACK.md) | EQ, crossfade, and speaker settings readback behavior |
| [MED2_SCPD_GAP.md](MED2_SCPD_GAP.md) | SCPD action coverage and gap analysis |
| [INFOHASH_RE.md](INFOHASH_RE.md) | Investigation into `X-SONOS-INFOHASH` / mDNS `infohash` |
| [INFOHASH_DERIVATION.md](INFOHASH_DERIVATION.md) | Infohash derivation hypotheses and tests |
| [INFOHASH_FORMULA.md](INFOHASH_FORMULA.md) | Follow-up notes on infohash inputs and behavior |

---

## Grouping, Topology & Sync Bus (`hwptp`)

| Document | Description |
|---|---|
| [GROUPING.md](GROUPING.md) | Grouping overview (local SOAP vs app/cloud orchestration, live experiments) |
| [GROUPING_LOCAL_RE.md](GROUPING_LOCAL_RE.md) | Local grouping as implemented by `soco` and Home Assistant |
| [GROUPING_LOCAL_FW_RE.md](GROUPING_LOCAL_FW_RE.md) | Firmware-side `x-rincon:`, GM state builder, and `800`/`806` error analysis |
| [GROUPING_FIXES_2026-12-23.md](GROUPING_FIXES_2026-12-23.md) | GENA peer ingestion, `RemoveMember`, bare `x-rincon:` URI, and retail description alignment |
| [GROUPING_REFUSAL_RE.md](GROUPING_REFUSAL_RE.md) | Detailed RE of `AddMember` refusal codes (`800`/`804`/`806`/`807`) and `TopologyMonitorProbe` |
| [JOIN_FLOW_RE.md](JOIN_FLOW_RE.md) | Join flow and handoff verbs (`BGCAS`, `BCG`, `BCOSG`, `DelegateGroupCoordinationTo`) |
| [HWMESSAGELIB.md](HWMESSAGELIB.md) | Notes on `hwmessagelib` |
| [HWPTP_SCHEMA.md](HWPTP_SCHEMA.md) | `hwptp` playback-state bus schema |
| [HWPTP_NANOPB.md](HWPTP_NANOPB.md) | Protobuf / nanopb message definitions for `hwptp` |
| [HWPTP_TRANSPORT.md](HWPTP_TRANSPORT.md) | `hwptp` transport layer analysis |
| [HWPTP_TRANSPORT_VERIFY.md](HWPTP_TRANSPORT_VERIFY.md) | Verification notes for `hwptp` transport |

---

## Certificates, TLS & Security

| Document | Description |
|---|---|
| [CERT_CHAIN_VALIDATION.md](CERT_CHAIN_VALIDATION.md) | Official app `certval` chain validation against Sonos root CAs |
| [LOCAL_ASSOC_NO_CERT_RE.md](LOCAL_ASSOC_NO_CERT_RE.md) | Analysis of unregistered/offline/local modes and why genuine device certs remain required |
| [DEVICE_CERT.md](DEVICE_CERT.md) | Device certificate structure (`cert.xml`), MDP1/MDP2/MDP3 layout, and provisioning flow |
| [NOTIFY_TLS_1843.md](NOTIFY_TLS_1843.md) | Why outbound GENA `NOTIFY` to `:1843` requires mTLS on fw 86+ |
| [FIRMWARE_ENCRYPTION.md](FIRMWARE_ENCRYPTION.md) | Sonos envelope encryption format used in `.upd` packages and device keys |

---

## Playback & Audio

| Document | Description |
|---|---|
| [RADIOBROWSER_PLAYBACK.md](RADIOBROWSER_PLAYBACK.md) | `x-rincon-mp3radio://` unfolding and live radio playback via `ffplay` |
| [TUNEIN_PLAYBACK.md](TUNEIN_PLAYBACK.md) | TuneIn OPML public resolution and legacy ID handling |
| [TUNEIN_CLOUD_RE.md](TUNEIN_CLOUD_RE.md) | Analysis of Sonos cloud TuneIn resolution |
| [LINE_IN_PIPE.md](LINE_IN_PIPE.md) | Virtual line-in pipe implementation notes (POSIX) |

---

## Firmware Analysis & Oracle

| Document | Description |
|---|---|
| [ANACAPAD_RUNTIME.md](ANACAPAD_RUNTIME.md) | Runtime behavior and notes on `anacapad` |
| [GHIDRA_ANACAPAD.md](GHIDRA_ANACAPAD.md) | Ghidra static analysis notes for `anacapad` |
| [REA_FINDINGS.md](REA_FINDINGS.md) | Reverse-engineering findings summary |
| [ORACLE.md](ORACLE.md) | Emulated firmware oracle setup notes |
| [SUB_FIRMWARE.md](SUB_FIRMWARE.md) | Sonos Sub Gen 1 (FENWAY) vs Gen 3 (VERTIGO) firmware feasibility study |
| [UPD_FORMAT.md](UPD_FORMAT.md) | `.upd` firmware container format specification |

---

## Reviews & Session Reports

| Document | Description |
|---|---|
| [ENDPOINT_REVIEW_STATIC.md](ENDPOINT_REVIEW_STATIC.md) | Static review of UPnP/REST/WS endpoints |
| [ENDPOINT_LIVE_REVIEW.md](ENDPOINT_LIVE_REVIEW.md) | Live interoperability review notes |
| [FINAL_REVIEW_DOCS.md](FINAL_REVIEW_DOCS.md) | Documentation review notes |
| [FINAL_REVIEW_ENDPOINTS.md](FINAL_REVIEW_ENDPOINTS.md) | Endpoint conformance review |
| [FINAL_REVIEW_SECURITY.md](FINAL_REVIEW_SECURITY.md) | Security and privacy review |
| [CAISSON_VIRTUEL_2026-12-23.md](CAISSON_VIRTUEL_2026-12-23.md) | Virtual Sub local mirror playback experiment |
| [RAPPORT_FINAL_2026-12-22.md](RAPPORT_FINAL_2026-12-22.md) | Session summary report (2026-12-22) |
| [RAPPORT_GROUPEMENT_NUIT_2026-12-23.md](RAPPORT_GROUPEMENT_NUIT_2026-12-23.md) | Grouping convergence report (2026-12-23) |
