# TuneIn « legacy → Sonos Radio » côté firmware — RE statique anacapad

**Livrable** : agent RE statique, 23/12/2026.
**Cible** : `donor0_jffs2/app/install/bin/anacapad.orig` — Sonos "Anacapa
Middleware Server" (UPnP/SOAP `:1400`), ELF 32 bits MSB PowerPC (MPC8272),
strippé, 13 716 120 octets, firmware donor 86.10-80260 Connect:Amp ZP120.
**Empreintes** : sha256 `c146747d24fe802f769081fca6709c1df40957b6dc80424cdca8402136e9bdc9`.
Comparaison secondaire (optionnelle) : `upd_re/sub/m8/app_install_8612/bin_anacapad`
(14 310 468 o, ère Sub 86.12) — **toutes les chaînes TuneIn sont identiques** :
mécanisme stable entre 86.10 et 86.12.

**Méthode** : 100 % statique. Ghidra 12.2 headless (`-noanalysis`, projet
existant `ghidra_work/anacapad/proj`, 6 passes de postScripts
`tunein_extract{,2,3,4,5,6}.java` → `out/decomp/tunein*.c`, 33+28+37+12
fonctions décompilées) + désassembleur PPC maison `ppcdec.py` et scanner
xrefs `xref_addr.py` (paire `addis`/`addi|ori` avec **calcul d'adresse réel** —
voir § Méthode, pièges). **Jamais exécuté** (binaire untrusted) ; **aucune sonde
réseau** ; `.orig` en lecture seule ; aucun secret dans ce document.

**Convention d'adressage** : `vaddr = offset_fichier + 0x10000000` (vérifié
readelf ; segments LOAD `0x10000000` R-E et `0x10d184e8` RWE, `.bss` à
`0x10d29000`). Adresses ci-dessous = **vaddr** sauf mention « off ».

**Contexte** : `docs/TUNEIN_PLAYBACK.md` (cascade universelle VM + décision
user « code propre et universel »). Les favoris cloud Sonos rejoués par
l'intégration Sonos **cœur** de Home Assistant (paquet `sonos-websocket`,
`media_player.py:405 _play_favorite`, via soco) arrivent sur le vrai firmware
sous la forme observée sur le fil :
`x-sonosapi-stream:tunein%3A4371?sid=303&flags=8292&sn=1` (DIDL NRJ :
`<dc:title>NRJ</dc:title>`, id `10092064tunein%3A4371`,
`SA_RINCON77575_X_#Svc77575-0-Token`). Ce document explique **ce que le
firmware vrai en fait** — faits, pas design de resolver.

---

## 0. Synthèse exécutive — verdicts aux 5 questions

| # | Question | Verdict | Confiance |
|---|---|---|---|
| **Q1** | Chemin SetAVTransportURI : où est logguée la conversion, quel handler ? | Handler SetAVT = `FUN_1033daa0` (« avt_impl »). La conversion TuneIn est **locale et synchrone**, avant la lecture : `FUN_100c0054` → gate compte `FUN_1019df20` (token 77575) → `FUN_100bfac4` (branche `sid==0x12f`) → trad ID via `catalog_svc_mgr` → URI réassemblée `x-sonosapi-stream:<nouvelID>?sid=…&flags=…&sn=…` → log « Successfully converted TuneIn while settingAVT. old: %s, new: %s » (`0x10ba55a8`) → événement media_chng → lecture. | **Établi** (décompilations + xrefs) |
| **Q2** | Requête cloud : URL, headers, sens de sid/flags/sn ? | **Correction** : `sonar.ws.sonos.com` = Trueplay/Sonar (calibration), **pas** TuneIn. La résolution d'ID passe par le service cloud registre **« translate »** (`ws.sonos.com`, flags `0xc000000`) → hôte `https://translate-<hhid>.lower-sslauth.sonos.com` (ménage) sinon `sslauth.sonos.com`. `sid=303` = service legacy TuneIn (**« Sonos Radio »** dans les logs fw) ; token DIDL = `(sid<<8)|7` → 303→**77575** ; `sid=254`→65031 (`SA_RINCON65031_`). Sémantique bit à bit de `flags`/`sn` : **gap déclaré**. | Établi pour l'hôte/chemin ; **partiel** pour flags/sn |
| **Q3** | Réponse : extraction de l'URL résolue ? | La conversion SetAVT **ne résout pas d'URL de stream** : elle **traduit l'ID de station** via `translateId` (cache local `objId::serviceId::targetId` ; sinon appel cloud `GET /content/api/catalog/id/<objId>?destinationServiceId=<sid>`, réponse JSON parseée : champs **`targetSid`**, **`audioSrcUUID`**, `sid`). L'URL de stream elle-même est construite/obtenue **aval** (playback), pas à SetAVT. | Établi pour la traduction ; **gap** : quel endpoint aval fournit l'URL stream |
| **Q4** | Migration legacy→nouvelle (FCS) ? | Drapeaux FCS `enableTuneInReplacement`/`enableTuneInMigration` (`0x10c00770/78`, offsets struct `+0xe7c/+0xe7d`) → `FUN_104d1d7c` (« TuneIn Migration enabled from FCS », `0x10bc9be0`) → `FUN_103d1d44` (move du fichier favoris + télémétrie `itemsMoved` + événement `radioFavoritesMoved`) → setting **`R_MigratedTuneIn`="true"** (état **local**). Migration **comptes** (`zpserviceaccounts.cxx`, logs « sr: ») : TuneIn→OAuth, retries (plafond ~4-5), garde connexion cloud, jeton `SA_RINCON65031_`/sid 254. Pas d'endpoint « liste des comptes migrés » identifié. | **Quasi établi** ; gap : endpoint liste comptes |
| **Q5** | Auth : credentials ménage requis ou identité appareil seule ? | **Ménage requis.** La gate de conversion exige un **compte de service** TuneIn (token 77575, `zpserviceaccounts.cxx:129`) ; l'échec loggue « could not reauthenticate Sonos Radio (no RSvcAccount found) » (`0x10b82150`). Le service translate est **par ménage** (sous-domaine `-<hhid>.lower-sslauth`). Headers cloud : HHID + User-Id + Serial + Api-Key + DeviceCert (conditionnels) + Bearer (conditionnel). **Aucun endpoint public** : « opml » = **0 hit** dans le binaire ; « radiotime » = type MIME uniquement (`audio/vnd.radiotime`, `0x10c0d6d6`). | **Établi** |

