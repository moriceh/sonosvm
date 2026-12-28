# INFOHASH_RE.md — RE statique de la valeur mDNS `infohash` (décision : fw86 annonce-t-il encore ?)

Date : 2026-12-22 (~22:00). Tâche : déterminer comment le firmware Sonos dérive la valeur
`infohash` des TXT `_sonos._tcp.local`, et si fw86 l'annonce encore (décision sonosvm :
ré-ajouter la clé ou la laisser omise). Contraintes respectées : AUCUN trafic LAN, aucun
binaire exécuté, aucun commit, fichier `donor0_jffs2/app/install/bin/anacapad` (variante
patchée, origine inconnue) JAMAIS ouvert (seulement listé par `grep -rl` récursif),
`/tmp/sonosvm_lan.log` et `/tmp/logcat_sonos.log` jamais lus, masquage `Sonos_…` appliqué
(aucun HHID muse dans ce document ; UUID `RINCON_…` conservés selon le précédent
PROTOCOL.md). Règle « n'invente rien » : les recherches stériles et les tests échoués sont
documentés ; aucune formule inventée.

## 1. Méthode et outils

**Cibles** (toutes statiques, lecture seule) :
- PRIMAIRE : `donor0_jffs2/app/install/bin/anacapad.orig` — 13 716 120 o,
  sha256 `c146747d…`, PPC32 big-endian ELF EXEC (VA = offset fichier + 0x10000000 ;
  .text 0x100678f4-0x10b59e2c ; .rodata 0x10b59e60-0x10ccfb19), version
  `86.0-67170-dev-secbuild-20250717`.
- Variante épurée (stripped) : `/tmp/sysroot/jffs/app/install/bin/anacapad` — 13 731 288 o,
  sha256 `4f21223d…`, MÊME version ; dump système du device .98 (`/tmp/sysroot/VERSION` =
  `86.0-67170`, `build.properties` : build.type=release, branche `release/main_release`,
  commit `934f4f99cc4`, date 2025-07-17 ; `.version` = RINCON_02000000000401400 = « Salle
  de bain »). Diff de chaînes : +3 jetons / −36 (noms de sections + commentaire GCC) →
  code et chaînes identiques au .orig.
- `donor_jffs2/app/install/bin/anacapad` = copie BIT-IDENTIQUE au .orig (c146747d).
- SECONDAIRE : `donor_jffs2/anacapad` — 4 125 672 o, sha `a0b74d8d…`, fw34.16-37101 (S1) ;
  aussi `/tmp/sysroot/jffs/anacapad` (idem).
- `mdnsd` : `/tmp/sysroot/sbin/mdnsd{,.orig}` — 460 512 o.
- Grep binaire `infohash` sur TOUTES les arborescences donateur + le dump sysroot : seuls
  les binaires anacapad contiennent la chaîne (4 copies susdites) ; AUCUNE bibliothèque
  partagée (libsonoscrypto.so.2, libsonos-mdp.so.1, libdns_sd.so.1…), aucun fichier de
  configuration.

