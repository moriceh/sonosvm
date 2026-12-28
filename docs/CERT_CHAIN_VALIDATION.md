# Validation de chaîne de certificats côté app Sonos — machinery `certval`

**Date : 2026-12-23.** Question user : « Si on ne prend aucun certificat spécifique
au device, on peut quand même l'associer aux autres enceintes ? En générant notre
propre certificat à partir du root CA sonos ? » — réponse RE + corrélations terrain.

**Sources** : `apk_jadx/sources/` (APK `com.sonos.acr2` v92.01.7, jadx — **non
fiable, analyse statique uniquement, aucune exécution**) ; corrélations terrain
22/12 (expériences cert) + `JOIN_FLOW_RE.md` + `GROUPING.md` + `APP_ADD_FLOW.md`.
**Aucun secret recopié** (HHID/JWT/apikey/SAN user : pas ici).

---

## 1. Sélection du mode TLS — `defpackage/lmi.java`

`lmi.a(String udn, String userId, xwf niveau)` construit la session TLS selon le
**niveau de sécurité `xwf`** (enum obfusqué, 5 constantes `a..e`) :

| niveau `xwf` | mode `TargetDevice` | flags | effet |
|---|---|---|---|
| `b` | — | — | `dq1.m("Failed requirement.")` → `null` (refus) |
| ordinal 1 | `AnyExpiredUnregistered` | `acceptLegacyCert=true, acceptExpired=true` | sécurité abaissée |
| ordinal 2 | `AnyUnregistered` | `acceptLegacyCert=true, acceptExpired=false` | sécurité abaissée |
| ordinal 3 | `Udn(udn, userId-depuis-SAN)` | `false, false` | **validation pleine** |
| autre | — | — | `u3h.c()` → `null` |

- tout niveau `!= xwf.e` loggue `e34.j.c(3, "session requested with lowered security: " + niveau)` ;
- le mode `Udn` extrait l'`userId` du SAN (`i2j.b1(str2, CoreConstants.DOT)`) ;
- appelants de `lmi.a(..., xwf)` : `v36`, `t9`, `qc4`, `lvk`, `r5c`, `tf5`, `k01`, `hf5` (non tracés ici — **gap G1**) ;
- ⚠️ l'enum `xwf` est décompilé en échec (`JADX WARN: Failed to restore enum`) → le
  mapping ordinal↔constante exact est ambigu ; seule la structure (3 modes + garde)
  est retenue comme **observée**.

## 2. `com/sonos/sdk/certval/` — validation contre les racines Sonos

- **`TargetDevice`** (classe scellée, `sonos-certval-kotlin_release`) : 4 variantes —
  `AnyExpiredUnregistered`, `AnyUnregistered`, `Id`, `Udn(udn, hhid, user)`. Champs
  `acceptLegacyCert` / `acceptExpired` (assouplissement signature/expiry).
- **`SonosDeviceTrustManager implements X509TrustManager`** :
  - `checkServerTrusted(chain, authType)` → délègue à **`Certval`** (JNI/SWIG natif :
    `Certval.INSTANCE`, `getDefaultRoots`, `tryLoadOrNull`, `SonosX509CertRef`) avec
    `acceptedIssuers` + `IssuingEnvironment` ; lève `CertificateParsingException` si
    les racines/émetteurs acceptés ne chargent pas ;
  - `checkClientTrusted(...)` → `throw new CertificateException("Not supported")`.
- **`NativeCertvalJNI` / `NativeCertval` / `CertvalEnv`** : pont JNI vers la lib native
  qui embarque les **racines Sonos** (`getDefaultRoots`) — la validation ne passe pas
  par le store système, mais par les racines embarquées dans l'app/native.
- Autres : `CertvalResult`, `IssuingEnvironment`, `SDXF` (champs X.509), `Certval$roots$1/2`.

## 3. Verdict (corrélé terrain 22/12 + docs grouping/ajout)

1. **Associer sans certificat device genuin = NON (via l'app).** L'ajout d'un produit
   est orchestré par le wizard natif + le **cloud MUSE** (`enrollDevices`,
   `getRegistrationStatus`, `transferDeviceRegistration` — appels cloud authentifiés
   JWT, cf. `APP_ADD_FLOW.md`) ; le device doit parler en TLS `:1443`/`:1843`. La
   validation de chaîne (`Udn` + `Certval` racines Sonos) exige une **vraie chaîne** :
   - terrain 22/12 : **fausse CA (même sujet/DN donateur) → REJETÉE par l'app** (2×) ;
     cert donateur réel (`certB.pem` + clé récupérée) → **acceptée** (session WS établie) ;
   - les modes abaissés `AnyUnregistered`/`AnyExpiredUnregistered` existent (devices
     « unregistered », cert expiré/legacy) mais **ne donnent pas de voie d'association
     sans cert genuine** — le rejet observé du flux d'ajout est décisif (**gap G2** :
     ces modes sautent-ils le root-check Certval ou seulement expiry/legacy ?).
