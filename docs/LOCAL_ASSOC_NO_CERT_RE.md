# Association / groupage LOCAL sans certificat device genuin — RE statique

**Date : 2026-12-23.** Question user : « créer des devices **sans certificats** et les
associer en local pour faire des groupes » ; indice vu en ligne « quand le MDP est
corrompu on peut quand même associer en local normalement ». Objectif : élucider la
**voie d'association/groupage locale SANS certificat device genuin**, et si elle existe,
quelles gates restent.

**Suite directe de** `CERT_CHAIN_VALIDATION.md` §6 (voie « unregistered » rouverte, gaps
**G2/G5/G6** y déclarés) — ce doc les **tranche**. Croise `APP_ADD_FLOW.md` (ajout = cloud
MUSE) et `JOIN_FLOW_RE.md` (groupage = cloud, SOAP local refusé 800).

**Sources (UNTRUSTED, statique uniquement, JAMAIS exécuté)** :
- APK `com.sonos.acr2` v92.01.7 via jadx : `apk_jadx/sources/` (`defpackage/lvk,lmi,xwf,
  vch,ap3,cc9,af5` ; `com/sonos/sdk/certval/*` ; `com/sonos/sdk/setup/wrapper/SCIUrlRequest` ;
  `com/sonos/sdk/musetransport/a`).
- Firmware fw86.10 : `upd_re/work_8610_m17/extracted/bin/anacapad` (14 Mo, ELF PPC stripped)
  + `upd_re/work_8610_m17/rootfs86/lib/libsonos-certval.so.2` + `libsonos-root-cert-bundle.so.2`
  + `rootfs86/etc/fallback_trusted_roots.rcb`. Méthode = `grep -a` strings SEULEMENT.
- Firmware 86.12 Fenway (Sub) : `upd_re/sub/m8/app_install_8612/bin_anacapad` (corroboration).
- **Aucun secret** (HHID/JWT/apikey/valeur de cert/SAN user : rien ici). `anacapad.orig` non touché.

---

## 0. Résumé exécutif — verdict aux 5 questions

| # | Question | Verdict | Confiance |
|---|---|---|---|
| **Q1** | Quand un device est-il `URL_TARGET_UNREGISTERED` ? | Le `Target` est **décidé par le SDK natif Wizard** (SWIG/JNI), pas le Java. Sémantique dérivée : *non enrôlé / pas dans un foyer* (factory, 1ᵉʳ ajout, ou identité MDP invérifiable) → UNREGISTERED ; *déjà enregistré* → REGISTERED. Le **choix du mode TLS** qui en découle est **observé**. | sémantique **dérivé**, mode TLS **observé** ; décision native = **gap** |
| **Q2 (G2)** | Le mode abaissé (`xwf.c`→`Any*`) accepte-t-il un cert **NON genuin** ? | **NON.** Le mode abaissé **ne court-circuite PAS le root-check** : il valide toujours via `mbedtls_x509_crt_verify_with_profile` contre un **bundle de racines Sonos** (variante *legacy*), + « Sonos field checks ». Il ne relâche que : (a) bundle racines *legacy*, (b) expiry (`AnyExpiredUnregistered`), (c) **liaison d'identité** (pas d'UDN/HHID passé). Un cert **auto-signé / faux CA** ne chaîne à **aucune** racine Sonos → **rejeté** (`BADCERT_NOT_TRUSTED`→`Invalid`). | **observé** (archi native + Java) |
| **Q3** | La garde `isRegistered` bloque-t-elle l'**ajout**, ou seulement les connexions persistantes ? | Seulement les **connexions persistantes WS** (contrôle runtime), **pas** l'étape d'ajout/enrôlement elle-même. `a.java:402` lève `UnregisteredDevice` à l'ouverture d'une `PersistentConnection`. L'ajout passe par le wizard + cloud (cf. Q5). | **observé** |
| **Q4** | Voie firmware « recovery / MDP corrompu / config mode » → association/groupage LOCAL ? | Le firmware a bien **config mode** (header HTTP local `x-rincon-configmode`, propagé aux membres bonded), **recoveryAP**, **factory reset**, **recoverBondedZone**, **mode offline** (guest policy + PSK), et un **canal local DTLS-PSK**. **MAIS** aucune de ces voies ne fournit d'association/groupage **sans cert** pour un device factice : le serveur TLS device **« Requires Device Certificate »**, l'enrôlement exige **« Securely Registered »** (cloud), et le canal DTLS-PSK local exige des **PSK distribués via l'enrôlement foyer**. | **observé** (strings firmware) ; « pas de voie contournée » = **dérivé** |
| **Q5** | Device **sans cert genuin** : (a) découvert, (b) associé, (c) groupé ? | **(a) OUI** (découverte mDNS/SSDP locale, sans cert). **(b) NON** via l'app : gate TLS cert (certval app **+** « Requires Device Certificate » device) **+** enrôlement cloud (« Securely Registered »). **(c) NON** pour un device sans cert : le groupage est cloud-orchestré (refus local 800) et exige des membres déjà enrôlés/crédibles. | (a) observé ; (b)(c) **dérivé** des gates |