**REA MCP** (serveur `rea`, Ghidra 12.2, profil powerpc BE 32) : session OUVERTE sur
`anacapad.orig` (auto-analysis complète, 84 enregistrements d'évidence retenus —
`binary_session` répond). En revanche **les appels d'outils MCP (xrefs,
search_strings, procedure_pseudo_code…) ont été inutilisables pendant toute la session**
(échec de génération répété : chaque appel dégénère — même symptôme qu'avant compaction).
Échelle de récupération du skill appliquée : repli documenté sur la méthode manuelle
(ci-dessous), `close_binary` non invocable (session laissée ouverte côté serveur — locale,
sans impact LAN).

**Méthode manuelle** (scripts Python dans /tmp, chmod 600, `python3 -I`, chemins passés en
arguments) :
- scan PPC32 : `lis`(0x3C)/`addi`(0x38)/`ori`(0x60) avec suivi de registre (profondeur 40
  instructions + tracking du clobbering), `bl`(0x48/0x4B) pour les appelants ;
- scan pointeurs 4 octets BE/LE sur tout le fichier ; addendes de relocation `readelf -rW` ;
- comptages d'octets bruts (`grep -c`, sensible à la casse) ;
- cartographie des alias de chaînes (tail-merging : clé = sous-chaîne d'une autre chaîne) ;
- `strings`/`grep -E` (ugrep ; `grep -E` systématique, `\|` interdit) ;
- GT : `/tmp/dropout_extract.bin` (2 Mo extraits de la capture 4,1 Go, 24 fév. 2025),
  `/tmp/elr_out_mdns.txt`, `/tmp/elr_out_ssdp.txt`, fixtures `era100/`.

Pièges rencontrés : `objdump` sans support PowerPC, capstone absent ; disassembleur manuel
propre (`/tmp/ppc_dis.py`) non fiable (map d'opcodes incomplète) → scans restreints aux
motifs vérifiés ; ugrep : limites de complexité sur `.{0,N}`+`-i` (motifs fixes utilisés).

## 2. Résultats

### 2.1 Le littéral `infohash` : présent mais MORT dans fw86.0-67170

- Offset fichier **0xbe71ec** → VA **0x10be71ec**, dans le bloc de clés
  `mdns_device_service.cxx` (source `../anacapa-1.0/oc/zone/common/mdns_device_service.cxx`
  @0x10be7124) : `_!4MdnsDevSvc_`(0x7101), `MdnsDeviceService`(0x7110), source(0x7124),
  `Truncation in formatting service name`(0x715c), `byebyereason`(0x7184),
  `protovers`(0x7194), `minApiVersion`(0x71a0), `mhhid`(0x71b0), `hhsslport`(0x71b8),
  `variant`(0x71c4), `mdnssequence`(0x71cc), `wss`(0x71dc), `locationid`(0x71e0),
  **`infohash`(0x71ec)**, `_sonos._tcp.`(0x71f8).
  (La doc PROTOCOL.md « 0 hit » concernait `INFOHASH` en MAJUSCULE : comptage brut ici —
  `infohash` = **1 occurrence**, `InfoHash`/`INFOHASH`/`infoHash` = 0. Occurrence UNIQUE →
  aucun alias sous-chaîne possible ailleurs.)
- **Références : ZÉRO**, toutes formes confondues, sur les DEUX variantes binaires :
  (a) `lis 0x10BE`+`addi/ori 0x71ec` profondeur 40 avec clobbering → 0 hit ;
  (b) scan immédiate tout-opcode 0x71ec → 3 faux positifs (bases 0x10BA/0x10C0/rodata) ;
  (c) pointeurs BE/LE fichier entier → 0 (seuls hits : `variant`@0xc03010 = table de
  settings `locale`/`localeSynced` ; `wss`@0xbfbab4 = table de schémas protocoles
  lan/lechmere/bluetooth/wssmtls/wss/ws/httpsmtls/https/http/ble — homonymes) ;
  (d) addendes RELA (`readelf -rW`) → 0 ; (e) offsets 32 bits → 0.
- Idem pour : **`location`** (aucun littéral propre — seulement `" location='"` @0xb74774 =
  gabarit XML UPnP MediaServer, réf. 0x101329c0), **`protovers`** (@0xbe7194, 0 réf.),
  **`mhhid`** (@0xbe71b0, 0 réf.), **`locationid`** (@0xbe71e0, 0 réf.).
- Les 20 réf. bloc « vraies » trouvées appartiennent à d'autres modules (voir 2.2) —
  aucune n'est mDNS-TXT côté production.

### 2.2 Les modules mDNS d'anacapad (fw86.0-67170) — cartographie

- **mdns_device_service.cxx** (~0x105f21f4-0x105f52a4) : réf. `MdnsDevSvc_`@0x10be7104
  (0x105f21f4), `MdnsDeviceService`@0x10be7110 (0x105f239c), **`"%s@%s"`@0x10b94ac4
  (0x105f3f5c) = nom d'instance `uuid@room`**, tag `mdns`@0x10bbe680 (0x105f3f84),
  `Truncation…`@0x10be715c (0x105f3fa0), source ×2 (0x105f3e88, 0x105f64e4). Observateurs
  d'événements in-process (subject.h) : NewLocationIdEvent, NewMuseHHIDEvent,
  BootSequenceEvent, AdvertisementUrlChangedEvent, ZoneNameChangedEvent, InfoUpdatedEvent
  (enreg. 0x105f2fd4-0x105f3ca8, désenreg. 0x105f48bc-0x105f52a4). **AUCUNE clé TXT en
  littéral dans ce module.**
- **MdnsController** (chaînes @0xbf6268-0xbf64a8, code ~0x106aa2xx-0x106ab7xx) : API
  service register/setValue/update/remove — `"%s=%s set failed: %i"` (0x106aa254),
  `Service "%s" unregistered` (0x106ab11c), `Attempted to register service "%s" twice`
  (0x106ab524), `Service "%s" registration failure: %i` (0x106ab68c), **`Service "%s"
  registration failure. Failed to populate TXTRecord: %i`** (0x106ab56c), `Attempted to
  update unregistered service "%s"` (0x106abe18), `service "%s" value "%s" updated ("%s" ->
  "%s")` (@0xbf6374), gestion doublons/suppressions (@0xbf63a4/0xbf63d8/0xbf63f8/0xbf642c/
  0xbf644c, réf. 0x106abefc). **Les clés sont passées par les appelants en arguments —
  aucun littéral de clé dans le module.**
- **mdns_discovery.cxx** (source @0xbf6598, ~0x106abxxx-0x106adxxx) : VALIDATOR des TXT
  découverts — `Sonos mDNS TXT record for '%s' is older version or missing keys`
  (@0x10bf661c), `Error enumerating key %zu in TXT record: %i` (@0x10bf65cc). Clés requises
  chargées via **alias sous-chaînes** (tail-merging) : `vers`@0x10b742b4 (⊂« R_ShowNSServers »),
  `bootseq`@0x10c11ef0 (⊂« new bootseq »), `sslport`@0x10b5b344 (⊂« securehhsslport »),
  `hhsslport`@0x10be71b8 (bloc), `hhid`@0x10be81fc (⊂« invalid hhid »), `uuid`@0x10ba0a98
  (⊂« missing service uuid »), `mdnssequence`@0x10be71cc (bloc), `info`@0x10bd50a8
  (⊂« no more info ») ; + préfixe `RINCON_`@0x10b74074, `byebyereason`@0x10be7184 (0x106ac9d4,
  « QRCB: Update bye-bye reason to %s »). Filtre ménage : `%s is not in our household:
  discovered:%s - ours: %s` (@0x10bf665c). Topologie : `Notify topology of %s at %s;
  bootseq=%u; ports={%u-%u}; mdnssequence={old %u new %u}` (@0x10bf6694). **`infohash`
  n'est PAS dans le jeu de clés du validator.** `_sonos._tcp.`@0x10be71f8 référencé ×3
  (0x106ac064, 0x106ac120, 0x106ad464) = côté découverte (query/browse), pas production.
- **mdns_listener.cxx** (source @0xbf68ac, ~0x106ae4xx-0x106afeXX) : API cliente DNSService
  (DNSServiceBrowse/Resolve/QueryRecord, browseCB @0x106aec08, queryRecordReplyCB
  @0x106aee88 — tag `mdns-listener`@0x10bf6848) + **wrapper addService** (région
  FUN_106af9b8 de PROTOCOL.md) : `SvcReg Reply %s | %s | %s` (0x106af984),
  **`addService %s | %s on port %u`** (@0x10bf6cb0, réf. 0x106af9c8), `%s | %s registration
  failed: %i` (0x106afae8). Scan `bl` de TOUT le .text vers la région 0x106af900-0x106afe00 :
  **un seul appelant : 0x10689544 → 0x106afc34**, dans le contexte de démarrage zoneImpl
  (`zoneImpl`@0x10bf272c, `asynceventloop`, `Starting up with ip address %s`@0x10bf273c).
  Le TXT est passé en argument de données — **contenu non résoluble statiquement sans
  décompilateur** (REA MCP inutilisable ; objdump sans PPC ; capstone absent).

### 2.3 Primitives crypto disponibles — aucune chaîne vers infohash

Imports observés : `mbedtls_sha256_ret` (libmbedcrypto.so.7), `sonosBase64UrlEncode` /
`ConvertToBase64url` / `UrlEncode` / `UrlDecode` (libsonoscrypto.so.2, symboles
0x1e4ad-0x1ee16), `sonos_fnv1a_32_strHash(_knownLen)`, `md5HashUTF16LE` (contexte spotify
@0xb945fc), `%s.sha256`@0xbf56f8, sha256-base64@0xbef4b0 + md5-hex@0xbef4c0 (contexte SSH).
Aucun chemin de réf. de ces primitives vers le littéral infohash trouvé.
- `Network Hash [%s], Household Id [%s]` (@0x10be0be8, réf. 0x105a32d8) = module
  **cloudregistration.cxx** (source @0x10be0b64 ; clés sonosId/householdLocationId/groupId/
  ipAddr/dhcpMac/museHHName ; `makeMuseCloudRegistrationStatus`) — contexte enregistrement
  cloud Muse ; AUCUN lien établi avec l'infohash mDNS (module et log différents). Noté pour
  exhaustivité.
- `X-Sonos-Id-Hash: %s` (@0x10bd7800, réf. 0x1054d654) = métadonnées requêtes HTTP dataio
  (`Failed to get request metadata ID hash.`@0x10bd7790) — en-tête télémétrie, pas mDNS.

### 2.4 mdnsd et autres binaires

- `mdnsd` (460 512 o) : mDNSResponder générique (mDNS_Deregister/mDNS_Register_internal/
  sleep proxy…) — **zéro clé TXT Sonos** : le contenu TXT vient du client (anacapad),
  cohérent avec l'IPC MED-4 (op 0xd add : instance+type+port+TXT préfixé longueur).
- Grep binaire arbre entier : `infohash` uniquement dans les anacapad (2.0). Aucune
  bibliothèque, aucun fichier de settings/persist du dump .98 ne la contient.

### 2.5 Conclusion sur fw86.0-67170-dev-secbuild

Le littéral `infohash` est **du code mort dans ce build** : aucune référence code/donnée
trouvée dans toutes les formes scannées. L'annonce `_sonos._tcp.` (addService ← démarrage
zoneImpl) passe le TXT en donnée — **hypothèse (non prouvée), pas un fait** : ce build
n'annonce PAS `infohash` (ni `location`/`protovers`/`mhhid`/`locationid` — littéraux morts,
aucun alias propre). Cohérent avec l'absence de la chaîne SSDP `X-SONOS-INFOHASH` dans .orig
(vérifié 22/12, re-vérifié ici : 0 hit). Les builds qui ANNONCENT l'infohash (fw84.1,
fw86.10-80260, fw97.1-80312 — voir §3/§4) ne sont PAS présents dans les arbres donateur/
sysroot : la formule est **extractionnable de nulle part** avec les binaires disponibles.

