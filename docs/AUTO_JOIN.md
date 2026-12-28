# `--auto-join` : rejoindre le premier groupe Sonos trouvé au boot

> Feature **opt-in**. Zéro uuid/IP/nom codé en dur. **Lecture seule** vers le
> coordinateur — le groupe réel n'est jamais modifié. Ajouté 24/12.

## 1. Ce que ça fait

```bash
python -m sonosvm serve --discovery lan --auto-join
```

Au boot, la VM browse le réseau local à la recherche de haut-parleurs Sonos
et **rejoint le premier coordinateur trouvé** — sans commande externe et sans
connaître d'uuid à l'avance. Elle devient membre du groupe : elle miroite la
lecture du coordinateur en sortie locale (ffplay).

Sans `--auto-join` (défaut) : comportement **inchangé** — la VM démarre
coordinateur autonome de son propre groupe.

Cas d'usage typique : arriver dans une maison avec un réseau Sonos, lancer la
VM, et qu'elle se greffe seule sur le groupe existant pour en miroiter le son.

## 2. Algorithme (`device.py` → `auto_join`)

1. **Browse générique** — M-SEARCH SSDP `ST: urn:schemas-upnp-org:device:ZonePlayer:1`
   (tous les Sonos y répondent, uuid inconnu compris). `discovery.browse_devices`
   collecte `(uuid, LOCATION)` de tous les répondants (USN `uuid:<u>::<st>`),
   fenêtre ~3 s, jusqu'à 3 essais (2 s entre essais).
2. **Filtre soi** — élimine son propre uuid (ne se rejoint jamais soi-même).
3. **Identification du coordinateur** — pour un Sonos vu, `GetZoneGroupState`
   (**lecture seule**) sur sa LOCATION : la ZGT liste les zones du réseau →
   premier `Coordinator` ≠ soi (`_zgt_first_coordinator`). La ZGT d'un Sonos
   rend toutes les zones ; on prend le coord d'un groupe, pas forcément le
   device interrogé.
4. **Join** — `_join_remote(coord_uuid)` : le mécanisme de join **existant**
   (adoption du roster complet du coord, CurrentURI nu `x-rincon:<coord>`,
   `QueueFollower` poll-based, SUBSCRIBE GENA au ZoneGroupTopology du coord).
   Voir docs/JOIN_FLOW_RE.md.
5. **Échec honnête** — découverte off / aucun Sonos / aucun coordinateur
   lisible → log clair, **reste coordinateur autonome**, pas de crash.

## 3. Sécurité — pourquoi le groupe réel n'est pas modifié

Le join sonosvm est **entièrement lecture seule vers le coordinateur** :

- M-SEARCH (browse) — requête découverte ;
- `GetZoneGroupState` — lecture d'état ;
- `SUBSCRIBE` GENA — flux d'événements.

Aucun verbe SOAP joiner→coord n'existe (soco n'en envoie pas ; le RE fw
joiner-side valide localement + pull l'état AVT du coord) — le coordinateur
**n'est même pas notifié** du join (gap hérité GROUPING_LOCAL_RE #10). Le
groupe réel (membres, lecture, volume) est **inchangé**. La VM miroite le
groupe en sortie locale ; **aucune musique n'est envoyée aux vrais Sonos**.

Opt-in uniquement — sans le drapeau `--auto-join`, aucune activité browse au
boot (la VM reste un simple haut-parleur virtuel passif).

## 4. Usage

```bash
# VM seule qui rejoint le premier groupe Sonos du LAN
python -m sonosvm serve --discovery lan --auto-join

# avec identité/profil (recommandé pour un nom distinct)
python -m sonosvm serve --identity identities/xxx.json --profile sub \
    --discovery lan --auto-join
```