**Fait headline** : le jeton DIDL observé `SA_RINCON77575_X_#Svc77575-0-Token`
est **calculé par le firmware** : `77575 = (303 << 8) | 7` où 303 = `sid` du
fil. Cette arithmétique apparaît **trois fois** dans le code (gate, parseur
flags, migration) — cf. § 2.4. Le `sid=303` du fil est donc bien l'identifiant
du service « TuneIn legacy » côté Sonos, appelé **« Sonos Radio »** par les
logs du firmware.

---

## 1. Q1 — Le chemin SetAVTransportURI (conversion TuneIn locale)

### 1.1 Handler SetAVT — `FUN_1033daa0` (catégorie log « avt_impl »)

Site de conversion `0x1033e7a0` (décompilation
`out/decomp/tunein2_setavt_conv_site__FUN_1033daa0_*.c`) :

```c
iVar5 = FUN_100c0054(local_df4 /*URI*/, &local_15fc /*sortie*/, 0x401, uVar7 /*objet service*/);
if (iVar5 != 0) {
    log("avt_impl", 5, "Successfully converted TuneIn while settingAVT. old: %s, new: %s",
        local_df4, &local_15fc);          // 0x10ba55a8
    strlcpy(local_df4, &local_15fc, 0x401);   // URI remplacée EN PLACE
}
// ensuite : événement media_chng + stockage URI à param_1+0x788 (lecture)
```

Le handler loggue aussi « SetAVTransportURI to %s » (`0x10ba5518`), et garde
les garde-fous « exceeded internal set AVT URI limit », « setAVT aborted
because operation is overridden », « Line-In playback is not permitted ».
Appelants du site : `FUN_1033e914`, `FUN_1033f648`, `FUN_103407f0`,
`FUN_103408c4`, `FUN_10341c04`, `FUN_1034a650` (variantes du chemin setAVT).

### 1.2 Orchestrateur de conversion — `FUN_100c0054`

```c
// gate 1 : FUN_100bf834(param_1) — pré-vérifie l'URI (préfixe + sid, cf. 1.3)
// gate 2 : FUN_1019df20(objetService, 0x12f, &compte) — compte TuneIn présent ?
iVar2 = FUN_1019df20(param_4, 0x12f, local_f08);
if (iVar2 != 0)
    uVar1 = FUN_100bfac4(param_1, param_2, param_3, 0x12f, 0);   // conversion
```

**Le sid `0x12f` (303) est codé en dur** dans ce chemin : la conversion
SetAVT ne vise que le service TuneIn legacy.

### 1.3 Gates URI — `FUN_100bf834` → `FUN_10136500` + `FUN_100bd900`

- `FUN_10136500` : `strncmp(uri, "x-sonosapi-stream:", 0x12) == 0` — le
  préfixe attendu.
- `FUN_100bd900` : parse l'URI (`FUN_107db820`), extrait le `sid`
  (`FUN_107dbda0`), teste `sid == 0xfe` (254 — cas spécial, cf. 2.4).

### 1.4 Gate compte — `FUN_1019df20` → `FUN_1019de14` (« zpserviceaccounts.cxx »)

`FUN_1019de14` (`out/decomp/tunein5_gate_deep__*.c`) :

```c
thunk_FUN_109ba2c8(objet + 0xa858,
    "../anacapa-1.0/oc/zone/zoneplayer/zpserviceaccounts.cxx", 0x81);  // ligne 129
uVar1 = FUN_10574c70(objet + 0x270, param_2 /*= sid<<8|7 = 77575*/, param_3, 0);
return uVar1 != 0;   // param_3 = buffer de sortie ( jeton/compte )
```

La gate cherche le **compte de service** dont le token est `77575` dans le
gestionnaire de comptes (`objet+0x270`). 9 appelants directs de `FUN_1019df20`
(xrefs Ghidra pass 5) — dont `FUN_1017b034`, qui loggue sur échec :
**« could not reauthenticate Sonos Radio (no RSvcAccount found) »**
(`0x10b82150`) → le sid 303 est nommé **« Sonos Radio »** par le firmware.

### 1.5 Converseur TuneIn — `FUN_100bfac4` (catégorie « mserver », niveau 5)

Branche `param_4 == 0x12f` (décompilation
`out/decomp/tunein3_id_conv_caller_FUN_100bfac4_*.c`) :