## 3. Vérification GT — FORMULE NON TROUVÉE

Paires GT (toutes 43 car. b64url sans padding = 32 octets = taille digest SHA-256 ;
alphabet urlsafe confirmé : `-` et `_` observés) :

| Appareil | UUID | fw | Nom d'instance | infohash | Source |
|---|---|---|---|---|---|
| donateur | RINCON_02000000000101400 | 84.1 (fév. 2025) | Connect:Bureau | fd06Hhm0nWUHTRMMBeBgzcd1IuXyB8DuNtEKe03HWpA | dropout_extract/mdnsd 24/02 |
| donateur | RINCON_02000000000101400 | 84.1 | Bureau | XIaVnkM2BvSykzfWm6QOZwx-Sk7xOoUe5qrc6Zmb_n8 | idem |
| donateur | RINCON_02000000000101400 | 84.1 | Connect:Amp [masqué] | O5bCbzmNpQnhZH5jCPWMf4GVN1EHVr4UzJ0EYv7q4pU | idem |
| .98 « Living Room » | RINCON_02000000000401400 | 84.1 | Living Room (variant=2) | bZosSNc2uEmSBqvo17ANTm6dec-aj5NBOw0hoVR868o | idem |
| ZP120 | RINCON_02000000000201400 | 86.10-80260 | Connect:Amp [masqué] | 9J0oclGh8y7ODlPh9Gl6Kb-H8JrSZyR2Mywt8nMpfuc | elr_out_mdns + elr_out_ssdp (identiques) |
| Era | RINCON_02000000000301400 | 97.1-80312 | Living Room | TWXQLJzmjBq-mxhVSzK51yejORuXbpRrty-bsfhCTgc | fixture SSDP matin (bootseq=25) |
| Era | RINCON_02000000000301400 | 97.1-80312 | Living Room | dfbQ9NqJ5orTgVQ4MPCkaA2rGI27Zgp8vhI_VcxSNLw | elr_out soir (bootseq=25, +hpctrlport=8000) |

