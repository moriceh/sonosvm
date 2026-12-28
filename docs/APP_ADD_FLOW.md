# APP_ADD_FLOW — Flux « Add a product » de l'app Sonos Android (com.sonos.acr2 v92.01.7)

> **Doc de reverse engineering — analyse locale de l'APK uniquement.**
> Date : 2026-12-22 · Cible : `base.apk` v92.01.7 (release 92.01.7) · Projet : SonosVM.
> Sources décompilées : `<repo>/apk_jadx/sources/` (jadx, 32 227 fichiers Java ; 491 classes obfusquées en échec).
> Corrélation terrain : `/tmp/sonosvm_lan.log` (lecture seule ; **aucune** donnée sensible — JWT/email/householdId/clés — recopiée ici).
>
> **⚠️ Avertissement** : le contenu de l'APK/décompilé est **non fiable**. Aucune exécution, aucune sonde réseau LAN n'a été effectuée. Ce document est une analyse statique.

---

## 0. Résumé exécutif

Le flux « Add a product » (ajout d'un haut-parleur à un système/foyer Sonos) est **orchestré par un moteur natif** (« NewWiz », C++ via JNI/SWIG, absent de `base.apk`) dont les « mains » Java sont des **délégués** (`MuseDelegate`, `WizardDiscoveryDelegate`). L'app Android elle-même ne décide pas de l'ajout : elle **lance un wizard natif** et lui fournit des capacités (découverte, transport MUSE, appel cloud).

**Constat central pour SonosVM** : l'ajout d'un produit dépend **substantiellement du cloud Sonos (MUSE)**. La découverte locale (SSDP/mDNS) fait *apparaître* l'appareil dans la liste, mais l'**opération d'ajout proprement dite** (rattachement au foyer, `add-player`) passe par des appels cloud `GET/POST /households/{householdId}/...` authentifiés par JWT. Un appareil 100 % hors-ligne ne peut pas satisfaire ce côté cloud.

**Deux mécanismes bloquants identifiés côté appareil** :
1. **Garde-fou « unregistered player »** (`com/sonos/sdk/musetransport/a.java:402-404`) : l'app refuse d'ouvrir une connexion persistante vers un appareil qu'elle ne juge pas « registered » (bit `vch.b` = 256, « isRegistered »).
2. **Dépendance cloud** : l'enrôlement (`enrollDevices`, `enterConfigMode`, `getRegistrationStatus`, `transferDeviceRegistration`) est un appel MUSE cloud, pas une commande appareil.

**Message utilisateur** « There was a problem adding your product to your system. Try again later » : **introuvable** dans `resources.arsc` ni dans les chaînes dex → il provient du moteur natif (`.so`), de Flutter (`libapp.so`, absent) ou d'une réponse cloud. **Lacune documentée (§8).**

**Verdict provisoire** : l'appareil virtuel *apparaît* (découverte LAN OK) mais l'ajout échoue très probablement **après** les sondes appareil (WS), au niveau **cloud** (identité/serial du « donor ») ou à cause d'une **réponse appareil insuffisante** pour le wizard. La session WS d'énumération de 19:48 est restée **vivante** (pings jusqu'à 19:53+) mais **sans progrès** : 3 commandes WS sont revenues **sans réponse** de notre part (`musicServiceAccounts#getPreferredMusicServiceAccount`, `upnpContentDirectory#call`, `localContentLibrary#getShares`). Retry 19:56 (après fix `8dda69b`) : ces 3 commandes sont **désormais répondues**. Aucune route REST appareil en 404 (tout en 200).

---

## 1. Architecture du flux d'ajout

L'app est **hybride** : natif Android + Flutter (assets présents, `libapp.so` manquant) + moteur natif « NewWiz » (C++/JNI/SWIG, `.so` absent de `base.apk`).

Chaîne d'appel de l'ajout (toutes preuves dans les fichiers cités) :

```
UI « Add a product » / SetupHomeTile
   └─ SetupController (defpackage/kwh.java)
        ├─ b() : télémétrie NFC puis lance le wizard natif
        │    oyh.h(obj, d8m.AddProduct, null, new ju(this,...,18), 2)
        │         └─ SetupSDKManager (defpackage/oyh.java) → r7m (WizardDescriptor)
        │              └─ SCINewWizManager.launchWizard(...)  [SWIG → NATIF]
        │                   com/sonos/sdk/setup/wrapper/SCINewWizManager.java
        │                   └─ WizardJNI.SCINewWizManager_launchWizard__SWIG_1 (NATIF, absent)
        └─ e() : callback de résultat du wizard (JSON {hhid, newHH, success})
```

- **`d8m.AddProduct`** : identifiant de service wizard (enum `LaunchService`, `com/sonos/sdk/setup/wrapper/LaunchService.java`, 86 services dont `AddProduct` / `AddProductPopup`).
- **`r7m`** (`defpackage/r7m.java`) : `WizardDescriptor(service, udn, params)` ; `udn` = identifiant de l'appareil ciblé.
- **`ju`** (`defpackage/ju.java`) : callback de résultat du wizard AddProduct — **jadx échoue** (`invoke`, 2068 unités d'instruction). C'est lui qui appelle `kwh.e(...)`.
- **`xtg`** (`defpackage/xtg.java`, `SystemSetupSwimlaneViewModel`) : bannière UI ; case 27 → télémétrie `u76.ADD_PRODUCT_FAILED/SUCCEEDED`, appelle `vec.c(...)`.

**Rôle des délégués Java** : le moteur natif ne sait pas parler au réseau lui-même ; il invoque les délégués Java :
- `com/sonos/sdk/setup/delegates/MuseDelegate.java` (2013 lignes, **136 handlers MUSE**) = les « mains » pour les appels MUSE (appareil + cloud).
- `com/sonos/sdk/setup/wrapper/WizardDiscoveryDelegate.java` (implémenté par `defpackage/af5.java`) = la « main » pour la découverte.

---

## 2. Flux pas à pas (avec preuves)

### 2.1 Découverte / apparition dans la liste (« visible » vs « addable »)

**Protocoles de découverte** (`com/sonos/sdk/setup/wrapper/SCDiscoveryProtocol.java`) :
`PROTOCOL_NONE / BLE / WIFI / SSDP / BT / INFO / CLOUD / LAN / ALL / SETUP_CAPABLE`.

**Voie de découverte par le wizard** (`defpackage/af5.java`, étend `WizardDiscoveryDelegate`) :
```java
public final void sendProductGetInfoRequest(String str) {   // str = UDN/serial
    ye5 ye5Var = (ye5) ye5.c.a();
    ...
    o62.L(r24Var, null, null, new nm4(7, null, ye5Var, str), 3);  // coroutine
}
public final void setActiveScan(boolean z) { ... new we5(...) ... }  // scan actif on/off
```
- `sendProductGetInfoRequest(udn)` : le moteur natif demande les **détails** d'un appareil découvert (modèle, nom, serial) pour l'afficher dans la liste. Route vers `defpackage/nm4.java` case 7 — **jadx échoue** (`invokeSuspend`, 1884 unités).
- **Corrélation log** : l'app récupère les infos appareil via `GET /api/v1/players/RINCON_.../info` (REST local, observé à 19:34, 19:36, 19:48, 19:53 et 19:56 dans `/tmp/sonosvm_lan.log`). **Toutes les réponses REST sont en 200 — aucune route appareil en 404** vers l'app.

**Bitmask de découverte** (`com/sonos/sdk/core/DiscoveredVia.java`) : `lan(1) | cloud(2)`. Un appareil peut être découvert via LAN **et/ou** cloud.

**« visible » vs « addable »** : aucun flag booléen simple `isAddable`/`canAdd` trouvé dans le code décompilé. L'apparition dans la liste = **découverte LAN** (SSDP/mDNS + `sendProductGetInfoRequest`). L'**addabilité** réelle est déterminée *à la volée* par le wizard natif + l'état cloud de l'appareil (voir §3 garde-fou « registered » et §4 cloud). Un appareil peut donc être **visible** (LAN) mais **non addable** (rejeter par le cloud / non « registered »).

### 2.2 Séquence au tap (clic sur l'appareil)

Séquence reconstruite (partiellement bloquée par jadx sur `ju`/`kyh`/`nm4`, complétée par le log terrain) :

1. `SetupController.b(otg, wq, v07, v072)` (`defpackage/kwh.java:95`) :
   - télémétrie NFC (`has_nfc` / `nfc_enabled` via `b8l`/`t7l`) ;
   - puis `oyh.h(..., d8m.AddProduct, null, new ju(this, otg, wq, v07, v072, 18), 2)` → **lance le wizard natif**.
2. Le moteur natif (via `MuseDelegate`/`WizardDiscoveryDelegate`) :
   - demande les infos appareil (`sendProductGetInfoRequest` → `nm4`) ;
   - ouvre une session WS vers l'appareil et émet une salve de commandes (voir §2.3) ;
   - effectue les appels cloud MUSE d'enrôlement (voir §4).
3. Le wizard rend un JSON `{hhid, newHH, success}` → `ju` → `SetupController.e(...)` (`defpackage/kwh.java:135`).

**Corrélation log — sessions WS d'énumération de l'app vers l'appareil virtuel.** Deux sessions observées (`ws upgrade` / `ws 101 OK`) : **19:48:20** (port 46244) et **19:56:08** (port 42064, après le fix `8dda69b` de 19:52).

Session **19:48** (la plus complète) :
```
19:48:19  GET /api/v1/players/RINCON_.../info            (infos appareil, REST local → 200)
19:48:20  WS upgrade /websocket/api ver=13 proto=v1.api.smartspeaker.audio → 101
19:48:20  subscribe: groups, devices, zones, upnpAlarmClock        (ACK)
19:48:20  settings#getRestrictedAdminSettings   (avec householdId + JWT app)  (ACK)
19:48:20  musicServiceAccounts#getPreferredMusicServiceAccount    (✗ SANS RÉPONSE)
19:48:20  unsubscribe: groups, devices          (désabonnement immédiat)
19:48:26  settings#getRestrictedAdminSettings   (re-poll ~6 s)               (ACK)
19:48:26  upnpSystemProperties#call ×2                                          (ACK)
19:48:26  upnpContentDirectory#call (GetAlbumArtistDisplayOption)  (✗ SANS RÉPONSE)
19:48:32  upnpSystemProperties#call ×2                                          (ACK)
19:48:32  localContentLibrary#getShares                           (✗ SANS RÉPONSE)
19:48:38  subscribe: playlists, upnpContentDirectory, favorites,
                     localContentLibrary, history                          (ACK)
19:48:38  unsubscribe: TOUT (zones, upnpAlarmClock, playlists, upnpContentDirectory,
                     favorites, localContentLibrary, history)
```
Lecture : l'app **sonde/énumère** l'appareil (infos + réglages admin + propriétés UPnP + partages) et s'abonne à plusieurs namespaces. **3 commandes WS sont revenues sans réponse de notre part** (`getPreferredMusicServiceAccount`, `upnpContentDirectory#call`, `getShares`) : le comptage log fait **53 commandes vs 50 frames répondues** sur la fenêtre 19:48–19:53. La session WS **n'a PAS été fermée** — elle est restée **vivante en pings** (`ws ping 192.0.2.126` jusqu'à ≥ 19:53:20) mais **sans aucun progrès** : l'énumération est bloquée en attente de ces 3 réponses. Le « unsubscribe massif » de 19:48:38 est un désabonnement de namespaces, **pas** une fermeture de session.

Session **19:56** (retry après fix `8dda69b`, 19:52) : les 3 commandes ci-dessus sont **désormais répondues** (`upnpContentDirectory#call → RESP`, `getShares → RESP`, à 19:56:08). → Le fix a levé le blocage d'énumération ; la suite (complétion de l'ajout) reste à vérifier (§7).

> ⚠️ Le log contient un JWT, un householdId et un email dans ces trames. **Ils ne sont volontairement pas recopiés ici.** Seules la structure (namespace/commande/horodatage) est rapportée.

### 2.3 Logique « addProduct » (`SetupController.e`, `defpackage/kwh.java:135-187`)

Extrait literal (les chaînes de log sont celles de l'app) :
```java
public final void e(otg otgVar, wq wqVar, JSONObject jSONObject, v07 v07Var, v07 v07Var2) {
    ...
    String string = jSONObject.getString("hhid");
    nwh nwhVar = nwh.a;                       // erreur « WizardError »
    if (string != null && string.length() != 0) {
        boolean zOptBoolean = jSONObject.optBoolean("newHH");
        // log: "addProduct isNewSonosSystem=" + zOptBoolean
        if (zOptBoolean) {
            // log: "addProduct claiming ownership of new system"
            this.i.e(string);                  // wl.e(hhid) : injection rôle OWNER (LOCAL)
        }
        ...
        boolean z = jSONObject.getBoolean("success");
        // log: "addProduct isSuccessful=" + z
        if (!z) { j6aVar.invoke(nwhVar); return; }   // → WizardError
        // log: "addProduct calling onSuccess"
        o62.L(w54Var, null, null, new gwh(this, otgVar, wqVar, a34Var, 1), 3); // télémétrie
        v07Var2.invoke(string);                // callback succès avec hhid
        return;
    }
    // log: "addProduct completed with empty systemId"
    j6aVar.invoke(nwhVar);                     // → WizardError
    // catch JSONException → log: "Parsing json from addProduct wizard failed"
    //                    → j6aVar.invoke(lwh.a)   // → JsonException
}
```

**Point clé — « claiming ownership of new system » (`newHH=true`)** : appelle `wl.e(hhid)` (`defpackage/wl.java`), qui est une **injection LOCALE** de rôle dans le `RolesCache` (SDK user `com.sonos.sdk.user`), **sans appel cloud** :
```java
public final void e(String str) {   // str = hhid
    // "RolesCache: <role> role injected for: '<hhid>'"
    // b6i.e(u9gVar, str)  +  this.q.put(str, new sth("OWNER", p()));  +  y(str);
}
```
→ Si `newHH=true` (nouveau système), l'app s'attribue le rôle OWNER localement. Pour un appareil **ajouté à un foyer existant** (`newHH=false`), cette branche est sautée.

**`vec.c` (`defpackage/vec.java`)** — géré par la bannière `xtg` case 27 :
- si `newHH` → programme une **réinitialisation de fuseau horaire** (« NewSystemTimeZones », case 24 `lb`) ;
- sinon → log « Existing household in ... timezone, will NOT be resetting timezone or timeserver ».

### 2.4 Rôle du polling `getProtectedSettings` / `getRestrictedAdminSettings`

Ces deux commandes apparaissent **à la fois** :
- **comme commandes WS appareil** (namespace `settings`) — c'est ce que l'app a envoyé à notre serveur (19:48) ;
- **comme appels cloud MUSE** dans le moteur wizard.

**Chemin cloud** (`defpackage/hwb.java` case 2, callback de `MuseDelegate.getRestrictedAdminSettings`) :
```java
rm8VarS = m9a.s(((a) w33Var2).f(str2));        // transport → client API
obj = museDelegate2.getAuthorization(this);    // token JWT
objF = rm8VarS.f(this, null, (String) obj, z); // appel CLOUD authentifié
// désérialisation en RestrictedAdminSettings
```
`rm8.f(...)` (`defpackage/rm8.java:185-213`) = appel cloud :
```
GET /households/{householdId}/settings/restrictedAdmin   (auth: JWT)
```
`rm8` expose aussi : `getProtectedSettings` = `/households/{householdId}/settings/protected/{setting}`, `getProtectedAdminSettings` = `/households/{householdId}/settings/protectedAdmin/{setting}`, `getRestrictedAdminSettings` = `/households/{householdId}/settings/restrictedAdmin`.

**Orchestration** : le moteur natif **sonde** ces réglages (poll ~6 s observé) pendant l'ajout pour valider l'état de l'appareil/foyer. **Silence yéti → l'app piétine puis ferme la session** (c'est exactement le comportement vu à 19:14 avant le fix `3079aa0`, et partiellement à 19:48). Le fix récent (répondeur `getProtectedSettings`/`getRestrictedAdminSettings` dans `sonosvm/src/sonosvm/httpd.py`) a stoppé le *piétinement*, mais la session a quand même été teardown → l'échec est **ailleurs** (cloud ou another sonde).

**Schéma `RestrictedAdminSettings`** (`defpackage/b6g.java`, modèle `com.sonos.sdk.muse.v1.model.RestrictedAdminSettings`) — 8 champs, seul `_objectType` requis :
| # | champ | type |
|---|-------|------|
| 0 | `_objectType` | String (**requis**, = « restrictedAdminSettings ») |
| 1 | `explicitContentFiltering` | Boolean (opt) |
| 2 | `userMetricsTracking` | Boolean (opt) |
| 3 | `recentlyPlayed` | Boolean (opt) |
| 4 | `accessPolicy` | `AccessPolicy` (opt) |
| 5 | `autoUpdatesEnabled` | Boolean (opt) |
| 6 | `hhSwgenState` | String (opt) |
| 7 | `museHHName` | String (opt) |

> La réponse actuelle de `httpd.py` (champs 1,2,3,5,6,7 + `_objectType`) est **structurellement valide** (il manque `accessPolicy`, optionnel). Donc la forme n'est probablement **pas** la cause directe de l'échec — mais le **contenu** (`museHHName`, `hhSwgenState`) pourrait être comparé par le wizard.

### 2.5 Dépendance cloud — l'enrôlement est un appel MUSE

`MuseDelegate` (`com/sonos/sdk/setup/delegates/MuseDelegate.java`) expose les commandes d'enregistrement ; **la plupart sont des appels cloud** via `dispatchMuseCallWithResult` → callback (`rwb`/`mwb`/`xwb`/...) → client `rm8`/`fm8` :
- `enrollDevices` (ligne 497) → `rwb` → `fm8` cloud (PortableSurroundsEnrollDevicesBody : primaryId, devices) ;
- `enterConfigMode` (505) / `exitConfigMode` (515) → `mwb` (cloud) ;
- `getRegistrationStatus` (805) → `xwb`, utilise le **transport appareil** (`((a) w33Var).i(target)` → endpoint `y8e`) ;
- `transferDeviceRegistration` (1756), `unenrollDevices` (1770).

**Endpoints REST foyer (cloud)** trouvés (clients `rm8`/`fm8`/`isa`) :
`/households/{householdId}/{alarms, areas, devices/local, entitlements, groups, history, localContentLibrary, musicServiceAccounts/preferred, portableSurrounds/{deviceDocking,deviceEnrollment,deviceLocation,deviceUnenrollment}, settings/{protected,protectedAdmin,restrictedAdmin}, systemTime/timeZone, zones/...}`.

**Scopes OAuth** (`defpackage/zwc.java:8`) : `openid, identity-read-basic, identity-write-creds, password-reset-complete, verify-email-complete, **add-player**, remove-player, hh-config, hh-config-admin, partner-auth, playback-control-all, offline_access`. Le scope **`add-player`** (présent dans le JWT de l'app) confirme que l'ajout d'un lecteur est une **opération cloud autorisée par scope**.

> **L'endpoint cloud précis « add player to household » n'a pas été localisé** (le scope `add-player` existe, mais la route exacte n'est pas identifiée dans le code décompilé). **Lacune §8.**

---

## 3. Garde-fou critique : « unregistered player » (découverte majeure)

`com/sonos/sdk/musetransport/a.java:398-405` (avant d'ouvrir une connexion WS persistante) :
```java
by9 by9Var = (by9) objN;
if (by9Var == null) throw new MuseTransportError.NoConnection();
if (!by9Var.i.a.a(vch.b)) {                       // vch.b = bit 256 = "isRegistered"
    d07.x("Cannot open persistent connection to unregistered player ", by9Var.a, ...);
    throw MuseTransportError.UnregisteredDevice.a;
}
```

**Décodage du bitmask d'état appareil `vch`** (`defpackage/vch.java`, map `o`) :
| bit | valeur | nom |
|-----|--------|-----|
| `vch.b` | 256 | **isRegistered** |
| `vch.c` | 128 | isNotQuarantined |
| `vch.d` | 64 | isOperationallyCompatible |
| `vch.e` | 32 | isViableCandidate |
| `vch.f` | 16 | isAtLeastAccessory |
| `vch.g` | 8 | isAtLeastSatellite |
| `vch.h` | 4 | supportsTopology |
| `vch.i` | 2 | isNotLowPerformance |
| `vch.j` | 1 | isNotPortable |

Le bit `isRegistered` est positionné dans `defpackage/ay9.java:67-69` :
```java
if (zx9Var.h) {                 // zx9.h = booléen « registered »
    vchVar = vchVar.c(vch.b);   // pose le bit isRegistered
}
```
`zx9` est construit par `defpackage/fdh.java:86` et `defpackage/ec.java:240` avec le booléen « registered » en **dernier argument**, dérivant de la couche découverte (statut d'enregistrement cloud / état déclaré de l'appareil). Les logs associés (`defpackage/ye3.java:1158-1160`) confirment : `if (wchVar2.a.a(vch.b)) { ... " is registered." }`.

**Implication SonosVM** : si l'appareil virtuel n'est pas jugé « registered », l'app **refuse la connexion persistante**. Or le log montre que l'app **a quand même ouvert** une WS vers notre appareil (19:48) — donc soit l'appareil a été jugé « registered » (identité/modèle/serial acceptés), soit ce garde-fou protège une connexion *différente* (persistante vs sonde transitoire). **À confirmer** (§8). C'est un mécanisme de premier ordre à surveiller : l'identité présentée par l'appareil (serial, modèle, statut) doit être cohérente et « crédible » pour l'app.

---

## 4. Branches d'erreur (ADD_PRODUCT_FAILED / « onError »)

**Types d'erreur wizard** (classes `defpackage/{nwh,lwh,mwh}.java`, étendent `owh`) :
- `nwh.a` = **« WizardError »** → déclenché par `success=false` **ou** `hhid` vide (« addProduct completed with empty systemId »).
- `lwh.a` = **« JsonException »** → échec de parsing du JSON du wizard (« Parsing json from addProduct wizard failed »).
- `mwh.a` = **« Other(message=...) »** → autre (ex. « Error persisting Sonos SystemId to sonosSystemManager from JoinExistingWizard »).

**Chemin UI** (`defpackage/xtg.java`, `SystemSetupSwimlaneViewModel`) : case 27 → émet la télémétrie `u76.ADD_PRODUCT_FAILED` / `ADD_PRODUCT_SUCCEEDED` (`defpackage/u76.java` : `ADD_PRODUCT_SUCCEEDED(10,"good","add_product")`, `ADD_PRODUCT_FAILED(-20,"bad","add_product")` — **analytics uniquement**), logs « Banner SetupHomeTile ran the AddProductWizard », « addProduct failed », « SetupHomeTile AddProductWizard JSON parsing failure », puis appelle `vec.c(...)`.

**Branches d'échec concrètes** (dans `kwh.e`) :
1. `hhid` absent/vide → `WizardError`.
2. `success=false` → `WizardError`.
3. `JSONException` sur le résultat → `JsonException`.
4. (en amont) échec d'un appel MUSE cloud → `MuseTransportError` / erreur formatée via `qwb` (`sendFailure(listener, name, formatMuseError(...))`).

**Message utilisateur** « There was a problem adding your product to your system. Try again later » : **absent** de `resources.arsc` et des dex (seules des variantes Alexa/Google Assistant/Sonos Voice existent). Il est donc généré par :
- le **moteur natif** (`.so`, absent), ou
- **Flutter** (`libapp.so`, absent), ou
- une **réponse cloud** (message d'erreur MUSE).
→ **On ne peut pas le corriger côté appareil seul** s'il reflète un rejet cloud. **Lacune §8.**

**Aucune route REST appareil en 404** : toutes les requêtes REST de l'app vers notre serveur (`GET /api/v1/players/{udn}/info`) ont reçu **200**. Le blocage observé à 19:48 n'est **pas** un 404 de route mais **3 commandes WS sans réponse** (§2.2) — corrigées par `8dda69b`. Pour le contract appareil complet (routes exposées par le firmware réel), se référer à `sonosvm/docs/API_V1.md` (§1 table des 425 routes, table brute `/tmp/anacapad_re/routerecords.txt`) — doc d'un **autre agent**, citée ici simplement comme référence croisée.

---

## 5. Dépendances cloud vs locales

| Étape | Local (appareil) | Cloud (MUSE) |
|-------|------------------|--------------|
| Découverte / apparition liste | ✅ SSDP/mDNS + `sendProductGetInfoRequest` | ✅ (voie `CLOUD`, bitmask `DiscoveredVia`) |
| Infos appareil (`/api/v1/players/{udn}/info`) | ✅ REST local | — |
| Session WS + subscriptions + sondes settings | ✅ (namespace `settings`, `upnp*`, etc.) | — |
| `getRestrictedAdminSettings` / `getProtectedSettings` | ✅ commande WS appareil | ✅ **aussi** appel cloud `/households/.../settings/...` |
| **Ajout au foyer (add-player)** | ❌ | ✅ **scope `add-player`, `/households/{hhid}/...`** |
| Enrôlement (`enrollDevices`, `enterConfigMode`) | — | ✅ appel cloud |
| « claiming ownership » (`newHH=true`) | ✅ injection `RolesCache` locale (`wl.e`) | — |
| Garde-fou « registered » | ✅ bit `vch.b` (dérive de l'état déclaré/cloud) | (état cloud) |

**L'ajout fonctionne-t-il si le cloud est injoignable ?** Très probablement **non** pour le rattachement au foyer (étape cloud). Le moteur peut sonder l'appareil en local, mais le `add-player` est une opération cloud scopée. **Un appareil 100 % offline ne peut pas être « ajouté à un foyer » via le chemin cloud normal.**

**Serial « removed from household »** : si l'appareil virtuel imite un « donor » dont le serial a été retiré d'un foyer, le cloud peut **refuser** le ré-enrôlement (serial déjà associé / état incohérent). Hypothèse forte pour l'échec observé. **Non vérifiable en analyse LAN seule** (§8).

---

## 6. Recommandations actionnables pour SonosVM (sans implémentation)

> Objectif : rendre l'appareil virtuel **ajoutable**. Classées par priorité. **Aucune de ces actions n'est implémentée ici** (contrainte : analyse/doc uniquement).

**P0 — Cible le côté cloud (vrai blocage probable)**
1. **Vérifier l'identité/serial présenté** : utiliser un serial **propre et non « deregistered »** (pas celui d'un donor « removed from household »). Un serial déjà vu du cloud est un candidat n°1 au rejet `add-player`.
2. **Instrumenter le trafic cloud de l'app** (proxy/mitm sur `*.sonos.com`, hors LAN Sonic) pour **capturer la route `add-player` exacte** et sa réponse d'erreur. C'est la seule façon de connaître le motif réel du refus (route + code d'erreur MUSE). → répond aux lacunes §8.
3. **Envisager un mode « foyer local »** : chercher dans l'app s'il existe un chemin d'ajout **sans cloud** (scopes `hh-config`/`offline_access`). Si oui, c'est la voie à satisfaire ; sinon, l'ajout offline est structurellement impossible.

**P1 — Satisfaire les sondes appareil (nécessaire mais pas suffisant)**
4. **Garantir des réponses complètes et stables** à : `GET /api/v1/players/{udn}/info`, `settings#getRestrictedAdminSettings`, `settings#getProtectedSettings`, `upnpSystemProperties#call`, `upnpContentDirectory#call`, `localContentLibrary#getShares`, `musicServiceAccounts#getPreferredMusicServiceAccount`. **Faits vérifiés (log 19:48–19:56)** : à 19:48 ces 3 commandes WS — `getPreferredMusicServiceAccount`, `upnpContentDirectory#call` (GetAlbumArtistDisplayOption), `getShares` — sont revenues **sans réponse** (53 cmd vs 50 frames), figeant l'énumération (session vivante en pings, **aucun progrès**) ; le retry 19:56 après fix `8dda69b` les voit **répondues**. Aucune route REST en 404 (tout en 200). → S'assurer que ces handlers WS restent implémentés et stables ; croiser avec le contract appareil (`sonosvm/docs/API_V1.md`, table des 425 routes — doc d'un autre agent).
5. **Remplir `RestrictedAdminSettings` avec un contenu crédible** : `museHHName` et `hhSwgenState` pourraient être comparés par le wizard à l'état du foyer. Tester des valeurs cohérentes (et observer si le teardown change).
6. **Supporter tous les namespaces subscribable** observés : `groups, devices, zones, upnpAlarmClock, playlists, favorites, history, localContentLibrary, upnpContentDirectory` (+ ACK subscribe/unsubscribe).

**P2 — Levier « registered » (§3)**
7. **Faire en sorte que l'appareil soit jugé « registered »** : le bit `vch.b` dépend de l'état déclaré (découverte/cloud). S'assurer que l'appareil ne tombe ni en « quarantined » ni en « not operationally compatible » (bits `vch.c`/`vch.d`). Surveiller les logs « is registered. » côté app.
8. **Cohérence d'identité sur tous les canaux** : même serial/modèle/nom en REST (`/info`), en WS, et (le cas échéant) en cloud. Toute divergence peut déclencher un rejet.

**P3 — Diagnostic**
9. **Corréler une nouvelle tentative d'ajout** avec un log serveur complet (durée session, dernière commande avant teardown) pour distinguer « échec cloud » (session courte, teardown net) vs « sonde appareil non satisfaite » (poll sans réponse).
10. **Ne pas tuer / redémarrer le serveur LAN existant** (pid 1631876) pendant ces tests ; les sonde réseau vers les appareils du LAN restent **interdites**.

---

## 7. Questions ouvertes

1. **Route cloud `add-player` exacte** + conditions de rejet (serial déjà-used ? modèle non-supporté ? entitlement foyer ?). *Affinement §9-Q2* : candidat principal = `POST /households/{hhid}/assignedPlayer/assignment/{sourceDeviceId}` (`defpackage/ok8.java:38`, « addAssignment ») ; enregistrement cloud via `GET /players/{playerId}/devices/registration` (`defpackage/oae.java`). La route « add player » finale n'est pas formellement confirmée (le moteur natif est absent).
2. **Le garde-fou « unregistered player » (§3)** bloque-t-il la session observée à 19:48, ou l'appareil a-t-il été jugé « registered » ? (La WS a bien été ouverte.)
3. **Existe-t-il un chemin d'ajout local/hors-ligne** (sans cloud) dans l'app ?
4. **Teardown à 19:48:38** : *résolu partiellement (§9)* — ce n'était **pas** une fermeture de session (désabonnement de namespaces uniquement ; session restée **vivante en pings** ≥ 19:53). Le retry **19:56** (toutes commandes répondues) est **resté en pings sans progrès** → le wizard attend **autre chose** (cloud `add-player`/registration, ou événement d'état device manquant). Tests dynamiques T1-T4 (§9-Q3) pour trancher.
5. **Origine du message utilisateur** « There was a problem adding your product... » (natif / Flutter / cloud).
6. **`museHHName` / `hhSwgenState`** : sont-ils comparés à l'état du foyer par le wizard ? Quelles valeurs acceptées ?
7. **`ju` / `kyh` / `nm4`** (jadx en échec) : séquence exacte au tap et callback de résultat du wizard.

---

## 8. Lacunes de l'analyse (outillage)

- **REA indisponible de façon permanente** : `REA_JADX_MCP_JAR is not set`, `retry_class=never` → impossible de décompiler les méthodes échouées via REA. **Bascule sur jadx/strings** conformément à la consigne.
- **jadx en échec** sur les méthodes critiques (dump sauté) :
  - `defpackage/ju.java` → `invoke` (2068 unités) — callback résultat wizard AddProduct ;
  - `defpackage/kyh.java` → `invokeSuspend` (2742 unités) — coroutine de lancement wizard ;
  - `defpackage/nm4.java` → `invokeSuspend` (1884 unités) — `sendProductGetInfoRequest` (découverte) ;
  - `defpackage/bxb.java`, `defpackage/wl.java` (`x`/`z`), `defpackage/oyh.java` (`f`).
  → Ces méthodes sont **partiellement reconstruites** via le contexte (constructors, appelants, logs), pas via leur corps.
- **Moteur natif absent** : les `.so` `WizardJNI`/`SCINewWizManager`/Flutter ne sont pas dans `base.apk` (split incomplet / téléchargement runtime). L'**orchestration exacte** du moteur (quel appel, dans quel ordre) reste **partiellement inconnue** ; elle est déduite des délégués Java (ses « mains »).
- **Trafic cloud non observable** en analyse LAN seule → la raison **réelle** du rejet d'ajout (côté MUSE) n'est pas prouvée, seulement déduite (scopes `add-player`, endpoints `/households/...`, garde-fou « registered »).

---

## 9. Pistes sonosvm (réponses aux 3 questions ciblées)

> Contexte empirique (log live) : la session **19:56** (après fix `8dda69b`) a eu **toutes** ses commandes d'énumération répondues (1 frame chacune), puis la session WS est restée **en pings seuls** sans progrès (ni `getProtectedSettings`, ni `addProduct`, ni teardown) — même forme que 19:48. **Conclusion : les 3 commandes sans réponse de 19:48 n'étaient PAS le blocage du wizard.** Le wizard attend **autre chose**.

### Q1 — Chaîne `isRegistered` : qui pose le bit `vch.b`(256), et peut-on le satisfaire localement ?

**Chaîne complète (preuve fichier:ligne)** :
1. **Garde-fou** : `com/sonos/sdk/musetransport/a.java:402-404` — `if (!by9Var.i.a.a(vch.b))` → « Cannot open persistent connection to unregistered player » → `MuseTransportError.UnregisteredDevice`.
2. **Pose du bit** : `defpackage/ay9.java:67-69` — `if (zx9Var.h) { vchVar = vchVar.c(vch.b); }` ; nom du bit : `defpackage/vch.java:52` (`vch.b`↔« isRegistered », valeur 256).
3. **Source de `zx9.h`** : booléen passé en **dernier arg** de `new zx9(...)` par `defpackage/fdh.java:86` et `defpackage/ec.java:240`. `fdh` = `buildFromRealDeviceInfo(muse.v1.DeviceInfo, String, boolean registered) → LanService` (`defpackage/fdh.java:16`). Le booléen vient de la **couche découverte** (appelant via `jdh.f` ← `tf5.java:266`).
4. **Donnée qui alimente le bit = réponse CLOUD MUSE** :
   - `com/sonos/sdk/muse/v1/model/DiscoveryInfo.java:138-152` (toString) : `{device, playerId, objectType, householdId (d), locationId, deviceId, groupId, websocketUrl, restUrl, allowGuestAccess (Boolean j), credentialTypeAllowed}` — c'est la **réponse cloud** de découverte.
   - `com/sonos/sdk/muse/v1/model/Player.java:138` : champ **« isUnregistered » (j)**.
   - `com/sonos/sdk/muse/v1/model/SecureRegState.java:20` : enum cloud `UNKNOWN / UNREGISTERED / LEGACY_REGISTERED / SECURE_REGISTERED / TRANSFER / OFFLINE / PREP_TRANSFER`.
   - Endpoint cloud : `GET /players/{playerId}/devices/registration` (`defpackage/oae.java`) ; modèle `DevicesGetRegistrationStatus200Response` (`SecureRegStatus`+`SecureRegState`, `defpackage/wa5.java`).
   - « Registration check » : `defpackage/ye3.java:1105-1167` — si le device n'a **pas** le bit `vch.b`, l'app appelle un callback (`g17.invoke`, l.1137) qui **rafraîchit** le device (verdict cloud), puis loggue « is/is not registered » (l.1154-1165).

**Réponse sonosvm** : le bit `isRegistered` est **piloté par la vue CLOUD de l'appareil** (statut d'enregistrement du serial côté MUSE), **pas** par un champ/événement que le device émet sur le WS local. **On ne peut pas le satisfaire par une sonde locale** (pas de champ `/info` ni d'événement WS qui le pose directement). Il est **structurellement cloud** : si le serial du device virtuel est `UNREGISTERED`/« removed from household » côté cloud, l'app le verra *unregistered* et refusera la connexion persistante.
→ **Nuance** : l'appareil **apparaît quand même** dans la liste (découverte LAN) et l'app **a ouvert** une WS à 19:48/19:56 → le garde-fou `UnregisteredDevice` n'a pas bloqué *ces* sessions (soit l'appareil a été jugé « registered », soit ce garde protège une connexion *persistante* distincte de la sonde transitoire). **À trancher dynamiquement** (test T1/T2 ci-dessous).

### Q2 — Chemin d'ajout local (local-only) : existe-t-il ?

**Preuves** :
- **Aucun** `localSetup` / `LocalSetup` / `LocalMuse` dans tout le code décompilé (grep vide).
- Services wizard (`com/sonos/sdk/setup/wrapper/LaunchService.java`) : `AddProduct / AddProductPopup / AddAccessory / AddStereo / AddSub / AddSurrounds / AddZone / AddSVC / AddFronts / AddVoiceService / AccessoryAddSwap / AddAlexa / AddGoogleAssistant` — **aucune variante « local »**.
- **Ajout d'un player au foyer = exclusivement cloud** :
  - `POST /households/{householdId}/assignedPlayer/assignment/{sourceDeviceId}` = `addAssignment` (`defpackage/ok8.java:38`), `removeAssignment` (l.153) ;
  - enrôlement surround : `/households/{hhid}/portableSurrounds/deviceEnrollment` (`defpackage/fm8.java`) ;
  - `GET /households/{hhid}/devices/local` = `getLocalDevices` (`defpackage/tk8.java:33`) — **lecture** des devices locaux d'un foyer (pas un chemin d'ajout).
- Les routes `/players/{playerId}/...` sont du **contrôle device-local** (power, volume, voice, zones/unjoin, trueplay, audioClip, effectiveSettings…) — **aucune** route d'ajout au foyer.
- Scopes `hh-config` / `offline_access` : référencés **uniquement** dans la liste statique `defpackage/zwc.java:8` (scopes OAuth), **pas** dans un chemin d'ajout local dédié.

**Réponse sonosvm** : **il n'y a PAS de chemin d'ajout local-only.** L'ajout d'un player au foyer passe par la route cloud `add-player` (`/households/{hhid}/assignedPlayer/assignment`, scope `add-player`). Le `hh-config`/`offline_access` ne déclenchent pas d'ajout local. → **Pour un SonosVM 100 % hors-ligne, l'étape cloud « add to household » est structurellement impossible à satisfaire** ; le device virtuel ne peut au mieux préparer le terrain (découverte + sondes + statut), pas conclure l'ajout via le chemin normal.

### Q3 — Ce que le wizard natif attend après l'énumération (débloquer le moteur)

**Preuves** :
- **Machine à états device « services »** (`defpackage/ye3.java`) : suit par device (`by9`) les champs **museHouseholdId** (`c`), **Muse API** (`f`), **registration** (bit `vch.b`), `websocketUrl`, `softwareVersion`, et les compare aux **événements topologie** :
  - « Household Id for X mismatch from topology » (`ye3.java:585`) ;
  - « Muse API for X mismatch from topology » (l.582) ;
  - « registration state changed for X. current: registered/unregistered » (l.629-636) ;
  - « Device X found via {LAN/cloud} for household {hhid} » (`p0`, l.549-551).
- Le bit `isRegistered` est **rafraîchi par un appel cloud** quand absent (`ye3.java:1130-1142`).
- **Limite** : le moteur natif (`.so`) est **absent** → son déclencheur *interne* exact (quel appel/engine state lance `addProduct`) **n'est pas observable** statiquement. On ne peut que déduire des délégués Java et de la machine à états.

**Lecture du blocage 19:56** : l'énumération (sondes + subscriptions) est **terminée et répondue**, mais le wizard **ne progresse pas** (session en pings, pas d'`addProduct`). Deux causes candidates (non exclusives) :
- **(a) Côté cloud** : le wizard a lancé (ou attend) l'appel cloud `add-player`/`assignedPlayer/assignment`, qui **échoue ou piétine** (serial unregistered / removed-from-household / identité incohérente). Invisible en LAN seul.
- **(b) Côté device** : le wizard attend un **événement d'état device** (topologie `groups`/`devices` avec `householdId` + statut registered cohérents) que notre device **n'émet pas**, donc la machine à états `ye3` ne voit aucun changement et le moteur n'avance pas.

**Réponse sonosvm / pistes** :
- **Événements à émettre** (hypothèse b) : pousser des événements WS `groups`/`devices` (topologie) avec un **museHouseholdId stable et cohérent** avec le foyer de l'app, et un **statut registered stable** (pas de flip-flop), pour que `ye3` voie « Device X … for household … » et que le moteur débloque. **Spéculatif** — à valider par test.
- **Cible la plus probable (a)** : l'identité/serial du device virtuel doit être **crédible côté cloud** (pas un serial « removed from household »). C'est le levier n°1, mais il est **cloud**, pas device.

**Tests dynamiques qui trancheraient** (le wizard natif + le cloud étant hors d'atteinte en analyse statique) :
- **T1 — Proxy cloud de l'app** (mitm sur `*.sonos.com`, *hors* LAN Sonic) pendant une tentative d'ajout : voir si l'app appelle `assignedPlayer/assignment` / `devices/registration` et **quelle réponse** (200/4xx) → tranche (a) vs (b).
- **T2 — Logcat app** (filtres « Registration check », « is registered », « Household Id … mismatch », « registration state changed ») pendant l'ajout : montre si l'app juge le device registered et quel householdId elle attend.
- **T3 — Émettre des événements topologie** (`groups`/`devices` WS avec householdId + registered cohérents) et observer si le wizard **avance** (sortie de pings, `addProduct`) → tranche (b).
- **T4 — Comparer avec un vrai appareil** (Era .132 / ampli .214, *lecture seule*) : quelles commandes/topologie un appareil « addable » reçoit-il que « Virtual Room » n'a pas.

**Synthèse §9** : le blocage 19:56 n'est **pas** les sondes device (elles sont répondues). Il est **soit cloud** (add-player/registration sur un serial peu crédible — cause la plus probable, **non corrigeable côté device seul**), **soit** un **événement d'état device manquant** (topologie registered/household) — testable par T3. Le chemin d'ajout est **exclusivement cloud** (Q2) ; le bit `isRegistered` est **purement cloud** (Q1). Donc pour SonosVM offline : l'ajout « normal » ne peut pas aboutir ; au mieux préparer découverte + sondes + statut, et éventuellement émettre la topologie attendue.

---

## 10. Index des preuves (fichiers absolus)

| Sujet | Fichier |
|-------|---------|
| SetupController (lancement + résultat addProduct) | `<repo>/apk_jadx/sources/defpackage/kwh.java` |
| SetupSDKManager (launch wizard) | `<repo>/apk_jadx/sources/defpackage/oyh.java` |
| WizardDescriptor (service/udn/params) | `<repo>/apk_jadx/sources/defpackage/r7m.java` |
| Callback résultat wizard (jadx échec) | `<repo>/apk_jadx/sources/defpackage/ju.java` |
| Coroutine lancement wizard (jadx échec) | `<repo>/apk_jadx/sources/defpackage/kyh.java` |
| Découverte getinfo (jadx échec) | `<repo>/apk_jadx/sources/defpackage/nm4.java` |
| Bannière UI add product | `<repo>/apk_jadx/sources/defpackage/xtg.java` |
| Timezone reset (newHH) | `<repo>/apk_jadx/sources/defpackage/vec.java` |
| Injection rôle OWNER (local) | `<repo>/apk_jadx/sources/defpackage/wl.java` |
| Erreurs wizard (WizardError/Json/Other) | `<repo>/apk_jadx/sources/defpackage/{nwh,lwh,mwh,owh}.java` |
| Télémétrie add_product | `<repo>/apk_jadx/sources/defpackage/u76.java`, `gwh.java` |
| Délégué MUSE (136 handlers) | `<repo>/apk_jadx/sources/com/sonos/sdk/setup/delegates/MuseDelegate.java` |
| Délégué découverte (SWIG) | `<repo>/apk_jadx/sources/com/sonos/sdk/setup/wrapper/WizardDiscoveryDelegate.java`, `defpackage/af5.java` |
| Protocoles découverte | `<repo>/apk_jadx/sources/com/sonos/sdk/setup/wrapper/SCDiscoveryProtocol.java` |
| Bitmask découverte LAN/cloud | `<repo>/apk_jadx/sources/com/sonos/sdk/core/DiscoveredVia.java` |
| Client API cloud MUSE (households) | `<repo>/apk_jadx/sources/defpackage/rm8.java` |
| Schéma RestrictedAdminSettings | `<repo>/apk_jadx/sources/defpackage/b6g.java` |
| Routing getRestrictedAdminSettings | `<repo>/apk_jadx/sources/defpackage/hwb.java` |
| Garde-fou « unregistered player » | `<repo>/apk_jadx/sources/com/sonos/sdk/musetransport/a.java` (l.398-405) |
| Bitmask état appareil (isRegistered…) | `<repo>/apk_jadx/sources/defpackage/vch.java` |
| Pose du bit registered | `<repo>/apk_jadx/sources/defpackage/ay9.java` (l.67-69), `zx9.java`, `fdh.java`, `ec.java` |
| Logs « is registered. » | `<repo>/apk_jadx/sources/defpackage/ye3.java` (l.1130-1160) |
| Scopes OAuth (add-player…) | `<repo>/apk_jadx/sources/defpackage/zwc.java` |
| Transport MUSE (connexion persistante) | `<repo>/apk_jadx/sources/com/sonos/sdk/musetransport/a.java` |
| Log corrélation terrain (lecture seule) | `/tmp/sonosvm_lan.log` (sans donnée sensible recopiée) |

---
*Fin de document — analyse statique, aucune exécution, aucune sonde LAN. REA indisponible ; méthodes jadx en échec notées §8. Pistes sonosvm + tests dynamiques T1-T4 : §9.*