1. log « URI: %s to translate » (`0x10b60ce8`) ;
2. parse l'URI : object ID (`FUN_107dbb0c`, décodage percent-encoding,
   préfixes acceptés `x-sonos*` / `x-rincon-cpcontainer:`), flags/sid
   (`FUN_107dbda0`), requête (`FUN_107dbe98`) ; troncature de l'ID en ":"/"%"；
3. **traduction de l'ID** : `FUN_100bf880(id, sortie, 0x101, flags, 0x12f,
   &DAT_10d29858)` — vtable du singleton **catalog_svc_mgr**
   (`DAT_10d29858`, initialisé par `FUN_10359268` : catégorie «
   catalog_svc_mgr », table 0x1e=30 entrées × 0x18, contexte « RCache ») ;
   succès = retour ∈ {1, 2} ;
4. **reassemblage** : `FUN_107db8b8(sortie, "x-sonosapi-stream:", nouvelID, 0,
   0x12f, 0, flagsOriginaux)` → format
   `x-sonosapi-stream:<id>?sid=<sid>&flags=<flags>&sn=<sn>` (séparateurs
   vérifiés : `?sid=` `0x10c0cd6c`, `&flags=` `0x10c0cd74`, `&sn=` `0x10c0bc10`) ;
5. log « TuneIn -> Sonos Radio URI: %s » (`0x10b60d18`), retour 1.

Autre branche (générique Rhapsody/Rincon) : « Translated ResURI: %s to %s »
(`0x10b60d38`, test `local_3c==0xfe`), « Couldn't parse object ID/protocol
info » (`0x10b60d7c`). Second appelant de `FUN_100bfac4` : `FUN_104a52c4`.

### 1.6 Lookup jeton — `FUN_107d37d0` (appelé par le parseur de flags)

Interroge le paramètre de requête **« sn »** (`DAT_10b60c5c`), `strtoul`, puis
vtable du registre global `DAT_10d25b8c` (**.got/.sdata**, rempli à
l'exécution — registre de comptes zpserviceaccounts) : slot +8 avec
`(tokenID, sn, sortie)`. Retourne le jeton de compte associé (ex. la chaîne
`SA_RINCON…` du DIDL). Appelants : `FUN_107dbda0` (flags) et `FUN_1013749c`.

---

## 2. Q2 — Requête cloud : hôtes, construction, headers, sid/flags/sn

### 2.1 Registre des services cloud (table @ `0x10bd680c`, stride 48 o)

Entrées `{domain@+0, flags@+4, name@+8}` — 22 entrées valide avant tables
voisines. Domains : `ws.sonos.com` (`0x10bd6698`), `sonos.com`
(`0x10bd660c`), `apigee.net` (`0x10bd67a4`), `''` (`0x10b59fc0`).
Extrait vérifié (octet 0 = première entrée de la table) :

| Service | domain | flags |
|---|---|---|
| **translate** | ws.sonos.com | **0xc000000** |
| setup | ws.sonos.com | 0xc000000 |
| service-catalog | ws.sonos.com | 0x2000000 |
| system-api | ws.sonos.com | 0x2000000 |
| music-accounts, oauth, feature-config×2, music-history, keys, … | ws.sonos.com / sonos.com / apigee.net | 0x2000000/0x4000000 |

### 2.2 Host builder — `FUN_10548c78` (+ appelant `FUN_10548ec4`)

```c
if ((table[serviceIdx*12] & 2) == 0) return 0;            // bit 1 = actif
name   = table[serviceIdx*3].name;                        // stride 12 mots = 48 o
hhid   = FUN_10561cb0(0x25, "");                          // config : household id
domain = FUN_10561cb0(0x31, "");                          // config : override domaine
if (hhid != "" )  fmt = "https://%s-%s.lower-sslauth.sonos.com%s";  // 0x10bd6626
else if (domain=="") fmt → "sslauth.sonos.com" (défaut)
else              fmt = "https://%s.%s%s";
snprintf(out, ..., fmt, name, hhid|domain, path);
```

**Conséquence pour translate** (flags `0xc000000`, bit 25 posé) :
`https://translate-<hhid>.lower-sslauth.sonos.com<path>` si hhid configuré,
sinon `https://translate.sslauth.sonos.com<path>` (ou override domaine).
→ **le service de traduction est scopé ménage**.

### 2.3 URL + headers génériques

- URL builder `FUN_105fdfdc` : `"%s/api/v%d/%s"` ; « Forwarding command to %s » ;
  `sonosCertvalSetSSLToSonosDevice` (pinning cert) ; Bearer conditionnel
  (`param_2+0x580`) ; headers `X-Sonos-Api-Key` (`param_2+0x18`),
  `If-None-Match`, `X-Sonos-Corr-Id`.
  **Note** : le chemin de traduction lui-même est `"/content/api"` +
  `"catalog/id/%s?destinationServiceId=%s"` — **hors** format `/api/v%d/`
  (constructeur dédié `FUN_105492a4`/`FUN_105fedc4`, longueur 0x25=37).
- Header builders : `FUN_107c2fa0` (« X-Sonos-Household-Id: %s » conditionnel,
  « X-Sonos-User-Id: %s », « X-Sonos-Serial: %s » — `FUN_10568a80`, 20 car.) ;
  `FUN_103d843c` (« X-Sonos-DeviceCert: %s » conditionnel — objet cert
  `DAT_10d25b98`, flag `+0x434`) ; `FUN_106534bc` checkApiKeyExists
  (« checkApiKeyExists: %s not set », « No key parameter found », « not
  loopback ») ; `FUN_105ffd44` (Accept, `Content-Type: application/json`,
  User-Agent `FUN_1055a9d0`, `X-Sonos-Firmware` `FUN_107f03d0`).