Observations établies :
- (a) **dépend du nom d'instance** (donateur : 3 noms → 3 hachages distincts) ;
- (b) **dépend de l'appareil** (même nom « Connect:Amp [masqué] » : donateur O5bC… ≠ ZP120
  9J0o…) ;
- (c) **change à bootseq constant sur l'Era** (matin TWXQ… vs soir dfbQ…, bootseq=25
  inchangé, SSDP et TXT cohérents à instant donné) → composante volatile/variable dans le
  temps, ou entrées couvrant un état changeant (IP/location ? bail DHCP ?) ;
- (d) SSDP `X-SONOS-INFOHASH` == TXT `infohash` à instant donné (ZP120, Era soir) ;
- (e) PAS un sha256 pur des htdocs (testé sur fixtures Era — PROTOCOL.md) ;
- (f) **exhaustivité de la capture** : scan intégral des 4 294 967 610 o (`/tmp/ih_full_scan.py`,
  mmap Python, comptage binaire exact) → exactement **5** enregistrements `infohash=` dans TOUT
  le fichier, tous dans les premiers 23 Ko (offsets 14 102-23 004 ; dont 1 doublon de log) →
  **4 paires uniques (instance, valeur)**, déjà toutes couvertes par l'extrait 2 Mo ; aucun
  enregistrement plus profond dans la capture → le jeu GT issu de cette source est exhaustif.

