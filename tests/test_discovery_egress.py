"""test_discovery_egress — sortie multicast forcée sur machines multi-interfaces.

Observé 24/12 sous Windows (PC avec interface Tailscale 100.x + LAN) :
l'OS peut choisir pour le multicast une interface de sortie DIFFÉRENTE de
celle qui porte l'IP annoncée — le M-SEARCH de browse/locate sort par
Tailscale, le LAN ne le voit jamais → ``--auto-join`` ne trouve aucun Sonos
alors que le répondeur entrant fonctionne (diag_browse.py : la seule
réponse était la VM elle-même, source = IP Tailscale).

``_mcast_egress_ip`` force ``IP_MULTICAST_IF`` sur l'IP annoncée, best
effort (échec silencieux → comportement OS par défaut).

Hermetic : fausse socket enregistrement des appels — aucun trafic
multicast réel, aucune dépendance à la topologie de la machine.

Run: python3 tests/test_discovery_egress.py
"""
import os
import socket
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

from sonosvm.discovery import _mcast_egress_ip

FAIL = []


def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


class FakeSk:
    """Fausse socket : enregistre les setsockopt, refus optionnel."""

    def __init__(self, refuse=False):
        self.calls = []
        self._refuse = refuse

    def setsockopt(self, level, opt, val):
        if self._refuse:
            # ex. Linux errno 99 « Cannot assign requested address » quand
            # l'IP n'est pas locale — le helper doit avaler.
            raise OSError(99, "Cannot assign requested address")
        self.calls.append((level, opt, val))


# 1. IP valide -> IP_MULTICAST_IF positionnée sur cette IP
sk = FakeSk()
_mcast_egress_ip(sk, "192.0.2.10")
ck(sk.calls == [(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                 socket.inet_aton("192.0.2.10"))],
   "IP valide -> setsockopt(IP_MULTICAST_IF, ip)")

# 2. Loopback / vide / None -> no-op (rien à forcer)
for v in ("127.0.0.1", "127.4.5.6", "", None):
    sk = FakeSk()
    _mcast_egress_ip(sk, v)
    ck(not sk.calls, f"{v!r} -> no-op")

# 3. IP invalide -> avalé (inet_aton lève OSError ; best effort)
sk = FakeSk()
try:
    _mcast_egress_ip(sk, "not-an-ip")
    ck(True, "IP invalide -> pas de raise")
except Exception as e:  # noqa: BLE001
    ck(False, f"IP invalide -> pas de raise (got {e!r})")
ck(not sk.calls, "IP invalide -> setsockopt non appelé")

# 4. Refus setsockopt (IP non locale sur cette machine) -> avalé
sk = FakeSk(refuse=True)
try:
    _mcast_egress_ip(sk, "192.0.2.10")
    ck(True, "refus setsockopt -> pas de raise (best effort)")
except Exception as e:  # noqa: BLE001
    ck(False, f"refus setsockopt -> pas de raise (got {e!r})")

print()
if FAIL:
    print(f"{len(FAIL)} FAIL")
    sys.exit(1)
print("ALL PASS")