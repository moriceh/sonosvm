# Groupage LOCAL Sonos — mécanisme soco/HA (ground truth LAN) et ce que sonosvm doit implémenter

**Livrable** : agent RE statique, 23/12/2026.
**Cibles** : sources statiques **non fiables, jamais exécutées** (lecture seule
`grep`/`Read` ; discipline `python -I` respectée par non-exécution) :

- **soco 0.32.6** — `/tmp/soco-0.32.6/soco/` : `core.py`, `services.py`,
  `zonegroupstate.py`, `groups.py`, `events_base.py`, `discovery.py`,
  `snapshot.py`, `data_structure_quirks.py`.
- **Intégration Sonos Home Assistant** —
  `/tmp/ha_sonos_integration_src/core/homeassistant/components/sonos/` :
  `speaker.py`, `media_player.py`, `__init__.py`, `household_coordinator.py`,
  `const.py`.

**Méthode** : 100 % statique. **Aucune** exécution de soco/HA, **aucune** sonde
réseau, **aucun** appel cloud. Chaque affirmation est taguée
**[observé]** (source lue), **[déduit]** (inféré de sources lues) ou
**[inféré]** (hypothèse honnête, gap assumé).

**Documents compagnons** :

- `JOIN_FLOW_RE.md` — RE statique anacapad fw86 (app→cloud muse, verbes
  handoff, 401/800). **Verdict §0 corrigé le 23/12** (note « ⚠️ Correction »
  après le tableau §0, posée par l'agent parent — **non retouché ici**).
- `GROUPING.md` — historique terrain (session 22→23/12, DP S2, convergence
  partielle). **Verdict « structurellement bloqué » corrigé le 23/12** (note
  après « Conclusion consolidée §6 » + périmètre §7, posés par l'agent parent
  — **non retouchés ici**).
- `GROUPING_LOCAL_FW_RE.md` (agent firmware, en cours) — côté firmware
  anacapad fw86 du groupage local.
- Ce document : **le mécanisme de groupage LOCAL tel que prouvé par soco/HA**
  (la ground truth LAN invoquée par l'user) + la liste de conformité sonosvm.

**Convention** : UUID RINCON = placeholders (`RINCON_<X>1400`) ; alias devices
(VM-A, VM-B, ZP120, Era). Aucun secret (HHID/JWT/serials) dans ce doc.

---

## 0. Résumé exécutif

**Le groupage Sonos est un mécanisme LOCAL. Preuve : soco et l'intégration
Sonos de Home Assistant groupent à 100 % en SOAP/GENA sur `:1400`, sans
aucun appel cloud/muse dans leur chemin de groupage.** **[observé]**

- **Join** : un seul verbe, POSTÉ sur l'enceinte **qui rejoint** (jamais sur
  le coordinateur) : `SetAVTransportURI(CurrentURI="x-rincon:<coordUid>")` sur
  `/MediaRenderer/AVTransport/Control` — soco `core.py:1844-1855`.
- **Unjoin** : `BecomeCoordinatorOfStandaloneGroup(InstanceID=0)` sur soi —
  `core.py:1857-1870`.
- **Stéréo / bonded zones** : `AddBondedZones` / `RemoveBondedZones` sur
  `/DeviceProperties/Control` — `core.py:1872-1906`.
- **Satellites (soundbar HT)** : `AddHTSatellite` / `RemoveHTSatellite` —
  `core.py:1908-1956`.
- **Volume de groupe** : `GroupRenderingControl` sur le **coordinateur** —
  `groups.py:129-167`.
- **Topologie** : le payload `ZoneGroupState` (identique pour tout le foyer)
  se propage par **GENA NOTIFY** (`ZoneGroupTopology`, variable
  `zone_group_state`) et par **SOAP `GetZoneGroupState`** —
  `zonegroupstate.py:1-62, 192-266`, `services.py:826-845`.
- **Aucun verbe B→A** dans le chemin join de soco : le coordinateur apprend
  le join par convergence topologique (voir §2), pas par appel du membre.
- **`household_id`** = SOAP local `GetHouseholdID` (`core.py:482-493`), pas
  cloud. Le service `GroupManagement` est **déclaré mais jamais utilisé** par
  soco (`services.py:848-849`, grep : 0 usage). **[observé]**

Le verdict antérieur « groupage = cloud-orchestré, SOAP local `:1400`
structurellement bloqué » était une **sur-généralisation** : il confondait
(i) le **chemin app** (commandes cloud muse + push coordinateur BGCAS — réel,
prouvé `JOIN_FLOW_RE.md` §1-2, inchangé) avec (ii) le **mécanisme
d'architecture** (local, prouvé soco/HA ici), et (iii) des **refus
d'acceptation fw86** observés sur des verbes précis (501/714/800/806 —
`GROUPING.md` §8.5) qui sont un problème de *gating firmware* (critères non
tranchés, RE en cours), pas une preuve que le groupage local n'existe pas.

### Réponses aux 5 questions (détail aux § cités)

| # | Question | Réponse courte | § |
|---|---|---|---|
| 1 | Flux local complet + soco touche-t-il le cloud ? | NON. 6 familles de verbes locaux (join/unjoin/partymode/stéréo/satellites/volume groupe), cibles et args précis (§1). `household_id` = SOAP local ; `GroupManagement` inutilisé. | §1 |
| 2 | Propagation coordinateur | Aucun verbe B→A. Convergence par `ZoneGroupState` distribué (GENA NOTIFY + SOAP Get) ; Devices réels s'abonnissent GENA aux pairs (preuve LAN `GROUPING.md` §8.2-8.4) ; échange interne = protocole node propriétaire (hors API LAN). | §2 |
| 3 | Spécificité S2/fw86 dans soco/HA | AUCUNE logique de groupage S2-specific dans soco ni HA : chemin firmware-agnostique. Les différences S2 vivent dans le *format* (DP 26 vars, ZGS v2) et l'*acceptation* fw86 (codes d'erreur), pas dans des verbes différents. | §3 |
| 4 | Ce que la VM doit implémenter | Membre : 8/9 déjà là (x-rincon: joiner, BGCAS/BCG/BCOSG, GENA, DP S2, miroir volume). Coordinateur : 7/10 déjà là. Gaps : RemoveMember no-op, ZGS coord périmé sur join initiator, ingestion GENA pairs, stéréo/bonded non modélisés, CurrentURI esclave nu. | §4 |
| 5 | VM↔VM et VM↔vrai | VM↔VM : les deux chemins passent (tests 11/11 + group two instances). VM↔vrai : client→VM OK ; VM membre de groupe réel OK ; VM coordinateur → membre réel REFUSÉ fw86 (800/806/501/714) ; devices réels ingèrent la topologie VM (GENA ACK 200) mais n'entrent pas membres. | §5 |