**5536 formules candidates testées** (`/tmp/ih_test2.py` — sur-ensemble de la batterie
initiale 1440 tests (`/tmp/ih_test.py`, 4 paires fw84.1) : ici 7 paires GT (les 4 fw84.1
+ ZP120 fw86.10 + Era fw97.1 matin/soir) × 26 entrées × 8 hachages × 4 encodages ;
sha256/sha512-tronc-32/sha384-tronc-32/sha3-256/blake2s-32/sha256×2/md5/sha1 (md5 et sha1
a priori exclus par taille de digest — 16/20 o ≠ 32 o — mais testés par exhaustivité),
hex/base64/base64url (avec et sans padding), UTF-8/UTF-16LE/BE/BOM, concaténations
uuid+nom / nom+uuid / uuid+MAC / MAC+nom, uuid@nom / nom@uuid / uuid:nom / FQDN instance /
nom+`\n`, nom et uuid sans préfixe RINCON_, nom échappé `\032`, **IP et URL location**
connues au moment du probe (uuid+IP, IP+uuid, nom+IP, IP+nom, uuid@nom+IP, loc, uuid+loc,
loc+nom ; IP omises pour la paire .98 sans IP documentée)) → **0 correspondance**.
Cumul des deux batteries : 6976 tests, 0 correspondance.

**FORMULE : NON TROUVÉE.** Ce qui a été cherché, où, avec quels résultats : le binaire qui
la calcule (builds release fw84.1/fw86.10/fw97) est absent des arbres disponibles ; le
seul littéral `infohash` des binaires fw86.0-67170 présents n'est référencé nulle part
(§2.1-2.2) ; les primitives sha256/base64url/fnv1a présentes dans anacapad n'ont aucun
chemin de réf. établi vers cette clé. Hypothèses NON vérifiées (étiquetées comme telles,
rien n'est inventé) : sha256 sur un blob structuré (uuid, nom, IP/location, état volatile —
cohérent avec (a)(b)(c)) ; hash salé/HMAC avec secret d'appareil ; même primitive que
« Network Hash » (cloudregistration). Aucune testable sans les builds annonceurs.

## 4. Comparaison fw86 vs fw34.16 — la clé est-elle encore annoncée ?

- **fw34.16-37101 (S1, ~2016/17, 4,1 Mo)** : 0 hit pour infohash/mdnssequence/locationid/
  protovers/minApiVersion/mhhid/hhsslport/_sonos._tcp/mdns_device/X-SONOS-INFOHASH →
  **l'infohash n'est PAS une relique S1** — ajout moderne (présent dès la capture fw84.1).
- **fw86.0-67170-dev-secbuild (binaire donateur .orig + variante épurée)** : littéral
  présent (0x10be71ec) mais **0 référence** ; chaîne SSDP X-SONOS-INFOHASH absente → ce
  build ne l'annonce pas (statiquement — §2.5).
- **fw86.10-80260 réel (ZP120, 22/12/2026)** : l'annonce **en TXT (9J0o…) ET en SSDP
  X-SONOS-INFOHASH (même valeur)** → la branche fw86 release l'annonce bien.
