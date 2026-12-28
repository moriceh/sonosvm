# MED-2 — Gap SCPD fw86.11 : 204 actions, remédiation par groupes

État : 2026-12-22 21:40. G1 `4103f77`, G2 `c9afce7`, G3 `a4a58cf`, G4
`dcc122d` (ContentDirectory 12 + SystemProperties 14) — **TERMINÉ** (total
104 actions, tableau ci-dessous).

## Contexte

La revue statique (ENDPOINT_REVIEW_STATIC.md) a comparé les 16 fixtures SCPD
`fixtures/htdocs8611/xml/*.xml` (SCPD fw 86.11 — provenance htdocs8611 à confirmer : extraction /tmp/v8611
éphémère, disparue ; ≠ htdocs rootfs sysroot 34.16, ≠ fixtures/htdocs8604) aux handlers SOAP de la VM
(`device.py` `_ctl_<Service>`). 204 actions déclarées ; compte exact des
manques (vérifié contre la source, le regex de med2_gap.py sous-comptait les
dispatchers en boucle/dictionnaire) :

| Service | Manquants | Groupe | Commit |
|---|---|---|---|
| AVTransport | 26 | G1 | 4103f77 |
| ZoneGroupTopology | 3 | G1 | 4103f77 |
| ZGT CheckForUpdate (SOAP) | 1 | G1 | 4103f77 |
| RenderingControl | 17 | G2 | c9afce7 |
| VirtualLineIn | 5 | G2 | c9afce7 |
| AlarmClock | 16 | G3 | a4a58cf |
| AudioIn | 6 | G3 | a4a58cf |
| MusicServices | 3 | G3 | a4a58cf |
| QPlay | 1 | G3 | a4a58cf |
| ContentDirectory | 12 | G4 | dcc122d |
| SystemProperties | 14 | G4 | dcc122d |

HTControl (8) : SKIPPÉ — absent du serviceList fw86 du ZP120.
DeviceProperties/GRC/Queue/ConnMgr/GM : complets avant MED-2 — **une exception** :
`GetButtonState` → 401 volontaire (device.py `_ctl_DeviceProperties` — seul trou
action-level sur 204 ; tracé addendum ENDPOINT_REVIEW_STATIC.md HIGH-1).

## Sources de GT (par ordre de priorité)

1. **Oracle fw86** (`fixtures/oracle_fw86/`) — runtime du VRAI anacapad
   émulé : GT roi pour le modèle donateur.
2. **Binaire fw34.16-37101** (4,1 Mo, REA/Ghidra session anacapad — étiqueté à tort
   « fw86.11 », correction 19:15) — strings de format,
   décompilations (EQ : FUN_10017e78/FUN_10019974 ; alarmes : fragments
   0x10326ccc-0x10326ed8 ; temps : 0x1034b494/0x10390af8).
3. **Era 100 fw97 live** (sondes SOAP :1400 LECTURE SEULE 21:10-21:30,
   /tmp/era_med2_probe*.py chmod 600, masquage HHID/UUID) — comportement
   transverse Sonos ; diverences fw97-vs-fw86 documentées au cas par cas.
4. **APK app 92.01.7** (jadx) — vocabulaire client (EQ : m0g.java/c8j.java/
   i4l.java).
5. **SCPD fixtures** — signatures (noms d'arguments, types) ; les allowedValue
   sont des GT de VALIDATION (ex. Recurrence).

Quand oracle/binaire fw86 contredisent l' Era fw97 : **fw86 prime** (la VM
émule le donateur), divergence notée.

## G1 — AVTransport 26 + ZGT 3 + CheckForUpdate SOAP (4103f77)

- État ajouté : `player.crossfade = "0"` (GT Era GetCrossfadeMode),
  `player.sleep_timer = ""` (GT Era GetRemainingSleepTimerDuration),
  `p.next_uri/next_uri_meta` (SetNextAVTransportURI).
- GetDeviceCapabilities → « NONE, NETWORK » / NOT_IMPLEMENTED ×2 (GT Era).
- GetTransportSettings → play_mode + RecQualityMode NOT_IMPLEMENTED (GT Era).
- GetCurrentTransportActions : arrêté → « Set, Stop, Play » (GT Era,
  virgule-espace) ; PLAYING → « Set, Stop, Play, Pause » (hypothèse).