---

## 1. Flux local complet (soco prouvé) — Q1

Tous les verbes ci-dessous sont des **HTTP POST locaux** vers
`http://<ip>:1400/...` : `Service.base_url = soco.base_url`
(`services.py:143-145`), `SoCo(ip, port=1400)` (`core.py:359`), propriété
`base_url` (`core.py:422`). **[observé]**

### 1.1 Join — `SoCo.join(master)` (`core.py:1844-1855`)

| Élément | Valeur |
|---|---|
| Cible | **l'enceinte qui rejoint** (`self`), PAS le coordinateur |
| URL | `/MediaRenderer/AVTransport/Control` (`services.py:929`) |
| Verbe | `SetAVTransportURI` (AVTransport:1) |
| Args | `InstanceID=0`, `CurrentURI="x-rincon:<master.uid>"`, `CurrentURIMetaData=""` |
| Effet client après appel | `zone_group_state.clear_cache()` (`core.py:1855`) → le prochain accès `.group` re-poll |

```python
# soco core.py:1844-1855  [observé]
def join(self, master, **kwargs):
    self.avTransport.SetAVTransportURI(
        [("InstanceID", 0),
         ("CurrentURI", f"x-rincon:{master.uid}"),
         ("CurrentURIMetaData", "")],
        **kwargs)
    self.zone_group_state.clear_cache()
```

Notes **[observé]** :

- `**kwargs` → timeout (HA passe `LONG_SERVICE_TIMEOUT` sur unjoin,
  `speaker.py:1194`).
- Le préfixe est **nu** : `x-rincon:` — distinct de `x-rincon-queue:`,
  `x-rincon-stream:`, `x-rincon-buzzer:`, `x-rincon-mp3radio:` (§1.7). Le
  `startswith("x-rincon:")` de la VM (`device.py:1564-1566`) exploite exactement
  cette distinction.
- HA applique le même verbe via soco : `speaker.soco.join(self.soco)` où
  `speaker` = chaque enceinte cible qui rejoint le speaker HA
  (`speaker.py:1156-1161`) ; si le speaker HA est lui-même esclave
  (`self.coordinator`), il `unjoin()` d'abord (`speaker.py:1150-1152`).
- Commentaire soco honnête sur partymode (§1.3) : « only tested on a
  two-speaker setup » (`core.py:1834-1836`).

### 1.2 Unjoin — `SoCo.unjoin()` (`core.py:1857-1870`)

| Élément | Valeur |
|---|---|
| Cible | soi-même |
| Verbe | `BecomeCoordinatorOfStandaloneGroup(InstanceID=0)` (AVTransport) |
| Après | `clear_cache()` |

Sémantique documentée par soco **[observé]** : « Seems to work ok even if you
remove what was previously the group master from its own group. If the speaker
was not in a group also returns ok » (`core.py:1860-1862`) → **no-op toléré**
si standalone. C'est le chemin cleanup utilisé par la VM
(`device.py:470-471` → `_become_standalone`) et prouvé sur ZP120 (BCOSG
standalone accepté, `GROUPING.md:255-258`).

HA : `unjoin()` (`speaker.py:1189-1194`) ; `unjoin_multi()` détache **les
rejointos d'abord, les coordinateurs ensuite** (`speaker.py:1204-1211`,
commentaire « Removing coordinators last better »,
`media_player.py:975`) puis `wait_for_groups([[s] for s in speakers])`
(`speaker.py:1213-1220`).

### 1.3 Partymode — `SoCo.partymode()` (`core.py:1827-1842`)

```python
[zone.join(self) for zone in self.visible_zones if zone is not self]
```

N join en parallèle : **chaque zone visible rejoint `self`** (le coordinateur
appariant). `visible_zones` = membres du ZGS avec `Invisible != "1"`
(`zonegroupstate.py:186-190, 408-409`) → les esclaves d'une paire stéréo et
les bridges sont exclus par construction.

### 1.4 Paire stéréo / bonded zones (`core.py:1872-1906`)

| Opération | Cible | Verbe | Args |
|---|---|---|---|
| `create_stereo_pair(rh_slave)` | **le master (gauche)** | `AddBondedZones` (`/DeviceProperties/Control`) | `ChannelMapSet="<L.uid>:LF,LF;<R.uid>:RF,RF"` |
| `separate_stereo_pair()` | master **ou** esclave | `RemoveBondedZones` | `ChannelMapSet=""`, `KeepGrouped="0"` |

**[observé]** : « The pairing operation must be applied to the speaker that
will become the master (the left-hand speaker of the pair) »
(`core.py:1888-1889) ; « this operation will succeed on dissimilar speakers,
unlike when using the official Sonos apps » (`core.py:1877-1878`). L'esclave
devient `Invisible="1"` dans le ZGS → exclu de `visible_zones`
(`zonegroupstate.py:408-409`). Format `ChannelMapSet` observé dans le ZGS :
`RINCON_001XXX1400:LF,LF;RINCON_002XXX1400:RF,RF` (`zonegroupstate.py:395-397`).
La réponse `AddBondedZones` peut échouer (`SoCoUPnPException`) si un speaker
est déjà dans une paire (`core.py:1884-1886`).

### 1.5 Satellites home-théâtre (soundbar) (`core.py:1908-1956`)

| Opération | Verbe | Args |
|---|---|---|
| `add_satellite_speakers(left_rear, right_rear)` | `AddHTSatellite` | `ChannelMapSet="<bar>:LF,RF;<right>:RR;<left>:LR"` |
| `separate_satellite_speakers()` | `RemoveHTSatellite` (par satellite) | `SatRoomUUID=<sat.uid>` |

Guard `@only_on_soundbars` (`core.py:178-190`) → `NotSupportedException` sinon.
Côté ZGS : éléments `<Satellite>` enfants de `<ZoneGroupMember>`
(`zonegroupstate.py:444-454`), marqués `_is_satellite` + `_satellite_parent` ;
un poll ZGS sur un satellite est **relayé vers le parent** (payload périmé —
`zonegroupstate.py:17-19, 212-219`). `RemoveHTSatellite` reset le tuning
Trueplay (avertissement `core.py:1947-1948`). Format HTSatChanMapSet observé :
`RINCON_001XXX1400:LF,RF;RINCON_002XXX1400:LR;RINCON_003XXX1400:RR`
(`zonegroupstate.py:397-398`). **C'est ce chemin qui gère les satellites/sub
d'une soundbar** — pas `AddBondedZones` (stéréo) ni `AddMember`.

### 1.6 Volume / mute de groupe (`groups.py:129-167`)

Toujours sur **`coordinator.groupRenderingControl`** =
`/MediaRenderer/GroupRenderingControl/Control` (`services.py:971-979`) :
`SnapshotGroupVolume` → `GetGroupVolume` / `SetGroupVolume` /
`GetGroupMute` / `SetGroupMute` / `SetRelativeGroupVolume`. Un membre n'a pas
de volume propre : il partage celui du groupe (miroir fait par la VM via
`QueueFollower`, `follow.py:160-179`).

### 1.7 Famille d'URIs `x-rincon` (récap)

| URI | Rôle | Source |
|---|---|---|
| `x-rincon:<uid>` | **join local** : CurrentURI d'un esclave (« slave zone ») | `core.py:1850` ; `snapshot.py:37` |
| `x-rincon-queue:<uid>#<inst>` | conteneur queue d'un device (play_queue, CurrentURI handoff) | `core.py:804` ; `device.py:1717` ; `GROUPING.md` §8.1 |
| `x-rincon-stream:<uid>` | switch line-in depuis un autre device | `core.py:1958-1976` |
| `x-rincon-buzzer:0` | alarme (programme buzzer) | `alarms.py:496` |
| `x-rincon-mp3radio:…` / `x-rincon-playlist:` / `x-rincon-cpcontainer:` | radio / playlist / conteneur MS | `core.py:3338-3346`, `ms_data_structures.py` |

**Deux formes « membre » coexistent** **[déduit de sources observées]** :

- join local soco → l'esclave rapporte `CurrentURI = x-rincon:<coord>` (forme
  esclave nue — `snapshot.py:37` ; détection HA `speaker.py:598-603` exige
  `startswith("x-rincon:")`, donc `x-rincon-queue:` ne matche PAS) ;