- Nécessite `--discovery lan` (multicast réel). En `lo` : browse loopback
  (ne trouve que d'autres VM locales sur les ports ciblés). En `off` :
  `_discovery` absent → log « découverte désactivée », reste standalone.
- **Identités distinctes** : deux VM **sans** `--identity` partagent l'uuid
  placeholder neutre (`RINCON_02000000000101400`) → chaque VM s'exclut
  mutuellement par le filtre « soi ». Pour plusieurs VM sur un réseau, donner
  à chacune une identité fraîche (`Identity.fresh`) ou un `--identity`
  distinct. (Vérifié en smoke test 24/12.)
- **Volume** — en tant que membre, la VM **miroir passif** le volume du
  groupe (`GetGroupVolume`) : elle suit le volume réel du groupe. Exempt de la
  règle ≤30 sur les SETS *actifs* (règle projet ; le miroir suit le choix du
  groupe, documenté). La VM ne fait **aucun SET de volume** sur le coord.
- **Windows** — fonctionne (socket standard) ; voir docs/WINDOWS_11_TEST.md
  (pare-feu : autoriser Python en entrée).

## 5. Validé (24/12)

- **Test hermetique** `tests/test_auto_join.py` — **11/11 PASS** :
  orchestration (browse, filtre soi, identification coord via ZGT, retry,
  échec honnête), `_join_remote` capturé, `soap.post_soap` mocké.
- **Smoke intégration** (2 VM `lo`, identités distinctes, ports isolés) :
  B `--auto-join` a trouvé A (coordinateur) et l'a rejoint — roster de B =
  `Coordinator=A` + membres `[A, B]`, SUBSCRIBE GENA A→B `200` + NOTIFY
  livré, follower pollant A (`GetTransportInfo` / `GetPositionInfo` /
  `GetGroupVolume` / `ContentDirectory/Browse`). Chemin échec (aucun Sonos) :
  reste standalone après 3 essais, pas de crash.
- **Régression** `run_all.sh` : ALL GREEN, 0 failure.
- **Test hermetique** `tests/test_discovery_egress.py` — **8/8 PASS** :
  sortie multicast forcée (`_mcast_egress_ip`, cf. §6 « machines
  multi-interfaces »).

## 6. Limites connues (honnêteté)

- **Machines multi-interfaces (VPN/Tailscale, multi-Cartes)** — l'OS peut
  choisir pour le multicast une interface de sortie **différente** de celle
  qui porte l'IP annoncée. Observé 24/12 sous Windows (PC avec Tailscale
  100.x + LAN 192.168.1.x) : le M-SEARCH du browse sortait par l'interface
  Tailscale, le LAN ne le voyait jamais → « aucun autre Sonos détecté »
  alors que le répondeur entrant fonctionnait (diag `tools/diag_browse.py` :
  la seule réponse était la VM elle-même, source = IP Tailscale). Corrigé :
  `IP_MULTICAST_IF` forcé sur l'IP annoncée (`discovery.py`
  `_mcast_egress_ip`, appliqué à `browse_devices`, `locate`, aux annonces
  SSDP et mDNS). Best effort : si l'IP n'est pas localize sur la machine,
  l'OS reprend la main (comportement inchangé). Diagnostic terrain :
  `python tools/diag_browse.py` (affiche IPs + réponses SSDP brutes).

- **Premier trouvé** — rejoint le premier coordinateur lisible, pas le
  « meilleur » groupe (pas de critère taille/état ; choix simple et
  prévisible).
- **Browse best-effort** — un Sonos qui ne répond pas au M-SEARCH dans la
  fenêtre est manqué (les 3 essais espacés couvrent les courses de démarrage).
- **Coord non notifié** (gap #10 hérité du join x-rincon) — le coordinateur
  réel ne sait pas que la VM a rejoint : il ne l'affiche pas comme membre de
  *son* groupe. La VM miroite côté local. Comportement du join existant, pas
  propre à `--auto-join`.
- **`lo` mode** — ne trouve que des VM locales sur les ports ciblés
  (`self.port`, 1901, 1902).