- Queue mirrors : ReorderTracksInQueue / RemoveTrackFromQueue (ObjectID
  regex `Q:\d+:(\d+)$`, convention DIDL VM 1-based) / RemoveTrackRange /
  RemoveAllTracks / CreateSavedQueue (AssignedObjectID « SQ:1 ») /
  AddURIToSavedQueue / SaveQueue / BackupQueue / ReorderTracksInSavedQueue
  (TrackList format inconnu → structural).
- ACK structurels sans sémantique hors-ligne : Next/Previous/
  NotifyDeletedURI/SnoozeAlarm/EndDirectControlSession/DelegateGroupCoordinationTo/
  ChangeCoordinator/ChangeTransportSettings (R1 BGCAS différée — critères
  H1-H5 inconnus, cf. JOIN_FLOW_RE.md).
- **SÉCURITÉ ≤30 %** : RunAlarm/StartAutoplay → ACK **sans appliquer** le
  Volume argumenté (règle absolue utilisateur ; testé avec Volume=100 →
  volume inchangé).
- ZGT SOAP : CheckForUpdate → UpdateItem via helper partagé
  `update_item_xml()` (REST+SOAP dédupliqué) ; SubmitDiagnostics /
  BeginSoftwareUpdate / ReportAlarmStartedRunning / ReportUnresponsiveDevice →
  ACK (miroirs REST 3973c75).
- SCPD : SetCrossfadeMode argument = `CrossfadeMode` (PAS NewCrossfadeMode) ;
  ConfigureSleepTimer = `NewSleepTimerDuration`.

## G2 — RenderingControl 17 + VirtualLineIn 5 (c9afce7)

- `eq_ext` = {SpeakerSize, SubGain, SubCrossover, SubPolarity, SubEnable,
  BondedState} — GT binaire fw34.16 : GetEQ FUN_10017e78 (lookup strcmp, inconnu
  → 402, InstanceID≠0 → 702) ; SetEQ FUN_10019974 (mêmes noms + internes FV0 /
  ValidateBondedState ; **QUIRK : poser SpeakerSize remet SubGain à 0** —
  reproduit). Confirmé APK : c8j.java/i4l.java envoient exactement ces
  chaînes (« SubEnabled » = constante UI interne JAMAIS sur le wire).
- Era fw97 : pas de jack → GetHeadphoneConnected 401 ; la VM (Connect:Amp,
  pas de jack non plus) renvoie « 0 » (hypothèse modèle documentée).
- OutputFixed 0 / SupportsOutputFixed 0 / RoomCalibration 0/0 par défaut
  (Era GT 1/1 = modèle Sonar ; localsettings donateur sans clé RoomCalibration
  → 0/0 hypothèse ; **sonde ZP120 fw86.10 réelle à faire** — hors ligne).
- VolumeDB : CurrentVolume = même échelle 0-100 (hypothèse ; **mapping dB réel
  à valider par sonde ZP120**). GetVolumeDBRange → 0/100. Era fw97 → 800.
- SetRelativeVolume (delta, clamp 0-100, int invalide → 402), RampToVolume
  (immédiat + RampTime « 0 »), RestoreVolumePriorToRamp, SetChannelMap ACK.
- ResetBasicEQ (bass/treble/loudness=0 + Left/RightVolume=str(volume)),
  ResetExtEQ (eq_ext[EQType]=0).
- VLI : StartTransmission → CurrentTransportSettings (hypothèse SCPD),
  StopTransmission/Next/Previous ACK, SetVolume → `vli_volume` séparé
  (A_ARG_TYPE_Volume DISTINCT du Volume RC ; défaut « 100 » hypothèse).
  GetProperties VM = legacy conservé (absent du SCPD fw86 ; Era → 401, le
  modèle n'a pas de line-in).

## G3 — AlarmClock 16 + AudioIn 6 + MusicServices 3 + QPlay 1

### AlarmClock

- **Diverence SCPD-vs-runtime confirmée** : le SCPD fw86.11 déclare
  `CurrentAlarmList`/`CurrentAlarmListVersion` pour ListAlarms, mais le
  runtime oracle fw86 émet les clés LEGACY `Alarms`/`AlarmIDCounter`
  (`fixtures/oracle_fw86/alarms.xml`, valeurs vides). L' Era fw97 utilise les
  noms SCPD avec la valeur document complète **échappée**
  (`<CurrentAlarmList>&lt;Alarms&gt;&lt;/Alarms&gt;</CurrentAlarmList>`,
  version `<uuid>:0` — sonde 21:25). **GT runtime oracle > SCPD** pour le
  modèle donateur : la VM garde Alarms/AlarmIDCounter ; liste vide →
  réponse octet-pour-octet == oracle.
- Sérialisation non-vide (hypothèse — aucun appareil fw86 avec alarmes observé) :
  entrées `<Alarm><ID>%u</ID><Time>%s</Time><Recurrence>%s</Recurrence></Alarm>`
  — champs exacts du binaire fw34.16 (REA 0x10326ccc « <Alarms> », 0x10326dfc
  « <Alarm> », 0x10326ebc « <ID>%u</ID> », 0x10326ec8 « <Time>%s</Time> »,
  0x10326ed8 « <Recurrence>%s</Recurrence> »). **ID/Time/Recurrence UNIQUEMENT**
  (aucun fragment Duration/Enabled/URI/Volume → les autres champs CreateAlarm
  sont stockés mais non sérialisés). `<Time>` = StartLocalTime tel quel.
  Échappement SOAP standard (cohérent fw97).
- `AlarmIDCounter` = dernier ID attribué (0 = aucune) — hypothèse.
- Recurrence validée contre l'allowedValueList SCPD {ONCE, WEEKDAYS, WEEKENDS,
  DAILY} → sinon 402. UpdateAlarm/DestroyAlarm ID inconnu → 402 (hypothèses).