2. **Générer notre propre certificat « à partir du root CA Sonos » = IMPOSSIBLE** pour
   une chaîne validée : il faut la **clé privée du root CA**, qui n'a jamais été dans
   le dump device (récupéré depuis le flash = clé du **device donateur** enveloppe
   MDP2 + intermédiaire `factory-key.pem` RSA-1024 ; la racine n'est que **publique**).
   Un faux CA au même DN/sujet est rejeté (terrain 22/12). Seule voie « genuine » = un
   **vrai certificat device** — celui du donateur = **une seule identité** ; un 2e
   device émulé présentant le même cert = collision d'identité (UDN/SAN vs mDNS) → rejet.
3. **Le groupage n'esquive pas la porte du cert.** Une fois les devices associés, le
   groupage est **orchestré par le cloud** (`createGroup`/`modifyGroupMembers`/
   `setGroupMembers`, chemins `households/{hhId}/groups/...`) + handoff coordinateur
   **BGCAS** POSTé à chaque membre (`JOIN_FLOW_RE.md`) ; le SOAP local direct
   (`AddMember`/`BGCAS` non sanctionnés) est **refusé en UPnPError 800** (`GROUPING.md`,
   rejouage déterministe sur le vrai ZP120). Le groupage exige donc des devices déjà
   enregistrés/associés → la validation cert s'applique en amont de tout.

## 4. Gaps déclarés (honnêteté RE)

- **G1** : quel niveau `xwf` le flux d'« Add a product » choisit exactement (callers
  `lmi.a` non tracés : `v36`/`t9`/`qc4`/`lvk`/`r5c`/`tf5`/`k01`/`hf5`).
- **G2** : `AnyUnregistered`/`AnyExpiredUnregistered` — le root-check `Certval` est-il
  court-circuité (trustAll) ou seulement `acceptLegacyCert`/`acceptExpired` ?
- **G3** : bit « isRegistered » (`vch.b` = 256, garde `unregistered player`,
  `com/sonos/sdk/musetransport/a.java:402-404`) — rôle exact dans le refus de connexion
  persistante (cf. `APP_ADD_FLOW.md` §0).
- **G4** : mapping ordinal↔constante de l'enum `xwf` (jadx échoue sur l'enum).

## 5. Ce que ça change pour SonosVM

- La VM **doit** présenter une chaîne device genuine pour être associée par l'app —
  c'est déjà le cas (`certB.pem` donateur + clé récupérée, `cert_recovered/`).
- Émuler un **2e** appareil (ex. Sub) comme device **distinct** associable par l'app
  est **bloqué** sans un second dump device genuine (identité/cert distincts) — voir
  `SUB_FIRMWARE.md` §4/§7 (émulation Sub = profil sur l'identité donateur, donc même
  cert → mismatch SAN/modèle côté app, à confirmer).
- Piste « cert auto-signé depuis une racine Sonos » : fermée (racine publique seule).
- Piste « modes abaissés » : **rouverte** par la voie « unregistered » (§6, 23/12 après-midi).

---

## 6. Réouverture (23/12 après-midi) — la voie « unregistered » : TLS abaissé

L'indice user (« MDP corrompu → association locale ») a motivé un traçage
supplémentaire : il existe une **voie de sécurité abaissée pour les devices NON
enregistrés**, qui affine (et ne contredit pas totalement) le verdict §3.

### 6.1 Le mode TLS dépend de l'état du target — `defpackage/lvk.java:227-279`

```java
boolean zG = cc9.g(target, SCIUrlRequest.Target.URL_TARGET_UNREGISTERED);
if (zG) {   // target NON enregistré
    listC0 = request.allowsCompatibleTls() ? y8m.c0(ap3.e, ap3.f, ap3.g)
                                           : y8m.c0(ap3.e, ap3.g);   // ciphers « compatibles »
    c1dVarA = lmi.a(udn, null, xwf.c).a();    // ← xwf.c = sécurité ABAISSÉE
} else if (URL_TARGET_REGISTERED) {
    c1dVarA2 = lmi.a(udn2, null, xwf.e).a();  // ← xwf.e = sécurité PLEINE
}
```

- **target UNREGISTERED → `xwf.c`** (abaissé ; `lmi` loggue « lowered security » pour
  tout niveau `!= xwf.e`) → mappe vers `TargetDevice.AnyExpiredUnregistered` /
  `AnyUnregistered` + negotiate TLS « compatible » (`allowsCompatibleTls`).
- **target REGISTERED → `xwf.e`** (pleine) → `TargetDevice.Udn` → validation Certval
  racines Sonos (§1-2).

### 6.2 La sévérité du root-check est dans le NATIF, pas dans le Java

`SonosDeviceTrustManager.checkServerTrusted` (:35-104) : les `return` anticipés
(:38-52) sont de **simples gardes null/empty** (chaîne vide, authType null) — PAS un
saut de mode. Le code appelle **toujours** `Certval.validate(this.target, chain,
roots)` (JNI natif) → `Valid / UnableToVerify / Expired / NotYetValid / Invalid`.
**La sévérité selon `target` (AnyUnregistered vs Udn) est décidée côté natif**
(`getDefaultRoots(target, …)`, `validate(target, …)`) — hors jadx → **G2**.