- Variantes HHID observées : `X-Sonos-Muse-Household-Id` (`0x10be1c04`),
  `X-Sonos-MuseHouseholdId` ×3 (`0x10bcf500/54/58c`) — chemin app/muse.

### 2.4 sid / flags / sn — sémantique

| Valeur | Sens | Preuve |
|---|---|---|
| `sid=303` (0x12f) | Service **TuneIn legacy** (« Sonos Radio » dans les logs fw). Codé en dur dans le chemin SetAVT. | `FUN_100c0054` (appel constant `0x12f`) ; « could not reauthenticate Sonos Radio » `0x10b82150` |
| `77575` | `= (303<<8)|7` — token de compte/jeton DIDL TuneIn legacy. **Calculé, jamais stocké.** | `FUN_1019df20` (`param_2<<8|7`) ; `FUN_107dbda0` (même arithmétique) ; DIDL observé `SA_RINCON77575_X_#Svc77575-0-Token` |
| `sid=254` (0xfe) | Cas **spécial** : skip du lookup jeton dans le parseur flags ; utilisé par la migration **comptes** avec `SA_RINCON65031_` (`65031 = 254<<8|7`, `0x10b83b24`) | `FUN_107dbda0` (`if (*param_2 != 0xfe)`) ; région `0x101a0a84` (`addi r25,r0,254`) + `0x101a0b90`/`0x101a0fe4` (ptr `SA_RINCON65031_`) |
| `sid=236` (0xec), `flags=0x8300` | Codés en dur dans le constructeur d'URI radio `x-sonosapi-radio:ST:%s?sid=%d&flags=%x&sn=%d` (`0x10b60c60`, site `0x100bf728`, `FUN_100bf618`) — pas les valeurs du fil | décompilation `tunein2_radio_uri_fmt_site__*` |
| `flags=288` | Codé en dur dans le constructeur HLS `x-sonosapi-hls:%s?sid=%u&flags=288` (`0x10b6089c`, `FUN_100be4bc`) | décompilation `tunein_hls_proto__*` |
| `flags=8292` (0x2064), `sn=1` (fil) | **Gap** : sémantique bit à bit non décodée. Observé identique sur 3 radios différentes → paramètres de session cloud, pas station-spécifiques. | fil (TUNEIN_PLAYBACK.md) |
| `sn` | Interrogé comme paramètre de requête URI par le lookup jeton (`FUN_107d37d0`) et par le fmt radio (`FUN_1057c390`, `DAT_10b60c5c`="sn") — rôle exact **gap** | décompilations |

### 2.5 Correction sonar.ws.sonos.com

`https://sonar.ws.sonos.com` (`0x10b7d63c`) est utilisé par le module
**Sonar/Trueplay** (calibration pièce) — voisins rodata : « sonar consistency:
%s », « trueplay », « SetRoomCalibrationStatus », « Device does not support
Sonar. » (région `0x10b8xxxx`), appelants `FUN_103afe7c`/`FUN_103b0fb4`.
**Ce n'est pas un service TuneIn** — `docs/TUNEIN_PLAYBACK.md` doit être corrigé
sur ce point (il listait sonar comme « cloud TuneIn »).

---

## 3. Q3 — Réponse : le moteur `translateId` (catalog_svc_mgr)

Module : `FUN_1035ca34` (moteur, `0x1035ca34`–`0x1035d6xx`, catégorie log
« catalog_svc_mgr »), callback `FUN_1035c90c`, constructeur singleton
`FUN_10359268`. Chaîne complète :

```
translateId(objectId, serviceId, targetObjectId, out)          [FUN_1035ca34]
 ├─ validations : « translateId: objectId missing » (0x10ba81dc),
 │   « translateId: serviceId missing » (0x10ba81fc),
 │   « translateId: targetObjectId missing » (0x10ba821c),
 │   « cannot perform translateId request; one or more parameters missing »
 │   (0x10ba8324)
 ├─ log niveau 7 : « translateId(%s, %s, %s) » (0x10ba8240)
 ├─ clé cache = objectId "::" serviceId "::" targetObjectId   (séparateurs "::" 0x10ba8258)
 ├─ CACHE (table 30 entrées × 0x18, param_1+0x28/0x2c/0x30, source cache.h:0x150) :
 │    hit → log 6 « retrieved translation from cache [%s] » (0x10ba825c), retour 1
 └─ miss → log 6 « translation not cached; connecting to translation service »
           (0x10ba8284)
     ├─ requête : préfixe "/content/api" (0x10ba82c0) + chemin construit par
     │    snprintf "catalog/id/%s?destinationServiceId=%s" (0x10ba82d0)
     │    avec (objectId, targetObjectId) ; hôte via registre « translate » (§2.2)
     ├─ HTTP async : FUN_107f14f0(request, callback=FUN_1035c90c, contexte)
     └─ callback FUN_1035c90c :
          log 7 « translateIdCallback %d %s » (0x10ba81c0)
          HTTP status == 0x33 (51) ?? ET status == 200 :
            parse corps (FUN_1035ab64 → JSON) :
              champ "sid"          (0x10bf30ac)
              champ "targetSid"    (0x10ba8318)   ← ID traduit
              champ "audioSrcUUID" (0x10ba9b78)
            log 6 « saved translation to cache [%s] » (0x10ba82f8)
```

