#!/usr/bin/env python3
"""Generic synthetic BGCAS rejoin helper for a running sonosvm instance.

Reads the coordinator's current ZoneGroupState (read-only), extracts the
coordinator UUID, group ID, and other members dynamically, and POSTs a
BecomeGroupCoordinatorAndSource invite to the local VM's AVTransport endpoint
so the VM mirrors the coordinator's group without touching the coordinator.

Usage:
  python tools/rejoin.py --coord-ip 192.0.2.10 --vm-ip 192.0.2.20 --dry-run
  python tools/rejoin.py --coord-ip 192.0.2.10 --vm-ip 192.0.2.20
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import time
import urllib.request

ZGS_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
    '<s:Body><u:GetZoneGroupState '
    'xmlns:u="urn:schemas-upnp-org:service:ZoneGroupTopology:1"/>'
    '</s:Body></s:Envelope>'
)

BGCAS_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
<s:Body>
<u:BecomeGroupCoordinatorAndSource xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">
<InstanceID>0</InstanceID>
<CurrentCoordinator>{coord}</CurrentCoordinator>
<CurrentGroupID>{gid}</CurrentGroupID>
<OtherMembers>{members}</OtherMembers>
<CurrentURI>x-rincon-queue:{coord}#0</CurrentURI>
<CurrentURIMetaData></CurrentURIMetaData>
<StreamRestartState></StreamRestartState>
<ResumePlayback>0</ResumePlayback>
</u:BecomeGroupCoordinatorAndSource>
</s:Body>
</s:Envelope>"""


def soap_post(url: str, action: str, body: str, timeout: int = 8):
    req = urllib.request.Request(
        url, data=body.encode("utf-8"), method="POST",
        headers={"SOAPACTION": f'"{action}"', "Content-Type": "text/xml"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def get_zgs(host: str, port: int = 1400) -> str:
    return soap_post(
        f"http://{host}:{port}/ZoneGroupTopology/Control",
        "urn:schemas-upnp-org:service:ZoneGroupTopology:1#GetZoneGroupState",
        ZGS_BODY,
    )[1]


def parse_groups(text: str):
    t = html.unescape(text)
    groups = []
    for m in re.finditer(
        r'<ZoneGroup\s+Coordinator="([^"]+)"\s+ID="([^"]+)"\s*>(.*?)</ZoneGroup>',
        t, re.S,
    ):
        groups.append((m.group(2), m.group(1), re.findall(r'UUID="([^"]+)"', m.group(3))))
    return groups


def main() -> int:
    ap = argparse.ArgumentParser("rejoin")
    ap.add_argument("--coord-ip", required=True, help="IP of the coordinator speaker")
    ap.add_argument("--coord-port", type=int, default=1400)
    ap.add_argument("--vm-ip", required=True, help="IP of the sonosvm instance")
    ap.add_argument("--vm-port", type=int, default=1400)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cg = parse_groups(get_zgs(args.coord_ip, args.coord_port))
    if not cg:
        print("ERROR: no ZoneGroup found on coordinator")
        return 2
    gid, coord_uuid, members = cg[0]
    vg = parse_groups(get_zgs(args.vm_ip, args.vm_port))
    vm_uuid = vg[0][1] if vg else ""
    others = [u for u in members if u not in (coord_uuid, vm_uuid)]
    payload = BGCAS_TEMPLATE.format(coord=coord_uuid, gid=gid, members=",".join(others))
    print(f"Coordinator={coord_uuid} gid={gid} others={len(others)} vm={vm_uuid}")
    if args.dry_run:
        print(payload)
        return 0
    status, _ = soap_post(
        f"http://{args.vm_ip}:{args.vm_port}/MediaRenderer/AVTransport/Control",
        "urn:schemas-upnp-org:service:AVTransport:1#BecomeGroupCoordinatorAndSource",
        payload,
    )
    print(f"POST VM -> HTTP {status}")
    time.sleep(2)
    print("VM groups:", parse_groups(get_zgs(args.vm_ip, args.vm_port)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
