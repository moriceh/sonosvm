# Tester sonosvm sous Windows 11 — guide local (avec son)

> Guide universel — aucune donnée spécifique à une machine. Audit de code +
> régression Linux (24/12) ; le rendu Windows réel (pare-feu, sortie audio
> ffplay) se valide sur la machine cible — voir §7.

## 1. Prérequis

| Outillage | Version | Installation |
|---|---|---|
| Python | **≥ 3.12** (`requires-python` du projet) | `winget install --id Python.Python.3.12` ou python.org |
| ffplay (ffmpeg) | récente | `winget install --id Gyan.FFmpeg` |
| Dépôt sonosvm | — | clone ou copie du dossier `sonosvm/` |

Vérification (PowerShell) :

```powershell
python --version     # Python 3.12.x attendu
where.exe ffplay     # chemin de ffplay.exe
```

Sans ffplay : la VM démarre, l'URI est acceptée, l'état `PLAYING` est simulé,
**mais aucun son n'est rendu** — log honnête `player WARN: ffplay absent
(ffmpeg non installé) …` (player.py). Ce n'est pas un crash.

## 2. Pare-feu Windows (une seule fois)

Au premier lancement, Windows affiche « Sécurité Windows — Une app demande
l'autorisation d'accès au réseau » pour `python.exe` → **Autoriser l'accès**
+ cocher **Réseaux privés** (la box domestique est un réseau privé).

Sans cette autorisation, les entrées SSDP 1900 / mDNS 5353 / HTTP 1400 sont
bloquées : la VM répond en local mais reste invisible des autres appareils
du réseau.

## 3. Lancer la VM

**Façon recommandée — installer le paquet dans le Python de la machine**
(une seule fois ; *editable* = le code reste dans `src/`, toute modif prend
effet au relancement ; **aucun venv nécessaire**) :

```powershell
cd C:\chemin\vers\sonosvm
python -m pip install -e .
python -m sonosvm serve --discovery lan
```

Après ça, `python -m sonosvm serve …` marche **depuis n'importe quel
dossier**, avec le Python de la machine. Si erreur de permission (Python
installé pour tous les utilisateurs) : `python -m pip install -e . --user`.
Si `pip` manque : `python -m ensurepip --upgrade`.

**Sans installation** — `PYTHONPATH` doit pointer vers `src/` en **chemin
absolu**, et rester défini **dans la même session** que la commande (une
variable d'environnement ne survit pas entre deux fenêtres/onglets) :

```powershell
cd C:\chemin\vers\sonosvm
$env:PYTHONPATH = "$PWD\src"      # absolu — « src » seul dépend du dossier courant
python -m sonosvm serve --discovery lan
```

`No module named sonosvm` = `PYTHONPATH` absent, relatif, ou défini dans une
autre session.

Sans `--identity` : **identité neutre placeholder** — nom `SonosVM`, identité
aléatoire locale (mac/uuid/serialfresh), aucun fichier créé. Le log de boot
affiche :

```
sonosvm: RINCON_<...>01400 @ <IP-du-PC>:1400 (group <gid>, coordinator=<soi-même>)
```

Pour un nom ou un modèle donné : fichier d'identité JSON + `--profile`
(docs/IDENTITY.md, docs/MODEL_PROFILES.md) — ex. `--profile sub`. Les
profils sont des JSON : identiques sous Windows et Linux.

## 4. Modes de découverte

| Mode | Effet |
|---|---|
| `lan` | multicast SSDP 1900 + mDNS 5353 sur le réseau → visible des vrais Sonos / Home Assistant / app. ⚠️ le code affiche lui-même « do not use next to real Sonos players without approval » |
| `lo` | loopback uniquement (127.0.0.1, sans IGMP) — réseau intact, test isolé |
| `off` | découverte désactivée |
| `auto` (défaut) | `lo` si l'IP annoncée commence par `127.`, sinon `lan` |

> **Portée réseau & join (important)** : la découverte est **multicast
> link-local** (SSDP `239.255.255.250:1900`, mDNS `224.0.0.251:5353`) — elle
> ne traverse **ni un routeur ni un autre sous-réseau**. La VM ne voit donc
> les vrais Sonos que s'ils sont sur le **même réseau local** qu'elle (et
> réciproquement). Par ailleurs sonosvm **ne rejoint jamais un groupe tout
> seul** : c'est une émulation de haut-parleur, elle démarre coordinateur
> autonome de son propre groupe. Le join se commande explicitement (POST
> `SetAVTransportURI` avec `x-rincon:<uuid-du-coordinateur>`, ou via l'app /
> HA une fois la VM découverte) — voir docs/JOIN_FLOW_RE.md.

Options utiles : `--port` (HTTP, défaut 1400), `--ssdp-port` (1900),
`--mdns-port` (5353), `--bind` (défaut `0.0.0.0`), `--ip` (IP annoncée,
défaut = détection automatique).

## 5. Avec le son — lecture standalone

La VM standalone ne joue rien tant qu'aucune URI ne lui est donnée. Le
contrôle passe par l'API UPnP sur `:1400` (SOAP). Exemple PowerShell
(les here-strings évitent tout échappement) :

```powershell
# 1) URI à jouer — tout flux http/https jouable par ffplay (mp3, AAC,
#    radio en flux direct…). Remplacer l'URL par la sienne.
$body = @'
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:SetAVTransportURI xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID><CurrentURI>http://exemple/stream.mp3</CurrentURI><CurrentURIMetaData></CurrentURIMetaData></u:SetAVTransportURI></s:Body></s:Envelope>
'@
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:1400/MediaRenderer/AVTransport/Control" `
  -Headers @{SOAPACTION='"urn:schemas-upnp-org:service:AVTransport:1#SetAVTransportURI"'} `
  -ContentType "text/xml; charset=utf-8" -Body $body

# 2) Lecture
$body = @'
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:Play xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID><Speed>1</Speed></u:Play></s:Body></s:Envelope>
'@
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:1400/MediaRenderer/AVTransport/Control" `
  -Headers @{SOAPACTION='"urn:schemas-upnp-org:service:AVTransport:1#Play"'} `
  -ContentType "text/xml; charset=utf-8" -Body $body

# 3) Volume — échelle Sonos 0-100. Règle du projet : ≤ 30 pour les SETS
#    actifs (le miroir passif d'un coordinateur est exempt — documenté).
$body = @'
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:SetVolume xmlns:u="urn:schemas-upnp-org:service:RenderingControl:1"><InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>20</DesiredVolume></u:SetVolume></s:Body></s:Envelope>
'@
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:1400/MediaRenderer/RenderingControl/Control" `
  -Headers @{SOAPACTION='"urn:schemas-upnp-org:service:RenderingControl:1#SetVolume"'} `
  -ContentType "text/xml; charset=utf-8" -Body $body
```

