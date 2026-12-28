"""test_auto_join — ``--auto-join`` : browse LAN → coordinateur → join.

Hermetic (browse + soap mockés, ``_join_remote`` capturé) : teste
l'orchestration — browse générique ``urn:...:ZonePlayer:1``, filtre de son
propre uuid, identification du coordinateur via GetZoneGroupState (lecture
seule), retry, échec honnête — PAS les sockets (browse_devices ≈ locate(),
déjà prouvé terrain ; auto_join est best-effort par conception).

Couvre :
* discovery off (``_discovery is None``) → False honnête, aucun join ;
* aucun autre Sonos → False, ``_join_remote`` NON appelé ;
* Sonos vu + coordinateur lisible → join DU COORD (pas un membre, pas soi) ;
* filtre soi : ne rejoint jamais son propre uuid ;
* retry : browse vide puis peuplé → join à l'essai 2 ;
* ``_zgt_first_coordinator`` parse la ZGS S2 + saute son propre groupe ;
* ``_zgt_first_coordinator`` injoignable → '' (pas de crash).

Run: python3 tests/test_auto_join.py
"""
import asyncio, os, sys
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

from sonosvm.identity import Identity
from sonosvm.device import Device

HTD = os.path.join(HERE, "fixtures", "htdocs8611")

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)

SELF = "RINCON_SELF0000000000"
COORD = "RINCON_COORD00000000"
OTHER = "RINCON_OTHER00000000"
SELF_URL = "http://127.0.0.1:1400/xml/device_description.xml"
OTHER_URL = "http://10.0.0.9:1400/xml/device_description.xml"

# ZGS S2 (forma wire fw86) : un groupe coordonné par COORD, membres [COORD, OTHER]
ZGS_S2 = (
    '<ZoneGroups><ZoneGroup Coordinator="' + COORD + '" ID=":123">'
    '<ZoneGroupMember UUID="' + COORD + '" ZoneName="Coord" />'
    '<ZoneGroupMember UUID="' + OTHER + '" ZoneName="Other" />'
    '</ZoneGroup></ZoneGroups>'
)


class FakeDiscovery:
    """browse_devices contrôlé : une page de résultats par essai (la dernière
    page se répète si plus d'essais que de pages). Compte les appels."""
    def __init__(self, *pages, headers=None):
        self._pages = list(pages)
        self._headers = headers or {}
        self.calls = 0
        self.reannounced = 0

    async def browse_devices(self, st, timeout=2.5):
        self.calls += 1
        assert st == "urn:schemas-upnp-org:device:ZonePlayer:1", st
        if not self._pages:
            return []
        return list(self._pages[min(self.calls - 1, len(self._pages) - 1)])

    def browse_headers(self, uuid):
        return dict(self._headers.get(uuid, {}))

    async def reannounce(self):
        self.reannounced += 1


class FakeMDNS:
    def __init__(self):
        self.reannounced = 0

    async def reannounce(self):
        self.reannounced += 1


def mk():
    i = Identity()
    i.uuid = SELF
    i.zone_name = "Self VM"
    i.host = "127.0.0.1"
    i.port = 1400
    return Device(i, HTD)


def capture_join(dev):
    """Remplace _join_remote par un capture (async) → liste des uuid joinés."""
    joined = []

    async def cap(u, m="", loc=""):
        joined.append(u)

    dev._join_remote = cap
    return joined