**Ce que ça répond** : à SetAVT, le firmware ne demande au cloud **aucune URL
de stream** — il demande la **traduction d'ID** (legacy TuneIn → ID Sonos
Radio moderne) + un UUID source audio. L'URL de stream effective est résolue
**aval** (au moment de la lecture, par le playback avec le compte de service —
jeton `SA_RINCON…`). **Gap déclaré** : l'endpoint aval exact de résolution
d'URL stream n'est pas identifié dans le binaire (candidates du registre :
`music-accounts`, `service-catalog`, `universal-search` — aucune xref directe
vers leurs noms trouvée depuis le chemin playback TuneIn).

Classifieur de service adjacent : `FUN_107dc194` — uniquement `param_3==0x12f`
+ `strncasecmp("tunein", name, 6)==0` → « tunein » ; `strtol==0` → « unknown »
(`0x10c0cd94` région, appelant `FUN_104e9f40` : URI → {service, name}).
Classifieur URI : `FUN_10317268` → « rincon_uri »/« vli »/« line_in »/« hta »/
« regular_uri »/« undefined ». Protocoles stream : `FUN_107e1af4` («
favorites » strncmp 9 ; construit `x-sonosapi-stream:` et
`x-sonosapi-stream:*:*:*`).

---

## 4. Q4 — Migration legacy → nouvelle

### 4.1 Drapeaux FCS

Sérialiseur config `FUN_1074e7e8` : `enableTuneInReplacement` = struct+**0xe7c**
(`0x10c00770`), `enableTuneInMigration` = struct+**0xe7d** (`0x10c00788`) —
aux côtés de `enableAmazonMusicDASH`, `enableAppleMusicHlsv7`,
`semiSleepConfig`, `zoneExperiments`. Sites de lecture des drapeaux :
`0x1026b8a8/c168` + `0x1074e9a0/b4/c8` (scan xref manuel).

### 4.2 Migration favoris (fichiers) — `FUN_104d1d7c` (« sp_impl ») → `FUN_103d1d44`

```
FUN_104d1d7c :
  setting "R_MigratedTuneIn" (vtable +0x1c sur objet+0x16c)  (0x10b83b10)
  si != "true" ET FUN_102efdfc (gate) ≠ 0 :
    log « TuneIn Migration enabled from FCS » (0x10bc9be0)
    FUN_103d1d44(*(objet+0x288)) :
      FUN_103cdca4 (construction liste) → FUN_103d0fc0 (MOVE réel des fichiers favoris)
      télémétrie "itemsMoved"=<count> ("error"/-1 → 1000)   (0x10bb5028)
      événement ("favorites","radioFavoritesMoved",1,1)     (0x10bb5034)
      FUN_103ce474(objet,"2",1)
    log « TuneIn Stations and Shows migrated successfull[y] » (0x10bc9c04)
       ou « migration failed »
    écrit R_MigratedTuneIn="true"     ← état PERSISTÉ LOCAL
```

Builder DIDL des favoris `FUN_103d09b8` (catégorie « favorites ») :
`x-sonosapi-show:` → « Radio Show »/« shortcut » ; `x-sonosapi-stream:` →
`FUN_107ddca8` + snprintf `SA_RINCON%d_` (`0x10bb4fcc`, `0x10b60e00`) ;
vide → « instantPlay » ; sinon → « Custom Station » ; xmlns dc/upnp/r,
parentID, restricted, cdudn, `upnp:class object.item.audioItem.audioBroadcast` ;
« Did not move favorite (%s "%s"); rc %d ».

**Où est le mapping ?** — **Local** : le store de favoris (fichiers déplacés) +
le registre de comptes (`R_SvcAccounts`, fichier comptes « accountsmgr »).
**Aucun endpoint cloud « liste des comptes migrés » identifié** (gap).

### 4.3 Migration comptes — région `0x101a0xxx` (zpserviceaccounts.cxx, « zpsa »)

Détection Ghidra en échec sur `0x101a0xxx`/`0x102f9xxx` → décodage manuel
(`ppcdec.py`). Faits :

- lecture du setting `R_MigratedTuneIn` (`0x101a0a44` : r4=0x10b83b10, len 16) ;
- constante **254** (`0x101a0a84` : `addi r25,r0,254`) + chaîne
  **`SA_RINCON65031_`** (`0x101a0b90`, `0x101a0fe4` : r5=0x10b83b24) → le
  compte migré utilise le token sid 254/65031 ;
- appel `FUN_102f9ce8` (ajout au liste de comptes) — code d'erreur **803**
  testé (`0x101a0b20` : `cmpli r3,803`) ;
- chemins d'échec (catégorie **« accountsmgr »**, `0x10ba0b28`) :
  « Failed to add migrated TuneIn account to accounts list. » (`0x10ba159c`,
  site `0x102f98cc`) et « Failed to write migrated TuneIn account file and
  push. » (`0x10ba15d4`, site `0x102f986c`) — **write + push cloud** ;
- retry : compteur à `*(r27-22448)`, log « sr: retry migration, res=%u,
  retry=%zu » (`0x10b83b78`, site `0x101a0eb4`), plafond visible 4→5
  (`0x101a0c04-0c`) ; codes visibles : 1015 (`0x101a0f3c`), 2049/0x801
  (`0x101a0f78/f8c` avec chaîne « needs_reauth » `0x10b837e8`) ;
- autres logs du module : « auth attempt skipped: %u » (`0x10b83c18`),
  « failed to update userInfo and clean up user hash for account sn: %u »
  (`0x10b83d50`) → migration **TuneIn → OAuth** avec re-auth.