**Verdict global** : la voie « unregistered/local » **existe réellement** (mode TLS abaissé,
config mode local, recoveryAP, mode offline, canal DTLS-PSK), mais **elle ne contourne pas
le certificat genuin** pour un device factice. Elle relâche *legacy/expiry/liaison d'identité*,
**pas l'authenticité de la chaîne**. Un device sans cert genuine Sonos **apparaît** (découverte)
mais **ne peut pas être enrôlé ni groupé** par le flux normal. L'indice « MDP corrompu →
association locale » se résume à : la corruption MDP (partition identité/modèle) empêche le
device d'atteindre « Securely Registered », donc l'app le traite en *unregistered* — ce qui
**n'ouvre** qu'un TLS **abaissé mais toujours ancré aux racines Sonos**, pas une porte sans cert.

---

## 1. Q1 — Détermination du `Target` (registered vs unregistered)

### 1.1 Le `Target` est un valeur SWIG du SDK natif Wizard — observé

`com/sonos/sdk/setup/wrapper/SCIUrlRequest.java:252-325` : enum `Target` = `NONE / CLOUD /
REGISTERED / UNREGISTERED`, chaque valeur pontée vers le natif (`WizardJNI.SCIUrlRequest_
URL_TARGET_*_get()`), et `getTarget()` (:55-57) = `Target.swigToEnum(WizardJNI.SCIUrlRequest_
getTarget(...))`. `allowsCompatibleTls()` (:25-27) idem (natif). **Donc le registered/
unregistered est décidé côté SDK natif (C++ « NewWiz »/Setup, hors jadx)** — le Java ne fait
que **lire** le `Target` et **choisir le mode TLS** en conséquence. → **gap G-A** (décision
native non tracée).

### 1.2 Sélection du mode TLS selon le `Target` — observé

`defpackage/lvk.java:235-261` (méthode `e`, montage d'une `SCIUrlConnection`) :

```java
boolean zG = cc9.g(target, SCIUrlRequest.Target.URL_TARGET_UNREGISTERED);   // :235 (equals)
if (zG) {                                                                    // target UNREGISTERED
    List listC0 = request.allowsCompatibleTls() ? y8m.c0(ap3.e, ap3.f, ap3.g)
                                                : y8m.c0(ap3.e, ap3.g);       // ciphers « compatibles »
    c1dVarA = lmiVar.a(udn, null, xwf.c).a();                                  // :242 → xwf.c
} else if (cc9.g(target, SCIUrlRequest.Target.URL_TARGET_REGISTERED)) {       // :257 REGISTERED
    c1dVarA2 = lmiVar2.a(udn2, null, xwf.e).a();                              // :261 → xwf.e
}
```

`cc9.g` (`defpackage/cc9.java:520-525`) = `obj.equals(obj2)` (+ garde null) → **égalité**.

### 1.3 Mapping enum `xwf` — résolu (clôt le gap G4 de `CERT_CHAIN_VALIDATION.md`)

`defpackage/xwf.java:18-26` (jadx n'a **pas** pu restaurer l'enum, mais les noms + ordinaux
sont lisibles) :

| constante | nom | ordinal | → `lmi.a` produce | flags |
|---|---|---|---|---|
| `xwf.b` | `"unknown"` | 0 | **refus** (`dq1.m("Failed requirement.")`→null, `lmi.java:29-31`) | — |
| `xwf.c` | `"expired"` | 1 | `TargetDevice.AnyExpiredUnregistered` (`lmi.java:38-39`) | `acceptLegacyCert=true, acceptExpired=true` |
| `xwf.d` | `"unregistered"` | 2 | `TargetDevice.AnyUnregistered` (`lmi.java:40-41`) | `acceptLegacyCert=true, acceptExpired=false` |
| `xwf.e` | `"registered"` | 3 | `TargetDevice.Udn(udn, userId-depuis-SAN, null)` (`lmi.java:43-47`) | `false, false` (liaison pleine) |

**Donc** : `lvk` mappe **UNREGISTERED → `xwf.c` (« expired ») → `AnyExpiredUnregistered`**
(le mode **le plus relâché** : legacy **et** expiry tolérés) et **REGISTERED → `xwf.e`
(« registered ») → `Udn`** (liaison pleine). `xwf.d` (« unregistered »/`AnyUnregistered`)
existe mais **n'est pas** utilisé par `lvk` pour le target UNREGISTERED (utilisé ailleurs :
`gl1,v36,woj,p4f,yd8,musetransport/g` — non tracés, **gap G-B**). Tout niveau `!= xwf.e`
loggue `e34.j.c(3, "session requested with lowered security: "+niveau)` (`lmi.java:33-35`).

### 1.4 Sémantique registered/unregistered — dérivée