- **Format heure = ESPACE, pas « T »** : strings binaire fw34.16
  `%04d-%02d-%02d %02d:%02d:%02d` (0x1034b494) et variante millisecondes
  `%04d-%02d-%02d %02d:%02d:%02d.%03ld` (0x10390af8) — confirme le GT Era
  GetTimeNow « 2026-12-22 20:10:14 » malgré le nom de type
  A_ARG_TYPE_ISO8601Time. Le parseur VM tolère espace/T/ms.
- GT Era fw97 (sonde 21:10) : GetFormat INV/INV (confirmé template binaire
  WS `<Format Time="INV" Date="INV"/>` 0x10326f90) ; GetTimeZone Index 27 +
  AutoAdjustDst 1 ; règle blob `ffc40a000503000003000502ffc4` (GetTimeNow
  CurrentTimeZone ET GetTimeZoneRule(27) — sonde 21:20) ; TimeGeneration
  « 20000001 » ; TimeServer `0-3.sonostime.pool.ntp.org` (4 entrées) ;
  DailyIndexRefreshTime « ». Le blob France GT Era est réutilisé pour la VM
  (même fuseau foyer — hypothèse documentée).
- GetTimeNow : calculé depuis l'horloge hôte (UTC + locale Europe/Paris via
  zoneinfo), format espace.
- SetTimeNow : ACK + stockage, **non appliqué** — l'horloge hôte (NTP) fait
  foi dans la VM (hypothèse : appliquer un offset casserait l'horloge si
  l'app synchronise une valeur erronée).
- **GetHouseholdTimeAtStamp : aucun GT succès.** Era fw97 échoue sur TOUS les
  formats testés : space futur → 401 ; space passé / space+ms / epoch / T →
  402 (sondes 21:20-21:30). L'app ne l'appelle pas (grep APK : absent). Le
  wrapper binaire fw34.16 FUN_101f7664 extrait TimeStamp → construit
  HouseholdUTCTime (pas de calcul visible). VM = hypothèse documentée :
  TimeStamp = heure locale foyer (Europe/Paris) → sortie le même instant en
  UTC, format espace ; illisible → 402.
- GetTimeZoneRule index inconnu → 402 (hypothèse, pas de GT).

### AudioIn (6)

- GT Era fw97 : GetAudioInputAttributes → Name « Audio Component » + Icon
  « AudioComponent » ; GetLineInLevel → 1/1. ZP120 fw86 réel (DONNEUR avec
  line-in !) hors ligne → GT Era supposé transverse (hypothèse ; re-sonde
  ZP120 à faire).
- StartTransmissionToGroup → CurrentTransportSettings = transport_settings()
  du player (miroir VLI StartTransmission — hypothèse SCPD) ;
  StopTransmissionToGroup ACK ; Set*/Get* attributes/levels round-trip
  (niveaux stockés tels quels, échelle inconnue — pas de validation inventée).
- Legacy conservés : GetProperties/SetFormat/SetSource (hors SCPD fw86).

### MusicServices (3)

- **GetSessionId → FAULT 806** (GT Era sonde 21:20, ServiceId/Username vides).
  VM sans services cloud → 806 pour tout appel (« service indisponible »).
  Pas de GT ServiceId valide (exigerait un appel cloud — hors périmètre
  lecture seule).
- ListAvailableServices offline → `<Services SchemaVersion="1"></Services>`
  (format GT Era SOAP), TypeList « » et version « 0 » (non capturés — l' Era
  **tronque la réponse à 20480 octets** avant ces arguments ; hypothèses).
  GT Era online = 19 services cloud régionaux (storePlay, Audible, Bandcamp,
  Bookmate, Deezer, Familystream, IDAGIO, iBroadcast, Mixcloud, Harmony,
  Murfie, Qobuz, TuneIn, Saavn, SoundMachine, Spotify, TIDAL, toníque,
  radioPup) avec `Policy Auth="AppLink" PollInterval="60"` + `Manifest`.
- Le template binaire fw34.16 `<Services LastUpdateDevice="%s" Version="%u"
  SchemaVersion="%u">` (REA 0x1031c1cc) siège dans la région des documents
  d'ÉVÉNEMENTS WS (<Playmode> 0x1031af1c, <Radio> 0x103303b0, <SavedQueues>
  0x1033bf20, <Shares> 0x1031f5cc, <AlarmClock> 0x10326f90...) → PAS le
  format SOAP ; le GT Era SOAP prime.