- setting voisin : `R_HideTuneIn` (`0x10b83940`, XML
  `<Setting Name="R_HideTuneIn" Value="true"/>` `0x10bef0d4`) + « HideTuneIn »
  (`0x10b83942`, `0x10bef0d6`) — masquage de l'UI TuneIn post-migration.

La gate `FUN_102efdfc` (pré-migration) est dans la région en échec de
détection — décompilation Ghidra corrompue, **non exploitée** (gap mineur).

---

## 5. Q5 — Verdict auth

1. **Compte de service requis à la conversion** : la gate `FUN_1019df20`/
   `FUN_1019de14` exige un compte RSvcAccount pour le token 77575 ; sinon
   « could not reauthenticate Sonos Radio (no RSvcAccount found) ». → sans
   credentials ménage (compte TuneIn/Sonos Radio provisionné), **pas de
   conversion**.
2. **Service translate scopé ménage** : hôte `translate-<hhid>.lower-sslauth…`
   (§2.2) ; headers cloud standard : `X-Sonos-Household-Id`, `X-Sonos-User-Id`,
   `X-Sonos-Serial`, `X-Sonos-Api-Key` (config appareil), `X-Sonos-DeviceCert`
   (conditionnel), `AUTHORIZATION: Bearer …` (conditionnel, `param+0x580`),
   `X-Sonos-MS-Sig`, `X-Sonos-Corr-Id`, `X-Sonos-Firmware`,
   `Content-Type: application/json` + pinning TLS
   (`sonosCertvalSetSSLToSonosDevice`).
3. **Migration comptes = cloud auth** : « write migrated TuneIn account file
   **and push** », « needs_reauth », OAuth — nécessite la connexion cloud du
   ménage.
4. **Aucun endpoint public/unauthentifié** : « opml » = **0 occurrence** dans
   le binaire ; « radiotime » = **type MIME uniquement**
   (`audio/vnd.radiotime`, `0x10c0d6d6`) ; pas de chemin TuneIn public
   (opml.radiotime.com etc.) — confirmé : la résolution legacy passe
   **exclusivement** par le cloud Sonos privé (service translate + comptes).

**Verdict** : la résolution legacy→nouvelle exige l'identité **ménage**
(HHID/user token) **et** l'identité **appareil** (serial, cert, api-key).
L'identité appareil seule ne suffit pas. (Fait pour le RE — ne pas concevoir
de resolver à partir de là : décision user « universel ou rien », cf.
TUNEIN_PLAYBACK.md.)

---

## 6. Flux reconstruit

### 6.1 SetAVT avec favori TuneIn legacy (ce que voit le firmware vrai)

```
App/HA → SOAP SetAVTransportURI(CurrentURI="x-sonosapi-stream:tunein%3A4371?sid=303&flags=8292&sn=1")
  → FUN_1033daa0 (avt_impl) : log « SetAVTransportURI to %s »
  → FUN_100c0054 :
      gate URI (préfixe x-sonosapi-stream: ; sid≠254 special)
      gate compte : FUN_1019de14 → token (303<<8)|7 = 77575 dans zpserviceaccounts
        [absent → « could not reauthenticate Sonos Radio » → PAS de conversion]
      FUN_100bfac4 (mserver) :
        parse URI → objectId « tunein:4371 » (percent-decoded), sid=303, flags=8292
        FUN_100bf880 → vtable catalog_svc_mgr → FUN_1035ca34 translateId :
            cache hit  → nouvelID
            cache miss → GET https://translate-<hhid>.lower-sslauth.sonos.com
                         /content/api/catalog/id/<objectId>?destinationServiceId=<targetId>
                         → JSON {targetSid, audioSrcUUID, sid} → cache
        FUN_107db8b8 → « x-sonosapi-stream:<nouvelID>?sid=303&flags=8292&sn=1 »
        log « TuneIn -> Sonos Radio URI: %s »
  → log « Successfully converted TuneIn while settingAVT. old: …, new: … »
  → URI remplacée en place → media_chng → lecture (URL stream résolue aval,
     avec jeton compte SA_RINCON77575_…)
```

*Note (honnêteté)* : la valeur exacte de `destinationServiceId` dans l'appel
cloud (303 ? un ID cible moderne ?) n'est pas certaine — le snprintf utilise
(objectId, **acStack_326 = targetObjectId**) ; la sémantique des 3 paramètres
de `translateId` (serviceId vs targetObjectId) est un **gap** mineur.

### 6.2 Migration FCS (premier boot après activation cloud)

```
FCS config (enableTuneInMigration @+0xe7d) → FUN_104d1d7c (sp_impl)
  R_MigratedTuneIn != "true" → gate FUN_102efdfc
  → FUN_103d1d44 : move fichiers favoris (FUN_103d0fc0)
     + télémétrie itemsMoved + événement radioFavoritesMoved
  → R_MigratedTuneIn="true" (local)
Comptes (zpserviceaccounts, « zpsa ») : migration TuneIn→OAuth (sid 254 /
  SA_RINCON65031_), ajout liste « accountsmgr », write fichier + push cloud,
  retries (sr: retry migration, plafond ~5), needs_reauth si échec auth,
  R_HideTuneIn → masquage UI
```

---

## 7. Gaps déclarés (non embellis)