- push coordinateur (BGCAS) → `CurrentURI = x-rincon-queue:<coord>#0` (forme
  conteneur queue — observé dans le handoff réel ZP120→VM, `GROUPING.md` §8.1,
  et utilisé par `_group_join` VM, `device.py:1717`).

### 1.8 soco touche-t-il JAMAIS le cloud pour le groupage ? NON.

- **Tous les verbes** du chemin groupage = POST local `:1400` (§1, tableau
  cibles). `Service.send_command` = HTTP POST vers `base_url`
  (`services.py:434`). **[observé]**
- **`household_id`** (`core.py:482-493`) = `deviceProperties.GetHouseholdID()`
  → SOAP **local** ; fw86 le sert bien en local (`device.py:911-916` : MA le
  poll toutes les ~10 s). Utilisé comme clé du cache `ZoneGroupState` par
  foyer (`core.py:1780-1786`), filtre discovery (header SSDP
  `X-RINCON-HOUSEHOLD`, `discovery.py:186, 192`) et clé singleton alarms —
  **jamais** comme identifiant cloud. **[observé]**
- **`GroupManagement`** : classe déclarée (`services.py:848-849`, docstring
  « for services relating to groups ») mais **zéro usage** dans soco (grep
  complet). Le join/unjoin passent par AVTransport, la stéréo par
  DeviceProperties. **[observé]**
- Grep `muse`/`cloud` dans le chemin groupage (`core.py`, `services.py`,
  `groups.py`, `zonegroupstate.py`, `events_base.py`) : **aucune occurrence**.
  Les seules mentions « S2 » de soco = batterie Move (`core.py:3223-3229`) et
  docstring discovery « split S1/S2 Sonos systems » (= plusieurs foyers sur un
  même LAN, contexte de migration — `discovery.py:303-306`). **[observé]**
- Le chemin **app** (cloud muse `createGroup`/`modifyGroupMembers`/
  `setGroupMembers` + orchestration coordinateur BGCAS) est réel et prouvé
  (`JOIN_FLOW_RE.md` §1-2, §5) — c'est **un** orchestrateur possible, pas le
  mécanisme d'architecture. soco/HA/MA sont des orchestrateurs **locaux**
  alternatifs qui aboutissent au même contrat device (§2, §5.3).

### 1.9 Séquence join complète (client soco/HA → devices)

```
Client                B (joiner)                 A (coordinateur)
  │  POST :1400/B      │                            │
  │──SetAVTransportURI─▶                            │
  │  (x-rincon:<A>)    │  [état membre interne fw]  │
  │                    │  [convergence topologie :  │
  │                    │   protocole node interne   │
  │                    │   (hors API LAN) + évent.  │
  │                    │   NOTIFY GENA inter-devices]│
  │                    │                            │
  │  GENA NOTIFY (ZoneGroupState complet, variable zone_group_state)
  │◀───────────────────┴────────────────────────────▶
  │  (chaque device notifie ses abonnés, payload identique foyer)
  │
  │  [option client] POST GetZoneGroupState (poll, cache 5 s)
  │──────────────────────────────────────────────────▶ (à A ou B)
```

Étapes **[déduit]** de `zonegroupstate.py:1-62` (docstring : payloads reçus
depuis `GetZoneGroupState` **et** callbacks d'événement d'abonnement ;
« identical between all speakers in a household ») + `services.py:826-845`
(hook GENA) + `core.py:1855` (clear_cache) + `speaker.py:1165-1187` (join_multi
incrémente + attend la convergence après chaque join, « avoids race
conditions in zone topology updates »).

---

## 2. Propagation coordinateur — Q2

**Question** : quand B fait `SetAVTransportURI(x-rincon:A)`, comment le
coordinateur A apprend-il que B a rejoint (vrai matériel) ? Verbe B→A ?

### 2.1 Aucun verbe B→A dans le chemin soco

Le join de soco n'émet **qu'un seul POST, vers B lui-même** (`core.py:1847` :
`self.avTransport...` = service de B). Il n'existe aucun appel de B vers A,
aucun `GroupManagement.AddMember`, aucune notification directe. **[observé]**

### 2.2 Le porteur de convergence = `ZoneGroupState` (deux canaux LAN)

Le payload `ZoneGroupState` est **identique pour tous les speakers d'un
foyer** (`zonegroupstate.py:7-15` **[observé]**, docstring + exemple :
`<ZoneGroup Coordinator="RINCON_..." ID="RINCON_...:46">` avec attributs
`ZoneGroupMember` BootSeq/Configuration/Icon/Invisible/IsZoneBridge/Location/
MinCompatibleVersion/SoftwareVersion/UUID/ZoneName + `<VanishedDevices/>`).
Il circule par :