- `APP_ADD_FLOW.md:246-248` : `zx9` est construit avec un booléen « registered » dérivant de
  la **couche découverte** (statut d'enregistrement cloud / état déclaré de l'appareil) ;
  `defpackage/ye3.java:1158-1160` loggue `if (wchVar2.a.a(vch.b)) { ... " is registered." }`.
- **Corroboration modèle `j3f`** (observé) : `defpackage/j3f.java` = le modèle **Product**
  (device découvert) ; son `toString` (:277-299) étiquette le champ `w` de type `xwf` comme
  **`registrationState=`**, aux côtés de `isInHousehold=` (:282), `groupId=`, `householdId=`,
  `classicHouseholdId=`, `serialNumber=`, `primaryDeviceId=`, `quarantineReasons=`,
  `CredentialType` (champ `J`). **Donc `xwf` = l'état d'enregistrement du produit** tel que
  porté par le modèle découvert (construit par `h3f.java`/`adh.java`) — cohérent avec le
  mapping §1.3 (`xwf` = unknown/expired/unregistered/registered) et avec le `Target` natif.
- Un device **découvert mais pas encore enrôlé** (factory, 1ᵉʳ ajout, ou identité MDP
  invérifiable → cf. §5.4) → traité **UNREGISTERED** → TLS abaissé (permet le contact initial).
- Un device **déjà dans un foyer** → **REGISTERED** → TLS plein (`Udn`).
- **Dérivé**, cohérent avec l'indice user (MDP corrompu = device dont l'identité n'est pas
  vérifiable → treated unregistered). La décision exacte (cloud ? flag device ? 1ᵉʳ ajout ?)
  est dans le natif Wizard → **gap G-A**.

---

## 2. Q2 (G2) — Le mode abaissé accepte-t-il un cert NON genuin ? **NON**

C'est le cœur. La sévérité est **dans la lib native** (`Certval.validate`), mais l'archi
Java + les strings de `libsonos-certval.so.2` permettent de la reconstituer.

### 2.1 Les 4 variantes `TargetDevice` et ce qu'elles passent au natif — observé

`com/sonos/sdk/certval/TargetDevice.java` : chaque variante construit un `SDXF` (struct
`sonos_device_x509_fields`) via `NativeCertval.sonosCertvalSetSSLToSonosDevice(sdxf,
acceptLegacyCert, id, udn, hhid, user)` (`NativeCertval.java:42-44`) :

| variante | `acceptLegacyCert` | `acceptExpired` | champs identité passés au natif |
|---|---|---|---|
| `AnyExpiredUnregistered` (:15-28) | **true** | **true** | **`null,null,null,null`** (aucune identité) |
| `AnyUnregistered` (:32-43) | **true** | false | **`null,null,null,null`** (aucune identité) |
| `Id(id,hhid,user)` (:63-100) | false | false | `id, null, hhid, user` |
| `Udn(udn,hhid,user)` (:104-141) | false | false | `null, udn, hhid, user` |

**Fait structurel décisif** : les modes abaissés `Any*` ne passent **aucune identité** (ni
UDN, ni HHID, ni id, ni user) au natif. Donc le natif **ne peut pas** faire de vérification
de liaison d'identité (UDN/SAN/HHID) en mode abaissé — il n'a rien à comparer.

### 2.2 Le root-check n'est PAS court-circuité : deux bundles de racines — observé

`com/sonos/sdk/certval/Certval.java` :
- `DeviceRoots` (:259-268) contient **deux** jeux de racines par environnement :
  `registered = loadRoots(trustLegacyCert=false)` et `unregistered = loadRoots(trustLegacyCert=true)`.
- `getDefaultRoots(target, env)` (:152-178) choisit le bundle selon `target.getAcceptLegacyCert()`
  (:162) : `true` → **bundle `unregistered`** (legacy), `false` → **bundle `registered`**.
- `loadRoots` (:180-195) → `NativeCertval.sonosCertvalGetSonosDeviceRootsForEnvWrapper(trustLegacyCert, cb)`
  : les racines sont **embarquées dans la lib native** (pas le store système).
- `validate(target, cert, roots)` (:216-255) : construit `sdxf = target.x509Fields()` puis
  appelle `NativeCertval.sonosCertvalValidate(sdxf, cert, roots, null, 0, outFlags)` (:224).
  Si natif faux → lit les flags `mbedtls` (:229-242) : `acceptExpired` masque
  `MBEDTLS_X509_BADCERT_EXPIRED` (:233-235) ; sinon `Expired`/`NotYetValid`/`Invalid`.

`SonosDeviceTrustManager.checkServerTrusted` (:35-104) : les `return` anticipés (:38-52) sont
des **gardes null/empty** uniquement ; le code appelle **toujours** `Certval.validate` (:77).
**Aucun saut de mode / trust-all côté Java.**

### 2.3 La lib native confirme : mbedtls + « Sonos field checks » + bundles par `CertType`

Strings de `upd_re/work_8610_m17/rootfs86/lib/libsonos-certval.so.2` (`grep -a`) :
- `sonos::certval::validate(sonos_device_x509_fields*, mbedtls_x509_crt* leaf, chain, crl,
  mbedtls_x509_crt_profile const*, char const* hostname, uint* out, verify_cb, bool,
  RootCACertBundle*)` → **vraie vérification X.509 mbedtls**.