async def main():
    # --- 1. discovery off (_discovery None) → False honnête, aucun join ----
    dev = mk()
    dev._discovery = None
    joined = capture_join(dev)
    r = await dev.auto_join()
    ck(r is False, "discovery off → auto_join False (honnête, pas de crash)")
    ck(joined == [], "discovery off → aucun join")

    # --- 2. aucun autre Sonos → False, _join_remote NON appelé ------------
    dev = mk()
    dev._discovery = FakeDiscovery([])
    joined = capture_join(dev)
    with mock.patch("asyncio.sleep", new=mock.AsyncMock()):
        r = await dev.auto_join(attempts=2, timeout=0.01)
    ck(r is False, "aucun Sonos détecté → False")
    ck(joined == [], "aucun Sonos → _join_remote NON appelé")

    # --- 3. Sonos vu + coord lisible → join DU COORD ----------------------
    dev = mk()
    dev._discovery = FakeDiscovery([(SELF, SELF_URL), (OTHER, OTHER_URL)])
    joined = capture_join(dev)
    soap = mock.AsyncMock(return_value=({"ZoneGroupState": ZGS_S2}, 200))
    with mock.patch("sonosvm.soap.post_soap", soap):
        r = await dev.auto_join(attempts=1, timeout=0.01)
    ck(r is True, "Sonos vu + coordinateur lisible → True")
    ck(joined == [COORD], "join DU COORDINATEUR (pas le membre OTHER, pas soi)")

    # --- 4. filtre soi : seul Sonos annoncé = soi → pas de join -----------
    dev = mk()
    dev._discovery = FakeDiscovery([(SELF, SELF_URL)])
    joined = capture_join(dev)
    with mock.patch("asyncio.sleep", new=mock.AsyncMock()):
        r = await dev.auto_join(attempts=1, timeout=0.01)
    ck(r is False and joined == [], "soi seul annoncé → filtre uuid, pas de join")

    # --- 5. retry : browse vide puis peuplé → join à l'essai 2 ------------
    dev = mk()
    dev._discovery = FakeDiscovery([], [(OTHER, OTHER_URL)])
    joined = capture_join(dev)
    soap = mock.AsyncMock(return_value=({"ZoneGroupState": ZGS_S2}, 200))
    with mock.patch("sonosvm.soap.post_soap", soap), \
            mock.patch("asyncio.sleep", new=mock.AsyncMock()):
        r = await dev.auto_join(attempts=3, timeout=0.01)
    ck(r is True and joined == [COORD], "retry : join à l'essai 2 (essai 1 vide)")
    ck(dev._discovery.calls == 2, "retry : exactement 2 browses effectués")

    # --- 6. _zgt_first_coordinator : parse S2 + saute son propre groupe ---
    dev = mk()
    zgs_two = (
        '<ZoneGroups>'
        '<ZoneGroup Coordinator="' + SELF + '" ID=":1">'
        '<ZoneGroupMember UUID="' + SELF + '" ZoneName="Self"/></ZoneGroup>'
        '<ZoneGroup Coordinator="' + COORD + '" ID=":2">'
        '<ZoneGroupMember UUID="' + COORD + '" ZoneName="Coord"/></ZoneGroup>'
        '</ZoneGroups>'
    )
    with mock.patch("sonosvm.soap.post_soap",
                    mock.AsyncMock(return_value=({"ZoneGroupState": zgs_two}, 200))):
        c = await dev._zgt_first_coordinator(OTHER_URL)
    ck(c == COORD, "_zgt_first_coordinator : saute son propre groupe, rend le 2e coord")

    # --- 7. _zgt_first_coordinator injoignable → '' (échec honnête) -------
    dev = mk()
    with mock.patch("sonosvm.soap.post_soap",
                    mock.AsyncMock(side_effect=OSError("boom"))):
        c = await dev._zgt_first_coordinator(OTHER_URL)
    ck(c == "", "_zgt_first_coordinator : injoignable → '' (pas de crash)")

    # --- 8. adoption foyer dynamique depuis browse_headers ----------------
    dev = mk()
    fake_hh = "Sonos_FAKEHOUSEHOLD0000000001"
    fake_mhh = f"{fake_hh}.01234567890123456789"
    fake_lc = "lc_11111111111111111111111111111111"
    dev._discovery = FakeDiscovery(
        [(OTHER, OTHER_URL)],
        headers={OTHER: {
            "X-RINCON-HOUSEHOLD": fake_hh,
            "HOUSEHOLD.SMARTSPEAKER.AUDIO": fake_mhh,
            "LOCATION.SMARTSPEAKER.AUDIO": fake_lc,
        }},
    )
    dev._mdns = FakeMDNS()
    joined = capture_join(dev)
    with mock.patch("sonosvm.soap.post_soap",
                    mock.AsyncMock(return_value=({"ZoneGroupState": ZGS_S2}, 200))):
        r = await dev.auto_join(attempts=1, timeout=0.01)
    ck(r is True and joined == [COORD], "adoption headers : join OK")
    ck(dev.idn.household_id == fake_hh, "adoption headers : household_id adopté")
    ck(dev.idn.muse_household_id == fake_mhh, "adoption headers : muse_household_id adopté")
    ck(dev.idn.location_id == fake_lc, "adoption headers : location_id adopté")
    ck(dev._discovery.reannounced == 1 and dev._mdns.reannounced == 1,
       "adoption headers : SSDP + mDNS reannounce appelés")

    # --- 9. fallback SOAP GetHouseholdID si headers vides -----------------
    dev = mk()
    fake_hh2 = "Sonos_FAKEHOUSEHOLD0000000002"
    dev._discovery = FakeDiscovery([(OTHER, OTHER_URL)], headers={})
    dev._mdns = FakeMDNS()
    joined = capture_join(dev)

    async def soap_side_effect(url, svc, action, args):
        if action == "GetZoneGroupState":
            return ({"ZoneGroupState": ZGS_S2}, 200)
        if action == "GetHouseholdID":
            return ({"CurrentHouseholdID": fake_hh2}, 200)
        return ({}, 401)

    with mock.patch("sonosvm.soap.post_soap", mock.AsyncMock(side_effect=soap_side_effect)):
        r = await dev.auto_join(attempts=1, timeout=0.01)
    ck(r is True and joined == [COORD], "fallback GetHouseholdID : join OK")
    ck(dev.idn.household_id == fake_hh2, "fallback GetHouseholdID : household_id adopté")
    ck(dev.idn.muse_household_id == f"{fake_hh2}.00000000000000000000",
       "fallback GetHouseholdID : muse_household_id dérivé")
    ck(dev._discovery.reannounced == 1 and dev._mdns.reannounced == 1,
       "fallback GetHouseholdID : SSDP + mDNS reannounce appelés")

    # --- 10. foyer custom explicite NON écrasé ----------------------------
    dev = mk()
    custom_hh = "Sonos_CUSTOMEXPLICIT000000009"
    dev.idn.household_id = custom_hh
    dev._discovery = FakeDiscovery(
        [(OTHER, OTHER_URL)],
        headers={OTHER: {"X-RINCON-HOUSEHOLD": fake_hh}},
    )
    dev._mdns = FakeMDNS()
    adopted = await dev._adopt_household(OTHER, OTHER_URL)
    ck(adopted is False, "foyer custom explicite → non écrasé")
    ck(dev.idn.household_id == custom_hh, "foyer custom explicite inchangé")
    ck(dev._discovery.reannounced == 0 and dev._mdns.reannounced == 0,
       "foyer custom explicite : aucun reannounce")

    print()
    if FAIL:
        print(f"{len(FAIL)} FAIL")
        for m in FAIL:
            print(" - " + m)
        sys.exit(1)
    print("ALL PASS")


asyncio.run(main())