1. **GENA NOTIFY** sur le service `ZoneGroupTopology` (variable
   `zone_group_state`) : `Subscription` → `add_subscription`
   (`events_base.py:479`), hook `ZoneGroupTopology._update_cache_on_event` →
   `zone_group_state.process_payload(source="event")` (`services.py:822-845`
   **[observé]**). Le hook tourne **avant** la mise en file d'événements
   (`services.py:632-636`, `zonegroupstate.py:305-307`).
2. **SOAP `GetZoneGroupState`** (poll) : `zonegroupstate.py:224-244` — cache
   5 s (`POLLING_CACHE_TIMEOUT=5`, `:78`), fallback si `SoCoUPnPException`
   (501 sur systèmes ~20+ players, `:221-223`) : abonnement ZGT éphémère →
   événement → désabonnement (`:249-310`, `update_zgs_by_event_default`
   `:302-310`). **[observé]**

Côté client, si une abonnement ZGT est active, `poll()` court-circuite et
sert le cache alimenté par les événements (`zonegroupstate.py:192-202`) →
**convergence push, pas poll**. Dédup par égalité après normalisation XSLT
(`:90-103`, `:338-344`). Parsing : `update_soco_instances` (`:413-455`)
détecte le coordinateur (`@Coordinator` == UUID membre, `:433-435`), les
satellites (`<Satellite>`, `:446-454`), les bridges (`IsZoneBridge`, `:441`),
l'invisibilité (`:408-409`). **[observé]**

### 2.3 Côté vrai matériel : devices ↔ devices par GENA (preuve LAN) + interne propriétaire

- **Preuve LAN observable** (`GROUPING.md` §8.2-8.4, capturé 23/12) : les
  devices réels **s'abonnissent GENA aux pairs** (ZP120 → NOTIFY GM +
  DeviceProperties + ZGT de la VM, callback `http://<VM>:1400/...`, ACK 200),
  **ingèrent la topologie du pair** (le ZGS du ZP120 contient le groupe VM
  après deltas NOTIFY de la VM — §8.3) et **construisent les attributs de pair
  depuis la NOTIFY DP du pair** (§8.4 : avant/après conformité DP S2). Le
  canal de propagation **observable sur le LAN** est donc bien le **GENA
  NOTIFY device-à-device**, payload `ZoneGroupState` + attributs DP porteurs.
  **[observé terrain]**
- **L'échange interne** (comment le firmware de A sait que B a rejoint *avant*
  de distribuer le nouveau ZGS) = protocole node propriétaire Sonos (chaîne
  anacapad « Node protocol version on %s incompatible » `0x10bb6c98`,
  `JOIN_FLOW_RE.md` §5 ; bus hwptp `follow.py:3-14`). **Hors API LAN** —
  domaine de l'agent firmware (`GROUPING_LOCAL_FW_RE.md`). **[inféré]**
- **Signal précoce côté membre** : l'événement AVTransport de B rapporte
  `av_transport_uri == current_track_uri == "x-rincon:<A>"` ; HA l'utilise
  pour poser le coordinateur de B **avant** la mise à jour ZGS — commentaire
  explicite : « The regrouping process will be completed during the next
  ZoneGroupState update » (`speaker.py:591-617` **[observé]**). Ce n'est pas
  un verbe B→A : c'est la NOTIFY AVTransport de B vers **ses abonnés**.
- **`GroupManagement` GENA** : les devices réels écoutent/émettent des NOTIFY
  GM (`GroupCoordinatorIsLocal`/`LocalGroupUUID` — miroir VM `device.py:295-301`
  d'après GT capturé 22/12 20:51) ; **HA ne s'y abonne PAS**
  (`SUBSCRIPTION_SERVICES` = alarmClock, avTransport, contentDirectory,
  deviceProperties, renderingControl, zoneGroupTopology — `speaker.py:86-93`
  **[observé]**). La source topologique de soco/HA = **ZoneGroupTopology
  uniquement**.

### 2.4 Convergence côté HA (référence d'implémentation client)

1. Une souscription ZGT **partagée** par entrée de config, créée à la
   découverte après cache de `household_id` (`__init__.py:311-317`), callback
   distribué à chaque speaker (`speaker.py:139-141`). **[observé]**
2. `async_dispatch_event` route par service (`speaker.py:517-541`) ;
   `ZoneGroupTopology → async_update_groups` (`speaker.py:1448-1455`) : parse
   `zone_group_state` pour `VanishedDevices` (raisons supportées : powered
   off / sleeping / switch to bluetooth / upgrade — `speaker.py:94, 978-999`)
   puis `create_update_groups_coro(event)` (`:1000-1005`). **[observé]**
3. `create_update_groups_coro` (`speaker.py:1007-1132`) : extrait le groupe
   (attribut événement `zone_player_uui_ds_in_group` via `getattr(..., None)`
   — en pratique `None` avec soco, fallback `_get_soco_group()` qui lit le
   cache `soco.group` `:1010-1032`) ; **seul le speaker dont l'uid ==
   group[0] (coordinateur)** reconstruit `sonos_group`/`sonos_group_entities`
   et pose/efface les coordinateurs des membres (`:1034-1119, 1121-1130`),
   puis `topology_condition.notify_all()`. **[observé]**
4. `join_multi` : join **incrémentaux** + `wait_for_groups` après chaque
   (timeout `WAIT_FOR_GROUPS_TIMEOUT=30 s`, `:81, 1364-1406`), puis
   `zone_group_state.clear_cache()` (`:1405-1406`). `unjoin_multi` : ordre
   rejoints-puis-coordinateurs + attente groupe [[s]…]. **[observé]**
5. Refus client-side : join inter-foyers rejeté par comparaison locale de
   `household_id` (`media_player.py:951-958`, `join_different_household`) —
   pas d'appel cloud. **[observé]**

### 2.5 Ce que la VM doit en retenir pour son coordinateur

- Émettre un **NOTIFY ZGT complet** (payload `ZoneGroupState`) à chaque
  changement de topologie — la VM le fait (`device.py:303-309` `_props_zgt`,
  `emit_sync` après état, fix deadlock `c1825fd` `device.py:1756-1764`).
- Le payload doit rester **identique quel que soit le device interrogé**
  (même foyer) — la VM construit son ZGS depuis `self.members`
  (`device.py:214-238`), donc la cohérence foyer exige que chaque membre VM
  connaisse la même liste (voir gap §4.3-3 : ZGS du coordinateur périmé sur
  join initiateur).
- `VanishedDevices` : la VM émet un bloc vide (`templates.py:221-227`) —
  suffisant pour soco/HA (pas de device disparu à signaler).

---

## 3. Spécificité S2 / fw86 dans soco et HA — Q3

**Réponse : soco et HA ne contiennent AUCUNE logique de groupage
spécifique S2/fw86.** Le chemin de groupage est firmware-agnostique ; les
différences de génération apparaissent dans (a) le *format* des payloads et
(b) l'*acceptation* par le firmware (codes d'erreur), jamais dans des verbes
différents.