Le son sort de la **sortie audio par défaut** de Windows (ffplay utilise la
sortie Windows — WASAPI/DirectSound). Le volume ffplay est calé sur l'échelle
Sonos 0-100 au démarrage du flux — limite connue : pas de changement à chaud
(backlog IPC ffplay, documenté docs/CAISSON_VIRTUEL_2026-12-23.md).

Arrêt : même endpoint AVTransport avec SOAPACTION `#Stop` (body `<u:Stop>`).
`Invoke-RestMethod` lève une exception sur réponse non-2xx (erreur SOAP
lisible dans le message).

## 6. Vérifier la découverte

- Log local : la ligne `sonosvm: … @ IP:1400` au boot.
- Depuis un autre poste du réseau : `curl http://<IP-du-PC>:1400/xml/device_description.xml`.
- App Sonos / Home Assistant : la VM apparaît comme un haut-parleur `SonosVM`.
  Règle Home Assistant documentée (docs/CAISSON_VIRTUEL_2026-12-23.md §6bis) :
  **1 IP = 1 speaker HA** — si une autre VM partage déjà cette IP, la seconde
  y est ignorée par HA par design (`is_available_speaker_ip`), ce n'est pas
  un bug sonosvm.

## 7. Ce qui n'a pas pu être vérifié depuis Linux (honnêteté)