- `mbedtls_x509_crt_verify_with_profile` → moteur de chaîne mbedtls (signature, chain, date).
- `sonos::RootCACertBundle::getRootCerts(CertType, ...)`, `getBundle(CertType, ...)`,
  `getRootCertsAddToChain(CertType, ...)` → enum **`CertType`** (registered/unregistered,
  mappé depuis le booléen `trustLegacyCert`).
- `s_trustDevCerts`, `s_getEnvironment`, `s_fallbackBundle`, `hasDynamicCertBundle()`,
  `loadCertBundle()`, `loadFallbackBundle()`, `findBestBundle()` → bundle **dynamique
  (cloud-fetchable)** + **fallback**.
- Sources du bundle : `libsonos-root-cert-bundle.so.2` (présente, 66 Ko),
  `/etc/fallback_trusted_roots.rcb` (présent), `ORIGIN/../root-cert-bundle`,
  `root_certs_metadata.txt` ; format **`.rcb`** signé (`sonosRcbParseCerts/VerifySig/
  ParseManifest`, `sonosRcbStatusToString`).
- **« Sonos field checks »** : `"scert validation failed Sonos field checks for "` +
  **`urn:sonos:udn`**, **`urn:sonos:hhid`** → la liaison d'identité compare les **SAN URN**
  du cert (`urn:sonos:udn:…`, `urn:sonos:hhid:…`) aux champs `sdxf`. **En mode `Any*`, ces
  champs sont `null` (§2.1) → ce contrôle de liaison est sauté**, mais le **root-check
  mbedtls reste**.
- `"Sonos legacy"` → existe une notion de cert **legacy** (signature/âge), distincte
  d'un cert **non genuin**.

### 2.4 Verdict G2

Le mode abaissé (`AnyUnregistered`/`AnyExpiredUnregistered`) **ne fait PAS de trust-all** :
1. il valide **toujours** la chaîne via `mbedtls_x509_crt_verify_with_profile` contre un
   **bundle de racines Sonos** (variante *legacy* : `trustLegacyCert=true`) ;
2. il tolère les certs **expirés** (`AnyExpiredUnregistered`) et **legacy** (`acceptLegacyCert`) ;
3. il **saut la liaison d'identité** (pas d'UDN/HHID/id/user → pas de comparaison SAN URN).

**Ce qu'il NE relâche PAS** : l'**authenticité de la chaîne**. Un cert **auto-signé**, un
**faux CA** (même sujet/DN donateur) ou **sans cert** ne chaîne à **aucune** racine du bundle
(registered *ou* legacy) → `MBEDTLS_X509_BADCERT_NOT_TRUSTED` → `CertvalResult.Invalid` →
`CertificateException` (`SonosDeviceTrustManager.java:93-94`). **Cela réconcilie le terrain
22/12** (fausse CA rejetée 2×, `CERT_CHAIN_VALIDATION.md` §3/§6.4) : le rejet vient du
**root-check**, quel que soit le mode. → **clôt G2 et G5** (le rejet 22/12 est cohérent avec
la gate cert, pas besoin d'invoquer le cloud/`isRegistered` pour l'expliquer).

> **Nuance honnête** : le bundle de racines est **dynamique / cloud-fetchable** avec fallback
> `/etc/fallback_trusted_roots.rcb`. Je n'ai **pas** dumpé les sujets CA (pas de valeur de cert
> en stock). L'inférence « un faux CA ne chaîne à aucune racine Sonos » suppose que le bundle
> (registered **et** legacy) ne contient que des CA Sonos — c'est l'hypothèse forte mais
> **non prouvée au bit-près** (il faudrait parser le `.rcb`). Si le bundle *legacy* contenait
> une racine « dev/test » publiquementKnown, la conclusion sur le *legacy* pourrait s'assouplir
> — mais `IssuingEnvironment.Prod.issuesDevCerts=false` (`IssuingEnvironment.java:44-53`) et
> les env dev (Test/Int/Perf/Stage) ne sont pas le chemin_prod → **faible risque**. → **gap G-C**.

---

## 3. Q3 — La garde `isRegistered` : connection persistante, pas ajout

`com/sonos/sdk/musetransport/a.java:402-404` (méthode `h(t2k, d34)` qui ouvre une
`PersistentConnection` WebSocket) :

```java
if (!by9Var.i.a.a(vch.b)) {                                    // vch.b = bit isRegistered (256)
    d07.x("Cannot open persistent connection to unregistered player ", by9Var.a, cy3.h, 2, null);
    throw MuseTransportError.UnregisteredDevice.a;
}
```

`defpackage/vch.java:31-45` : `vch` =集 de bits ; la map `o` nomme `vch.b` (256) =
**`"isRegistered"`** (aussi `isNotQuarantined`=128, `isOperationallyCompatible`=64,
`isViableCandidate`=32, etc.). `by9Var.i.a.a(vch.b)` = « le player possède le bit isRegistered ».

