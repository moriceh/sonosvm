# diag_browse.py — teste le browse SSDP tel que le fait sonosvm --auto-join.
# Universel, stdlib seule (aucune installation requise).
# Usage (depuis ce dossier, sur le PC qui doit voir les Sonos) :
#     python diag_browse.py
import socket
import time

# Toutes les IPs de la machine (multi-cartes / VPN = indice)
try:
    _, _, ips = socket.gethostbyname_ex(socket.gethostname())
    print(f"IPs de la machine : {ips}")
except OSError:
    pass

# IP par défaut (même détection que sonosvm default_ip)
s0 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s0.connect(("8.8.8.8", 53))
    MYIP = s0.getsockname()[0]
except OSError:
    MYIP = "127.0.0.1"
finally:
    s0.close()
print(f"IP par défaut (route multicast) : {MYIP}\n")

GROUP, PORT = "239.255.255.250", 1900
ST = "urn:schemas-upnp-org:device:ZonePlayer:1"

# MÊME approche que SSDP.browse_devices (discovery.py) : socket éphémère NON bindé
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
probe = (
    f"M-SEARCH * HTTP/1.1\r\nHOST: {GROUP}:{PORT}\r\n"
    f"MAN: \"ssdp:discover\"\r\nMX: 2\r\nST: {ST}\r\n\r\n"
).encode()
print(f"→ M-SEARCH  ST: {ST}  →  {GROUP}:{PORT}")
s.sendto(probe, (GROUP, PORT))

s.settimeout(4.0)
n = 0
t_end = time.time() + 4.0
while time.time() < t_end:
    try:
        data, addr = s.recvfrom(65535)
    except socket.timeout:
        continue
    n += 1
    h = {}
    for ln in data.decode("latin1", "replace").split("\r\n")[1:]:
        k, _, v = ln.partition(":")
        h[k.strip().upper()] = v.strip()
    print(f"← {addr[0]}  USN={h.get('USN', '?')}  ST={h.get('ST', '?')}")
    print(f"         LOC={h.get('LOCATION', '?')}")

print(f"\n=> {n} réponse(s) SSDP en 4 s")
if n == 0:
    print("   0 réponse : le M-SEARCH ne sort pas/n'atteint pas les Sonos, ou la")
    print("   réponse unicast ne revient pas au socket éphémère (pare-feu ?).")
else:
    print("   Des réponses reviennent : le browse sortant fonctionne ; si --auto-join")
    print("   ne trouve toujours rien, le problème est dans la collecte/parsing du code.")
s.close()