- Le projet est en Python pur asyncio + ffplay : rien d'Unix-spécifique dans
  le code (pas de `fcntl`, pas de handlers signal, `default_ip()` par trick
  UDP connect, subprocess via `shutil.which`). Régression Linux après le fix
  de portabilité §8 : `test_app_loopback` et `test_group_two_instances`
  passent (0 failure).
- **Non validé ici** (machine Linux) : l'invite pare-feu Windows, la sortie
  audio ffplay sous WASAPI, le comportement réseau réel. En cas de souci,
  fournir : log stdout de la VM + sortie de `where.exe ffplay` +
  `python --version`.

## 8. Fix de portabilité Windows (appliqué 24/12)

`discovery.py` (`MDNS.start`) appelait `socket.SO_REUSEPORT` en accès nu —
cet attribut **n'existe pas sous Windows** (winsock ne le définit pas) →
`AttributeError` au démarrage de mDNS dans tous les modes `lo`/`lan`, donc
crash de la VM au boot. Remplacé par une détection de capacité (`hasattr`) :
universelle, aucun test de plateforme codé en dur. Comportement Linux
inchangé (SO_REUSEPORT y existe → toujours activé, co-binding 5353 préservé).
Sous Windows, SO_REUSEADDR seul suffit au co-binding multicast.

## 9. Deux instances sur le même PC Windows (mode « sub ») — limite

Le partage SSDP 1900 + mDNS 5353 entre deux VM sur la même machine (le mode
« Virtual Sub » joined, docs/CAISSON_VIRTUEL_2026-12-23.md) est **garanti
sous Linux** (SO_REUSEADDR + SO_REUSEPORT). Sous Windows, SO_REUSEADDR
autorise le co-binding multicast mais l'unicast va au dernier bind — le mode
sub joiné n'a pas les mêmes garanties. Pour un test local simple : **une
seule instance**. Le join à un vrai Sonos depuis Windows reste possible en
mode `lan` (découverte multicast), mais pas deux VM partageant les ports sur
la même machine.

## 10. Multicast + VPN/Tailscale : PC multi-interfaces (diagnostiqué 24/12)

**Symptôme terrain** (PC Windows avec Tailscale `100.64.0.1` + LAN
`192.0.2.126`) : `--auto-join` ne trouve **aucun** Sonos (« aucun autre
Sonos détecté » ×3), alors qu'un contrôleur LAN (`192.0.2.3`) découvre et
intègre la VM sans problème, et qu'un Sonos One existe sur le LAN
(`192.0.2.189`).

**Diagnostic** (`tools/diag_browse.py`, stdlib seule — `python
tools/diag_browse.py`) : le M-SEARCH ne reçoit qu'**une** réponse — la VM
elle-même — et elle arrive **depuis l'IP Tailscale**. Conclusion : Windows
a choisi l'interface Tailscale comme **sortie multicast** (le routage
multicast ne suit pas la route par défaut unicast) ; le M-SEARCH n'a jamais
atteint le LAN. Le join (`locate()`) échouait pour la même raison.

**Fix** (appliqué, `discovery.py`) : `IP_MULTICAST_IF` forcé sur l'IP
annoncée (`_mcast_egress_ip`, best effort) dans `browse_devices`,
`locate()`, les annonces SSDP (`reannounce`/`byebye`) et mDNS. L'IP annoncée
= `--ip` ou la détection `default_ip()` (triche connect UDP → ici le LAN,
même avec Tailscale présent). Test hermetique : `tests/test_discovery_egress.py`.

**À retester sur ce PC** : `python -m sonosvm serve --discovery lan
--auto-join` doit maintenant voir le Sonos One `.189` (ou son coordinateur).
Si ça échoue encore : relancer `tools/diag_browse.py` — s'il liste
maintenant des réponses LAN (`.189`…), le reste est dans le join ; sinon,
regarder l'IP source des réponses (encore Tailscale ?).