**Verdict Q3 (observé)** : la garde bloque l'ouverture d'une **connexion persistante WS**
(contrôle runtime) vers un player **non enregistré** — elle **ne bloque pas** l'étape
d'ajout/enrôlement. Elle protège une connexion *différente* de la sonde transitoire
(`APP_ADD_FLOW.md:248` : l'app a quand même ouvert une WS de sonde vers la VM → le garde-fou
protège la persistante, ou la VM avait été jugée registered). Donc `isRegistered` est une
gate **post-enrôlement** (contrôle), **pas** la gate d'ajout. → **affine G3** ; le rôle *exact*
dans le refus d'ajout reste via les gates §5 (cloud/cert), pas via cette ligne.

---

## 4. Le canal TLS « compatible » (ap3) — observé

`defpackage/ap3.java:24-40` : `ap3.e` = bundle TLS **1.3/1.2** (ciphers étendus `listC1`) ;
`ap3.f` = idem **+ TLS 1.1 / 1.0** (`agk.TLS_1_1, agk.TLS_1_0`) ; `ap3.g` = `ap3(false,false,
null,null)` (placeholder cleartext). Dans `lvk` (:238), `allowsCompatibleTls()` vrai →
`y8m.c0(ap3.e, ap3.f, ap3.g)` = combine les bundles → **autorise les vieilles versions TLS**
pour un device unregistered. Confirme : la voie unregistered **relâche la negotiate TLS**
(protocoles/ciphers), **pas** l'exigence d'une chaîne ancrée aux racines Sonos (§2).

---

## 5. Q4 — Voie firmware « recovery / MDP corrompu / config mode »

`grep -a` sur `anacapad` (fw86.10) + corroboration `bin_anacapad` (86.12 Sub). **Toutes les
voies observées sont des mécanismes de recovery/calibration/réseau, PAS une porte
d'association sans cert pour un device factice.**

### 5.1 Config mode — local (header HTTP), propagé aux membres bonded — observé

- `EnterConfigMode` / `ExitConfigMode` / `exitconfig` ; `x-rincon-configmode:` (header HTTP)
  avec sous-valeurs `sonar-calibrate-complete`, `sonar-calibrate-tone`, `speaker-detect`,
  `speaker-detect.mp3`, `trueroom-tone`.
- Modes observés : `button-notify`, `room_calibration-calibrate`, `speaker-detect`, `Trueroom`,
  `sonar-calibrate` → **calibration/réseau**, **pas** « associer un nouveau device » ni
  « créer un groupe ».
- `failed to propagate EnterConfigMode to bonded zone members`, `failed to call EnterConfigMode
  on bonded member`, `failed to call ExitConfigMode on bonded zone member` → le config mode
  **se propage aux membres d'un bonded zone** (mécanisme local, mais sur un groupe **déjà** formé).
- **Lecture** : config mode = canal local (header `x-rincon-configmode`) pour tâches de
  calibration, répliqué au sein d'un groupe existant. **Ne crée pas** d'association sans cert.

### 5.2 « Securely Registered » — la gate d'enrôlement (cloud) — observé

- `cloudregistration.cxx` (`../anacapa-1.0/oc/zone/common/cloudregistration.cxx`),
  `cloudRegistration`, `getRegistrationStatus`, `getUserDeviceRegistrations`,
  `completeDeviceRegistration`, `initDeviceRegistration`, `refreshDeviceRegistration`,
  `transferDeviceRegistration`, `Caching muse cloud registration event`.
- **Gates** : `Not securely registered`, `Player is not securely registered`,
  `failed to fetch config: not securely registered`, `getHistory failed. Securely Registered:`.
- **Cert dans l'enrôlement** : `NewCertRegistrationEvent`, `Refresh registration cert`,
  `Received NewCertRegistrationEvent inprocess-event. Sonos ID`.
- **Lecture** : l'enrôlement est **cloud (MUSE)** et aboutit à l'état **« Securely Registered »** ;
  sans cet état, le device **ne peut pas fetch sa config**. L'enrôlement implique des
  **événements de cert** → cohérent avec la gate cert (§2) et `APP_ADD_FLOW.md` §2.5 (scope
  OAuth `add-player`, appels cloud `enrollDevices`/`getRegistrationStatus`).

### 5.3 MDP = partition identité/modèle (pas « mot de passe ») — observé + ambiguïté

- `X-SONOS-MDPMODEL:` (header HTTP), `sonosMdpSerialToString`, `hal_flash_get_mdp`,
  `hal_flash_get_mdp2` (+`_wrapper`), `/MDP2Ver`, `/MDP3Ver`, `mdp2Ver`, `MDP flag update`,
  `mdp_write failed`, `get_mdp failed`, `libsonos-mdp.so.1`, `emdp style`.