### 3.1 Preuves soco

- Grep `S2`/`muse`/`household`/version dans le chemin groupage : aucune
  branche comportementnelle. Les seules mentions : batterie Move « may only
  work on Sonos 'S2' systems » (`core.py:3223-3229`, hors groupage) ;
  discovery multi-foyers « split S1/S2 Sonos systems » (`discovery.py:303-306`,
  = plusieurs foyers sur un réseau, filtrage SSDP local `:186-214`).
  **[observé]**
- `data_structure_quirks.py` = quirks **DIDL-Lite des services musicaux**
  (protocolInfo Spotify/Amazon manquants, parentID manquant —
  `data_structure_quirks.py:21-52`), **rien au groupage**. **[observé]**
- Seul fallback de parsing lié à une version : « Compatibility fallback for pre-10.1 firmwares
  where a `ZoneGroups` element is not used » (`zonegroupstate.py:418-422`) —
  tolérance de *parsing* ZGS, pas de comportement de groupage. **[observé]**
- Les différences firmware se manifestent en **codes UPnP** levés en
  `SoCoUPnPException` (tables `UPNP_ERRORS` par service, ex. AVT
  `services.py:933-957`, AlarmClock 801 `services.py:794-801`) — soco ne
  spécialise pas le verbe selon la version. **[observé]**
- Commentaires d'honnêteté soco (le seul « seems to work » du chemin) :
  unjoin (`core.py:1860-1862`), partymode (`core.py:1834-1836`), stéréo sur
  speakers dissemblables (`core.py:1877-1878`). Aucune limitation S2.
  **[observé]**

### 3.2 Preuves HA

- `household_coordinator.py` = helper de **stockage** par foyer
  (poll local d'un soco au hasard du foyer, `:69-88`) — aucune API cloud.
  **[observé]**
- Distinction S1/S2 présente uniquement pour la **batterie** (« S1 firmware
  detected… battery info may update infrequently », `speaker.py:893-905`).
  **[observé]**
- Refus join inter-foyers = comparaison locale `household_id`
  (`media_player.py:951-958`). **[observé]**

### 3.3 Où vivent réellement les différences S2/fw86 pour sonosvm

1. **Format DeviceProperties S2** : 26 variables (ZoneName, Icon,
   Configuration, Invisible, …, SecureRegState, SettingsReplicationState,
   ChannelMapSet, HTSatChanMapSet, …) — forme S1 abolie (pas de
   RoomName/HouseholdID/ZoneUUID). GT capturé ZP120 fw86.10 (`GROUPING.md`
   §8.4, commit `c6565a5`). **Les devices réels construisent leurs attributs
   de pair depuis la NOTIFY DP du pair** : une VM en DP S1 était perçue
   « non enregistrée » (`SecureRegState="0"`, `ZoneName=""`) → join refusé
   (`device.py:311-319`). **[observé terrain]**
2. **Format ZGS v2** (S2 wire) : `templates.zone_group_state_xml_v2`
   (`templates.py:167-227`, attributs MinCompatibleVersion/BootSeq/etc. ;
   branche `sw_generation >= 2` `device.py:229-232`). **[observé]**
3. **Acceptation fw86** des verbes locaux : refus observés sur ZP120
   fw86.10 (`GROUPING.md` §8.5) : `SetAVTransportURI x-rincon:<VM>` → **501**
   (persistant) ; `x-rincon-queue:<VM>#0` → **714** ; `AddMember` → **800 →
   806** après fix DP ; `BCG` → **800** ; `DelegateGroupCoordinationTo` →
   **200** une fois (00:15:24) / 1034 / 402. Critères d'acceptation non
   tranchés (H1-H5 : contexte session cloud / handshake hwptp / identité
   source au-delà de l'IP — `JOIN_FLOW_RE.md` §8, `GROUPING_REFUSAL_RE.md`,
   `GROUPING_LOCAL_FW_RE.md` agent firmware). **[observé terrain + RE en cours]**
4. **Nuance importante** : ces refus concernent des **combinaisons
   verbe/direction/contexte précises** testées depuis la VM. Ils ne
   contredisent pas l'existence du mécanisme local (soco/HA prouvent qu'il
   fonctionne entre devices réels — c'est la ground truth de l'user), mais
   documentent un **gating d'acceptation fw86** sur les voies locales
   testées. Le 800 des 7 essais §6/§6bis porte sur les **verbes de handoff**
   (BGCAS/BCG/AddMember/RemoveMember) ; le 501/714 (§8.5) sur les URIs de
   join côté ZP120. **[déduit]**

---

## 4. Ce que sonosvm doit implémenter — Q4

Deux cas d'usage : **(a)** être un **membre local valide** qu'un vrai
coordinateur / HA / soco / MA peut grouper ; **(b)** être un **coordinateur
local** capable d'accepter + notifier des membres. État actuel croisé avec
`device.py`, `follow.py`, `events.py`, `templates.py`, tests.

### 4.1 VM en tant que MEMBRE (groupable)