- UpdateAvailableServices → ACK. Legacy GetServiceList conservé.

### QPlay (1)

- QPlayAuth(Seed) → Code/MID/DID **vides** (succès tolérant) ; Seed vide →
  402 (hypothèse). La crypto Tencent réelle (clé device + backend) est
  INDISPONIBLE hors-ligne — ajournée. QPlay = fonctionnalité Chine
  uniquement. Strings binaire : `<qq:X_QPlay_SoftwareCapability>QPlay:2`,
  `/QPlay/Control`, `#QPLAY_SUPPORT#`, `urn:schemas-tencent-com:service:QPlay:1`.
- Legacy GetDeviceIdInfo conservé.

## G4 — ContentDirectory 12 + SystemProperties 14

### ContentDirectory (12)

- **Chemin/namespace GT** : les DEUX device descriptions (oracle fw86 + Era
  fw97) déclarent serviceType `urn:schemas-upnp-org:service:ContentDirectory:1`
  avec controlURL canonique `/MediaServer/ContentDirectory/Control` (SCPDURL
  `/xml/ContentDirectory1.xml`) ; ConnectionManager aussi sous /MediaServer/.
  L' Era fw97 est LENIENT sur le namespace SOAP (la sonde 21:10 a utilisé
  `urn:schemas-sonos-com:service:ContentDirectory:1` avec succès) mais strict
  sur le chemin : `/ContentDirectory/Control` court → HTTP 405 HTML (fw97).
  Routing VM permissif (`_svc_from_path` : seg[-2] ou seg[0]) : les deux
  chemins fonctionnent. `SVC_TYPES` ContentDirectory → upnp-org ✓ correct.
- GetAlbumArtistDisplayOption → « WMP » (GT Era 22/12) ; RefreshShareIndex
  stocke l'option demandée (ACK, IsIndexing reste « 0 » offline).
- GetBrowseable/SetBrowseable → « 1 » GT, round-trip normalisé.
- GetLastIndexChange → « » **donnée Era « S2024-10-21 19:32:01 » NON
  recopiée** (spécifique au device source). Strings fw34.16 :
  ` LastIndexChange="` @0x1031f168.
- GetShareIndexInProgress → « 0 » (GT Era).
- FindPrefix(ObjectID, Prefix) → {StartingIndex « 0 », UpdateID « 0 »} ;
  GetAllPrefixLocations → {TotalPrefixes « 0 », PrefixAndIndexCSV « »,
  UpdateID « 0 »} (bibliothèque vide offline, hypothèse).
- CreateObject(ContainerID, Elements) → {ObjectID « », Result « »} :
  **CreateObject = SHARES** d'après REA — « CreateObject returned %d;
  Container: %s; Elements: %s; Ret ObjId: %s » @0x1032a728, « createObject:
  invalid share %s » @0x1032ef18 ; enregistrements d'action
  CreateObject/FindPrefix/GetAllPrefixLocations/GetLastIndexChange/
  RequestResort @0x10348108-0x103481f8, PrefixAndIndexCSV @0x10348280.
  Pas de format ObjectID dans le binaire → implémentation structurelle
  (ACK vides, pas de backend partage hors-ligne).
