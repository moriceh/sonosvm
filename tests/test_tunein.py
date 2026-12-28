"""Tests hors-ligne — résolution TuneIn / favoris cloud Sonos (23/12 après-midi).

Cas prouvé : l'intégration sonos de HA rejoue les « Favoris » du compte Sonos
(home-assistant/core media_player.py _play_favorite → soco.play_uri(uri,
title=..., meta=DIDL cloud original)) avec des URI cloud percent-encodées
« x-sonosapi-stream:tunein%3A4371?sid=303&amp;flags=8292&amp;sn=1 » et un DIDL
dont le dc:title donne le nom de la station (NRJ pour 4371). L'ID cloud
(legacy TuneIn) ≠ ID OPML public « sNNNN » : cascade VM universelle =
OPML public direct (IDs en forme sNNNN) → recherche par dc:title ;
AUCUNE carte locale d'IDs (décision user 23/12 : code propre et universel).
Ici : extraction et titre purs, AUCUN réseau (résolution réseau vérifiée
en live)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sonosvm import player as _player_mod  # noqa: E402
from sonosvm.player import (  # noqa: E402
    _didl_title,
    _tunein_station_id,
)

FAILURES = []


def check(name, got, want):
    if got != want:
        FAILURES.append(f"{name}: reçu « {got} » — attendu « {want} »")
        print(f"FAIL {name}: {got!r} != {want!r}")
    else:
        print(f"ok   {name}")


# --- extraction d'ID (formats observés le 23/12) ---
check("favori cloud percent-encodé (NRJ 09:29)",
      _tunein_station_id(
          "x-sonosapi-stream:tunein%3A4371?sid=303&amp;flags=8292&amp;sn=1"),
      "4371")
check("favori cloud : brut",
      _tunein_station_id("x-sonosapi-stream:tunein:4660?sid=303&flags=8292&sn=1"),
      "4660")
check("Sonos réel ST:sNNNN",
      _tunein_station_id("x-sonosapi-radio:ST:s2339?sid=250&flags=8224&sn=0"),
      "s2339")
check("stream sNNNN",
      _tunein_station_id("x-sonosapi-stream:s2339?sid=1&flags=2"),
      "s2339")
check("tunein: nu", _tunein_station_id("tunein:s2339"), "s2339")
check("vide", _tunein_station_id(""), "")

# --- titre DIDL (favori : métadonnées cloud échappées XML par le parseur VM) ---
ESCAPED = ('&lt;DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
           'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
           'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/"&gt;'
           '&lt;item id="10092064tunein%3A4371" parentID="10092064tunein%3A4371" '
           'restricted="true"&gt;&lt;dc:title&gt;NRJ&lt;/dc:title&gt;'
           '&lt;upnp:class&gt;object.item.audioItem.audioBroadcast&lt;/upnp:class&gt;'
           '&lt;desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:'
           'metadata-1-0/"&gt;SA_RINCON77575_X_#Svc77575-0-Token&lt;/desc&gt;'
           '&lt;/item&gt;&lt;/DIDL-Lite&gt;')
check("titre DIDL échappé (cas réel favori NRJ)", _didl_title(ESCAPED), "NRJ")
check("titre DIDL brut",
      _didl_title("<DIDL-Lite><dc:title>NRJ</dc:title></DIDL-Lite>"), "NRJ")
check("titre meta vide", _didl_title(""), "")
check("titre sans DIDL", _didl_title("pas de didl ici"), "")

# --- garde-fou : aucune carte locale d'IDs (décision user 23/12) ---
check("pas de _TUNEIN_ID_MAP dans player",
      hasattr(_player_mod, "_TUNEIN_ID_MAP"), False)

print()
if FAILURES:
    print(f"{len(FAILURES)} ÉCHEC(S) :")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
print("test_tunein : TOUT VERT")