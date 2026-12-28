"""Member-side group playback (queue follow + virtual sync).

Real firmware behaviour (static RE — docs/REA_FINDINGS.md §4.2(i)):
a member joined with ``CurrentURI = x-rincon-queue:<coordUuid>#<instance>``
does NOT fetch its queue over UPnP Browse. The real mechanism runs on the
hwptp *playback-state* bus (``hm://hwptp/v1/devices/<uuid>/{state,
state_conflict,pull_playback,queue,...}``): coordinator/member state machine
(``state_id``, StateRequest/tp_StateResponse, desync -> "Restarting track"),
``ConnectPullPlaybackRequest`` on ``/pull_playback``, ``QUEUE_URI`` event +
coordinator AVT resolution, TSV playback history (``play_track``,
``ms_played``, ``playback_id_v3``, ``next_playback_id``). The audio clock is
a separate subsystem (``sonosClockGetTime`` imported from
``libsonos-time-c.so.1`` + SNTP) — hwptp is NOT a clock PTP.
``GetCoordinatorSourceInfo`` has 0 occurrences in anacapad fw86: the 401
fault in fixtures/oracle_fw86/csi.xml is likely a generic unknown-action
response. The wire schema is now statically confirmed (docs/HWPTP_NANOPB.md —
22 messages, protobuf-standard wire per §2.7) and implemented in
``sonosvm.hwptp`` (codec + topics, tests/test_hwptp.py); the *transport*
(hm:// bus resolution) still awaits dynamic capture, so the poll-based path
below remains the default.

Until the hwptp transport is captured, sonosvm implements the *virtual* equivalent:

1. Queue fetch via ContentDirectory Browse on the ``x-rincon-queue`` container
   (coordinator side: device._ctl_ContentDirectory).
2. Position/state mirroring: poll the coordinator's GetTransportInfo and
   GetPositionInfo every SYNC_PERIOD seconds and align the local clock
   (second granularity — real fw pushes state over hwptp topics and reads the
   libsonos-time-c/SNTP clock; documented gap).
3. Track advance: the coordinator's GetPositionInfo TrackURI is the current
   track — when it changes, the member switches (stop → new uri → play at the
   aligned position). Real fw delegation runs over hwptp topics
   (``DelegateGroupCoordinationTo``, "seamless" path); this poll-based follow
   is the virtual equivalent.
4. Coordinator loss: after FAIL_LIMIT consecutive failed ticks the member
   self-promotes to standalone coordinator — virtual stand-in for real group
   renegotiation (hwptp topics / DelegateGroupCoordinationTo). GroupID
   semantics on coordinator death were not observed; a fresh gid is minted,
   like the explicit BCOSG flow.

CurrentURI shape on a joined member (fix 4, 23/12): a member joined through
``x-rincon:<coord>`` reports ``CurrentURI = x-rincon:<coord>`` bare — the
real slave form (soco snapshot.py:37 ; HA early coordinator detection
speaker.py:598-617 requires ``startswith("x-rincon:")``). The queue container
form ``x-rincon-queue:<coord>#0`` remains the Browse ObjectID used by
``fetch_queue`` below. Consequence: ``_apply_queue``'s queue-form guard never
matches a joined member, so the bootstrap is a natural no-op there — track
changes are owned by ``member_align`` (device.py, TrackURI poll).
"""
from __future__ import annotations

import asyncio
import re
import time

from . import soap

AVT = "urn:schemas-upnp-org:service:AVTransport:1"
CD = "urn:schemas-upnp-org:service:ContentDirectory:1"
GRC = "urn:schemas-upnp-org:service:GroupRenderingControl:1"


def parse_queue_uri(uri: str):
    """``x-rincon-queue:<uuid>#<instance>`` -> (uuid, instance); else ('', '0')."""
    m = re.match(r"x-rincon-queue:([^#]+)#(\d+)", uri or "")
    return (m.group(1), m.group(2)) if m else ("", "0")


def hms_to_secs(t: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+)", t or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else 0.0


def parse_didl_tracks(result_xml: str):
    """(uri, meta) pairs from ``<res ...>uri</res>`` items (device._didl_items
    shape). The SOAP layer escapes the DIDL payload — unescape first."""
    from xml.sax.saxutils import unescape
    txt = unescape(result_xml or "")
    out = []
    for m in re.finditer(r"<res[^>]*>([^<]*)</res>", txt):
        if m.group(1):
            out.append((m.group(1), ""))
    return out