- **Lecture** : **MDP** = la **partition flash d'identité/modèle/sérial** du device (MDP2/MDP3
  = versions ; `X-SONOS-MDPMODEL` = modèle ; `sonosMdpSerialToString` = sérial). « MDP corrompu »
  = **identité/modèle illisible** → le device ne peut pas présenter d'identité crédible →
  l'app le traite *unregistered* (§1.4) et il n'atteint pas « Securely Registered » (§5.2).
- **Ambiguïté honnête** : en français « MDP » = souvent « **mot de passe** ». Les strings
  firmware pointent vers **identité/modèle** (MDP2/MDP3, modèle, sérial), **pas** un champ
  « password ». La mémoire projet note « clé du device donateur enveloppe **MDP2** » → MDP2
  porte l'identité/clés. **Les deux lectures convergent** : identité/cleé corrompue → device
  non-enregistrable. Aucune string « password recovery » Sonos dans l'APK (déjà noté
  `CERT_CHAIN_VALIDATION.md` §6.3). → **gap G-D** (signé exact de « MDP » non prouvé au bit-près).

### 5.4 Recovery / factory / recoveryAP / recoverBondedZone — observé

- **Recovery AP** : `recoveryap`, `recoveryAP` (les deux binaires) → point d'accès Wi-Fi de
  **recovery** du device (mode setup local sans réseau), pas une porte d'enrôlement sans cert.
- **Factory reset** : `factoryReset`, `sonosFactoryResetFull` (86.12), `/management/factoryReset`,
  `factoryReset.txt`, `not factory reset`, `factory reset had errors`.
- **Recovery bonded zone** : `recoverBond`, `recoverBondedZone` (+ `hard failure`,
  `partner is incompatible. Stopping without recovering`, `reducing bonded zone to`,
  `retrying as topology hasn't`, `separating this player from bonded zone`, `successful`),
  `recoverSat`, `Failed sending state to new bonded zone. Schedule recovery`.
  → **récupération d'un bond existant**, avec **contrôle de compatibilité partenaire**
  (`partner is incompatible`) ; pas une création de groupe sans cert.
- **Recovery firmware/fichier** : `/jffs/recovery.log`, `forcing jffs anacapad recovery update`,
  `FileRecoverVersion`, `Failed To Set Firmware Recovery URL To` → recovery **firmware**, pas association.
- **Comptes corrompus** : `accountCorruption`, `corruptedAccountRemoval`, `Found corrupted
  accounts`, `Corrupted accounts not updated`, `corruptModifyRecord`, `DATA_CORRUPTION` →
  gestion d'erreurs **cloud/comptes**, pas voie d'association locale.

### 5.5 Mode offline + canal DTLS-PSK local — observé (nuance importante)

- **Mode offline** : `ACTIVATE_OFFLINE_PLAYER`, `AP_LOGIN`, `AP_LOGIN_OFFLINE`, `offlinePsk`,
  `s_auth_offline_policy_`, `Using guest policy`, `Using guest policy for offline mode`,
  `Not in offline mode`, `OFFLINE_WAS_REQUESTED`, `OFFLINE_RESTRICTIONS`, `s/offline/restrictions`,
  `No cloud-sourced config`, `OFFLINE_RESOLVE_FINISHED`.
  → un player **peut** opérer **hors-ligne** via une **guest policy** + un **PSK offline** +
  login AP, **avec restrictions** (`OFFLINE_RESTRICTIONS`). Ce n'est **pas** une voie
  d'enrôlement/groupage sans cert pour un device factice ; c'est un mode dégradé restricted.
- **Canal local device↔device = DTLS-PSK (pas cert)** : `controlPsk`/`ControlPsk id`,
  `HhPsk id`/`HhPsk`, `roomEncPsk`/`RoomEncPsk id`, `lanSwapPsk`, `backupPsk`,
  `backupControlPsk`, `backupHhPsk`, `backupLanSwapPsk`, `backupRoomEncPsk`, `accessoryWifiPsk`,
  `apSkv`, `Encoding DTLS HH PSK failed`, `PSK rotation successful`, `Pushed PSK update to
  netstartd`, `Unable to generate new control PSK/HH PSK/lan swap PSK/room name encrypt PSK`.
  → **Fait architecture** : le **canal local Sonos (contrôle/groupage inter-device) est DTLS
  avec des PSK** (HH PSK = foyer, control PSK, room-enc PSK…), **pas** avec des certificats.
  **MAIS** ces PSK sont **distribués via l'enrôlement foyer** (cloud + « Securely Registered »,
  §5.2) : un device **non enrôlé** ne reçoit pas le **HH PSK** → ne peut pas rejoindre le
  canal local. Le « local sans cert » existe **au niveau transport** (DTLS-PSK), mais la
  **distribution des PSK est gated par l'enrôlement** → un device sans cert genuin n'atteint
  jamais le statut qui lui donnerait les PSK.

### 5.6 Le serveur TLS device exige un cert — observé (gate device-side)

