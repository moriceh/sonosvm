# Contrat device côté APP — Sonos acr2 v92.01.7

**Livrable REA/APP_DEVICE_CONTRACT** — analyse 100 % locale de l'APK décompilé (`apk_jadx/sources`, 32 227 fichiers Java, jadx exit 3 = 491 classes obfusquées en échec, normal). Aucune sonde réseau LAN, aucune exécution de contenu APK. Complète `API_V1.md` §2 (ground-truth firmware fw86) et `APP_ADD_FLOW.md` (flux d'ajout, autre agent) sans les dupliquer.

Device concerné : SonosVM `RINCON_02000000000101400` (ZP120, « Virtual Room »). Symptôme : le device APPARAÎT dans « Ajouter un produit » mais n'est pas ajoutable ; l'app envoie `settings#getProtectedSettings` (~6 s) ; sonosvm répondait un minimum (enveloppe + `_objectType`), payload incomplet.

---

## 0. Résumé exécutif

1. **Les 3 PSK de `ProtectedSettings` sont OPTIONNELS** côté désérialiseur (nullables, `defpackage/i9f.java`). Un body `{"_objectType":"protectedSettings"}` parse sans exception. Le consommateur SDK (`defpackage/p9f.java`) exige seulement que la réponse soit de variante `TypeProtectedSettings` ; sinon il retourne `null` (pas d'exception). → **un payload minimal DOIT suffire à débloquer l'ajout** ; le blocage observé venait du **silence** de sonosvm (session WS piétinée → teardown), corrigé par `3079aa0`.
2. **L'enveloppe de réponse muse est stricte** : tableau JSON de **exactement 2 éléments** ; si `cmdId` présent → réponse : `cmdId` = UUID valide, **`success` OBLIGATOIRE** (booléen, sinon `throw new wjb("success","response")`), `response` = message d'erreur optionnel (`defpackage/i7i.java` `d()`, lignes 150-199).
3. **Deux chemins vers l'info device** : (a) muse `getInfo` → `GET /players/{playerId}/info` (min API 1.17.0, body = `DiscoveryInfo` direct, `defpackage/oce.java`) ; (b) REST legacy `https://host:sslport/api/v1/players/{udn}/info` construit depuis le record SSDP (`defpackage/jdh.java` 662-711), fetch dans `a39.b()` — **méthode NON décompilée** (trou documenté §9).
4. **Découverte = SSDP uniquement** (pas de mDNS/NsdManager dans le chemin de découverte Sonos). Parse complet dans `defpackage/dui.java` 700-805 : `USN` (UUID), `NT`/`ST` = `urn:schemas-upnp-org:device:ZonePlayer:1`, `SERVER` (regex version+modèle), `LOCATION`, `X-RINCON-BOOTSEQ`, etc. Filtrages stricts documentés §6.2.
5. **TLS** : 3 modes selon le niveau de sécurité `xwf` (`defpackage/lmi.java`) — `AnyExpiredUnregistered`/`AnyUnregistered` (trustAll) ou `Udn` (validation Racines Sonos via JNI `Certval`, userId extrait du SAN `urn:sonos:user:(\d+)`). Le cert actuel de sonosvm est accepté (session WS établie observée).
6. **Handshake WS** : `GET` + `X-Sonos-Api-Key` + `Sec-WebSocket-Protocol: v1.api.smartspeaker.audio` (+ `v3.api.smartspeaker.audio` si softwareVersion ≥ 89.62260-8) + `permessage-deflate` ; le client **rejette** une en-tête `Sec-WebSocket-Extensions` préexistante (`defpackage/gwl.java` 35-36).
7. **Poll 6 s** : mécanique SDK `q9f`/`t46`/`onf`/`p9f` — chaque appel `SonosSystem.getProtectedSettings()` non « settled » **re-déclenche** le fetch muse ; le poller `t46.d()` a un plafond de **10 tentatives** puis loggue `Method failed to poll:`. La cadence exacte 6 s n'est pas pinnée à une constante (cf. §3.6 et §9).

---

## 1. Périmètre & méthode

- **Source** : `apk_jadx/sources/` (jadx terminé). Modèles muse v1 en noms préservés (`com/sonos/sdk/muse/v1/model/`), sérialiseurs kotlinx en `defpackage/` (noms obfusqués).
- **Preuves** : chaque affirmation cite classe + méthode (+ lignes pertinentes). Extraits de code limités au strict nécessaire.
- **Ground-truth croisé** : `/tmp/sonosvm_lan.log` (lecture seule) contient des frames muse réels émis par un client LAN (peer `192.0.2.2`, voir §9 sur l'identité) — utilisés pour valider la forme filaire. **Aucun secret (JWT, email, householdId, nom de foyer, clé API) n'est recopié ici.**
- **REA indisponible** : `mcp__rea__inspect_*` → `capability_unavailable` (`REA_JADX_MCP_JAR` non défini) ; bascule jadx/strings/dex selon consigne. Les méthodes non décompilées sont signalées (§9).

---

## 2. Architecture protocole « muse » (rappel)

Couche HTTP-style au-dessus de WebSocket :

- **Opération** = `(namespace, command)` + chemin REST template + méthode HTTP. Ex. `settings#getProtectedSettings` → `GET /households/{householdId}/settings/protected/{setting}`.
- **Frame** = tableau JSON `[header, body]` (2 éléments exigés).
- **Namespace settings** = `"settings"` (côté app : `defpackage/m9a.java` 1174 `mj8Var.a("settings", v93.y, false)` pour `rm8`, 1179 pour `mee` ; `defpackage/ofc.java` 970 `new mee("settings", …)`). Le log LAN montre des namespaces **versionnés** (`"settings:1"`, `"playback:1"`, `"groupVolume:1"`…) émis par le peer `192.0.2.2` — l'app source, elle, écrit le namespace nu (`defpackage/wdg.java` `b()` : `jtk.L(xj9Var, "namespace", ec3Var.a)`). **sonosvm doit accepter les deux formes** (cf. §9).
- **Cibles** (`defpackage/q3k.java`) : `playerId`, `deviceId`, `auxDeviceId`, `groupId`, `householdId`, `locationId`, `userId` (NONE = "").
- **Méthodes HTTP** (`defpackage/lc3.java`) : a=DELETE, b=GET, c=POST, d=PUT, e=PATCH.
- **Descripteur d'opération** `defpackage/ec3.java` : `a`=namespace, `b`=command, `c`=body (souvent `EmptySerializable`), `d`=méthode (lc3), `e`=path, `f`=pathParams (`oc3[]`), `g`=queryParams, `j`=qgl (version API), `k`=async, `m`=cmdId (UUID), `o`=token authorization, `i`=corrId. Construit par `defpackage/kk0.java` `q()` (140-157).

---

## 3. Axe 1 — Réponses WS settings (PRIORITÉ)

### 3.1 Enveloppe des frames muse

**Encode requête** — `defpackage/i7i.java` `p(ec3, t2k, yn9)` (226-269) + header par `defpackage/wdg.java` `b(Object)` (186-228) :

```java
jtk.L(xj9Var, "cmdId", ec3Var.m.toString());        // UUID, toujours
jtk.L(xj9Var, "namespace", ec3Var.a);
jtk.L(xj9Var, "command", ec3Var.b);
jtk.J(xj9Var, "async", Boolean.valueOf(ec3Var.k)); // bool
jtk.K(xj9Var, "apiVersion", qglVar != null ? qglVar.a : 1);
// "type" : nom du modèle réponse (sj7.a()) si présent
// "authorization" : "Bearer " + token si présent
// "corrId" si présent
// cible : jtk.L(xj9Var, q3kVar.a, t2kVar.b) si q3kVar != NONE
```

Body : `{}` si `EmptySerializable`, sinon JSON sérialisé + **fusion des pathParams/queryParams dans le body** (`i7i.p()` 243-263 : `linkedHashMap.put(str, fk9VarA)` pour chaque `oc3`). « body must be an object » sinon.

> Exemple réel (log `/tmp/sonosvm_lan.log` 71-72, peer .2) : `[{"namespace":"settings:1","command":"getPlayerSettings","cmdId":"<uuid>","playerId":"RINCON_02000000000101400"},{}]` — `async`/`apiVersion` absents (valeurs par défaut probablement omises par l'encodeur JSON ; `jtk.J`/`K` sont des putters simples, l'omission vient du writer `xj9`).

Pour `getProtectedSettings` appelé par `p9f` avec `setting=""` : pathParams = `[oc3("setting","")]` → **body = `{"setting":""}`**.

**Decode réponse/événement** — `defpackage/i7i.java` `d(yn9, byte[])` (150-199) :

| Condition | Comportement app |
|---|---|
| `size != 2` | log `message must be a JSON array with 2 elements`, retour `null` |
| header sans `cmdId` | **événement** (`n36`) : cibles, `xgl(namespace, apiVersion)`, `type` |
| header avec `cmdId` | **réponse** (`h5g`) : `UUID.fromString(cmdId)` (doit être un UUID valide), **`success` requis** — absent → `throw new wjb("success","response")` ; valeur parsée en booléen (bool ou string `"true"`/`"false"` insensible à la casse) — sinon `IllegalStateException "<v> does not represent a Boolean"` |
| header `type`/`namespace`/`apiVersion` | défauts `"message"`/`"message"`/`1` (l. 164-168) |
| clés cible présentes | collectées en `t2k(q3k, valeur)` (l. 169-174) |

→ **sonosvm doit toujours répondre** `[{"cmdId":"<même UUID>","success":true}, <body>]` à chaque requête (ACK implicite). En cas d'erreur : `success:false` + optionnellement `"response":"<message>"`.

### 3.2 `settings#getProtectedSettings` — contrat exact

**Appel client** (`defpackage/rm8.java`) :
- `e(d34, String setting, String minApi?, boolean z)` (133-182) : `kk0.q(ec3.p, this.a, "getProtectedSettings", lc3.b /*GET*/, "/households/{householdId}/settings/protected/{setting}", [oc3("setting", setting)], [], null, minApi, null, rca.E("1.28.0"), false, 2048)` — **min API 1.28.0**, body requête `EmptySerializable`, réponse attendue `SettingsGetProtectedSettings200Response`.
- `d(String setting, d34)` (102-130) : wrapper → `e(cont, setting, null, false)`.

**Consommateur SDK principal** (`defpackage/p9f.java`, coroutine déclenchée par `q9f.h()`) :

```java
// pour chaque holder onf (r,s,t) non « settled » (.d() == list vide) :
rm8 rm8VarS = m9a.s(this.l);          // namespace "settings"
objD = rm8VarS.d("", this);           // setting = "" → body {"setting":""}
// … sur retour :
if (!(resp instanceof SettingsGetProtectedSettings200Response.TypeProtectedSettings)) break; // → null
return ((TypeProtectedSettings) resp).b;   // ProtectedSettings
```

→ **seule la variante `TypeProtectedSettings` est exploitée** ; `TypeOfflinePsk` → `null` (silencieux) ; toute autre forme → le cast/décodage échoue amont.

**Modèle de réponse polymorphe** (`com/sonos/sdk/muse/v1/model/SettingsGetProtectedSettings200Response.java`) : classe scellée, 2 variantes :
- `TypeProtectedSettings` (`@z8h(with = s5.class)`) — champ `b` = `ProtectedSettings`
- `TypeOfflinePsk` (`@z8h(with = r5.class)`, 43-44) — champ `b` = `OfflinePsk`, `toString` = `"TypeOfflinePsk(value=" + b + ")"`

Discrimination par le `_objectType` du body (mécanisme polymorphe kotlinx) : `"protectedSettings"` → TypeProtectedSettings, `"offlinePsk"` → TypeOfflinePsk.

**`ProtectedSettings`** (`com/sonos/sdk/muse/v1/model/ProtectedSettings.java`, sérialiseur `defpackage/i9f.java`) :

| Champ JSON | Type | Obligatoire | Défaut |
|---|---|---|---|
| `_objectType` | String | non (optional) | `"protectedSettings"` |
| `controlPsk` | `OfflinePsk` | **non** (null) | null |
| `roomEncPsk` | `OfflinePsk` | **non** (null) | null |
| `lanSwapPsk` | `OfflinePsk` | **non** (null) | null |

`i9f.java` : `ple("protectedSettings", i9fVar, 4)` avec `k("_objectType", true)`, `k("controlPsk", true)`, `k("roomEncPsk", true)`, `k("lanSwapPsk", true)` → les 3 PSK optionnels. `toString` : `"ProtectedSettings(objectType=…, controlPsk=…, roomEncPsk=…, lanSwapPsk=…)"`.

**`OfflinePsk`** (`com/sonos/sdk/muse/v1/model/OfflinePsk.java`, sérialiseur `defpackage/nzc.java`) :

| Champ JSON | Type | Obligatoire |
|---|---|---|
| `id` | String | **OUI** (`k("id", false)`) |
| `key` | String | **OUI** (`k("key", false)`, via `Action.KEY_ATTRIBUTE`) |
| `_objectType` | String | non (défaut `"offlinePsk"`) |

Constructeur synthétique : `if (3 != (i & 3)) { lea.N(i, 3, nzc.a.getDescriptor()); throw null; }` → **id et key requis** dans un `OfflinePsk` présent.

**Comportement si champ manquant/invalide** :
- PSK null → **toléré** partout (désérialise à null).
- `OfflinePsk` présent sans `id`/`key` → `lea.N` (MissingFieldException) → réponse rejetée (erreur décodage).
- Réponse non-tableau-2-éléments ou `success` manquant → erreur amont (`i7i.d`), la coroutine `p9f` voit une exception (`y6g`) → holder non settled → re-polled (jusqu'à 10 fois, §3.6).
- `p9f` : variante ≠ TypeProtectedSettings → `null` (pas de crash) ; le holder reste seedé avec `new OfflinePsk()` vide (`q9f` constructeur).

**Consommateur wizard** (`defpackage/bxb.java`, dispatché par `MuseDelegate.getProtectedSettings` 792-796) : lit `Wizard.getMUSE_SETUP_SETTING()` depuis le JSON d'entrée, appelle `rm8.e(cont, setting, minApi, allowLegacyCerts)`, puis **re-sérialise la réponse en JSON** (variante TypeOfflinePsk → serialize `b` ; TypeProtectedSettings → serialize `b` ; sinon `g.h()`/throw) pour le listener wizard. → le wizard attend une réponse décodable dans l'une des 2 variantes.

**Consommateur fonctionnel** (`defpackage/ts7.java` 487, « HeadphonesLanSwapClientManager ») :

```java
String str3 = ((OfflinePsk) sonosSystem.getProtectedSettings().t.b.getValue()).b; // lanSwapPsk.key
if (!i2j.F0(str3)) return str3;                     // clé présente → OK
// sinon : log "getWifiPsk: Lan swap psk not present for serial=…, playerId=…" + erreur is7.d
```

→ `lanSwapPsk.key` n'est requis que pour la feature **lan-swap headphones** ; absence = erreur fonctionnelle locale, **pas** un blocage d'ajout.

### 3.3 `settings#getProtectedAdminSettings`

- `rm8.c()` (50-99) : `GET /households/{householdId}/settings/protectedAdmin/{setting}`, **min API 1.13.0**, réponse `SettingsGetProtectedAdminSettings200Response`. Wrapper `rm8.b(setting, cont)` (19-47).
- Réponse polymorphe, **5 variantes** (`SettingsGetProtectedAdminSettings200Response.java` 18-44) : `TypeNetworksList` (→ `NetworksList`), `TypeOfflinePsk` (→ `OfflinePsk`), `TypeProtectedAdminSettings` (→ `ProtectedAdminSettings`), `TypeSonosnet` (→ `Sonosnet`), `TypeSonosnetEnabled` (→ `SonosnetEnabled`). Discrimination par `_objectType` interne : `"networksList"` (`defpackage/sdc.java` 20), `"offlinePsk"`, `"protectedAdminSettings"`, `"sonosnet"` (`defpackage/zpi.java` 20), `"sonosnetEnabled"` (`defpackage/aqi.java` 20).
- **`ProtectedAdminSettings`** (sérialiseur `defpackage/x8f.java`) : `_objectType` (défaut `"protectedAdminSettings"`), `sonosnetEnabled`, `sonosnet`, `networks` (List), `offlinePsk` — **tous optionnels**.
- Wizard : `MuseDelegate.getProtectedAdminSettings` 786-790 (même pattern que getProtectedSettings).
- Setter : `rm8.i()` (299-…) : `POST /households/{householdId}/settings/protectedAdmin`, min API 1.13.0, body `SettingsSetProtectedAdminSettingsBody`.

### 3.4 `settings#getRestrictedAdminSettings`

- `rm8.f()` (185-…) : `GET /households/{householdId}/settings/restrictedAdmin` (pas de `{setting}`), **min API 1.7.0**, réponse `RestrictedAdminSettings` (modèle direct, pas de variante).
- **`RestrictedAdminSettings`** (sérialiseur `defpackage/b6g.java`) — **8 clés, toutes optionnelles** :

| Champ JSON | Type modèle |
|---|---|
| `_objectType` | String, défaut `"restrictedAdminSettings"` |
| `explicitContentFiltering` | Boolean |
| `userMetricsTracking` | Boolean |
| `recentlyPlayed` | Boolean |
| `accessPolicy` | `AccessPolicy` |
| `autoUpdatesEnabled` | Boolean |
| `hhSwgenState` | String |
| `museHHName` | String |

- Wizard : `MuseDelegate.getRestrictedAdminSettings` 820-824.
- Setters : `rm8.k()` : `PUT …/restrictedAdmin` min API 1.21.0 ; `rm8.l()` : `PUT …/restrictedAdmin/userMetricsTracking` min API 1.33.1.

### 3.5 `PublicSettings` — modèle présent, **appel absent**

- Sérialiseur `defpackage/oef.java` 19-21 : `ple("publicSettings", oefVar, 2)` — `_objectType` (défaut `"publicSettings"`) + `radioLocation` (String, optionnel).
- **Aucune commande `getPublicSettings` ni chemin `settings/public` dans l'app v92.01.7** (grep vide) ; le modèle `PublicSettings.java` n'est référencé que par son sérialiseur. → sonosvm n'a **pas besoin** de l'implémenter pour le flux d'ajout (mais ne doit pas casser si sondé).

### 3.6 Mécanique de polling côté SDK (pourquoi ~6 s)

Chaîne : `SonosSystem.getProtectedSettings()` (`com/sonos/sdk/core/SonosSystem.java` 3703-3711) :

```java
synchronized (this._protectedSettings) {
    if (!this._protectedSettings.i()) {          // i() = « settled » : r.e()||s.e()||t.e()||c
        this._protectedSettings.o(this.contextProvider);
        this._protectedSettings.h(this.target, this.pausedFlow, this.scope);  // RE-DÉCLENCHE le fetch
    }
}
```

→ **chaque appel non settled re-lance le fetch muse**. `q9f.h()` (q9f.java 32-46) câble 3 holders `onf` (r=controlPsk, s=roomEncPsk, **t=lanSwapPsk** — confirmé par ts7) avec des commandes `cj8(znf, 11/12/13)` puis lance `p9f` (poll) + abonnements.

- `defpackage/t46.java` (classe de base « polled state ») :
  - constantes statiques : `o = 300 ms`, `p = 3 s`, `q = 50 s` (30-34) — usage dans des lambdas **non décompilées** (`nm4`, `uk4`, `s46`) → cadence exacte non pinnée (§9).
  - `d(t46, int, d34)` (63-176, smali) : poller **single-flight** (`AtomicBoolean e` getAndSet), appelle la fonction de poll `r8.d` (=`p9f`), émet le résultat dans le flow d'état `g` ; sur exception : compteur de tentatives, **plafond 10**, puis log `Method failed to poll: …` (niveau erreur).
  - `e(v07, List, io6, w54)` (206-227) : installe le poller + « foreverLoop » ; `f()` (229-252) : annulation.
- `defpackage/bea.java` `d()` (smali 360-438) : boucle avec **délai 2000 ms** (`y8m.J(2000, …)`) appelant `getProtectedSettings()` deux fois (389, 421), vérifiant `q9f.s.d()` et un enum `oal` avant `emit` — un des candidats à la cadence observée.
- **Observation terrain (mission)** : poll ~6 s pendant l'ajout ; le silence sonosvm → session WS piétinée → teardown → device DISPARAÎT (corrigé par `3079aa0` : répondeur). La réponse minimale doit donc **toujours arriver** (même vide) pour garder la session vivante.

---

## 4. Axe 2 — `GET /api/v1/players/{pid}/info`

### 4.1 Deux chemins

**(a) muse (post-connexion WS)** — `defpackage/oce.java` `b(boolean, d34)` (ligne 33) :

```java
qgl qglVarE = rca.E("1.17.0");
ec3 ec3VarQ = kk0.q(ec3.p, this.a, "getInfo", lc3.b /*GET*/, "/players/{playerId}/info",
                    new oc3[0], new oc3[0], null, null, null, qglVarE, true, 2048);
// body requête : EmptySerializable ; réponse : DiscoveryInfo (mvf.b(DiscoveryInfo.class))
```

→ **min API 1.17.0**, cible `playerId`, body requête `{}`, **body réponse = `DiscoveryInfo` direct** (désérialisé par `defpackage/cf5.java`). Pas de wrapper dans ce chemin.

**(b) REST legacy (découverte SSDP)** — `defpackage/jdh.java` (branche `qah`, 671-711) : construit l'URL depuis le record SSDP :

```java
uri   = fui.c;                       // LOCATION
str   = fui.g;                       // softwareVersion (filtre xpi/ypi)
host  = uri.getHost();  sslport = efa.d0(fui);  udn = fui.a;
url = "https://" + host + ":" + sslport + "/api/v1/players/" + udn + "/info"
// si location ou sslport manquant : log "badly formed location URL: location or sslport was missing"
```

L'URL (objet `rr8`, parseur `defpackage/qr8.java`) est stockée dans `a39.e` (`a39` = `Request(udn, infoHash, bootseq, hhid, url)` — `toString` 131-141). Le fetch effectif : `defpackage/tf5.java` `a(str, d34)` (111-224) — log `"[info] getInfo requested for {udn} in 2s"` → **délai 2 s** → `a39Var.b(rr8Var, str2, skVar, if5Var)` avec callback `sk(19, tf5)`. **`a39.b()` (506 unités) et `sk.invoke()` (3092 unités) sont NON décompilées** → format de réponse REST legacy et rigueur de parsing non recoverables localement (§9). En cas d'échec : événement `esg(a39.a, msg.g)`.

Branche `pah` (jdh 657-670) : URL = `dx5.o("https://", c2b.e.getHost(), ":", c2b.g, c2b.c)` (c2b = record LAN, `c` = chemin complet), fetch conservé (`a39Var.e = rr8VarE2`).

### 4.2 `DiscoveryInfo` / `DeviceInfo` / `SdkVersions` — contrat champ par champ

**`DiscoveryInfo`** (`com/sonos/sdk/muse/v1/model/DiscoveryInfo.java`, sérialiseur `defpackage/cf5.java` 21-32, `ple("discoveryInfo", cf5Var, 11)`) :

| # | Champ JSON | Type | Obligatoire |
|---|---|---|---|
| 1 | `device` | `DeviceInfo` | **OUI** (`k("device", false)`) |
| 2 | `playerId` | String | **OUI** (`k("playerId", false)`) |
| 3 | `_objectType` | String | non (défaut `"discoveryInfo"`) |
| 4 | `householdId` | String | non |
| 5 | `locationId` | String | non |
| 6 | `deviceId` | String | non |
| 7 | `groupId` | String | non |
| 8 | `websocketUrl` | String | non |
| 9 | `restUrl` | String | non |
| 10 | `allowGuestAccess` | Boolean | non |
| 11 | `credentialTypeAllowed` | `CredentialType` | non |

Constructeur : `if (3 != (i & 3)) lea.N(…)` → device + playerId requis. Ordre des champs modèle : a=device, b=playerId, c=objectType, d=householdId, e=locationId, f=deviceId, g=groupId, h=websocketUrl, i=restUrl, j=allowGuestAccess, k=credentialTypeAllowed (confirmé par `eca.f` 324-338).

> **Note fw86 vs app** : `API_V1.md` §2 (ground-truth firmware) indique un wrapper `discoveryInfo` à 10 champs côté fw86 (`deviceId` absent fw86, ajouté fw97). Côté **app v92.01.7**, `deviceId` est optionnel → absente = toléré. Le wrapper `{「discoveryInfo": {…}}` vs flat : voir §4.4.

**`DeviceInfo`** (`com/sonos/sdk/muse/v1/model/DeviceInfo.java`, sérialiseur `defpackage/q65.java` 24-44, `ple("deviceInfo", q65Var, 20)`) :

| # | Champ JSON | Type | Obligatoire |
|---|---|---|---|
| 1 | `id` | String | **OUI** (`k("id", false)`) |
| 2 | `_objectType` | String | non (défaut `"deviceInfo"`) |
| 3 | `primaryDeviceId` | String | non |
| 4 | `serialNumber` | String | non |
| 5 | `deviceId` | String | non |
| 6 | `model` | String | non |
| 7 | `modelDisplayName` | String | non |
| 8 | `color` | String | non |
| 9 | `capabilities` | Set | non |
| 10 | `deviceFeatures` | List | non |
| 11 | `apiVersion` | String | non |
| 12 | `minApiVersion` | String | non |
| 13 | `versions` | `SdkVersions` | non |
| 14 | `name` | String | non |
| 15 | `websocketUrl` | String | non |
| 16 | `softwareVersion` | String | non |
| 17 | `hwVersion` | String | non |
| 18 | `swGen` | Integer | non |
| 19 | `quarantineReasons` | List | non |
| 20 | `vanishReason` | `VanishReason` | non |

→ Seul `id` est requis. (fw86 : 19 clés par `API_V1.md` §2 — cohérent, `deviceId` ajouté fw97.)

**`SdkVersions`** (`com/sonos/sdk/muse/v1/model/SdkVersions.java` 55-77, sérialiseur `defpackage/lwg.java` 20-25, `ple("sdkVersions", lwgVar, 5)`) :

| Champ JSON | Type | Obligatoire | Défaut |
|---|---|---|---|
| `controlAPI` | List\<String\> | **OUI** (bit 0 : `if (1 != (i & 1)) lea.N(…)`) | — |
| `_objectType` | String | non | `"sdkVersions"` (`g`) |
| `trueplaySDK` | List\<String\> | non | null |
| `audioTxProtocol` | List\<String\> | non | null |
| `htAudioTxProtocol` | List\<String\> | non | null |

→ Correspond au « versions = {_objectType:'sdkVersions', 4 tableaux plats} » de `API_V1.md` §2. `controlAPI` **requis** si `versions` présent.

**`CredentialType`** (enum scellé, `CredentialType.java` 20) : valeurs connues `GUEST_TOKEN`, `ACCESS_TOKEN`, `API_KEY`, `GUEST_TOKEN_PIN` (+ `unknownCredentialType`). Sérialiseur name `"credentialType"`.

**`VanishReason`** (enum scellé, `VanishReason.java` 20) : `BLUETOOTH`, `ERROR`, `EXPIRED`, `LOW_BATTERY`, `NEW_IP`, `NEW_SSID`, `POWERED_OFF`, `SLEEPING`, `UNKNOWN`, `UPGRADE` (+ `unknownVanishReason`).

### 4.3 Mapping interne & rigueur du parsing (`defpackage/eca.java` `f()` 206-343)

`eca.f(j3f, DiscoveryInfo, xwf, String)` transforme le `DiscoveryInfo` réceptif en modèle interne `j3f` :
- `j3f.a = playerId`, `j3f.b = rch.b(playerId)` (normalisé) ;
- `versions` : chaque élément parsé par `ypi.d(String) → qgl` (version API) ; si `versions` null → **défauts** (`tv5.a`) + `deviceInfo.k` (apiVersion) ;
- `hwVersion` (`deviceInfo.q`) : regex stricte `^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)-(0|[1-9]\d*)\.(0|[1-9]\d*)$` → `HardwareVersion` (sinon null, ignoré) ;
- `websocketUrl` (`discoveryInfo.h`) : `new URI(...)` → host:port → `j3f.z` ;
- si `deviceInfo.o == null && websocketUrl != null` : recrée DeviceInfo avec `swGen 1032191` (constante) ;
- `j3f.F = discoveryInfo` (conservé intégralement), `j3f.J = credentialTypeAllowed`, `j3f.w = xwf` (niveau sécurité).

→ Rigueur : parsing **tolérant** (champs optionnels nullables, défauts) sauf `id`/`device`/`playerId`/`controlAPI` requis ; la regex hwVersion est stricte mais son échec est non fatal (null).

### 4.4 Wrapper `discoveryInfo` vs flat

- **Chemin muse (oce)** : le body de réponse EST le `DiscoveryInfo` **flat** (désérialiseur `cf5` appliqué directement au body, `mvf.b(DiscoveryInfo.class)`). Le `_objectType:"discoveryInfo"` est un champ interne du modèle (optionnel).
- **Chemin REST legacy (a39.b)** : **non décodable localement** (méthode non décompilée). Le modèle interne `defpackage/h3f.java` (`ple("com.sonos.sdk.discovery.Product", h3fVar, 39)`, 26-66) est un wrapper **interne UI** à 39 champs avec `discoveryInfo` **optionnel** (l. 58, sérialiseur `cf5.a` en position 31) — ce n'est **pas** le format filaire. Ground-truth firmware : `API_V1.md` §2 (wrapper `discoveryInfo` 10 champs fw86). **Recommandation sonosvm** : servir le flat `DiscoveryInfo` sur le chemin muse ; pour le REST legacy, suivre `API_V1.md` §2 (le fetch legacy a39.b n'est pas prouvé comme bloquant — la session WS + muse `getInfo` suffisent post-découverte).

---

## 5. Axe 3 — Session WS

### 5.1 URL & handshake HTTP

`defpackage/v36.java` `x(by9, o3b)` (~834) + `defpackage/gwl.java` (constructeur 22-82) :

- **URL** = `by9.d` (`websocketUrl`, URI) — `by9` = record service LAN construit par `kdh.java` 55 / `fdh.java` 86 / `ec.java` 240 (à partir de DiscoveryInfo/SSDP).
- **Requête** : `GET` (`g94.t("GET", null)`), en-têtes :
  - `X-Sonos-Api-Key: <token>` (`g94.a("X-Sonos-Api-Key", rq8Var.b)`) ;
  - handshake RFC6455 ajouté par `gwl` (70-74) : `Upgrade: websocket`, `Connection: Upgrade`, `Sec-WebSocket-Key: <generated>`, `Sec-WebSocket-Version: 13`, `Sec-WebSocket-Extensions: permessage-deflate` ;
  - `Sec-WebSocket-Protocol` : `"v1.api.smartspeaker.audio"`, **+ `"v3.api.smartspeaker.audio, "` si softwareVersion ≥ 89.62260-8** (v36.x).
- **`gwl` rejette** une en-tête `Sec-WebSocket-Extensions` **déjà présente dans la requête sortante** : `ProtocolException("Request header not permitted: 'Sec-WebSocket-Extensions'")` (35-36).
- **Validation sous-protocoles** (44-67) : la liste doit contenir `h2_prior_knowledge` ou `http/1.1` ; `h2_prior_knowledge` exclusif ; `http/1.0` interdit ; `null` interdit ; `SPDY_3` retiré.
- **Connexion** : `new f(host, url, gwl, o3b, new i7i(7), by9.f, …)` ; échec → log `"[websocket] <host> onFailure: <classe>: <message>"` (`gwl.E` 93-100), états `ep3` (a initial, c failed, d …).

→ **sonosvm** : répondre `101` avec `Sec-WebSocket-Protocol` écho, accepter `permessage-deflate` (ou négocier absent — le client le *demande*), ne pas exiger d'en-tête Sonos-specific au-delà de `X-Sonos-Api-Key`. Session actuelle : établie (observe log 19:14, memory).

### 5.2 TLS & validation certificat

`defpackage/lmi.java` `a(String udn, String str2, xwf security)` + `defpackage/bji.java` + `com/sonos/sdk/certval/` :

- `xwf.b` ⇒ échec (« Failed requirement ») ; `xwf != e` ⇒ log « session requested with lowered security ».
- **Ordinal 1** → `TargetDevice.AnyExpiredUnregistered`, `trustAll=true`, `hostnameVerifier=true` ;
- **Ordinal 2** → `TargetDevice.AnyUnregistered`, `trustAll=true`, `hostnameVerifier=false` ;
- **Ordinal 3** → `TargetDevice.Udn(udn, str2)`, `trustAll=false`, `hostnameVerifier=false`.
- `SSLContext "TLS"` + TrustManager `bji` : `checkClientTrusted` → `throw CertificateException("Not supported")` ; `checkServerTrusted` : trustAll → ignore ; sinon `SonosDeviceTrustManager.checkServerTrusted` ; **mode Udn** : extrait l'userId du SAN certificat via regex `^urn:sonos:user:(\d+)$`, sinon « Unable to extract userId from certificate ».
- `SonosDeviceTrustManager` (35-103) : `Certval.validate(target, cert, roots)` (JNI natif, racines Sonos par environnement Prod/Test/Stage/Int/Perf) → `Valid` OK ; `UnableToVerify` → `CertificateExpiredException("Unable to verify")` ; `Expired`/`NotYetValid`/`Invalid` → exceptions correspondantes.

→ Pour SonosVM (cert auto-signé) : seul un mode trustAll (ordinaux 1/2) passe ; le mode Udn exige une chaîne racinée Sonos + SAN `urn:sonos:user:<id>`. Cf. `DEVICE_CERT.md` (autre agent) pour la stratégie cert. Le cert actuel de sonosvm est accepté (WS établi).

### 5.3 Frames & codec

- Codec = `defpackage/i7i.java` (instancié `new i7i(7)` dans v36.x) : encode `p()` (§3.1), decode `d()` (§3.1).
- Transport = `com/sonos/sdk/musetransport/f.java` (`PersistentConnectionImpl`) : `d(byte[])` dispatche les frames (asyncRequestAck ignoré ; événements groups/localDevices/groupCoordinatorChanged pré-traités ; « Discarding localDevices event: malformed » si parse KO ; erreur décodage → « Failed to decode message from N bytes ») ; `f()` envoi (file d'attente 16 Mo max, « [websocket] send failed » → ConnectionClosed).
- Compression : `permessage-deflate` demandée au handshake (gwl 74).

### 5.4 subscribe / unsubscribe

- Frame observée (log 69, 73) : `[{"namespace":"playerVolume:1","command":"subscribe","cmdId":"<uuid>","playerId":"RINCON_02000000000101400"},{}]` et idem `groups:1` avec `householdId`.
- L'app attend une **réponse** `cmdId` identique + `success:true` (§3.1) — les 10 subscribe ont été ACKés avec succès (memory, 19:14).
- Les événements poussés (frames sans `cmdId`) sont traités comme `n36` ; les événements inconnus/malformés sont discardés (f.java).

---

## 6. Axe 4 — Découverte SSDP

### 6.1 M-SEARCH & sockets

`defpackage/dui.java` 569 :

```
M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n\r\n
```

Émission multicast `239.255.255.250` (`dui.h()` 818-839, par interface réseau) et broadcast `255.255.255.255` (`dui.g()` 807-816).

### 6.2 Parse dui.java (700-805) — champs lus, filtrages, rejets

En-têtes lus (map linkedHashMap) et règles :

| En-tête | Usage | Rejet si |
|---|---|---|
| `NT` / `ST` | doit == `urn:schemas-upnp-org:device:ZonePlayer:1` (704) | sinon record **ignoré** (map → null) |
| `USN` | UUID via regex `uuid:([^:]+?)::` (`defpackage/iui.java` 10, `fwf c`) | pas d'UUID → log `[ssdp] Ignoring record with no UUID: …` |
| `NTS` | `ssdp:byebye` → ByeBye ; `ssdp:alive` → Notify ; null → UnicastReply (`defpackage/hui.java`) | — |
| `HOUSEHOLD.SMARTSPEAKER.AUDIO` | → `mhhid` (champ 9) | vide → null |
| `X-RINCON-HOUSEHOLD` | → `classicHouseholdId` (champ 10) | vide → null |
| `X-RINCON-BOOTSEQ` | → `bootseq` (champ 4) | **non-ByeBye et bootseq null** → `[ssdp] Ignoring record with no bootseq or location` (749-750) |
| `LOCATION` | → `location` URI (champ 3) | idem (location null) ; **host == `0.0.0.0`** → `[ssdp] Ignoring record with invalid location` (751-752) |
| `SERVER` | regex `Sonos/(\S+)\s+\(([^)]+)\)` (`iui.java` 9, `fwf b`) : groupe 1 = softwareVersion, groupe 2 = modèle (`defpackage/rjd.java`) | pas de match → `[ssdp] Ignoring record with no software version` (756-757) |
| `X-RINCON-VARIANT` | → `variant` int (champ 5), défaut 0 | non numérique → 0 |
| `SECURELOCATION.UPNP.ORG` | → `secureLocation` URI (champ 6) | — |
| `LOCATION.SMARTSPEAKER.AUDIO` | → `locationId` (champ 11) | vide → null |
| `X-RINCON-REASON` | → `reason` (champ 12), **ByeBye seulement**, défaut `"unknown"` | — |
| `X-SONOS-INFOHASH` | → `infoHash` (champ 13) | — |

**Mapping modèle** (783-795) : si modèle commence par `"ZPS"` (`p2j.o0(str, "ZPS", false)` = startsWith) → `substring(2)` ; sinon map `defpackage/iui.java` 11 : `ANVIL→Sub`, `BR100→ZoneBridge` ; sinon modèle conservé. (Transformation `ZPS` cosmétique — §9.)

→ **sonosvm doit émettre** : NOTIFY `NT: urn:schemas-upnp-org:device:ZonePlayer:1` (ou ST), `USN: uuid:<udn>::…`, `SERVER: Sonos/<softwareVersion> (<model>)`, `LOCATION: https://<host>:<port>/…`, `X-RINCON-BOOTSEQ`, et idéalement `SECURELOCATION.UPNP.ORG` / `LOCATION.SMARTSPEAKER.AUDIO` / `X-RINCON-VARIANT`. Le device ZP120 VM : model `ZP120` (pas de transformation ZPS/map).

### 6.3 SsdpRecord & événements découverte

- `defpackage/fui.java` = `SsdpRecord` (13 champs, ordre ci-dessus) ; `defpackage/hui.java` = enum `Notify(0)`, `UnicastReply(1)`, `ByeBye(2)`.
- `defpackage/qah.java` = wrapper événement `Ssdp(record=fui, timestamp=a79)`, `toString` `"Ssdp(record=…, timestamp=…)"` ; dispatché par `defpackage/jal.java` 449 (`new dsg(new qah(fuiVar, e79.a.now()))`).
- Types d'événements découverte gérés par `defpackage/jdh.java` : `oah` (DiscoveryInfo + xwf + timestamp, 723-737), `nah`, `pah` (record LAN c2b → URL info, 657-670/744-789), `qah` (SSDP → URL info, 671-711), `rah` (p3m → HardwareVersion, 634-653).
- `jdh` émet les listes de devices vers l'UI via `this.k.g(a39Var)` (721) ; dédup/péremption : `a39Var.equals(a39Var2)` ou `sahVar.a().b()` → discard (716-718).

### 6.4 mDNS

**Aucun chemin mDNS/NsdManager dans la découverte Sonos** : le discovery path est exclusivement SSDP (`dui.java`). Les références `NsdManager` trouvées (`wk6`, `g20`, `e47`, …) ne sont pas dans ce chemin (non vérifiées en détail — hors périmètre contrat device).

---

## 7. Axe 5 — Checks « ajoutabilité »

### 7.1 Certificat & niveau de sécurité

- Validation TLS §5.2 : le device doit présenter un cert accepté selon le mode `xwf`. Pour un device LAN auto-signé non enregistré : modes 1/2 (trustAll) requis ; mode 3 (Udn) = échec sauf cert raciné Sonos + SAN userId.
- `xwf` (niveau sécurité) est porté par les événements découverte (`oah.a.b`) et loggue « session requested with lowered security » si abaissé.

### 7.2 PSK / lan swap

- `lanSwapPsk.key` requis uniquement pour HeadphonesLanSwap (`ts7.java` 487-497) ; absence → erreur locale `is7.d`, **pas** un gating d'ajout.
- `controlPsk`/`roomEncPsk` : aucun consommateur bloquant trouvé dans le flux d'ajout (holders r/s de `q9f`, seedés vides).

### 7.3 États device

- `DeviceInfo.quarantineReasons` (List) + `SonosSystem.getQuarantinedDevices()` (3713-3715) : suivi des devices quarantaine — un device quarantaine est probablement exclu de l'ajout (logique exacte non localisée, §9).
- `DeviceInfo.vanishReason` : motif de disparition SSDP (enum §4.2).
- Modèle interne `h3f` (Product) : `registrationState`, `vanishedReason`, `quarantineReasons`, `isInHousehold`, `householdIdForSetup` — l'UI filtre probablement sur ces champs (non décodé en détail).

### 7.4 Flux wizard (MuseDelegate / SetupController)

- `com/sonos/sdk/setup/delegates/MuseDelegate.java` : dispatche les commandes wizard par nom (`MUSE_SETUP_NAME`) avec cible (`MUSE_SETUP_TARGET`) et drapeau `allowLegacyCerts` (`bwb.y(name, json, false)`) : `getProtectedSettings` 792-796 (→ `bxb`), `getProtectedAdminSettings` 786-790, `getRestrictedAdminSettings` 820-824, `getPlayerSettings` 780-784, `addAudioPlayers` 297-303, `addZoneDefinition` 316-320, etc.
- `defpackage/wdg.java` (SetupController, 774-834) : parse les réponses wizard JSON `{"success": bool, "hhid": String}` — `JoinExistingWizard` (774-800 : « JoinExistingWizard successfully completed with null system ID » / « JoinExistingWizard failed » / « Parsing json from JoinExistingWizard failed »), `WelcomePermissionsWizard` (822-834). **Ces parsing sont côté app (réponses du cloud/wizard), pas du device** — hors contrat device direct.
- Détail complet du flux d'ajout : voir `APP_ADD_FLOW.md` (autre agent).

### 7.5 Diagnostic SonosVM (synthèse)

1. Device visible = SSDP OK (records parsés, device dans la liste).
2. Blocage historique = **silence** sur `settings#getProtectedSettings` → session WS piétinée → teardown → device DISPARAÎT (memory `3079aa0`).
3. Répondeur minimal (enveloppe `[header{cmdId,success:true}, {"_objectType":"protectedSettings"}]`) **devrait suffire** : les 3 PSK sont optionnels (§3.2), `p9f` accepte la variante TypeProtectedSettings même avec PSK null.
4. Points de vigilance restants : réponse **toujours** dans les délais (poll ~6 s, plafond 10 tentatives `t46.d`) ; `success:true` + `cmdId` exact (§3.1) ; ne pas envoyer de frame malformée (tableau ≠ 2 éléments → `i7i.d` retourne null, session piétinée).
5. Payload complet (PSKs réels) = amélioration fonctionnelle (lan swap), pas bloquant — « capture .214 à venir » (memory).

---

## 8. Structures JSON prêtes à l'emploi (sonosvm)

> Enveloppe de réponse muse (toujours) : `[{"cmdId":"<UUID de la requête>","success":true}, <body>]`. Erreur : `[{"cmdId":"…","success":false,"response":"<message>"}, {}]`.

**`settings#getProtectedSettings`** — réponse minimale valide (body) :

```json
{"_objectType": "protectedSettings"}
```

Réponse complète (variante TypeProtectedSettings, PSKs présents — `id` et `key` requis dans chaque PSK) :

```json
{
  "_objectType": "protectedSettings",
  "controlPsk": {"id": "<deviceUdn>", "key": "<base64>"},
  "roomEncPsk": null,
  "lanSwapPsk": {"id": "<deviceUdn>", "key": "<base64>"}
}
```

Variante alternative acceptée par le décodeur (mais `p9f` la rejettera en `null`) :

```json
{"_objectType": "offlinePsk", "id": "<deviceUdn>", "key": "<base64>"}
```

**`settings#getProtectedAdminSettings`** — body minimal (variante TypeProtectedAdminSettings, tout optionnel) :

```json
{"_objectType": "protectedAdminSettings"}
```

**`settings#getRestrictedAdminSettings`** — body minimal (tout optionnel) :

```json
{"_objectType": "restrictedAdminSettings"}
```

Exemple complet :

```json
{
  "_objectType": "restrictedAdminSettings",
  "explicitContentFiltering": false,
  "userMetricsTracking": true,
  "recentlyPlayed": true,
  "autoUpdatesEnabled": true,
  "hhSwgenState": "<string>",
  "museHHName": "<nom foyer>"
}
```

**`getInfo` (muse, body = DiscoveryInfo flat)** — minimal (device + playerId requis) :

```json
{
  "_objectType": "discoveryInfo",
  "playerId": "RINCON_02000000000101400",
  "device": {
    "id": "RINCON_02000000000101400",
    "_objectType": "deviceInfo",
    "serialNumber": "52-aa-00-00-00-00",
    "model": "ZP120",
    "modelDisplayName": "Zone Player",
    "color": "White",
    "name": "Virtual Room",
    "softwareVersion": "86.5-69420",
    "hwVersion": "1.0.0.1-2.0",
    "apiVersion": "1.28.0",
    "minApiVersion": "1.7.0",
    "websocketUrl": "wss://192.168.x.x:1843/websocket",
    "versions": {"_objectType": "sdkVersions", "controlAPI": ["1.28.0"], "trueplaySDK": [], "audioTxProtocol": [], "htAudioTxProtocol": []}
  },
  "householdId": "<householdId>",
  "locationId": "<locationId>",
  "groupId": null,
  "allowGuestAccess": false,
  "credentialTypeAllowed": "API_KEY"
}
```

> `device.id` requis ; `versions.controlAPI` requis si `versions` présent ; `hwVersion` au format regex §4.3 si renseigné. Valeurs serial/model/version = placeholders à aligner sur la capture .214 (`API_V1.md` §2). **Ne jamais committer de householdId/réel.**

**Requête `getProtectedSettings` attendue sur le fil** (pour tests sonosvm) :

```json
[{"namespace":"settings","command":"getProtectedSettings","cmdId":"<uuid>","householdId":"<hhid>"},{"setting":""}]
```

(namespace nu côté app source ; le peer .2 du log utilise `"settings:1"` — accepter les deux.)

---

## 9. Questions ouvertes & manquants

1. **`a39.b()` + `sk.invoke()` non décompilées** (fetch REST legacy `/info` + parsing réponse + callback 19) : format de réponse REST legacy et rigueur inconnus. REA indisponible (`REA_JADX_MCP_JAR` non défini) → non recoverable cette session. Piste : capture réseau future ou REA une fois configuré.
2. **Cadence exacte du poll 6 s** : constantes `t46` o=300 ms / p=3 s / q=50 s, mais usage dans `nm4`/`uk4`/`s46` (lambdas non décompilées) ; `bea.d` = délai 2000 ms. La cadence observée (~6 s) n'est pas rattachée à une constante unique.
3. **Identité du peer `192.0.2.2`** dans `/tmp/sonosvm_lan.log` : frames avec namespaces versionnés (`settings:1`, `playback:1`, `groupVolume:1`) — probablement Music Assistant (cf. plan IP mission), pas l'app (.126). L'app source écrit des namespaces nus. **sonosvm : accepter les deux.**
4. **Logique « quarantaine »** (exclusion device quarantaine de l'ajout) : champs identifiés (`quarantineReasons`, `registrationState`) mais gating exact non localisé.
5. **Transformation modèle `"ZPS"` → `substring(2)`** (`dui.java` 784-785) : sémantique cosmétique non élucidée (aucun impact ZP120).
6. **`SettingsGetProtectedAdminSettings200Response`** : 5 variantes listées (§3.3) mais modèles `Sonosnet`/`SonosnetEnabled`/`NetworksList`/`AccessPolicy` non détaillés champ par champ (hors chemin bloquant).
7. **`getPublicSettings`** : aucun appelant dans v92.01.7 (§3.5) — à confirmer avec les versions futures.
8. **491 classes jadx en échec** : `a39.b`, `sk.invoke`, `bea.d` (smali partiel), `nm4`/`uk4` (lambdas t46) concernent les trous ci-dessus ; les modèles muse v1 (critiques) sont tous décompilés.

---

## 10. Index des sources (preuves)

| Sujet | Classes/méthodes |
|---|---|
| Codec frames muse | `defpackage/i7i.java` `d()` 150-199, `p()` 226-269 ; header `defpackage/wdg.java` `b()` 186-228 |
| Opérations settings | `defpackage/rm8.java` b/c 19-99, d/e 102-182, f 185-…, i/k/l 299-461 ; `defpackage/oce.java` 33 ; `defpackage/mee.java` 50 |
| Namespace/settings SDK | `defpackage/m9a.java` 1174/1179 ; `defpackage/ofc.java` 970 ; `defpackage/ec3.java` ; `defpackage/kk0.java` `q()` 140-157 ; `defpackage/lc3.java` ; `defpackage/q3k.java` |
| Sérialiseurs | `i9f` (ProtectedSettings), `nzc` (OfflinePsk), `x8f` (ProtectedAdminSettings), `b6g` (RestrictedAdminSettings), `oef` (PublicSettings), `cf5` (DiscoveryInfo), `q65` (DeviceInfo), `lwg` (SdkVersions), `h3f` (Product interne), `sdc`/`zpi`/`aqi`/`l8`/`k8` (admin sub-models) |
| Modèles | `com/sonos/sdk/muse/v1/model/` : ProtectedSettings, OfflinePsk, SettingsGetProtectedSettings200Response, SettingsGetProtectedAdminSettings200Response, RestrictedAdminSettings, PublicSettings, ProtectedAdminSettings, DiscoveryInfo, DeviceInfo, SdkVersions, CredentialType, VanishReason |
| Polling SDK | `com/sonos/sdk/core/SonosSystem.java` 3703-3711 ; `defpackage/q9f.java` ; `defpackage/t46.java` 29-34, 63-176, 206-252 ; `defpackage/onf.java`/`st1.java` ; `defpackage/p9f.java` ; `defpackage/bea.java` 360-438 ; `defpackage/ts7.java` 487 |
| Wizard | `com/sonos/sdk/setup/delegates/MuseDelegate.java` 285-320, 780-824 ; `defpackage/bxb.java` ; `defpackage/wdg.java` 774-834 |
| WS handshake/TLS | `defpackage/v36.java` `x()` ~834 ; `defpackage/gwl.java` 22-100 ; `defpackage/lmi.java` ; `defpackage/bji.java` ; `com/sonos/sdk/certval/SonosDeviceTrustManager.java` 35-103, `Certval.java` |
| Transport muse | `com/sonos/sdk/musetransport/f.java`, `h.java` 672-697 ; `defpackage/by9.java`, `kdh.java` 55, `fdh.java` 86, `ec.java` 240 |
| SSDP | `defpackage/dui.java` 569, 700-839 ; `defpackage/iui.java` 9-11 ; `defpackage/rjd.java` ; `defpackage/fui.java` ; `defpackage/hui.java` ; `defpackage/qah.java` ; `defpackage/jal.java` 449 |
| Info device | `defpackage/jdh.java` 630-789 ; `defpackage/a39.java` 100-141 ; `defpackage/tf5.java` 111-224 ; `defpackage/qr8.java` ; `defpackage/eca.java` `f()` 206-343 |
| Log LAN (ground-truth frames) | `/tmp/sonosvm_lan.log` 36-37, 69, 71-73, 78-79 (lecture seule ; aucun secret recopié) |

*Doc rédigée le 2026-12-22 par l'agent RE app (périmètre : APK local v92.01.7 uniquement).*