class QueueFollower:
    """Keeps one group member aligned with its coordinator (queue, position,
    state). On sustained coordinator loss (FAIL_LIMIT consecutive failed
    ticks) the member self-promotes to standalone coordinator — the virtual
    stand-in for real fw group renegotiation over hwp/hwptp (wire pending)."""

    SYNC_PERIOD = 2.0
    FAIL_LIMIT = 5          # ~10s of coordinator silence before promotion

    def __init__(self, dev, coord_uuid: str, coord_base: str):
        self.dev = dev
        self.coord_uuid = coord_uuid
        self.coord_base = coord_base.rstrip("/")
        self.tracks: list[tuple[str, str]] = []
        self._task: asyncio.Task | None = None
        self._stopping = False

    # ------------------------------------------------------------- lifecycle
    async def start(self):
        await self.fetch_queue()
        self._apply_queue()
        self._task = asyncio.ensure_future(self._sync_loop())

    async def stop(self):
        self._stopping = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    # ------------------------------------------------------------- queue fetch
    async def fetch_queue(self):
        out, code = await soap.post_soap(
            self.coord_base + "/ContentDirectory/Control", CD, "Browse",
            {"ObjectID": "x-rincon-queue:%s#0" % self.coord_uuid,
             "BrowseFlag": "BrowseDirectChildren", "Filter": "*",
             "StartingIndex": "0", "RequestedCount": "0", "SortCriteria": ""})
        if code == 200 and isinstance(out, dict):
            self.tracks = parse_didl_tracks(out.get("Result", ""))

    def _apply_queue(self):
        """Bootstrap the local player from the fetched queue — only while the
        player still points at the queue container. After that, track changes
        are owned by the GetPositionInfo TrackURI poll in member_align (so
        sync ticks never disturb playback). Since fix 4 (23/12) a joined
        member reports the bare ``x-rincon:<coord>`` (not the queue container
        form), so this guard is naturally a no-op for joined members — kept
        unchanged on purpose; the queue form remains the Browse ObjectID."""
        p = self.dev.player
        if self.tracks and p.uri.startswith("x-rincon-queue:"):
            p.uri, p.uri_meta = self.tracks[0]

    # ------------------------------------------------------------- sync loop
    async def _sync_loop(self):
        avt = self.coord_base + "/MediaRenderer/AVTransport/Control"
        fails = 0
        while not self._stopping:
            try:
                await asyncio.sleep(self.SYNC_PERIOD)
                await self.fetch_queue()      # queue may change after we joined
                self._apply_queue()
                ti, c1 = await soap.post_soap(avt, AVT, "GetTransportInfo",
                                              {"InstanceID": "0"})
                pi, c2 = await soap.post_soap(avt, AVT, "GetPositionInfo",
                                              {"InstanceID": "0"})
                if c1 != 200 or c2 != 200 or not isinstance(ti, dict):
                    raise ConnectionError(f"coordinator control failed: {c1}/{c2}")
                fails = 0
            except Exception:
                fails += 1
                if fails >= self.FAIL_LIMIT:
                    # coordinator gone: promote self (virtual delegation).
                    # _stopping first so _become_standalone does not try to
                    # stop the task we are running in.
                    self._stopping = True
                    self.dev._follower = None
                    await self.dev._become_standalone()
                    return
                continue
            state = ti.get("CurrentTransportState", "")
            pos = hms_to_secs(pi.get("RelTime", "")) if isinstance(pi, dict) else 0.0
            tui = pi.get("TrackURI", "") if isinstance(pi, dict) else ""
            await self.dev.member_align(state, pos, tui)
            # Miroir du volume de groupe — firmware réel : un membre n'a pas
            # de volume propre, il PARTAGE le volume du groupe (celui du
            # coordinateur). Best-effort HORS try principal (une panne RC ne
            # doit pas déclencher FAIL_LIMIT/promotion) : GetGroupVolume
            # coordinateur (SCPD donateur fw86.11, GroupRenderingControl:1 —
            # même famille fw86 que ZP120 .214). Passif : suit le knob réel
            # de l'utilisateur SANS borne ≤30 (la règle borne les sets ACTIFS,
            # cf. httpd._apply_volume). via dev._set_volume → GENA RC/GRC →
            # listener __main__ → broadcast WS playerVolume (slider app live).
            try:
                gi, c3 = await soap.post_soap(
                    self.coord_base
                    + "/MediaRenderer/GroupRenderingControl/Control",
                    GRC, "GetGroupVolume", {"InstanceID": "0"})
                if c3 == 200 and isinstance(gi, dict):
                    v = gi.get("CurrentVolume")
                    if v is not None and int(v) != self.dev.player.volume:
                        await self.dev._set_volume(str(int(v)))
            except Exception:
                pass

    def __repr__(self):
        return (f"<QueueFollower coord={self.coord_uuid} base={self.coord_base} "
                f"tracks={len(self.tracks)}>")