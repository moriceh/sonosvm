# API_V1.md — Schéma REST `/api/v1` et protocole WS du donateur fw 86 (binaire fw86.0-67170)

> **Sources** : analyse statique de `anacapad.orig` (13,7 Mo, md5 `5a8a347c`, fw 86.0-67170-dev-secbuild-20250717)
> + capture live Era 100 fw 97.1-80312 (PROTOCOL.md §761-846) + ground-truth sonosvm `.214`.
> **Méthode** : désassemblage PPC32 BE (ppcdec), scan de matérialisations de chaînes
> (addis+addi appariement lâche), tables de registres, vtables. Binaire **non fiable** —
> static analysis only. adresses = VA fichier (file_offset + 0x10000000).
> **Convention ppcdec** : la cible affichée pour `bl` est systématiquement +4 par rapport
> à la vraie cible (cible = VA_bl + sext(w & 0x03FFFFFC)).

---

## 1. Table des routes REST

### 1.1 Structure des enregistrements

La table de routes commence à **0x10B62014**. Chaque enregistrement fait **24 octets**
(6 mots × 4 B) :

| offset | taille | contenu |
|--------|--------|---------|
| +0x00 | 4 | **stub** : `0x100C3844` = GET, `0x100C382C` = PUT |
| +0x04 | 4 | `0x00000000` (réservé) |
| +0x08 | 4 | **pointeur triplet** → chaîne `'param,namespace,command[,param2]'` |
| +0x0C | 4 | **pointeur chemin** → chaîne URL `'households/{householdId}/...'` |
| +0x10 | 4 | **flags** (voir §1.3) |
| +0x14 | 4 | **extra** (compteur d'arguments, souvent 0) |

Espacement entre enregistrements : **0x18 = 24 octets**. Total : **425 enregistrements**
(423 cohérents + 2 avec appariement sémantique incorrect — voir §1.4).

### 1.2 Stubs et dispatcher

- **Stub GET** `0x100C3844` : charge `r8 = 0`, test `cmplwi r6, 0` → si `r6 == 0` retourne
  NULL, sinon tail-call vers le dispatcher.
- **Stub PUT** `0x100C382C` : charge `r8 = 1`, même logique.
- **Dispatcher** `0x100C3090` : frame pile ~17 Ko, appelle la PLT `0x10D26E00` pour
  construire les tampons de commande, résout le triplet en commande interne (mécanisme
  de résolution du namespace `'info'` non identifié — voir §10).

### 1.3 Flags (4 octets, décodage partiel)

Exemples observés :

| flags | routes | interpretation probable |
|-------|--------|------------------------|
| `0x21000101` | `/info` (GET) | auth=2, type=1, catégorie=1, méthode=1 |
| `0x20011102` | homeTheater, management | auth=2, type=1, catégorie=0x11, méthode=2 |
| `0x20000102` | playback, groups | auth=2, type=0, catégorie=1, méthode=2 |
| `0x20031101` | settings/protected | auth=2, type=3, catégorie=0x11, méthode=1 |

L'octet 0x2x semble indiquer « route protégée » ; l'octet 0x20 « route publique ».
Décodage complet non confirmé.

### 1.4 Anomalies d'appariement

40 enregistrements sur 425 présentent un triplet dont le namespace ne correspond pas au
chemin (ex. `0x10B6205C` : triplet `householdId,history,clearHistory` + chemin
`players/{playerId}/homeTheater`). Ces enregistrements sont probablement des entrées
héritées ou des redirections. L'enregistrement `/info` **cohérent** est à `0x10B6235C` :

```
0x10B6235C  GET  'playerId,info,getInfo'  'households/{householdId}/players/{playerId}/info'
            flags=0x21000101  extra=0
```

Un second enregistrement `/info` existe à `0x10B62344` (forme courte `players/{playerId}/info`)
mais son triplet (`householdId,households,setLocation`) est incohérent — probablement une
entrée résiduelle.

### 1.5 Routes principales (extrait)

| méthode | chemin | triplet | record |
|---------|--------|---------|--------|
| GET | `households/{HHID}/players/{PID}/info` | `playerId,info,getInfo` | `0x10B6235C` |
| GET | `households/{HHID}/history` | `householdId,history,getHistory` | `0x10B62014` |
| GET/PUT | `households/{HHID}/groups/{GID}/playback` | `groupId,playback,...` | `0x10B628xx` |
| GET | `households/{HHID}/settings/protected/{setting}` | `householdId,settings,getProtectedSettings,setting` | `0x10B635EC` |
| GET | `households/{HHID}/settings/protectedAdmin/{setting}` | `householdId,settings,getProtectedAdminSettings,setting` | `0x10B63604` |
| GET | `households/{HHID}/settings/protectedAdmin` | `householdId,settings,getProtectedAdminSettings,setting` | `0x10B6361C` |
| GET | `households/{HHID}/settings/public` | `householdId,settings,getPublicSettings` | `0x10B635D4` |
| GET | `households/{HHID}/players/{PID}/settings/player` | `playerId,settings,getPlayerSettings` | `0x10B633C4` |
| PUT | `households/{HHID}/players/{PID}/settings/player` | `playerId,settings,setPlayerSettings` | `0x10B6340C` |
| GET | `households/{HHID}/players/{PID}/homeTheater` | `playerId,homeTheater,...` | `0x10B62074` |
| PUT | `households/{HHID}/players/{PID}/management/factoryReset` | `playerId,management,factoryReset` | `0x10B6247C` |

> ⚠️ **Couverture VM** : seules 4 familles REST sont servies (info, façade
> upnp*, registration, transfer — MED-6) ; le delta global reste ouvert (HIGH-3
> PARTIEL, FINAL_REVIEW_ENDPOINTS.md), le reste → 404.

La table complète (425 entrées) était dans `/tmp/anacapad_re/routerecords.txt`
(/tmp **VOLATILE** — peut avoir disparu ; extraction **partielle** : la route
transfer @0xb65be4 y avait MANQUÉE, fenêtre de scan insuffisante — source
autoritative = table de routes fw86.0-67170 ~0xb64000 du binaire .orig).
(format : `va\tmethode\ttriplet\tchemin\tflags\textra`).

---

## 2. Schéma `/info` — résolution fw 86

### 2.1 Résumé

GET `/api/v1/players/{playerId}/info` retourne un objet **`discoveryInfo`** (wrapper)
contenant un objet **`device`** imbriqué de type **`deviceInfo`**. Le schéma **plat**
(36 clés, builder `0x10735C50`) est du **code mort** (vtable orpheline `0x10BFFBC0`,
zéro référence ; noms de clés incohérents avec le schéma fw 86 : `playerId`/`serial`/
`swVersion` au lieu de `id`/`serialNumber`/`softwareVersion`).

Cette structure est **identique** à la capture Era fw 97 (PROTOCOL.md:761-846) :
wrapper `discoveryInfo` + objet `device` imbriqué `deviceInfo`. La contradiction
documentée dans PROTOCOL.md:770 (schéma plat vs imbriqué) est **résolue** par le
binaire fw 86 : le schéma imbriqué est le seul valide.

### 2.2 Builder discoveryInfo — `0x10745D7C`

Point d'entrée du builder : `0x10745D7C` (tail : `0x10745D78`).
Vtable disc : `0x10C00028` = `[0x10744984, 0x1074459C, 0x10745FF0(thunk), 0x10745D78(entry), 0x107455BC]`.
6 sites de construction de la vtable : `0x106E7988`, `0x107445C8`, `0x107449B0`,
`0x10744DA0`, `0x10744EA0`, `0x1081A574`.

Constructeur disc : `0x10744D84` (alloue 92 octets via `0x107A78D8`, stocke vtable
`0x10C00028` à `obj[0]`, initialise `obj+8` via `0x1073D58C`, zero `[452]/[456]/[460]/[464]`).
Appelants : `0x106E7F2C` (dans `f106E7EF4`), `0x10810C90` (dans `f10810C5C`),
`0x1081A518` (dans `f1081A448`).

Populateur : `0x1074526C` (pas de chaînes ; appelle `0x1073F5F0`, `0x107444AC`×4,
`0x108B221C`×7, `0x108A3F90`×5). Appelants : `0x106E8354`, `0x107455E4` (dans
`f107455C0`), `0x1081A568`.

### 2.3 Wrapper `discoveryInfo` — 10 champs

| # | clé JSON | adresse chaîne | condition (offsets view) | setter | type |
|---|----------|---------------|--------------------------|--------|------|
| 1 | `_objectType` | `0x10B8612C` | gadget sur `view[4]` → idx 92 → `'discoveryInfo'` | — | string (registre) |
| 2 | `playerId` | `0x10B7FD20` | check `0x107A7BF8(view+508)==0` && `view[508]!=0` ; valeur `r5=view[508]` | `0x1055C160` | string |
| 3 | `householdId` | `0x10BDA090` | chaîne `[452]/[456]` ; valeur `r5=view[456]` | `0x1055C160` | string |
| 4 | `locationId` | `0x10BDA09C` | chaîne `[480]/[484]` ; valeur `r5=view[484]` | `0x1055C160` | string |
| 5 | `restUrl` | `0x10C0003C` | chaîne `[588]/[592]/[596]` ; valeur `r5=view[592]` | `0x1055C160` | string |
| 6 | `allowGuestAccess` | `0x10C0005C` | chaîne `[616]/[617]` ; valeur `view[617]` | `0x1055BDD0` | bool |
| 7 | `credentialTypeAllowed` | `0x10C00044` | via `0x1070F078(view[620])` / `0x1070F064(view[620])` ; écrit à `0x10745F5C-0x10745F80` | `0x1055C160` | string |
| 8 | `groupId` | `0x10BB7C18` | chaîne `[532]/[536]/[540]` ; valeur `r5=view[536]` | `0x1055C160` | string |
| 9 | `websocketUrl` | `0x10BF8478` | chaîne `[560]/[564]/[568]` ; valeur `r5=view[564]` | `0x1055C160` | string |
| 10 | `device` | `0x10C1A240` | conditionnel : check `0x1073E6B8(view+8)==0` à `0x10745DD0` ; entre sous-objet via `0x1055BD60` à `0x10745FC4`, remplit via `bl 0x1073E6CC(out, view+8, r28)` à `0x10745FE0`, ferme via `0x1055B584` à `0x10745FE8`, saute à `0x10745DE0` | — | objet imbriqué |

**Note** : `deviceId` n'est **pas** écrit par le builder fw 86 (8 sites d'écriture de
`'deviceId'@0x10B8BEC0` : `0x10737354`, `0x107399CC`, `0x1076F418`, `0x107700C4`,
`0x10772170`, `0x10772AF0`, `0x10779618`, `0x107DF830` — aucun dans le builder disc).
La capture Era fw 97 **ajoute** `deviceId` au wrapper → évolution du schéma entre fw 86 et fw 97.