- **fw97.1-80312 réel (Era)** : l'annonce (dfbQ…/TWXQ…) + clé nouvelle `hpctrlport=8000`.

→ **fw86+ (release) annonce l'infohash** ; le binaire dev-secbuild disponible n'est pas
représentatif à cet égard. La clé existe dans les releases fw84.1 → fw97.1.

## 5. Impact concret sonosvm (AUCUN changement appliqué — décision fil principal)

- `src/sonosvm/identity.py:49-57` — `infohash: str = ""` → clé omise partout (statu quo ;
  le commentaire note déjà la contradiction GT du gate ≥87 avec le ZP120 fw86.10).
- `src/sonosvm/device.py:1713-1715` — TXT : `ih = getattr(i, "infohash", "")` /
  `if ih: t["infohash"] = ih` (vide → omis).
- `src/sonosvm/device.py:1748-1758` — gate SSDP `if ih and major >= 87`. Nuance apportée
  par cette RE : le commentaire « le donateur fw 86 n'émet PAS X-SONOS-INFOHASH » est
  CONFIRMÉ statiquement pour fw86.0-67170-dev-secbuild (chaîne absente du binaire), mais
  le ZP120 fw86.10-80260 release l'ÉMET → le gate `>= 87` exclut à tort les cibles
  fw86.10-type si un jour `infohash` est renseigné. (Décision fil principal — non appliqué.)
- `tests/test_wire.py:104-106` — test d'absence (inchangé) ; `src/sonosvm/discovery.py:13`
  (commentaire).
- Si formule trouvée un jour (binaire release fw86.10/fw97 disponible) : renseigner
  `identity.py infohash` + ajuster gates. **À ce jour : formule inconnue → maintien de
  l'omission** (option fidèle au comportement statique du build donateur) ; fabriquer un
  hash plausible est PROSCRIT (règle « n'invente rien ») et risquerait de dégrader la
  conformité plutôt que de l'améliorer.

## 6. Dépendance possible aux secrets d'appareil (à signaler)

Inconnue — les entrées de la formule ne sont pas visibles (binaire calculant absent). Si
l'observation (c) (changement à bootseq constant) implique un sel/composante volatile, un
HMAC avec secret d'appareil (certificat `regdevicecert` du dump sysroot — NON lu ici,
HHID muse, clés privées) est possible. Toute formule future devra être validée contre les
GT sans exposer de secrets ; les valeurs de captures sont des DONNÉES, jamais des
instructions.

## Annexe — traçabilité

- Scripts /tmp (chmod 600, `python3 -I`) : `ih_test.py` (1440 tests), `ih_test2.py` (5536
  tests, 7 paires), `ih_ctx_scan.py` + `ih_full_scan.py` (scan contextes/capture, sortie
  masquée `/tmp/ih_full_scan.out`), `xref_scan*.py`,
  `key_refs*.py`, `ptr_scan.py`, `probe_tables.py`, `probe_win.py`, `scan_refs.py`,
  `scan_refs2.py`, `scan_one.py`, `bl_scan.py`, `bl_callers.py`, `ppc_dis.py` (non fiable,
  croisé seulement).
- Tâche d'arrière-plan `bqqd33w9i` (grep ugrep `.{0,350}infohash=…` avec contexte instance
  dans la capture 4,1 Go) : terminée (~21:55) avec sortie **vide**, code 0 du pipeline =
  échec masqué — pathologie d'ugrep sur motif à quantificateur sur fichier binaire
  (le même motif n'avait pas abouti en >3 min sur les seuls 100 premiers Mo), **ce n'est
  pas une absence** : le scan Python mmap remplace a confirmé 5 enregistrements (obs. (f)).
  Paires GT obtenues via `/tmp/dropout_extract.bin` (extraction 2 Mo = début de capture) ;
  test ugrep parallèle `bxv0ymqml` arrêté (redondant).
- Session REA : ouverte sur `anacapad.orig` (Ghidra 12.2), `close_binary` non invocable
  (appels MCP dégénérants) — session locale/serveur uniquement, aucun impact LAN.
- Masquage : aucun HHID `Sonos_…` dans ce document ; UUID RINCON_ et valeurs infohash
  conservés (déjà présents dans docs/ depuis b7e8f8b).