1. **Endpoint aval de résolution d'URL stream** : la traduction d'ID est
   établie ; le chemin qui transforme `x-sonosapi-stream:<id>` en URL de flow
   lisible (avec le jeton compte) n'a pas été tracé jusqu'au bout (région
   playback/mserver large).
2. **Sémantique bit à bit de `flags` (8292=0x2064, 0x8300, 288) et de `sn`** :
   valeurs codées en dur observées, bits non décodés.
3. **`FUN_1019de14` internals** : la vérification de compte passe par
   `FUN_10574c70` (gestionnaire +0x270) — non décompilé (profondeur limitée).
4. **Régions `0x101a0xxx` / `0x102f9xxx`** : détection de fonction Ghidra en
   échec (déjà documenté GHIDRA_ANACAPAD §5.3) — décodage manuel seulement ;
   la gate `FUN_102efdfc` reste corrompue en décompilation.
5. **`destinationServiceId`** : paramètre exact de l'appel translate non
   certain (cf. note §6.1).
6. **Endpoint « liste comptes migrés »** : absent du binaire (si existent,
   ils sont côté app/cloud, pas firmware).
7. **xref Ghidra lacunaires** sur ce binaire (total_xrefs=0 sur plusieurs
   chaînes utilisées) — tous les sites cités ici ont été re-vérifiés au
   scanner manuel `xref_addr.py` (paire addis/addi|ori avec calcul d'adresse
   signé réel) ou aux décompilations pass 1-6.

### Pièges méthodologiques rencontrés (pour reproduire)

- `addi` **signe-étend** son immédiat : une cible dont lo ≥ 0x8000 requires
  `addis+ori` (ou `addis(hi+1)+addi(négatif)`) — un scan naïf sur les 16 bits
  bruts produit des **faux positifs** (ex. 0x10b90000-31904 = 0x10b88368 ≠
  0x10ba8368). Le scanner `xref_addr.py` calcule l'adresse réelle.
- Opcode `addis` = **15** (pas 14 = `addi`).
- Ghidra headless : `-process <nomDuProgramme>` (ici `anacapad.orig`), projet
  existant `proj anacapad` ; `getEntryPoint()`/`getFromAddress()` retournent
  `Address` (→ `.getOffset()` pour un long) ; `InstructionList` n'existe plus
  (Ghidra 12) ; `createFunction` en milieu de région = décompilation partielle.