### 2.4 Objet `device` imbriqué (deviceInfo) — 19 clés

Sous-builder : `0x1073E6C8` (thunk vtable `0x1073EC38` ; appel récursif à `0x1073EC54`).
Vtable deviceInfo : `0x10BFFF20` = `[0x101C747C, 0x101CA1DC, 0x1073EC38, 0x1073E6B4, 0x1073FCB8]`
+ chaînes inline `'quarantineReasons'@0x10BFFF34`, `'softwareVersion'@0x10BFFF48`,
`'vanishReason'@0x10BFFF58`. **Zéro référence** (vtable orpheline — le sous-objet est
construit par appel direct, pas via vtable).

Sous-objet à `input+252` : check `0x1077C944`, entrée clé via `0x1055BD60` à `0x1073EB94`,
remplissage `0x1077C96C(out, input+252, ctx)`, fermeture `0x1055B584`.

| # | clé JSON | adresse chaîne | instruction | source (offset device) | setter | type |
|---|----------|---------------|-------------|------------------------|--------|------|
| 1 | `_objectType` | `0x10B8612C` | gadget sur `input[4]` → idx 83/84 → `'deviceInfo'` | — | — | string (registre) |
| 2 | `id` | `0x10BA1728` | `0x1073E738-0x1073E73C` | `input[8]` | `0x1055C160` | string |
| 3 | `deviceFeatures` | `0x10BFFC1C` | `0x1073E7D8` | tableau depuis `input[184]` ; helpers elem `0x1074D518`/`0x1074D528` (écrivent `_objectType='feature'` via gadget) | `0x1055BCF4`/`0x1055BCF8` (array start), `0x1055B520`/`0x1055B588` (array end) | array[obj] |
| 4 | `quarantineReasons` | `0x10BFFF34` | `0x1073E910` | `0x1073E910` ; helper `0x107A8C04`/`0x107A8BF0`, writer `0x1055C0AC` | array writer | array[string] |
| 5 | `color` | `0x10C941BC` | `0x1073E9D0` | `[32/40/60]` ; valeur `[148]` | `0x1055C160` | string |
| 6 | `capabilities` | `0x10BFFC0C` | `0x1073E9F4` | tableau depuis `input[172]` ; helper elem `0x1070EE64` | array writer | array[string] |
| 7 | `primaryDeviceId` | `0x10BFFC84` | `0x1073EA68` | — | `0x1055C160` | string |
| 8 | `serialNumber` | `0x10B7E0B0` | `0x1073EA88` | — | `0x1055C160` | string |
| 9 | `model` | `0x10C13FB8` | `0x1073EAA8` | — | `0x1055C160` | string |
| 10 | `modelDisplayName` | `0x10B9498C` | `0x1073EAC8` | — | `0x1055C160` | string |
| 11 | `softwareVersion` | `0x10BFFF48` | `0x1073EAE8` | — | `0x1055C160` | string |
| 12 | `hwVersion` | `0x10BE3588` | `0x1073EB08` | — | `0x1055C160` | string |
| 13 | `swGen` | `0x10BFFC3C` | `0x1073EB28` | — | `0x1055BE5C` | int |
| 14 | `apiVersion` | `0x10BFBED8` | `0x1073EB48` | — | `0x1055C160` | string |
| 15 | `minApiVersion` | `0x10BE71A0` | `0x1073EB68` | — | `0x1055C160` | string |
| 16 | `versions` | `0x10B7EF04` | `0x1073EB88-0x1073EB90` (addis r4,r0,0x10B8 + addi r4,r4,-4348 → 0x10B80000-0x10FC = **0x10B7EF04**) | sous-objet : entrée `0x1055BD60` à `0x1073EB94`, remplissage `0x1077C96C`, fermeture `0x1055B584` | — | objet imbriqué |
| 17 | `name` | `0x10CB8E24` | `0x1073EBC4` | `input[312]` | `0x1055C160` | string |
| 18 | `websocketUrl` | `0x10BF8478` | `0x1073EBE4` | `input[340]` | `0x1055C160` | string |
| 19 | `vanishReason` | `0x10BFFF58` | `0x1073EC20` (clé queue) | check `0x107A9114(input[440])` | `0x1055C160` | string (conditionnel) |