### 6.3 Gates complémentaires observées

- **Garde `isRegistered`** (`com/sonos/sdk/musetransport/a.java:402-403`) :
  `if (!by9Var.i.a.a(vch.b)) → "Cannot open persistent connection to unregistered
  player"` — bit `vch.b` = isRegistered. Bloque la connexion **persistante** WS d'un
  player non enregistré (`APP_ADD_FLOW.md` §0). Rôle exact dans l'ajout = **G3**.
- **`enterConfigMode`** : uniquement dans `MuseDelegate.java` → appel **cloud MUSE**
  (pas une commande 100 % locale).
- **Recovery MDP** : aucune string « recovery / MDP / factory / corrupt » Sonos dans
  l'APK (bruit BouncyCastle) → recovery « MDP corrompu » probablement **firmware**
  (traçage dédié lancé → `LOCAL_ASSOC_NO_CERT_RE.md`).

### 6.4 Verdict affiné (remplace « modes abaissés non exploitables » du §5)

| contexte | mode TLS | cert requis ? |
|---|---|---|
| device **enregistré** (dans un foyer) | `xwf.e` → `Udn` + Certval racines Sonos | **oui, chaîne genuine** |
| device **non enregistré** (factory / MDP corrompu / 1ᵉʳ ajout ?) | `xwf.c` → `Any*` (abaissé) + TLS compatible | **probablement assoupli** — à confirmer (G2) |

- La voie « unregistered » est une **piste réelle** pour associer sans cert genuine —
  colle avec l'indice user (MDP corrompu = device non enregistré).
- **MAIS** le terrain 22/12 (fausse CA rejetée pendant l'ajout) doit se réconcilier :
  soit le VM était contacté en contexte *registered*, soit le rejet vient du **cloud
  enroll** / de la garde `isRegistered`, pas du TLS → **G5**.
- Le **groupage** reste orchestré cloud (`JOIN_FLOW_RE.md`, refus local 800) — une voie
  locale de groupage pour device en recovery serait une découverte majeure (à vérifier
  firmware, Q4 de l'agent dédié).

### 6.5 Gaps ajoutés

- **G2** : `Certval.validate(target=AnyUnregistered, …)` natif — court-circuite le
  root-check (trustAll) ou ne relâche que expiry/legacy-sig ?
- **G5** : le rejet 22/12 de la fausse CA était-il TLS (mode Udn malgré tout) ou cloud/
  isRegistered ? Le VM était-il en target *unregistered* à ce moment ?
- **G6** : chemin firmware « recovery / MDP corrompu / config mode » → association ou
  groupage LOCAL sans cloud ? (agent RE dédié → `LOCAL_ASSOC_NO_CERT_RE.md`.)

### 6.6 Résolution (23/12) → voir `LOCAL_ASSOC_NO_CERT_RE.md`

Les gaps ci-dessus sont **tranchés** par `LOCAL_ASSOC_NO_CERT_RE.md` (RE statique APK +
strings firmware fw86.10/86.12) :
- **G2 → NON, le mode abaissé ne fait pas de trust-all** : `Certval.validate` appelle toujours
  `mbedtls_x509_crt_verify_with_profile` contre un **bundle de racines Sonos** (variante
  *legacy* via `CertType`/`trustLegacyCert`, `Certval.DeviceRoots` registered vs unregistered)
  + « Sonos field checks » (SAN `urn:sonos:udn`/`urn:sonos:hhid`). Il ne relâche que
  **legacy/expiry/liaison d'identité/negotiate TLS**, **pas l'authenticité de la chaîne** →
  un cert auto-signé / faux CA / absent est **rejeté** dans les deux modes. Les modes `Any*`
  ne passent **aucune identité** au natif (`TargetDevice.java:15-43`). Enum `xwf` résolu
  (`xwf.java:18-26` : c="expired"→`AnyExpiredUnregistered`, e="registered"→`Udn`).
- **G5 → le rejet 22/12 de la fausse CA s'explique par le root-check** (pas besoin d'invoquer
  cloud/`isRegistered`) : la fausse CA ne chaîne à aucune racine Sonos → `BADCERT_NOT_TRUSTED`.
- **G6 → voies firmware locales observées** (config mode header `x-rincon-configmode`,
  recoveryAP, factory reset, `recoverBondedZone`, mode offline `ACTIVATE_OFFLINE_PLAYER`/
  `offlinePsk`, canal local **DTLS-PSK**) — **mais aucune ne contourne le cert genuine** :
  serveur TLS device « Requires Device Certificate », enrôlement cloud → « Securely
  Registered », PSK foyer distribués à l'enrôlement. Verdict Q5 : device sans cert genuin
  **découvert OUI** (mDNS), **associé/groupé NON**. « MDP » firmware = partition identité/
  modèle (`X-SONOS-MDPMODEL`, `hal_flash_get_mdp2`), pas « mot de passe ».