Strings `anacapad` : **`Requires Device Certificate`**, `SSL server certificate status
verification FAILED`, `t get client device certs`, `mbedTLS: error parsing private key` /
`error reading private key`, `libmbedx509.so.7`, `mbedtls_x509_crt_*`, `Failed to register
TLS HAL`. Et **les mêmes symboles** `sonos::certval::validate(...)` / `RootCACertBundle::
getRootCerts(CertType)` que `libsonos-certval.so.2` → **le firmware valide lui aussi** des
certs device (serveur TLS :1443/:1843 + clients) via la même machinerie racines.
**Donc un device sans cert genuine ne peut pas établir la session TLS** (gate device-side
« Requires Device Certificate » + gate app-side certval §2).

---

## 6. Q5 — Verdict final : device sans cert genuin

| étape | possible sans cert genuin ? | gates | preuve |
|---|---|---|---|
| **(a) Découvert** (apparaît dans la liste) | **OUI** | découverte mDNS/SSDP locale, **sans cert** | `mdns_discovery.cxx`, `Discovered new player`, `DAT_IN_SETUP_DISCOVERY`, `DNSServiceRegister` (anacapad) ; `APP_ADD_FLOW.md:76-78` (`lan(1)\|cloud(2)`, « visible ≠ addable ») |
| **(b) Associé / enrôlé** (device réel contrôlable) | **NON** (flux normal) | ① TLS app→device : **certval** (chaîne ancrée racines Sonos, §2) **+** « **Requires Device Certificate** » device (§5.6) ; ② enrôlement **cloud** → « **Securely Registered** » (§5.2) ; ③ garde `isRegistered` sur connexion persistante (§3) | §2, §3, §5.2, §5.6 ; `APP_ADD_FLOW.md` (cloud MUSE, scope `add-player`) |
| **(c) Groupé** (avec de vrais Sonos) | **NON** (device sans cert) | groupage **cloud-orchestré** (refus SOAP local **800**) ; membres doivent être enrôlés/crédibles ; canal local **DTLS-PSK** gated par enrôlement (§5.5) ; `recoverBondedZone: partner is incompatible` | `JOIN_FLOW_RE.md` (createGroup/modifyGroupMembers cloud, BGCAS handoff, 800) ; §5.5 |

**Réponse à l'indice user** (« MDP corrompu → association locale ») : la corruption MDP
(identité/modèle, §5.3) met le device en état *unregistered* → l'app lui parle en **TLS abaissé**
(`xwf.c`→`AnyExpiredUnregistered`, §1.3) **et** il existe bien des voies locales (config mode,
recoveryAP, mode offline, DTLS-PSK). **Mais aucune ne permet d'enrôler/groupé un device SANS
cert genuine** : le TLS abaissé reste ancré aux racines Sonos (§2), l'enrôlement exige « Securely
Registered » (cloud, §5.2), le serveur device exige un cert (§5.6), et le canal local exige des
PSK distribués à l'enrôlement (§5.5). « Associer en local normalement » = vrai **pour un device
dont le cert est genuine mais l'état d'enrôlement est perdu** (recovery), **pas** pour un device
factice sans cert.

---

## 7. Voie reconstruite — registered vs unregistered, ce qui est relâché

```
Device découvert (mDNS/SSDP)  →  Target décidé par SDK natif Wizard (gap G-A)
   │
   ├─ UNREGISTERED (non enrôlé / identité MDP invérifiable)
   │     lvk.java:242 → lmi.a(udn, null, xwf.c["expired"]) → AnyExpiredUnregistered
   │       • bundle racines = "unregistered"/legacy (trustLegacyCert=true)   [relâché: legacy]
   │       • acceptExpired=true                                              [relâché: expiry]
   │       • sdxf SANS identité (udn/hhid/id/user = null)                    [relâché: liaison SAN/URN]
   │       • TLS "compatible" : ap3.e+f+g → TLS 1.0/1.1 autorisés            [relâché: negotiate TLS]
   │       • root-check mbedtls TOUJOURS actif                               [PAS relâché: authenticité]
   │
   └─ REGISTERED (dans un foyer)
         lvk.java:261 → lmi.a(udn2, null, xwf.e["registered"]) → Udn(udn, userId-depuis-SAN)
           • bundle racines = "registered" (trustLegacyCert=false)
           • acceptLegacyCert=false, acceptExpired=false
           • sdxf AVEC identité (udn, hhid, user) → « Sonos field checks » SAN urn:sonos:udn/hhid
           • TLS plein (ap3.e : TLS 1.2/1.3)
   ↓
Certval.validate (natif) : mbedtls_x509_crt_verify_with_profile(chain, bundle[CertType])
   + « Sonos field checks » (SAN URN) si identité fournie
   → Valid / Expired / NotYetValid / Invalid / UnableToVerify
```

**Ce que le mode abaissé relâche** : bundle racines *legacy*, expiry, **liaison d'identité**
(SAN/URN), negotiate TLS (versions/ciphers).
**Ce qu'il ne relâche PAS** : l'**authenticité de la chaîne** (root-check mbedtls contre les
racines Sonos) — un cert non genuin échoue dans les deux modes.