| # | Exigence (ground truth soco/HA) | État VM | Preuve / gap |
|---|---|---|---|
| 1 | Accepter `SetAVTransportURI(x-rincon:<coord>)` sur `/MediaRenderer/AVTransport/Control` → état membre | ✅ | `device.py:1556-1572` (`_set_uri`), `:1574-1647` (`_join_remote`) — fix `f85b1e2` ; `tests/test_join_legacy.py` 11/11 |
| 2 | Adopter le gid du coordinateur (lecture ZGS coord) | ✅ | `device.py:1589-1626` (GetZoneGroupState lecture seule + dé-échappement `:1607-1614`) ; fallback gid minté `:1627-1628` |
| 3 | Miroir queue/état du coordinateur (réel : bus hwptp interne) | ✅ virtuel | `follow.py:77-183` (QueueFollower poll 2 s, FAIL_LIMIT 5 → promotion standalone `:145-154`) ; écart documenté `follow.py:1-40` |
| 4 | Accepter `BecomeGroupCoordinatorAndSource` / `BecomeGroupCoordinator` (push coordinateur) | ✅ | `device.py:472-475` → `_become_coordinator :1767-1837` (branche handoff délégué `:1786-1806`, signature observée 23/12 00:05) |
| 5 | Accepter `BecomeCoordinatorOfStandaloneGroup` (unjoin, no-op toléré) | ✅ | `device.py:470-471` → `_become_standalone :1746-1765` |
| 6 | GENA conforme : NOTIFY initial propertyset complet seq 0 + deltas ; format NTS propchange / X-SONOS-SERVICETYPE | ✅ | `events.py:25-89` ; fix format `2f5f091` (`GROUPING.md` §8.2) |
| 7 | DeviceProperties S2 26 variables (les pairs construisent leurs attrs depuis la NOTIFY DP) | ✅ | `device.py:311-329` ; commit `c6565a5` (`GROUPING.md` §8.4) |
| 8 | Miroir volume de groupe (GetGroupVolume coord → set local) | ✅ | `follow.py:160-179` ; triptyque Master+LF+RF `device.py:1678-1687` |
| 9 | **CurrentURI esclave nu** : après join local, le membre réel rapporte `CurrentURI = x-rincon:<coord>` (forme esclave — `snapshot.py:37`, détection HA `speaker.py:598-617` exige `startswith("x-rincon:")`) | ⚠️ écart | La VM pose `x-rincon-queue:<coord>#0` (`device.py:1637`) → son événement AVT ne déclenche **jamais** la détection précoce HA (le chemin ZGS fonctionne quand même). Amélioration : émettre la forme nue dans les props AVT post-join, garder la forme queue en interne pour le follower. **[déduit]** |

### 4.2 VM en tant que COORDINATEUR (accepter + notifier des membres)