**Note** : `deviceId` n'est **pas** dans le sous-builder fw 86 (cf. §2.3). La capture
Era fw 97 l'ajoute → évolution post-86.

### 2.5 Sous-objet `versions` — builder `0x1077C96C`

Check d'entrée : `0x1077C944`. Le builder écrit :

| # | clé | adresse chaîne | instruction | type |
|---|-----|---------------|-------------|------|
| 1 | `_objectType` | `0x10B8612C` | `0x1077C9AC` — gadget sur `device[252][4]` → idx 231 → `'sdkVersions'` | string (registre) |
| 2 | `controlAPI` | `0x10C02480` | `0x1077C9C4` (+ sites `0x107C4C20`, `0x107C5308`, `0x1083D6B8`) | array[string] |
| 3 | `trueplaySDK` | `0x10C0248C` | `0x1077CA4C` | array[string] |
| 4 | `audioTxProtocol` | `0x10C02498` | `0x1077CAD4` | array[int] |
| 5 | `htAudioTxProtocol` | `0x10C024A8` | `0x1077CB28` | array[int] |

**Structure JSON** (fw 86, d'après le binaire) :

```json
"versions": {
  "_objectType": "sdkVersions",
  "controlAPI": ["3.7.3", "1.54.1"],
  "trueplaySDK": ["6"],
  "audioTxProtocol": [3],
  "htAudioTxProtocol": [7]
}
```

**Divergence avec la capture Era fw 97** : PROTOCOL.md:806 note `versions: {sdkVersions:
controlAPI [...]}` — notation ambiguë. Le binaire fw 86 écrit `_objectType='sdkVersions'`
+ les 4 tableaux **au même niveau** dans le sous-objet `versions`, pas de clé `sdkVersions`
imbriquée. La notation Era signifie probablement `{_objectType: 'sdkVersions', controlAPI: [...]}`
(shorthand) ou reflète une nesting fw 97 ajouté. **À confirmer** par capture fw 86 live.

**Valeurs fw 86 — GT live .214 (revue 22/12 20:49, ENDPOINT_LIVE_REVIEW.md:165,233)** :
le binaire ne contient pas les valeurs concrètes des tableaux (peuplées
dynamiquement). Le vrai ZP120 .214 (fw 86.10) émet les **4 clés** :
`controlAPI ["1.54.1"]`, `trueplaySDK ["6"]`, `audioTxProtocol [3]`,
`htAudioTxProtocol [7]` (ère fw97 : controlAPI `["1.54.1","3.7.3"]`) ; la VM
aligne les 4 (shape == réel ZP prouvé). L'ancienne mention « 3 clés absentes
chez .214 » provenait d'une capture partielle — corrigée 22/12.

### 2.6 Code mort — builder plat `0x10735C50`

Vtable plate : `0x10BFFBC0` = `[0x0, 0x10734250, 0x107345E8, 0x10736334(thunk), 0x10735C4C(entry), 0x10737174]`
+ chaînes inline `'isCoordinator'`, `'isVisible'`, `'isSatellite'`, `'isSecure'`,
`'capabilities'`, `'deviceFeatures'`, `'bootSequenceId'`, `'swGen'`. **Zéro référence**
(vtable orpheline). Le builder plat écrit 36 clés (sonosId, anacapaUptimeSeconds,
apiVersion, bootSequenceId, capabilities, color, deviceFeatures, dhcpMac, groupId,
groupName, householdLocationId, hwVersion, ipAddr, isCoordinator, isSatellite, isSecure,
isVisible, minApiVersion, model, modelDisplayName, museHouseholdId, museHouseholdName,
networkIPAddress, networkMask, port, primaryDeviceId, playerId, roomName, serial,
sessionId, swGen, swVersion, systemUptimeSeconds, versions, _objectType). Noms de clés
incohérents avec fw 86 (`playerId`/`serial`/`swVersion` ≠ `id`/`serialNumber`/
`softwareVersion`) → **code mort hérité** d'une version antérieure.

---

## 3. Mécanique du registre `_objectType`

### 3.1 Table de slots

**Table** : `0x10C0571C` — 311 entrées × 4 octets, chacune un pointeur vers une chaîne
de nom dans la liste alphabétique des noms du registre (`0x10C049xx`–`0x10C057xx`).
Slot 0 = `'none'@0x10B974A0`.

### 3.2 Gadgets

- **`0x107A79E4`** : `lwz r3, 4(r3) ; blr` — lit l'index de type à `obj[4]`.
- **`0x107A754C`** : conversion index → nom : `cmpli r3, 311` ; base `0x10C0571C` ;
  `rlwinm r3, r3, 2` ; `lwzx` ; fallback `''@0x10B59FC0` si index ≥ 311.

### 3.3 Constructeur de base

**`0x107A78D8`** : `stw r4, 4(r3)` — stocke l'index de type à `obj[4]` (r4 = index).
+ écriture provisionnelle à `obj[0]` (écrasée par les appelants).

### 3.4 Indices de type confirmés

| type | index | note |
|------|-------|------|
| `'none'` | 0 | fallback |
| `'deviceInfo'` | 83 | doublon à 84 |
| `'discoveryInfo'` | 92 | |
| `'sdkVersions'` | 231 | |
| `'protectedSettings'` | 211 | |
| `'protectedAdminSettings'` | 210 | |
| `'feature'` | — | `@0x10C04DF0` (liste noms) |

### 3.5 Sites d'instanciation

- **idx 92** (discoveryInfo) : `0x102BF4C4`, `0x102BF548`, `0x10459200`, `0x1053663C`,
  `0x10744D8C`, `0x109A2088`, `0x109A2158`, `0x109A2734`, `0x109A2804`, `0x10B15300`.
- **idx 84** (deviceInfo) : 11 sites (`0x100FB664`, `0x1011119C`, `0x10287E5C`,
  `0x102C3780`, `0x103132A4`, `0x103140D8`, `0x104EE788`, `0x105FD41C`, `0x105FD444`,
  `0x10706178`, `0x109ECE3C`), majoritairement via `0x108A4C88`.

### 3.5 Setters JSON

| setter | adresse | type |
|--------|---------|------|
| string | `0x1055C160` | chaîne |
| bool | `0x1055BDD0` | booléen |
| int | `0x1055BE5C` | entier 32 bits |
| array start | `0x1055BCF4` / `0x1055BCF8` | début tableau |
| array end | `0x1055B520` / `0x1055B588` | fin tableau |
| sub-object enter | `0x1055BD60(out, key)` | entrée sous-objet |
| sub-object exit | `0x1055B584(out)` | sortie sous-objet |
| autre | `0x1055C158`, `0x1055B47C` | divers |

---

## 4. Protocole WebSocket

### 4.1 Enveloppe de réponse — builder `0x106F4B98`

Trame de **4480 octets**. Clés d'enveloppe :

| clé | type | note |
|-----|------|------|
| `success` | bool | toujours présent dans les ACK |
| `cmdId` | string/number | identifiant de commande |
| `errorCode` | conditionnel | présent en cas d'erreur |
| `responseFailed` | conditionnel | présent en cas d'échec |
| paire de session | dynamique | sessionId/householdId ou groupId |

Format de trame : `'%s%c%s%s'@0x10BFBF0C` + `'muse'` + `'Commands'@0x10BFBF18`.
Sender : `0x106F4EB0`.

### 4.2 Parseur entrant — `0x106FC600`

Clés reconnues dans les messages entrants : `sessionId`, `householdId`, `groupId`,
`cmdId`, `command`, `apiVersion`, `namespace`.

### 4.3 Wire muse

Le protocole muse utilise un encodage binaire avec un préfixe de longueur **varint**
(preuve décodeur `0x10AF8C7C`→`0x10AF8CFC` : lecteur déplié `andi. 0x80` + `rlwinm`
0/7/14/21 ; encodeur `0x10AF9EC8`→`0x10AF9EDC` : classes `cmpldi 0x7f`/`0x3fff`).
**Format wire = protobuf standard** (tag varint `(fn<<3)|wt`, wt ∈ {0,2}, longueurs
varint). La mention « pré-réservation 2 octets » = mouline de buffer encodeur, pas le wire.

### 4.4 Handlers settings (WS)

| handler | adresse | note |
|---------|---------|------|
| `getProtectedSettings` | `0x106CE7CC` → `0x106CE6CC` | |
| `getProtectedAdminSettings` | `0x106CE96C` → `0x106CE82C` | |
| `getPublicSettings` | `0x106CE5E0` | |
| sérialiseur settings | `0x106EADA8` | |
| validateur clé API | `0x10737240` | |
| builder wwwAuthenticate | `0x10752138` | |

### 4.5 Chaîne de validation clé API

- Dispatcher `0x100C3780` : `bl 0x1070171C` (validation).
- Échec : `'Invalid api key'` → HTTP 400 à `0x100C37A4` via `0x100C2924`.
- Code erreur : `ERROR_API_KEY_VALIDATION_FAILED@0x10C045B4`.
- **fw ≥ 97 valide la clé API** ; le donateur fw 86 (binaire fw86.0-67170) est **antérieur** à cette
  validation → sonosvm répond 200 quelle que soit la clé.

---

## 5. Endpoints d'enregistrement

### 5.1 Chaînes

| chaîne | adresse | note |
|--------|---------|------|
| `'__provisioned__'` | `0x10B8A22C` | marqueur d'état provisionné |
| `'RE-REGISTERING'` | `0x10CAF47C` | état de ré-enregistrement |
| `'Registering'` | `0x10B6F408`, `0x10B953B8`, `0x10BE BAD0` | état d'enregistrement |
| `'register'` | `0x10B8A258` + 15 autres sites | sous-chaîne fréquente |

### 5.2 Flux d'ajout (constats app officielle)

- L'app (.126, `Sonos/92.1.7` + okhttp/5.4.0) interroge `/api/v1/players/{PID}/info`
  avec l'en-tête `x-sonos-api-key: <clé>` (clé au niveau foyer).
- L'app **ne fetch jamais** `:1400/device_description` (0 occurrence dans les logs) :
  le rendu « Ajouter un produit » dépend **entièrement** du REST `/info`.
- Le polling `.126` s'arrête quand l'écran « Ajouter un produit » est fermé.
- Music Assistant (.2) tape aussi `/api/v1/players/local/info` (8×) → l'Era sert le
  même `discoveryInfo` sur ce chemin.

---

## 6. Pool de codes modèles

| chaîne | adresse | note |
|--------|---------|------|
| `'urn:dev:ops:44974-zp-'` | `0x10B5D908` | préfixe UPnP pour modèles Sonos |
| `ZP120` | — | modèle donateur (Connect:Amp) → `model: '120'` (dérivation `ZP` prefix retiré) |
| `ZPS57` | — | modèle Era 100 → `model: 'S57'` (dérivation `ZP` → `S`) |

La dérivation du champ `model` depuis le tag zp n'est **pas confirmée** pour fw 86
(PROTOCOL.md:856 note « ⚠️ dérivation à confirmer fw 86 »).

---

## 7. Audit docs — résolutions de contradictions

### 7.1 PROTOCOL.md:770 — schéma plat vs imbriqué : **RÉSOLU**

PROTOCOL.md:770 décrivait une contradiction entre le schéma plat (deviné, inexploitable)
et le schéma imbriqué (capture Era fw 97). Le binaire fw 86 **confirme** le schéma
imbriqué : wrapper `discoveryInfo` + objet `device` imbriqué `deviceInfo`. Le builder
plat (`0x10735C50`, 36 clés) est du code mort (vtable orpheline `0x10BFFBC0`, zéro
référence). La réécriture `httpd.py` (commit nested-schema) est **validée** par le
binaire fw 86.

### 7.2 Différences structurelles ours-vs-Era après fix framing

Seules manques (PROTOCOL.md:843-846) : `device.color`, `device.hwVersion`,
`versions.sdkVersions.{trueplaySDK, audioTxProtocol, htAudioTxProtocol}`.
Aucune clé en trop, aucun type divergent. Le binaire fw 86 confirme l'existence de
`color` (clé #5 du sous-builder) et `hwVersion` (clé #12) → ces champs **doivent**
être présents dans la réponse fw 86 (valeurs inconnues mais clés confirmées).

### 7.3 `deviceId` au niveau wrapper

La capture Era fw 97 inclut `deviceId` au niveau wrapper (`discoveryInfo`). Le binaire
fw 86 ne l'écrit **pas** dans le builder disc → champ ajouté entre fw 86 et fw 97.
sonosvm **n'a pas** à l'inclure pour fw 86 (mais peut le faire pour la compatibilité
fw 97+).

---

## 8. Mécanique interne — builders et vtables

### 8.1 Pattern de construction d'objet

1. **Constructeur** : alloue la mémoire (`0x107A78D8` base ctor, stocke index type à
   `obj[4]`), stocke la vtable à `obj[0]`.
2. **Peuplement** : appelle le populateur qui remplit la structure interne (offsets
   `obj[452]`–`obj[620]` pour disc, `input[8]`–`input[440]` pour deviceInfo).
3. **Sérialisation** : la vtable contient un thunk de sérialisation (swap d'arguments :
   `r31=r4; r4=r3; r3=r31; bl builder; r3=r31[40]; blr`) qui appelle le builder.
4. **Builder** : écrit les clés JSON via les setters (§3.5), gère les conditions
   (chaîne de drapeaux octets/mots à des offsets fixes), et les sous-objets imbriqués.

### 8.2 Chaîne de handlers HTTP

Route → stub (GET/PUT) → dispatcher `0x100C3090` → résolution triplet → bus interne →
handler. Les candidats handler pour `/info` :

- **`f1081A448`** (dans tables handler `0x10B73744` et `0x10C1037C`) : crée 2 vues
  discoveryInfo (ctor `0x1081A518` + `0x10810C5C`) + populateur (`0x1081A568`) +
  stockage vtable pile (`0x1081A574-7C`).
- **`f106E7EF4`** (appelé depuis `0x105F61C8`, `0x105F6E8C` dans `f105F6D90`) :
  ctor + `0x109BA54C` + `0x109BA878`.
- **`f107455C0`** : pas d'appelants ni de références données (mort ?).

La fonction exacte servant le `/info` REST **n'est pas définitivement épinglée** (le
mécanisme de résolution du namespace `'info'` depuis le dispatcher n'est pas clarifié —
voir §10). Le schéma est néanmoins **entièrement résolu**.

---

## 9. Pièges d'analyse (firmware oddities)

Ces bizarreries sont **inhérentes au firmware** et ne doivent **pas** être « corrigées » :

- **Encodages de queue non-standard** : `0x4E800421` (op19 après mtlr), `0x4CC63182`.
- **Gadget bc** : dépend du CR du caller ; `bo=4` = brancher si CR[BI]==0, `bo=12` =
  brancher si CR[BI]==1 ; `bi=30` (CR7) testé après `cmplwi` (qui écrit CR0) — usage
  non-standard du CR.
- **ppcdec bl +4** : la cible affichée par ppcdec est systématiquement +4 par rapport à
  la vraie cible. Convention : `cible = VA_bl + sext(w & 0x03FFFFFC)`.
- **Matérialisation de chaînes** : `addis rX,r0,hi16` + `addi rX,rX,lo16` — le scan
  doit utiliser l'appariement **lâche** (addi peut être jusqu'à 6 instructions après ;
  vérifier rt ET ra ; lo16 signé).