---

## 8. Gates restantes (récapitulatif)

1. **Root-check certval** (app + device) : chaîne doit chaîne à une racine Sonos (bundle
   registered **ou** legacy). `Certval.java:152-255`, `libsonos-certval.so.2` (mbedtls),
   `anacapad` « Requires Device Certificate ». **Non contournable sans la clé racine Sonos.**
2. **Enrôlement cloud → « Securely Registered »** : `cloudregistration.cxx`,
   `failed to fetch config: not securely registered`. Sans lui, pas de config, pas de contrôle.
3. **Garde `isRegistered`** (connexion persistante) : `musetransport/a.java:402-404`, `vch.b`=256.
4. **Distribution PSK foyer** (canal local DTLS) : `HhPsk`/`controlPsk`/`roomEncPsk` distribués
   via l'enrôlement → un device non enrôlé n'a pas les PSK du canal local.
5. **Groupage cloud + handoff BGCAS** : `JOIN_FLOW_RE.md` (createGroup/modifyGroupMembers,
   refus local 800) ; `recoverBondedZone: partner is incompatible`.

---

## 9. Gaps déclarés (honnêteté RE)

- **G-A** : décision native Wizard *registered/unregistered* (cloud ? flag device ? 1ᵉʳ ajout ?
  MDP corrompu ?) — hors jadx (`SCIUrlRequest.getTarget` = SWIG natif). Sémantique dérivée (§1.4).
- **G-B** : quels callers choisissent `xwf.d` (« unregistered »/`AnyUnregistered`) vs `xwf.c`
  (`gl1,v36,woj,p4f,yd8,musetransport/g`) — non tracés. `lvk` utilise `xwf.c` pour UNREGISTERED.
- **G-C** : contenu **exact** des bundles racines registered vs legacy (parse du `.rcb` /
  `libsonos-root-cert-bundle.so.2`) — non dumpé (pas de valeur de cert en stock). Hypothèse
  forte : CA Sonos uniquement (→ faux CA rejeté dans les deux modes). `IssuingEnvironment.Prod.
  issuesDevCerts=false` renforce.
- **G-D** : signe exact de « MDP » (identité/modèle vs « mot de passe ») — strings penchent
  identité/modèle (MDP2/MDP3, `X-SONOS-MDPMODEL`, sérial), mais ambiguïté FR non levée au bit-près.
- **G-E** : le **mode offline** (`ACTIVATE_OFFLINE_PLAYER`, `offlinePsk`, guest policy) pourrait
  théoriquement offrir une interaction locale restreinte — je n'ai **pas** prouvé s'il permet une
  **association/groupage** fonctionnelle sans enrôlement cloud (il a des `OFFLINE_RESTRICTIONS`).
  À creuser si la piste offline devient prioritaire (nécessiterait RE natif offline, hors périmètre statique strings).
- **G-F** : corrélation terrain — le « MDP corrompu → association locale » vu en ligne n'a pas
  été reproduit ici (statique seul). La reconstration §6 est **dérivée**, pas observée en live.

---

## 10. Implications SonosVM

- La VM **doit** présenter une chaîne device genuine (déjà le cas : `certB.pem` donateur + clé)
  pour être associée — confirmé, inchangé (`CERT_CHAIN_VALIDATION.md` §5).
- **Émuler un 2ᵉ device (Sub) sans second dump genuine = bloqué** : le root-check (§2) rejette
  tout cert ne chaîneant pas aux racines Sonos, quel que soit le mode TLS. Un 2ᵉ device émulé
  avec le **même** cert donateur = collision d'identité (SAN/URN vs mDNS), et le « Sonos field
  checks » (§2.3) comparant `urn:sonos:udn`/`urn:sonos:hhid** renforcerait le rejet en mode REGISTERED.
- **Piste « modes abaissés / unregistered »** : rouverte par `CERT_CHAIN_VALIDATION.md` §6,
  **mais fermée ici pour un device sans cert genuine** — elle ne relâche que legacy/expiry/
  liaison d'identité/TLS-negotiate, **pas l'authenticité** (§2.4, §7).
- **Piste « local sans cert »** : le canal local est **DTLS-PSK** (§5.5), mais les PSK sont
  gated par l'enrôlement → sans enrôlement cloud (« Securely Registered »), pas de PSK foyer,
  pas de canal local. Le « local » Sonos **n'est pas** « sans enrollment ».
- **Piste offline (G-E)** : la seule voie qui *pourrait* mériter un INVESTIGATE supplémentaire
  (mode `ACTIVATE_OFFLINE_PLAYER` / `offlinePsk` / guest policy) — mais restrictions explicites,
  et nécessiterait du RE natif offline (pas du strings seul).

---

*Doc produit par RE statique (jadx + `grep -a` firmware). Aucun binaire exécuté, aucun appel
réseau/cloud, `anacapad.orig` non touché, aucun secret persisté. Verdicts étiquetés
observé/dérivé/inféré ; gaps G-A…G-F déclarés §9.*