| # | Exigence | État VM | Preuve / gap |
|---|---|---|---|
| 1 | Servir `GetZoneGroupState` (SOAP) + payload ZGS conforme (Coordinator/ID/membres/Satellite/VanishedDevices ; formats S1 et S2) | ✅ | `device.py:387-389` ; `zone_group_state() :214-238` ; `templates.py:101` (S1), `:167-227` (S2 + VanishedDevices `:221-227`) |
| 2 | Souscriptions GENA ZGT/GM/DP/AVT/RC + NOTIFY topologie complète | ✅ | `events.py` ; `_props_zgt :303-309` (ZoneGroupState/ZoneGroupName/ZoneGroupID/ZonePlayerUUIDsInGroup/MuseHouseholdId) ; `_props_gm :295-301` (GT 22/12 20:51) |
| 3 | `AddMember` (coordinateur invite) → push BGCAS au membre + MAJ membres + NOTIFY | ✅ | `device.py:411-413` → `_group_join :1689-1735` (localisation SSDP, POST BGCAS args complets `:1710-1722`, dédup `:1725-1730`, NOTIFY ZGT/GM) ; `tests/test_group_two_instances.py` |
| 4 | `RemoveMember` (coordinateur retire un membre) | ❌ **no-op** | `device.py:1743-1744` (`_group_leave` → `{}`). Réel : gm_impl a `RemoveMember`/`localRemoveMember` (`0x10bb6c80`/`0x10bb7028`, `JOIN_FLOW_RE.md` §5) + validations 800. Gap à combler (ou documenter comme simulation assumée). |
| 5 | `GroupRenderingControl` : Get/SetGroupVolume, Get/SetGroupMute, SetRelativeGroupVolume, SnapshotGroupVolume | ✅ | `device.py:761-777` (SCPD fw86.11, MED-3) |
| 6 | Répondre SOAP **puis** notifier (pas de deadlock réponse/ACK NOTIFY) | ✅ | `emit_sync` (`device.py:1756-1764, 1831-1836`, fix `c1825fd` — faim mutuelle observée 23/12 00:13:10) |
| 7 | Accepter BGCAS/BCG/BCOSG d'un coordinateur réel ou d'un flux app | ✅ | `device.py:470-475` (cf. §4.1-4/5) |
| 8 | Stéréo/bonded zones/satellites en tant que coordinateur (`AddBondedZones`/`RemoveBondedZones`/`AddHTSatellite`/`RemoveHTSatellite` avec effet d'état) | ❌ **ACK générique** | `device.py:948-958` : `{}` sans modélisation (« aucun GT observable »). Gap si la VM doit héberger une paire stéréo/des satellites. **[observé]** |
| 9 | **Ingestion GENA des pairs** (s'abonner aux NOTIFY des autres devices pour converger passivement) | ❌ | `GROUPING.md` §8.7 : « la VM ne s'abonne PAS aux pairs ni n'accepte leurs NOTIFY ». Conséquences : (i) en tant que membre, la VM poll le coord (QueueFollower) au lieu d'ingérer son ZGT ; (ii) en tant que coordinateur, elle ne peut pas vérifier passivement l'ingestion par les membres réels. Gap structurel. |
| 10 | **ZGS du coordinateur à jour après un join initiateur** (B fait `x-rincon:` vers A sans passer par A) | ❌ | `device.py:1578-1581` : « Le coord N'EST PAS notifié ». Sur vrai fw la convergence est interne/GENA inter-devices (§2.3) ; la VM n'a pas de canal interne → le ZGS de A reste à 1 membre après que B a rejoint (test_join_legacy ne vérifie que le ZGS de B). Le chemin AddMember (A invite B) maintient A correct (`_group_join` append `:1725-1730`). Gap VM↔VM sur la voie x-rincon:. |

### 4.3 Verbes/états/événements GENA exigés — récapitulatif

Pour être un **membre valide** aux yeux de soco/HA/MA (chemin local) :

- SOAP : `SetAVTransportURI(x-rincon:<coord>)` (join), `BCOSG` (unjoin),
  BGCAS/BCG (push coordinateur), `GetTransportInfo`/`GetPositionInfo`/
  `GetMediaInfo` (miroir), `GetGroupVolume` (volume groupe).
- GENA émis : AVTransport (CurrentCrossfadeMode, URI/TrackURI),
  ZoneGroupTopology (payload ZGS), GroupManagement (4 props),
  RenderingControl (LastChange triptyque Master/LF/RF — `events.py:109-131`).
- DP S2 conforme (NOTIFY 26 vars) pour que les pairs réels construisent leurs
  attrs de pair depuis la VM (`GROUPING.md` §8.4).

Pour être un **coordinateur valide** :

- SOAP : `GetZoneGroupState`, `GetZoneGroupAttributes`, `AddMember`/
  `RemoveMember` (GM), `GroupRenderingControl` complet, `SetAVTransportURI`
  (queue propre), BGCAS sortant vers les membres invités.
- GENA : même liste que membre + payload ZGS **identique foyer** + NOTIFY sur
  chaque changement d'état (topologie, volume de groupe).

---

## 5. Groupement VM↔VM et VM↔vrai — Q5

### 5.1 VM↔VM : les deux chemins fonctionnent en local

1. **Voie coordinateur-initiée** (AddMember → push BGCAS) :
   `tests/test_group_two_instances.py` — A invite B : ZGS 2 membres côté A et
   B, B sait que A coordonne, bootseq sync (±6 s), miroir PLAYING + résolution
   de track (`TrackURI`), suivi d'avancement de track, BCOSG → délégation
   (`DelegatedGroupCoordinatorID`), re-add sans doublon (dédup), promotion
   standalone de B après mort du coord. **[observé test]**
2. **Voie joiner-initiée** (`x-rincon:`) : `tests/test_join_legacy.py` 11/11 —
   B rejoint A : acceptation, ZGS B à 2 membres, adoption du gid de A,
   `CurrentURI = x-rincon-queue:A#0`, miroir PLAYING via follower, BCOSG
   cleanup. **[observé test]**
3. **Asymétrie connue** : sur la voie 2, le ZGS de A (coordinateur) n'est pas
   mis à jour (pas de verbe B→A, pas de canal interne VM — §4.2-10). Sur vrai
   fw, A convergerait (§2.3) ; un client soco lisant le ZGS de A le verrait
   périmé sur une VM. Gap VM↔VM à documenter/combler (options : la VM-B
   pousse une notification vers A — non fidèle au protocole réel ; ou A
   re-poll B — non plus ; ou ingestion GENA §4.2-9 — la voie fidèle).

### 5.2 VM↔vrai : ce qui marche, ce qui coince

| Direction | État | Preuve |
|---|---|---|
| Client local (soco/HA/MA) → VM : join `x-rincon:`, GENA, DP | ✅ | fix `f85b1e2` (MA 23:48 : x-rincon: reçu et maintenant traité) ; SUBSCRIBE ×7 services → 200 (`GROUPING.md` §6ter) ; GENA/DP conformes (`2f5f091`, `c6565a5`) |
| Coordinateur réel → VM (membre) : push BGCAS | ✅ accepté | BGCAS POSTé par ZP120 sur :1843 mTLS observé 23/12 00:03-00:05 ; VM implémente les deux branches (`device.py:1786-1821`) |
| VM coordinateur → membre réel : `AddMember`/BGCAS | ❌ refus fw86 | 800 → 806 après fix DP (`GROUPING.md` §8.5) ; critères H1-H5 non tranchés (RE en cours) |
| VM → vrai device : joiner-side `x-rincon:`/`x-rincon-queue:` | ❌ refus fw86 | 501 / 714 persistants (`GROUPING.md` §8.5) |
| Devices réels ingèrent la topologie VM (GENA NOTIFY GM/DP/ZGT) | ✅ partiel | ZP120+Era ingèrent le groupe VM dans leur ZGS, NOTIFY ACK 200 (`GROUPING.md` §8.3) — **mais n'entrent pas membres** (« l'adhésion membre non » §8.3) |
| Délégation `DelegateGroupCoordinationTo` | ⚠️ fragile | 200 une fois (00:15:24) puis 1034/402 — recette non rejouable (`GROUPING.md` §8.5) |

### 5.3 Ce qui coince côté coordinateur réel (notification/topologie)

1. **Gating d'acceptation fw86** sur les verbes locaux (501/714/800/806) :
   critères non isolés (contexte session cloud ? handshake hwptp ? identité
   source ?) — `JOIN_FLOW_RE.md` §8 H1-H5, `GROUPING_REFUSAL_RE.md`,
   `GROUPING_LOCAL_FW_RE.md` (agent firmware). **[RE en cours]**
2. **Asymétrie GENA** : la VM n'ingère pas les NOTIFY des pairs (§4.2-9) →
   convergence unilatérale (la VM émet, les réels ingèrent une partie, la VM ne
   reçoit/expire rien des réels).
3. **Adhésion membre vs ingestion topologie** : les réels ingèrent la
   topologie VM (§8.3) mais le join effectif exige le contexte que le SOAP
   brut local ne porte pas (§8.6 : « l'adhésion membre semble exiger un
   contexte de session absent du SOAP brut local ») — à recouper avec la RE
   firmware.
4. **Bit `isRegistered`** (ajout app = cloud, `GROUPING.md` §7/ADD_FLOW) :
   statut cloud de la VM inconnu (`GROUPING.md` §8.8-bis) — hypothèse H1
   toujours vivante pour les refus.

### 5.4 Contraste chemins (app/cloud vs local) — inchangé, renvoyé

Le chemin **app** reste documenté tel quel (`JOIN_FLOW_RE.md` §1-2, §5, verdict
corrigé 23/12 en note) : app → muse REST (`createGroup`/
`modifyGroupMembers`/`setGroupMembers`, `households/{hhId}/groups/...`) →
coordinateur orchestre → POST BGCAS à chaque membre → validation contexte →
GENA ZGT+GM. Le chemin **local** (soco/HA/MA, ce doc) aboutit au **même
contrat device** : état membre + convergence `ZoneGroupState` + NOTIFY GENA.
Les deux aboutissent au même ZGS ; seuls l'orchestrateur (cloud vs client LAN)
et le verbe d'entrée (BGCAS push coordinateur vs `x-rincon:` côté joiner)
diffèrent. **[déduit]**

---

## 6. Gaps honnêtes et points ouverts

1. **`GROUPING_LOCAL_FW_RE.md`** (agent firmware) : critères exacts
   d'acceptation fw86 (501/714/800/806/1034/402), mécanisme interne de
   propagation coordinateur (protocole node / hwptp), validation « Clone »
   BGCAS. Ce doc ne les préjuge pas.
2. **RemoveMember VM** : no-op (`device.py:1743-1744`) — à implémenter ou
   documenter comme simulation assumée (cf. JOIN_FLOW_RE R2 : option « faire
   rejeter en 800 pour coller au fw » — à arbitrer user).
3. **ZGS coordinateur périmé sur join initiateur** (VM↔VM voie x-rincon:) —
   gap de fidélité topologie (§5.1-3).
4. **Ingestion GENA entrante** (VM ne s'abonne pas aux pairs) — gap
   structurel de convergence bidirectionnelle (`GROUPING.md` §8.7).
5. **Stéréo/bonded/satellites non modélisés** (`device.py:948-958` ACK
   générique) — suffisant pour un ACK conforme, insuffisant pour héberger une
   paire stéréo.
6. **CurrentURI esclave nu** post-join (§4.1-9) — écart HA-détection
   précoce ; le chemin ZGS compense.
7. **hwptp transport** non capturé : le miroir queue/état de la VM est un
   équivalent **poll-based** documenté (`follow.py:1-40`), pas le bus réel.
8. **`zone_player_uui_ds_in_group`** (HA `speaker.py:1028`) : attribut
   événement jamais set par soco 0.32.6 (grep : seule occurrence = le
   `getattr` lui-même) → HA utilise toujours le fallback poll-cache. Non
   bloquant pour la VM. **[observé]**

---

## Annexe A — Table de citations soco (fichier:ligne)

| Sujet | Citation |
|---|---|
| join (verbe/cible/args) | `core.py:1844-1855` |
| unjoin (BCOSG) | `core.py:1857-1870` |
| partymode | `core.py:1827-1842` |
| create_stereo_pair / AddBondedZones | `core.py:1872-1893` |
| separate_stereo_pair / RemoveBondedZones | `core.py:1895-1906` |
| AddHTSatellite / satellite mapping | `core.py:1908-1941` |
| RemoveHTSatellite | `core.py:1943-1956` |
| only_on_soundbars guard | `core.py:178-190` |
| household_id = GetHouseholdID local | `core.py:482-493` |
| zone_group_state property (clé foyer) | `core.py:1780-1786` |
| is_visible / is_bridge / is_coordinator / is_satellite | `core.py:496-545` |
| x-rincon-queue (play_queue) | `core.py:804` |
| switch_to_line_in (x-rincon-stream) | `core.py:1958-1976` |
| batterie S2 (hors groupage) | `core.py:3223-3229` |
| SoCo(ip, port=1400) / base_url | `core.py:359, 422` |
| Service base (base_url/control/scpd/event) | `services.py:99-150` |
| send_command (POST local) | `services.py:434` |
| subscribe() service | `services.py:591-627` |
| _update_cache_on_event (hook doc) | `services.py:629-644` |
| ZoneGroupTopology._update_cache_on_event → ZGS | `services.py:822-845` |
| GroupManagement déclaré, inutilisé | `services.py:848-849` |
| AVTransport control_url | `services.py:923-958` |
| GroupRenderingControl | `services.py:971-979` |
| volume/mute groupe (coord) | `groups.py:129-167` |
| ZGS docstring (2 sources, identique foyer) | `zonegroupstate.py:1-62` |
| POLLING_CACHE_TIMEOUT=5 | `zonegroupstate.py:78` |
| XSLT normalisation | `zonegroupstate.py:90-103` |
| poll (SOAP + cache + satellite parent + 501 fallback) | `zonegroupstate.py:192-266` |
| update_zgs_by_event_default (ZGT fallback) | `zonegroupstate.py:302-310` |
| process_payload (dédup) | `zonegroupstate.py:330-356` |
| parse_zone_group_member (Invisible→visible) | `zonegroupstate.py:358-411` |
| update_soco_instances (Coordinator/Satellite/Bridge) | `zonegroupstate.py:413-455` |
| parse_event_xml (propertyset→variables) | `events_base.py:66-164` |
| SUBSCRIBE (Callback/NT/TIMEOUT, sid, add_subscription) | `events_base.py:445-479` |
| X-RINCON-HOUSEHOLD (SSDP local) | `discovery.py:186, 192` |
| « split S1/S2 » (multi-foyers) | `discovery.py:303-306` |
| famille URI x-rincon (slave zone) | `snapshot.py:34-37` |
| quirks = DIDL musical uniquement | `data_structure_quirks.py:21-52` |

## Annexe B — Table de citations HA (fichier:ligne)

| Sujet | Citation |
|---|---|
| SUBSCRIPTION_SERVICES (6 services, PAS GM) | `speaker.py:86-93` |
| WAIT_FOR_GROUPS_TIMEOUT=30 / UNJOIN_SERVICE_TIMEOUT=0.1 | `speaker.py:81` ; `media_player.py:76` |
| souscription ZGT partagée + cache household_id | `__init__.py:311-317` |
| dispatch événements par service | `speaker.py:517-541, 1448-1455` |
| détection coord précoce via AVT x-rincon: | `speaker.py:591-617` |
| S1 = batterie seulement | `speaker.py:893-905` |
| async_update_groups (VanishedDevices) | `speaker.py:978-1005` ; raisons `:94` |
| create_update_groups_coro (group[0] seul + notify) | `speaker.py:1007-1132` |
| join (soco.join sur chaque cible) | `speaker.py:1147-1163` |
| join_multi (incrémental + wait) | `speaker.py:1165-1187` |
| unjoin / unjoin_multi (ordre) | `speaker.py:1189-1194, 1196-1220` |
| wait_for_groups + clear_cache | `speaker.py:1364-1406` |
| async_join_players (refus inter-foyers local) | `media_player.py:929-966` |
| async_unjoin_player (coalescence) | `media_player.py:969-1009` |
| household_coordinator = stockage local | `household_coordinator.py:21-104` |

## Annexe C — Croisement implémentation sonosvm (fichier:ligne)

| Sujet | Citation VM |
|---|---|
| _set_uri (détection x-rincon: nu) | `device.py:1556-1572` |
| _join_remote (membre, gid coord lecture seule, follower) | `device.py:1574-1647` |
| _group_join (AddMember coord → push BGCAS) | `device.py:1689-1735` |
| _group_leave (no-op — gap) | `device.py:1743-1744` |
| _become_standalone (BCOSG, emit_sync) | `device.py:1746-1765` |
| _become_coordinator (BGCAS/BCG, branche handoff) | `device.py:1767-1837` |
| dispatch ZGT/GM/AVT/DP | `device.py:387-420, 422-475, 903-959` |
| GetHouseholdID local | `device.py:911-916` |
| AddBondedZones et al. = ACK générique (gap) | `device.py:948-958` |
| GroupRenderingControl complet | `device.py:761-777` |
| ZGS builder S1/S2 + VanishedDevices | `device.py:214-238` ; `templates.py:101, 167-227` |
| props GM/ZGT/AVT | `device.py:241-309` |
| DP S2 26 vars | `device.py:311-329` |
| EventManager (NOTIFY seq 0 + deltas, RC LastChange) | `events.py:25-131` |
| QueueFollower (poll, promotion, volume) | `follow.py:77-183` |
| tests join legacy / group two instances | `tests/test_join_legacy.py` ; `tests/test_group_two_instances.py` |