- `grep -aob` rend des offsets **décimaux** — convertir en hex avant de
  composer une vaddr (coquilles d'arithmétique mentales = faux négatifs).

---

## Annexe A — Adresses/strings clés (preuves)

Toutes vérifiées `grep -aob` + décodage chaîne sur `anacapad.orig` (off
fichier = vaddr - 0x10000000).

### Chaînes

| vaddr | Contenu | Rôle |
|---|---|---|
| 0x10ba55a8 | « Successfully converted TuneIn while settingAVT. old: %s, new: %s » | log conversion SetAVT |
| 0x10ba5518 | « SetAVTransportURI to %s » | log handler SetAVT |
| 0x10b60ce8 | « URI: %s to translate » | log converseur |
| 0x10b60d04 | « x-sonosapi-stream: » | préfixe URI stream |
| 0x10b60d18 | « TuneIn -> Sonos Radio URI: %s » | log URI traduite |
| 0x10b60c60 | « x-sonosapi-radio:ST:%s?sid=%d&flags=%x&sn=%d » | fmt radio (sid=236/flags=0x8300 durs) |
| 0x10b6089c | « x-sonosapi-hls:%s?sid=%u&flags=288 » | fmt HLS (flags=288 dur) |
| 0x10b60d38 / 0x10b60d7c | « Translated ResURI: %s to %s » / « Couldn't parse object ID… » | branche générique |
| 0x10b82150 | « could not reauthenticate Sonos Radio (no RSvcAccount found) » | gate compte 303 |
| 0x10b83b10 / 0x10b83b24 | « R_MigratedTuneIn » / « SA_RINCON65031_ » | migration |
| 0x10b83b78 | « sr: retry migration, res=%u, retry=%zu » | retry comptes |
| 0x10b83780 / 0x10b837e8 / 0x10b83c18 / 0x10b83d50 | « zpsa » / « needs_reauth » / « auth attempt skipped: %u » / « failed to update userInfo… » | module comptes |
| 0x10ba0b28 | « accountsmgr » | catégorie log comptes |
| 0x10ba159c / 0x10ba15d4 | « Failed to add migrated TuneIn account to accounts list. » / « Failed to write migrated TuneIn account file and push. » | échecs migration |
| 0x10bc9be0 / 0x10bc9c04 | « TuneIn Migration enabled from FCS » / « TuneIn Stations and Shows migrated successfull » | migration FCS |
| 0x10bb5028 / 0x10bb5034 | « itemsMoved » / « radioFavoritesMoved » | télémétrie/événement |
| 0x10b83940 / 0x10b83942 / 0x10bef0d4 / 0x10bef0d6 | « R_HideTuneIn » / « HideTuneIn » (+ XML setting) | masquage UI |
| 0x10c00770 / 0x10c00788 | « enableTuneInReplacement » / « enableTuneInMigration » | drapeaux FCS |
| 0x10ba81b0…0x10ba8380 | « catalog_svc_mgr », « translateIdCallback %d %s », « translateId: objectId/serviceId/targetObjectId missing », « translateId(%s, %s, %s) », « retrieved translation from cache [%s] », « translation not cached; connecting to translation service », « /content/api », « catalog/id/%s?destinationServiceId=%s », « saved translation to cache [%s] », « targetSid », « cannot perform translateId request… », « zpCatalogTranslation », « catalogSvcMgr » | module traduction |
| 0x10ba9b78 / 0x10bf30ac | « audioSrcUUID » / « sid » | champs JSON réponse |
| 0x10b60588+ (×53) | « urn:schemas-rinconnetworks-com:metadata-1-0/… » | métadonnées Rincon (héritage Rhapsody/TuneIn) |
| 0x10c0cd6c / 0x10c0cd74 / 0x10c0bc10 | « ?sid= » / « &flags= » / « &sn= » | séparateurs URI |
| 0x10b60c5c | « sn » | paramètre requête |
| 0x10bd6626 | « https://%s-%s.lower-sslauth.sonos.com%s » | fmt hôte ménage |
| 0x10bd6784 / 0x10bd67e0 | « service-catalog » / « translate » | registre services |
| 0x10b7d63c | « https://sonar.ws.sonos.com » | **Trueplay/Sonar — PAS TuneIn** |
| 0x10c0d6d6 | « radiotime » (dans « audio/vnd.radiotime ») | MIME seul |
| 0x10c09b4c / 0x10bb33f4 / 0x10be4334 / 0x10ba4de4 / 0x10bb58fc / 0x10bb58d8 / 0x10bb58c4 / 0x10b5d928 / 0x10bd77d3 | « X-Sonos-Household-Id » / « X-Sonos-User-Id » / « X-Sonos-Serial » / « X-Sonos-Api-Key » / « X-Sonos-DeviceCert » / « Bearer » / « X-Sonos-MS-Sig » / « X-Sonos-Corr-Id » / « X-Sonos-Firmware » | headers cloud |
| — | « opml » | **ABSENT (0 hit)** |

### Fonctions (vaddr → rôle)

| Fonction | Rôle |
|---|---|
| FUN_1033daa0 | handler SetAVT (« avt_impl »), site conv 0x1033e7a0 |
| FUN_100c0054 | orchestrateur conversion (gate URI + gate compte 0x12f) |
| FUN_100bf834 / FUN_10136500 / FUN_100bd900 | gates URI (préfixe, sid≠254) |
| FUN_1019df20 / FUN_1019de14 | gate compte token 77575 (zpserviceaccounts.cxx:129) |
| FUN_100bfac4 | converseur TuneIn (branche sid==0x12f) |
| FUN_100bf880 | trad ID via vtable catalog_svc_mgr |
| FUN_107db8b8 | assembleur `x-sonosapi-stream:<id>?sid=&flags=&sn=` |
| FUN_107db820/107dbb0c/107dbda0/107dbe98 | parseur URI (ctor/objectId/flags/query) |
| FUN_107d37d0 | lookup jeton compte (registre DAT_10d25b8c, param « sn ») |
| FUN_10359268 | ctor singleton catalog_svc_mgr (« RCache », 30×0x18) |
| FUN_1035ca34 | moteur translateId (cache + cloud) |
| FUN_1035c90c | callback réponse (status 200, JSON) |
| FUN_1035ab64 | parseur corps JSON (targetSid/audioSrcUUID/sid) |
| FUN_104d1d7c / FUN_103d1d44 / FUN_103d0fc0 | migration FCS / exec / move fichiers |
| FUN_103d09b8 | builder DIDL favoris (SA_RINCON%d_) |
| FUN_100bf618 | fmt x-sonosapi-radio (sid=236, flags=0x8300 durs) |
| FUN_100be4bc | proto HLS (flags=288 dur) |
| FUN_10548c78 / FUN_10548ec4 | host builder registre services |
| FUN_105fdfdc / FUN_105ffd44 | URL builder /api/v%d/ + headers |
| FUN_107c2fa0 / FUN_103d843c / FUN_106534bc | headers HHID/Serial / DeviceCert / Api-Key |
| FUN_107dc194 / FUN_10317268 / FUN_107e1af4 | classifieurs service/URI/protocole |
| FUN_1017b034 | re-auth Sonos Radio (log « no RSvcAccount found ») |
| FUN_102f9ce8 / FUN_102f9274 / FUN_102f44b0 | migration comptes (erreur 803, write+push) |

## Annexe B — Secrets

**Aucun secret dans ce document.** Les valeurs HHID/JWT/apikey/tokens observées
sur le fil ou dans les logs ne sont jamais recopiées ; seuls des formats
(`%s`) et des identifiants non sensibles (sid, tokens SA_RINCON calculés)
apparaissent. Règle mémoire : masquer tout log avant affichage
(`s/eyJ[A-Za-z0-9._-]*/[JWT]/g`, `Sonos_[A-Za-z0-9.]{6,}` → `[hhid]`).

## Annexe C — Artefacts RE

- Décompilations : `ghidra_work/anacapad/out/decomp/tunein{,2,3,4,5,6}_*.c`
  (~110 fonctions), logs `out/tunein_headless*.log`, ancres
  `out/tunein*_anchors.txt`.
- Scripts : `ghidra_work/anacapad/scripts/tunein_extract{,2,3,4,5,6}.java`,
  `ppcdec.py`, `xref8.py` (historique), `/tmp/tunein_re/xref_addr.py`
  (scanner xref corrigé — à recopier dans scripts/ si utile ; /tmp volatile).
- Binaire comparé 86.12 : `upd_re/sub/m8/app_install_8612/bin_anacapad` —
  chaînes TuneIn identiques (mécanisme stable).