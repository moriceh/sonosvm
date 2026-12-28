# App Sonos 92.01.7 — détection VPN et contrôle hors LAN (RE jadx, 23/12 07:55-08:00)

Contexte : user hors de la maison, tentative de contrôle via Tailscale + exit node —
« l'app ne semble pas fonctionner ». Question : erreurs dans les logs VM / RE de l'app ?

## Constat logs VM (`/tmp/sonosvm_lan.log`, window 07:37→07:57)

- **Aucune erreur côté VM liée à l'app.** Dernière activité app (.126) : connexion WS
  07:37:01 (TLS :1443, `proto=v1.api.smartspeaker.audio`), énumération complète de la vue
  pièce jusqu'à 07:37:13 — dont `playerVolume#subscribe` → **ACK + événement immédiat**
  (2 frames) et **événement volume `vol=18` poussé à 07:37:05** (fix slider en preuve live).
- Silence total de .126 depuis 07:37:13 ; le WS de 07:37:01 n'a JAMAIS été loggué closed
  (TCP zombie — téléphone parti du LAN).
- **Zéro trafic 100.64.0.1/10 (CGNAT Tailscale)** vers la VM ; aucune nouvelle IP source
  LAN. Sources depuis 07:37 : Era .132 (hammering GET / → 403, connu), MA .2, ZP120 .214,
  .116, et .43 (nos outils/monitor). Le téléphone n'a jamais reconnu la VM à distance.
- Effet de bord du fix upnp* observé : `upnpQueue#subscribe` 07:37:07 → plus de timeout
  10,2 s (ancien comportement) ; unsubscribe à 07:37:13 (6 s) = autre chemin
  (scope UI / app qui part), pas une expiry. `playbackExtended` unsubscribe à 3 s (scope UI).

## RE jadx — l'app DÉTECTE le VPN et l'affiche en erreur

1. **`defpackage/ps.java`** — classe `CapabilitiesDiscovered(network, isConnectionMetered,
   isWANCapable, isLANCapable, **isVPN**, wifiInfoState)` : l'évaluation des capacités
   réseau inclut explicitement l'état VPN.
2. **`defpackage/os.java:62`** — check de capacité WAN journalisant `transportVPN`
   (détection via `NetworkCapabilities` — Tailscale utilise `VpnService` → le réseau
   système est marqué VPN).
3. **`defpackage/wx9.java`** (`WizardLanConnectionDelegate`) — `isOnLAN()` +
   `isVPNActive()` exposés au **Setup SDK natif via `com/sonos/sdk/setup/wrapper/WizardJNI.java`** :
   l'état VPN est remonté au SDK natif de setup/appairage.
4. **`defpackage/j00.java:1395-1438`** — état `SystemStatus "vpn_on"` → écran d'erreur :
   - titre `R.string.vpn_title_snf2` = **« Turn off your VPN »** ;
   - sous-titre `vpn_subtitle` = **« Turning off your VPN may help us connect to your
     Sonos system. »** ;
   - icône `ic_triangle_error` + bouton `vpn_open_vpn_settings` = « Go to Android VPN
     settings » (`Intent("android.settings.VPN_SETTINGS")`).
5. **Diagnostics corrélés** : `zkj.java:39` `SystemNotFound(isVPN=…, isLocalNetworkPermissionDenied=…)` ;
   `af8.java:38` `NotConnected(isLANConnected=…, nearbySystemsFound=…, isVPN=…)` ;
   `tx0.java:101` événement wizard `vpn_state_changed {"active": bool}` ; `sxh.java`
   « Error collecting VPN state flow ».
6. Aucun hit « tailscale » ni `tun0`/`TYPE_TUN` dans les sources : la détection est
   générique (couche `NetworkCapabilities`/SDK natif), pas ciblée Tailscale — mais
   Tailscale (VpnService) la déclenche identiquement.

## Pourquoi le contrôle hors LAN ne peut pas marcher pour la VM (même sans détection VPN)

- La VM est **local-only** : elle parle l'API locale (:1400/:1443/:1843) mais PAS le
  protocole cloud Sonos. Hors du LAN, l'app pilote le foyer via le **cloud** (relay) —
  la VM est injoignable par ce chemin (les vrais Sonos ZP120/Era, eux, sont pilotables
  à distance via leur relay cloud).
- La découverte mDNS/SSDP ne traverse pas Tailscale/VPN ; l'app garde l'IP privée
  découverte sur place (192.0.2.43) — non routable depuis l'extérieur.
- Exit node Tailscale avec « Allow LAN access » : le plancher TCP pourrait acheminer
  jusqu'à 192.0.2.43, mais (a) l'app affiche quand même l'écran « Turn off your VPN »
   dès que `isVPN`, (b) la household state distante de la VM reste sans relay cloud.
  Donc non viable en l'état.

## Options réalistes

1. **Attendre d'être revenu sur le LAN** (état actuel) : fix slider déployé et prouvé
   live (événement vol=18 reçu par l'app 07:37:05) — confirmation du slider à faire à la maison.
2. Backlog lointain si contrôle distant voulu : faire parler le **protocole cloud Sonos**
   côté VM (gros morceau — non planifié), ou exposer la VM publiquement (désconseillé :
   cert/TLS + l'app utiliserait de toute façon l'IP privée du foyer).

## Règles appliquées

Sondes lecture seule uniquement ; rien committé ; aucun restart ; RE statique jadx
(UNTRUSTED — lecture/grep seulement) ; logs masqués JWT/HHID avant tout extrait.