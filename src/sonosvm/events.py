"""GENA eventing: subscription registry + NOTIFY delivery."""
from __future__ import annotations

import asyncio
import time
import uuid as _uuid
from dataclasses import dataclass, field
from urllib.parse import urlparse
from . import http_notify


@dataclass
class Subscription:
    sid: str                      # uuid:...
    callback: str                 # http://ip:port/notify
    service_id: str               # urn:upnp-org:serviceId:ZoneGroupTopology
    timeout: float
    seq: int = 0
    props: dict[str, str] = field(default_factory=dict)   # last state (full refresh)

    def expired(self) -> bool:
        return time.monotonic() > self.timeout


class EventManager:
    """Per-service subscriptions. Chaque SUBSCRIBE reçoit un NOTIFY immédiat
    avec le propertyset COMPLET (seq 0 — GT réel 23/12), puis des NOTIFY delta
    par publish().
    GT appareils réels (live review 22/12 20:51, ZP120+Era) : corps SUBSCRIBE
    VIDE + NOTIFY initial immédiat — l'affirmation oracle fw86 « no initial
    event » était CONTREDITÉE par les 2 réels."""

    def __init__(self):
        self.subs: dict[str, Subscription] = {}

    def subscribe(self, callback: str, service_id: str, timeout: int,
                  state: dict[str, str], sid: str | None = None) -> str:
        # sid fourni par l'appelant (httpd Server._next_sid : compteur
        # séquentiel partagé GENA/WS-alarmClock, GT réel « uuid:<UUID>_sub<10> ») ;
        # repli uuid4 (usage autonome).
        sid = sid or "uuid:" + str(_uuid.uuid4())
        self.subs[sid] = Subscription(
            sid=sid, callback=callback, service_id=service_id,
            timeout=time.monotonic() + timeout, props=dict(state))
        return sid

    async def notify_initial(self, sid: str) -> bool:
        """NOTIFY immédiat post-SUBSCRIBE : propertyset COMPLET (état stocké
        à l'abonnement), seq 0 — GT réel capturé 23/12 00:12 (ZP120) : le
        premier NOTIFY après SUBSCRIBE porte SEQ: 0, les deltas suivent
        (publish() incrémente). Corps SUBSCRIBE vide côté réponse."""
        s = self.subs.get(sid)
        if not s:
            return False
        s.seq = 0
        return await http_notify.notify(s.callback, s.sid, s.seq,
                                        s.service_id,
                                        _body_xml(s.props, s.service_id))

    def renew(self, sid: str, timeout: int) -> bool:
        s = self.subs.get(sid)
        if not s:
            return False
        s.timeout = time.monotonic() + timeout
        return True

    def unsubscribe(self, sid: str) -> bool:
        return self.subs.pop(sid, None) is not None

    def sweep(self):
        for sid in [k for k, s in self.subs.items() if s.expired()]:
            self.subs.pop(sid, None)

    async def publish(self, changed: dict[str, str]):
        """changed: service_id -> {var: value}. Sends to all matching subs."""
        self.sweep()
        tasks = []
        for s in list(self.subs.values()):
            svc = s.service_id
            # service id inside the subscription may be the short name too
            if svc not in changed:
                continue
            for v, val in changed[svc].items():
                s.props[v] = val
            body = _body_xml(changed[svc], svc)
            s.seq += 1
            tasks.append(http_notify.notify(s.callback, s.sid, s.seq, svc, body))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _body_xml(props: dict[str, str], service_id: str = "") -> bytes:
    # GENA event body. RenderingControl = LastChange Sonos RÉEL (format attendu
    # par soco parse_event_xml events_base.py:66-163 + HA speaker.py:662-668) :
    # <LastChange> = XML <Event RCS> échappé avec <InstanceID><Volume
    # channel="Master|LF|RF" val=../>... — soco reconstruit le dict
    # {'Master':..,'LF':..,'RF':..} que HA attend (volume["Master"], balance).
    # Autres services : propertyset plat UPnP standard (HA lit transport_state /
    # current_crossfade_mode en plat via camel_to_underscore).
    if service_id.endswith(":RenderingControl"):
        return _rc_lastchange_xml(props)
    propsxml = "".join(f"<e:property><{k}>{_esc(v)}</{k}></e:property>"
                       for k, v in props.items())
    return ('<?xml version="1.0"?>'
            '<e:propertyset xmlns:e="urn:schemas-upnp-org:event-1-0">'
            + propsxml + "</e:propertyset>").encode()


def _rc_lastchange_xml(props: dict[str, str]) -> bytes:
    # LastChange RC : Volume→channel Master, LF/RF→channel LF/RF,
    # Mute/Loudness→channel Master, Bass/Treble/AudioInputLatency plats.
    # Namespace InstanceID = RCS (soco cherche AVT/ puis RCS/ — events_base).
    # Deux niveaux d'échappement : val= échappé pour le contexte attribut,
    # puis l'Event entier échappé pour le contexte texte de <LastChange>
    # (soco : variable.text → XML.fromstring → dé-échappe un niveau).
    inner = []
    for k, v in props.items():
        if k == "Volume":
            inner.append(f'<Volume channel="Master" val="{_esc_attr(v)}"/>')
        elif k in ("LF", "RF"):
            inner.append(f'<Volume channel="{k}" val="{_esc_attr(v)}"/>')
        elif k in ("Mute", "Loudness"):
            inner.append(f'<{k} channel="Master" val="{_esc_attr(v)}"/>')
        else:
            inner.append(f'<{k} val="{_esc_attr(v)}"/>')
    event = ('<Event xmlns="urn:schemas-upnp-org:metadata-1-0/RCS/">'
             '<InstanceID val="0">' + "".join(inner) + "</InstanceID></Event>")
    return ('<?xml version="1.0"?>'
            '<e:propertyset xmlns:e="urn:schemas-upnp-org:event-1-0">'
            f'<e:property><LastChange>{_esc(event)}</LastChange></e:property>'
            "</e:propertyset>").encode()


def _esc_attr(v: str) -> str:
    # échappement pour valeur d'attribut XML (val="...")
    return (str(v).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _esc(v: str) -> str:
    from xml.sax.saxutils import escape
    return escape(str(v))