- UpdateObject/DestroyObject → ACK silencieux (no-op offline).
- RequestResort(SortOrder) → ACK.
- Legacy conservé : GetSearchCapabilities/GetSortCapabilities/
  GetSystemUpdateID/Browse.

### SystemProperties (14)

- GetRDM → « 0 » (GT Era 21:50, `<RDMValue>0</RDMValue>`) ; EnableRDM
  normalisé, round-trip. Strings fw34.16 : GetRDM @0x1034968c, WebCode
  @0x103496a0/0x103497d0.
- GetWebCode → « » (hypothèse — pas de GT ; code web hors-ligne).
- **Registre de comptes en mémoire** (`self._accounts` + `_account_serial`) :
  - Format GT `donor_jffs2/settings/accounts.xml` (STRUCTURE SEULE, valeurs
    donateur jamais recopiées — fichier gitignored, mode 600) :
    `Id="UUID-36"` 8-4-4-4-12 → **AccountUDN = `str(uuid.uuid4())`**
    (hypothèse : AccountUDN == attr Id) ; SerialNum séquentiel ;
    enfants UN/MD/OADevID/Token/Key/Hash/Tier/**NN optionnel** ;
    NextSerialNum/SchemaVersion/PreferredSerialNum au niveau racine.
  - AddAccountX(type, id, pwd) → {AccountUDN uuid4}, SerialNum = ++compteur.
  - AddOAuthAccountX(...7 args) → {AccountUDN uuid4, AccountNickname « »}
    (stocke token/key/oadevid/authcode/redirect/hash/tier).
  - ProvisionCredentialedTrialAccountX → {IsExpired « 0 », AccountUDN uuid4}.
  - RemoveAccount(type, id) / EditAccountPasswordX / EditAccountMd /
    SetAccountNicknameX(UDN) / RefreshAccountCredentialsX(AccountUID ≈ UDN,
    hypothèse ; fallback recherche par type seul) / ReplaceAccountX(UDN →
    NOUVEAU uuid4 → NewAccountUDN, SerialNum conservé) /
    ResetThirdPartyCredentials (vide token/key/hash de tous) /
    DoPostUpdateTasks (ACK, rien à faire offline).
  - **Politique lenient** : compte/UDN inconnu → ACK silencieux (codes
    d'erreur inconnus, pas d'invention).
  - Types de comptes dans les tests = FAUSSES valeurs (« 99999 » etc.).
- Legacy conservé : SetString/GetString/Remove (table VariableName +
  fallback WS_UPNP_VARIABLES + `_sysprops` paresseux).

## Tests

`tests/test_wire.py` : test_med2_avt_zgt (G1), test_med2_rc_vli (G2),
test_med2_g3 (G3, ~55 assertions), test_med2_g4 (G4, ~50 assertions :
defaults CD GT Era, round-trips, UDN regex UUID-36, registre comptes,
legacy conservés, 401 inconnu). Suites : test_wire 0 fail, test_websocket
ALL OK, test_group_two_instances 0 fail, test_hwptp OK.
(test_app_loopback : échec mDNS PRÉ-EXISTANT environnemental — avahi tué.)

## Restent ouverts (MED-2 + différé)

- **MED-2 terminé** (G1+G2+G3+G4) : il ne reste que des points sans GT :
- **Sonde ZP120 fw86.10** (quand .214 revient — /tmp/zp120_med2_probe.py prêt) :
  mapping VolumeDB dB réel, RoomCalibration fw86, HeadphoneConnected, set
  d'EQType réel, AudioIn defaults donateur, ListAlarms non-vide.
- GetHouseholdTimeAtStamp : format réel inconnu (Era échoue partout).
- QPlayAuth : crypto Tencent réelle.
- AlarmIDCounter sémantique exact + ListAlarms non-vide fw86 : sans GT.
- AbsTime NOT_IMPLEMENTED, HMAC M-SEARCH, dd/status-zp, LED default,
  displayVersion, bluetoothPolicy, :1843 mTLS, infohash : cf. docs dédiés.

## Règles de sécurité rappels

- Volume **jamais > 30 %** dans tous les cas (règle absolue utilisateur) ;
  RunAlarm/StartAutoplay ne appliquent jamais le Volume argumenté.
- Sondes Era = LECTURE SEULE (SOAP :1400 GET-state/actions sans effet),
  masquage HHID/RINCON/locid, scripts /tmp chmod 600 jamais committés.
- « -> 200 » ≠ livré : vérifier le corps (chunked Era : décoder, troncature
  20 KiB ; regex de réponse SOAP : tolérer le préfixe `u:`).