- **Arithmétique hexadécimale** : toujours calculer en Python, jamais manuellement
  (erreur récurrente : `0x10B80000 + (-4348) = 0x10B7EF04`, pas `0x10B8EF04`).

---

## 10. Inconnues et angles morts

| sujet | statut | note |
|-------|--------|------|
| Vtable plate `0x10BFFBC0` | **code mort** | zéro référence ; builder 36 clés inexploitable |
| Vtable deviceInfo `0x10BFFF20` | **orpheline** | zéro référence ; sous-objet construit par appel direct |
| Handlers candidats | **partiellement tracés** | `f1081A448` et `f106E7EF4` identifiés ; fonction exacte /info non épinglée |
| Namespace `'info'` | **mécanisme inconnu** | pas de chaîne standalone `'info\x00'` dans le binaire ; résolution depuis le dispatcher non clarifiée |
| CR machinery | **non-standard** | `bo=4`/`bo=12`, `bi=30` après `cmplwi` (CR0) — usage non-standard documenté §9 |
| Encodages queue | **firmware** | `0x4E800421`, `0x4CC63182` — ne pas « corriger » |
| `versions` nesting fw 97 | **à confirmer** | binaire fw 86 : `_objectType='sdkVersions'` + tableaux au même niveau ; capture Era notation ambiguë |
| Valeurs `versions.*` fw 86 | **inconnues** | peuplées dynamiquement ; ground-truth `.214` : `controlAPI: [api_version]`, 3 autres clés absentes |
| `color` / `hwVersion` fw 86 | **clés confirmées, valeurs inconnues** | sous-builder fw 86 écrit ces clés ; valeurs dépendent du device réel |
| `deviceId` wrapper fw 86 | **absent** | ajouté entre fw 86 et fw 97 (cf. §7.3) |
| Table complète routes | **425 entrées (extraction partielle — transfer @0xb65be4 manquée, cf. §2)** | `/tmp/anacapad_re/routerecords.txt` (/tmp volatile) ; 40 anomalies d'appariement |
| Flags décodage | **partiel** | octet 0x2x/0x20 probable auth/pub ; décodage complet non confirmé |

---

## 11. Références croisées

- **PROTOCOL.md:761-846** — capture Era fw 97 `discoveryInfo` (validation croisée).
- **PROTOCOL.md:770** — contradiction schéma plat/imbriqué → **résolue** (§7.1).
- **PROTOCOL.md:843-846** — diff structurel ours-vs-Era après fix framing.
- **MEMORY.md** — état session sonosvm (pairing app .126, deviceInfo
  corrigé ground-truth `.214`).
- **`/tmp/anacapad_re/routerecords.txt`** — table 425 routes (/tmp **VOLATILE** —
  source autoritative = table fw86.0 .orig ~0xb64000 ; extraction partielle, cf. §2).
- **`/tmp/anacapad_re/routes.txt`** — 521 chaînes route/triplet brutes (idem volatile).
- **anacapad.orig** — `donor0_jffs2/app/install/bin/anacapad.orig` (13,7 Mo, md5 `5a8a347c`).

---

*Document produit par l'agent RE (anacapad statique) — 2026-12-22. Pas de commit git.
Binaire non fiable — static analysis only. Adresses VA fichier (file_offset + 0x10000000).*