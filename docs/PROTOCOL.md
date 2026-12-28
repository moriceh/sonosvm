# Sonos (modèle 17 « connectx », S2-gen 86.x) — observations terrain

> Toutes les affirmations ci-dessous sont **observées** (binaire, emulation, paquets capturé) avec leur source.
> Cibles RE : `donor0_jffs2/app/install/bin/anacapad.orig` (version embarquée `//VERSION` =
> **86.0-67170-dev-secbuild-20250717**, MINCOMPATVER 85.0-00000 — les mentions « @85.0 » du document
> désignent ce binaire ; sha256 c146747d…) & `/tmp/v8611/root/opt/bin/anacapad` (86.11-82170,
> extraction éphémère — métadonnées archivées : `Connect_amp/sonos-firmware-archive/data/{raw,upd}/86.11-82170-*.json`).
> ⚠️ `donor_jffs2/anacapad` (4 125 672 o, sha a0b74d8d…) = **fw34.16-37101** (S1, 2016/17) —
> ancienne cible RE étiquetée à tort « fw 86.11 » (correction 22/12 19:15, cf. httpd.py) ; les
> adresses FUN_100xxxxx / 0x103xxxxx citées dans les sections mDNS/alarmes proviennent CE
> binaire. Le donateur a tourné fw86.0-67170 après MAJ du 30/08/2025 (upgrade.log :
> 84.1-63110 → 86.0-67170-1-17.upd GA, client .126) ; son binaire = `app/install/bin/
> anacapad` (13 716 120 o, table de routes REST modernes à partir du fichier ~0xb64000).
> `extract/rootfs86` (VERSION 86.0-67170) ne contient PAS `/opt/bin/anacapad` — seulement
> `anacapad.sha256` pointant vers `/jffs/app/install/bin/anacapad` : en fw86 le binaire vit
> dans JFFS2, pas dans le rootfs.
> Oracle = QEMU-PPC32 (`qemu-ppc-static -cpu e300c2`)
> + sysroot = squashfs 86.11 + JFFS2 donneur réel + shim LD_PRELOAD (`tools/shim/chkshim.s`).

## Identité (donor, clonable hors-ligne)
- `SERIAL=020000000001G`, MAC `02:00:00:00:00:01`, `uuid=RINCON_02000000000101400` (= MAC + suffixe `01400`) — **affiché par netstartd émulé** à partir du MDP (`/dev/mtd/0`, block0 NAND, MDP2 v4).
- Model 17, Submodel 3, Series `C100`, Region 2, HW features 0x20, DCOFS calibrage amp présent.
- `mdputil` émulé (binaire PPC du rootfs) = parseur de référence du MDP2 (flags, clés, calibration).
- `regdevicecert/prod/cert.xml` : certificat X.509 device (issuer « Sonos Device Authentication Root CA », CN=020000000001) avec SANs normalisés :
  `sonos-<MAC>.smartspeaker.audio`, `urn:sonos:udn:…`, `urn:sonos:mode:17.3`, `urn:sonos:serial:…`,
  `urn:sonos:generation:2` (**S2**), `urn:sonos:hid:Sonos_msU1…` (household).
  **CORRECTION 2026-12-22** : le fichier du dump est **corrompu / partiellement écrit** (le device
  régénérait son cert au moment du dump — `regdevicecert/`) : `<certificate>` contient 1677 car.
  base64 valides (~1257 o DER alors que le SEQUENCE déclaré fait 1794 o), puis **2331 NUL**, puis
  333 car. base64, et la balise fermante est `</encrypted-private-key>` sans balise ouvrante
  correspondante. Il n'y a **pas** d'enveloppe `ARKqS7` ici (préfixe des PSK de
  `settings/netsettings.json` uniquement — notes précédentes qui mélangeaient les deux).
  `<metadata>` : expiration 1783331041000 (ms), `encryption-key-type=0`.
  → la copie de l'identité TLS du doneur est **impossible hors-ligne** (données manquantes) ;
  anacapad génère sa propre chaîne auto-signée en état usine (prouvé avec l'oracle).
- `settings/*.xml|json` du doneur = formats de persistance à respecter (accounts.xml avec VClock*, netsettings.json avec psk `sonos.hh.1…`, syssettings.xml Name/Value, zones.json, cloudconfig.json…).

## Découverte réseau
- **SSDP/SDDP** : `sddpd` (Control4, `/etc/sddpd.conf`, Type `sonos:Zoneplayer`, Proxy `media_service,amplifier`, MaxAge 1800) bind **UDP 239.255.255.250:1902**. L'appareil émet aussi des `NOTIFY` sur **1900** (observé passivement sur le LAN) : `LOCATION: http://IP:1400/xml/group_description.xml`, `NT: urn:smartspeaker-audio:service:SpeakerGroup:1` / `uuid:speakerGroup:…`.
- **mDNS** : `mdnsd` = portage d'Apple mDNSResponder (répondeur seul ; l'enregistrement des services passe par le socket de contrôle unix (patché ici à `/tmp/mdnsd`) via `libdns_sd` par anacapad). Nom : `sonos-<MAChex>.local` / `.smartspeaker.audio`, service `_smartspeaker-audio._tcp`.
- Fichiers de service (SCPD) à servir : fixtures `htdocs8611/xml/` (AVTransport1.xml, GroupManagement1.xml, Queue1.xml, VirtualLineIn1.xml, `satellite_device.xml`, `group_description.xml` avec `#TOKENS#`…).

## Ports & services
- **1400** HTTP (`anacapa.conf: Port/SSLPort 1443/SecureHHSSLPort 1843`; `enableUPnPOverTLS` cloud config = mTLS device↔device avec les certificats ci-dessus).
- **1902** SDDP, **1900** SSDP legacy (broadcast probes), **5353** mDNS, **1443/1843** HTTPS.
- HTTP endpoints observés côté device : `/status`, `/xml/device_description.xml`, `/xml/group_description.xml`, `/<Service>/Control`, `/<Service>/Event`, `/Support/aggregate`, `/setup/…`, `/jffs` paths via `g_pszJFFSRoot`.

## Boot (inittab 86.11)
`/etc/Configure` → `run_sshd` → `runledmgrd` → **`runnetstartd`** (`/wifi/netstartd` : NetManager, lit MDP via `/dev/mtd/0` (MEMGETINFO etc.), écrit flags `/var/run/*`, PSK household, `resolv.conf`) → `runmdns` (`/sbin/mdnsd -f`) → `rundiagprocessd` → `runanacapa` (`anacapactl start-demo` → **anacapad**) → `runchrony` (`chronyd`, pool `N.sonostime.pool.ntp.org`, drift `/jffs/chrony/chrony.drift`, correction via slew/step) → `runsddp` (`/sbin/sddpd -n`).

## anacapad (observé sous emulation)
1. `chk_probe` (FUN_10b1fa70 @85.0) : `open("/dev/chk") ; ioctl(0x4004F301, &out)` ; le driver doit répondre **`out == 0x1996`** (« system word » ; la même constante que le seed AES du legacy updater model-16/17). Échec ⇒ `while(true);` (deadlock sans syscall) dans FUN_1006832c.
2. Parse CLI `-c conf -u user -C caps -d debug` (défaut `/opt/conf/anacapa.conf`), `chdir(ServerRoot)`, `conf/mime.types`, PidFile `log/anacapa.pid`, lit `/jffs/netsettings.txt`, `/jffs/localsettings.txt`, `/opt/conf/anacapa_logger.toml` (clés TOML : sections `[[FILE]]/[[UDP]]/[STDERR]`, `name,fileSize,preserveSize,defaultLevel,backup,filter` ; destination fichier **codée en dur `/opt/log/<name>`**).
3. Attend l'état réseau du NetManager (`hardstop wanted` puis threads/poll en attente d'IP sur le pont `br0`).

## Sync horloge & grouping
- **hwptp — CORRECTION 2026-12-22** (REA_FINDINGS.md §4.2(ii)) : **n'est pas un bus d'horloge PTP**, et ne
  transitse pas par libhwmessagelib (netlink noyau `HW_EVQ` — cf. « Bus hwevtq » + HWMESSAGELIB.md).
  `hm://hwptp/v1` siège dans anacapad : topics par appareil `hm://hwptp/v1/devices/<uuid>/{state,
  state_conflict,volume,play,set_shuffle,set_repeat,pull_playback,queue}` = **bus d'état playback**
  (machine à états `state_machine_id`/`state_id`, `StateRequest`/`tp_StateResponse`, désynchronisation →
  « Restarting track », PUT state correctifs) ; `hm://hwptp/v1/tsv` = historique TSV (`play_track`,
  `ms_played`, `playback_id_v3`, `next_playback_id`) ; `hm://hwptp/v2/resolve/%s/%d/%s` +
  `%s/content_encryption_key/%s` + `%s/cache_key` = résolution membre et clé de contenu audio.
  Messages reçus (« Got %s from hwptp ») : `replace_state`, `set_volume`, `log_out`, `observe_state`
  (nanopb). Topics `hm://hwp/v1/{notify,resolve,settings,state}` : **0 occurrence** dans anacapad fw86
  (autre composant). `hm://hwp-events/v1/log_event` = télémétrie Esdk*. Délégation de groupe :
  `DelegateGroupCoordinationTo` (chemin « seamless »).
- **Horloge audio = sous-système distinct** (CORRECTION 2026-12-22) : `sonosClockGetTime` est un **import**
  de `libsonos-time-c.so.1` (rootfs86/lib, 67052 o : API timeval, `sonosConvertMonotonicTimeToBootTime`,
  `sonosGetSuspendedTime`) + modules SNTP (`sntppoll.cxx`, `sntpsrv.cxx`). Bus HWEVTQ ≠ horloge (preuves statiques).
- **chrony** comme discipline système ; driftfile persistant.
- Grouping via UPnP : `GroupManagement AddMember/RemoveMember`, `ZoneGroupTopology GetZoneGroupState`, `BecomeCoordinatorOfStandaloneGroup`; audio inter-zones par URI `x-rincon-queue:`, `x-rincon-stream:` (HTTP chunked).

## Chiffrement firmware
- `.upd` PPC (modèle 17) : conteneur `49 7f 16 35`; sections kernel/rootfs **chiffrées AES (enveloppe PKCS#1)**, recipient **model-17** `f2acc70d…`, clé RSA-2048 **récupérée** (wrapper dans l'updater `upgrade` @0x18f98 du 34.16 plaintext ; procédure reproductible via `sonos_firmware.legacy`). Composants 86.4/86.11 déchiffrés locaux sous `/tmp`.
- Section `application` d'un `.upd` = **tar** contenant `bin/anacapad`.
- **fw 86 (`bin/upgrade`, 86.0-67170) — résultat Ghidra (334 fonctions décompilées, détail `FIRMWARE_ENCRYPTION.md`)** :
  chemin de déchiffrement reconstitué (enveloppe `[u32 champ0][u32 longueur_totale]` → ZZ0053 parse → ZZ0052 init
  avec clé → ZZ0045/ZZ0050 longueur + boucle 8 Ko → ZZ0047/ZZ0044 final/free ; échec → erreur 49) **mais la clé
  n'est jamais provisionnée sur ce build** : lue une seule fois (`*(ctx+0xb4)`, dispatcher `FUN_100046c8`), jamais
  écrite (0 occurrence sur 334 fonctions), poignée NULL → erreur 48 « no encrypted upgrade key available » (table
  `.rodata` `0x1001fe80`, entrées 47/48/49 = unsupported / no key / decrypt error) — exactement le log recovery de
  déc 2024. `libsonoscrypto.so.2` = signature uniquement (« %s signed with key %u », PEM RSA). Gating « unsupported
  on this product » probablement côté serveur ou dans un autre build produit. anacapad sans lien avec la clé
  d'upgrade (JWE cloud + cert.xml seulement).

## Oracle local
```
tools/oracle.sh <netstartd|anacapad|mdnsd|sddpd>   # avec sysroot /tmp/v8611/root + shim
tools/net_capture.py                              # écoute passive 5353/1900/1902 (JSONL)
```
Limites connues : chroot/bridge nécessitent CAP_NET_ADMIN (→ pont `br0` hôte créé manuellement une fois), `/var/run` et chemins relatifs résolus hors `-L` (→ overrides jffs + cwd), `bwrap/unshare` bloqués AppArmor.

## Bus hwevtq — clarification (GPL 14.18)
- `libhwmessagelib.so.1` (67K) = client **netlink générique noyau**, famille **`HW_EVQ`** (`genl_ctrl_resolve`,
  `parseRawNetlinkMessage`, `connection_sendMsgToKernel`), multicast groups
  `hwevtq_{audio,battery,button,btnpwr,capzone,ht,led,sensor,temp,wakeup,switch}`. Tables d'enum complètes
  (`HWEVTQ_EventInfo` 51 valeurs, `HWEVTQ_EventSource` 62, `hwmessage_messageType`, …) : **HWMESSAGELIB.md**.
  anacapad = consommateur (`RHWEvtHandlerZP::readEvent`), souscrit à 9 des 11 groupes (`WAKEUP`, `BUTTON_POWER` absents).
- Contrepartie kernel = `/tmp/gpl/drivers/hwevent_queue/` (GPL) : famille genl `HWEVTQ_CMD_EVENT`,
  attrs `MSG(string 256)/TIMESTAMP_SECS/USECS(u64)/EVTSRC/EVTINFO(u16)/PRIVATE(u32)` + chrdev.
  ⇒ bus **inter-processus local uniquement**. Le wire réseau hwptp/hwp n'est PAS là-dedans (propriétaire, hors GPL)
  ⇒ à obtenir par oracle émulé (2 instances) ou RE d'anacapad/libsonos-time-c.

## Contrat GroupManagement (SCPD 86.11, fixtures htdocs8611/xml/GroupManagement1.xml)
- `AddMember(MemberID, BootSeq:ui4)` ⇒ out `CurrentTransportSettings, CurrentURI, GroupUUIDJoined, ResetVolumeAfter, VolumeAVTransportURI`.
- `RemoveMember(MemberID)` ; `ReportTrackBufferingResult(MemberID, ResultCode:i4)` ; `SetSourceAreaIds(DesiredSourceAreaIds)`.
- State vars événementiels : `GroupCoordinatorIsLocal(bool)`, `LocalGroupUUID(string)`, `VirtualLineInGroupID`, `ResetVolumeAfter`, `VolumeAVTransportURI`.
- Devenir-coordonnateur = actions **AVTransport** (SCPD 86.11) : `BecomeGroupCoordinator`,
  `BecomeGroupCoordinatorAndSource`, `BecomeCoordinatorOfStandaloneGroup` (dispatch avt_impl FUN_10340f90 @85.0,
  vtable +0x54 sur l'objet zone-group, machine « becomeStandalone » FUN_103f2cb0 avec retry, modules log `topology`/`groups`).

## ZoneGroupState & /status — gabarits extraits du binaire (85.0)
- ZGS (constructeur DOM, message d'erreur : « missing UDN, Location, Title, or Icon ») :
  `<ZoneGroupState><ZoneGroups><ZoneGroup Coordinator="uuid" ID="…"><ZonePlayer uuid=… isCoordinator=…><ZoneName>…</ZoneName><Icon>…`
  (fragments `@0xc1103c` : `<ZoneGroup Coordinator="` / `" ID="` ; parseurs imposent UDN/Location/Title/Icon).
- `/status` (printf, région `@0xc11260`) : `<ZonePlayers><ZonePlayer group='%s' prevgroup='%s' virtuallineingroupid='%s'
  [htsat='true'] wirelessmode='%u' channelfreq='%u' behindwifiext='%u' wifienabled='%u' ethlink='%u'
  ssdp='%u' mdns='%u' location='%s' inbondedzone='%s' inhtconfig='%s' model='%s' modeldisplayname='%s'
  serialnumber='%s' hwversion='%s' version='%s' audiotxver='%u' htaudiotxver='%u' tpsdkver='%s' swgen='%u'
  quarantinereason='%s' mincompatibleversion='%s' legacycompatibleversion='%s' compatible='%u' apiversions='%s'
  idle='%u' uuid='%s'>…</ZonePlayer></ZonePlayers>` ; + blocs `<MediaServers>` (Name/UDN/Location/T/EXT),
  `<Service UDN NumAccounts Md%u Username%u Token%u Key%u Nickname%u SerialNum%u Flags%u Tier%u Password%u>` ;
  `<VanishedZonePlayer uuid curgroup reasonforvanish vanishbatterypercentage vanishbatterytemperature timesincevanish>`.
- device_description tokens : #HOST# #VENDOR_NAME# #DISPLAY_NAME# #UUID# #MODEL# #SW_VERSION# #SW_GENERATION#
  #HW_VERSION# #SERIAL_NUM# #MAC_ADDRESS# #SW_MINCOMPATVER# #SW_LEGACYCOMPATVER# #API_VERSION# #MIN_API_VERSION#
  #DISPLAY_VERSION# #EXTRA_VERSION# #NS_VERSION# #NODE_PROTO_VERSIONS# #HTA_FRAME_VERSIONS# #MUSE_API_VERSIONS#
  #TRUEPLAY_SDK_VERSIONS# #NAME# #ZONETYPE# #FEATURE1..4# #SERIESID# #VARIANT# #INT_SPEAKER_SIZE# #MEMORY# #FLASH#
  #FLASH_REPARTITIONED# #AMP_ONTIME# #RETAIL_MODE# #SSL_PORT# #HHSSL_PORT# #MEDIASERVER_NAMESPACE# #CD_NAMESPACE# #QPLAY_SUPPORT#.

## mDNS (binaire, mdns_device_service.cxx @0xbe7124.., anacapad 85.0)
- Type enregistré : **`_sonos._tcp.`** (avec point final). TXT keys (littéraux contigus @0xbe71cc):
  `byebyereason, protovers, minApiVersion, mhhid, hhsslport, variant, mdnssequence, wss, locationid, infohash`.
- **Capture RÉELLE du fil (24 fév.)** — bundle diagnostic donateur `donor0_jffs2/dropout_triggered.xml`
  (fichier sparse 4,1 G, 2 Mo utiles = `<ZPSupportInfo>` : /opt/log/mdnsd.log avahi sur br0 + anacapad.log
  CounterTable + netstartd/wacd/wpa_supplicant + /proc/ath_rincon/*) : TXT 466 o du donateur, instance
  `RINCON_02000000000101400@Living\032Room._sonos._tcp.local.` :
  `wss=/websocket/api, variant=1, uuid=RINCON_02000000000101400, sslport=1443,
  location=http://192.0.2.66:1400/xml/device_description.xml, mhhid=Sonos_<hhid>.<suffix>,
  hhsslport=1843, hhid=Sonos_<hhid>, bootseq=6, minApiVersion=1.1.0, protovers=1.44.1
  (≠ api_version 1.54.1), infohash=O5bCbzmNpQnhZH5jCPWMf4GVN1EHVr4UzJ0EYv7q4pU, mdnssequence=0, vers=5,
  locationid=lc_80b4…`.
  → **instance mDNS = `<uuid>@<room name>`** ; 3 noms historiques donateur = 3 infohash
  (`Connect:Bureau`→fd06…, `Bureau`→XIaV…, `Connect:Amp [masqué]`→O5bC…) : l'infohash **varie selon le nom
  d'instance**, formule inconnue (PAS un sha256 pur des htdocs — testé sur fixtures Era).
  → **hostname = `Sonos-<MAChex maj>.local`** (A capture : `Sonos-020000000001.local → 192.0.2.66`) ;
  l'ancien « label sonos-<MAChex> » = hostname, pas instance (erreur « Failed construct mdns hostname »
  conservée tel quel).
  → SSDP : le donateur fw 86 **n'émet pas** `X-SONOS-INFOHASH` (chaîne absente des binaires fw86 .orig + patchée, vérifié 22/12 strings ; idem S1 4,1 Mo) ; Era fw 97.1 oui.
- Wrapper enregistrement : `addService %s | %s on port %u` → DNSServiceRegister(name,type,port) (FUN_106af9b8, PLT slot 0x10d26984, unique appelant).
- `_smartspeaker-audio` apparaît uniquement en namespaces URN (SSDP ST/NT), pas comme regtype mDNS littéral (85.0).
  La découverte de groupes par l'app = NOTIFY SSDP SpeakerGroup (générateur exact dans RGroupAdvertiser, formats string retrouvés).

### MED-4 — `_spotify-connect._tcp` (mdns_spotify_service.cxx — GT binaire fw34.16 4,1 Mo ; strings fw86.0 .orig + Era fw97 live)
- Enregistrement via IPC vers mdnsd (op 0xd=add / 0xe=del, log « mDNS IPC add/del %s [%s]
  ret:%d ») : FUN_100578d0 (add @0x100578d0, appelé au boot par l'init device FUN_10057c00)
  et FUN_100573f0 (del @0x100573f0). Message = instance(64) + type(64) + port(u16) +
  TXT length-prefixé.
- **Instance = `sonos<MAChex maj>`** (ex. `sonos020000000001`) : snprintf « sonos%02X ×6 »
  sur les 6 octets MAC de eth0 (FUN_10254dcc = socket+ioctl SIOCGIFHWADDR 0x8927).
  PAS `<uuid>@<zone>` (réservé à `_sonos._tcp`). Divergence fw97 : l'Era live (sonde
  22/12) annonce `sonosRINCON_<uuid>` — GT binaire fw34.16 prioritaire (notre lignée).
  fw86.0 .orig : pas de littéral d'instance — strings parallèles `CPath` @0xbd55b0 +
  `/spotifyzc` @0xb5f5e0 + `_spotify-connect._tcp` @0xbd55c0 + `X-Spotify-Connect-Disabled`
  @0xcafd14 (assemblage runtime).
- **SRV port = 1400** (SOAP) : champ contexte+0x48 (u16 BE) du message IPC, MÊME champ
  lu par FUN_10057c00 pour « http://%s:%d/xml/group_description.xml » (int*+0x12 =
  octet 0x48) ; corrélation Era fw97 live : port=1400 ✓.
- **SRV target = hostname `Sonos-<MAChex>.local`** (mdnsd ; GT Era live ✓).
- **TXT = 2 character-strings** : « VERSION=1.0 » (@0x10323e60, premier lu par la boucle
  local_38+0) + « CPath=/spotifyzc » (@0x10323e6c). Era fw97 live : « CPath=/spotifyzc »
  + « VERSION=1 » (ordre + version divergents — fw97).
- Gating réel FUN_10057820 = 6 conditions d'état interne (réseau/module spotify ; si 0 →
  del + timer retry 5 s via FUN_1025e53c) — NON modélisé hors-ligne ; annonce
  inconditionnelle = comportement live Era observé.
- sonosvm : `MDNS.SERVICES` += `_spotify-connect._tcp` + `_instance()`/`_srv_port()` par
  service + branche TXT dédiée (test_med4_mdns).

### MED-6 — REST `/api/v1` : `PUT players/{pid}/devices/transfer` (implémenté 314f565)
- GT table de routes anacapad **fw86.0** (.orig c146747d…, fichier 0xb65be4) :
  « players/{playerId}/devices/transfer » + triplet « playerId,devices,transferDeviceRegistration »
  + variante « households/{householdId}/players/{playerId}/devices/transfer ».
  ⚠️ Route ABSENTE du binaire fw34.16 4,1 Mo (pas de routes modernes du tout : seulement
  `/info` + `/device_account/registration{,/id,/state,/status}`) ; l'extraction
  `/tmp/anacapad_re/routerecords.txt` (425 routes, binaire fw86.0) avait MANQUÉ cette route
  (fenêtre de scan 0xb64000-0xb6b000 insuffisante) — d'où la premisse erronée de la revue
  statique (« table @0x10B62014 fw86 » = en réalité table fw86.0, première entrée
  households/{householdId}/history).
- Côté app (apk 92.01.7, oae.java:85) : `transferDeviceRegistration`, méthode `lc3.d` = **PUT**
  (enum lc3 décodé : a=DELETE, b=GET, c=POST, d=PUT, e=PATCH — lc3.b=GET confirmé live sur
  `/api/v1/players/<pid>/devices/registration`), header API `1.38.0`, corps = chaîne JSON
  (MUSE_SETUP_TARGET/NAME — MuseDelegate ~l.1756), réponse `EmptySerializable` = corps VIDE.
  Préfixe `/api/v1` observé live : app .126 → VM `GET /api/v1/players/<pid>/info` ; sonde Era
  20:33 sur `/api/v1/players/<pid>/devices/registration`.
- sonosvm : PUT strict (+ variante households) → 200 corps vide ; log des CLÉS du corps
  uniquement (les valeurs peuvent porter un HHID) ; POST ou autres sous-path → 404 inchangé.
  Le transfert de registration est un chemin cloud/muse : hors-ligne rien à transférer.
  **Probe PUT sur un vrai device INTERDITE** (mutant d'état — hors autorisation lecture seule).

## Join/leave grouping (contrat AVTransport SCPD 86.11 — implémenté et testé)
- Devenir membre : POST `MediaRenderer/AVTransport/Control` **BecomeGroupCoordinator**
  args in: InstanceID, CurrentCoordinator, CurrentGroupID, OtherMembers(csv), TransportSettings, CurrentURI,
  CurrentURIMetaData, SleepTimerState, AlarmState, StreamRestartState, CurrentQueueTrackList, CurrentVLIState.
  → membre copie URI/groupe, événement ZGT+GM(GroupCoordinatorIsLocal=false)+AVT ; location coordinateur = IP appelant (observé).
- Quitter/devenir standalone : **BecomeCoordinatorOfStandaloneGroup**(InstanceID in; out DelegatedGroupCoordinatorID, NewGroupID) — renvoie l'ancien coordinateur.
- Ajouter quelqu'un à NOTRE groupe (role coordinateur) : app → nous `GroupManagement.AddMember(MemberID=<uuid autre>, BootSeq)` ;
  la diffusion vers l'autre ZP (BecomeGroupCoordinator) est à confirmer entre 2 instances oracle (v1 : seul flux app-piloté implémenté).
- Reprise : BecomeGroupCoordinatorAndSource(+CurrentSourceState, ResumePlayback).

## Statut implémentation (sonosvm v0.2)
- discovery.py : SSDP alive/byebye/M-SEARCH (formats capturés exacts, max-age 1800/3600), mDNS PTR/SRV/TXT/A (_sonos._tcp réel).
- device.py/httpd.py/events.py/soap.py : services + SOAP + GENA (SID/SEQ, INIT state, deltas), grouping state machine join/leave.
- tests/test_wire.py : hors-ligne, 0 multicast émis sur LAN réel ; `python3 tests/test_wire.py`.
- Boucle 2 instances validée (B joint groupe de A via BecomeGroupCoordinator, événements, /status groupe, sortie).
- En attente (gate br0/oracle) : wire hwptp, pull audio membre (x-rincon-queue fetch), SDDP/1902 payloads.
  (infohash/wss/protovers TXT : **résolus** — capture 24 fév. § mDNS ci-dessus.)

## sonosvm v0.3 — test découverte boucle-local (tests/test_app_loopback.py)
- `--discovery lo` : pas d'IGMP (loopback non multicast), réponses M-SEARCH/PTR en unicast.
- Validé hors-LAN : M-SEARCH ssdp:all → 4 réponses (rootdevice/uuid/ZonePlayer/SpeakerGroup avec GROUPINFO),
  PTR `_sonos._tcp` → instance `sonos-<MAC>`, GET de l'LOCATION → device_description.
- Sur un même hôte, REUSEPORT délivre l'unicast:1900 à UNE socket → le test vérifie le vainqueur ; multicasse réel = LAN (br0).

## Queue service (implémenté)
- SCPD 86.11 : actions AddURI/AddMultipleURIs/Browse/CreateQueue/RemoveTrackRange/... (serviceId `urn:sonos-com:serviceId:Queue`).
- Impl: file unique (QueueID=1) en mémoire, updateID monotone, événements GENA sur changement; AVTransport.AddURIToQueue mappé dessus.
- `settings/savedqueues.rsq` du donor = chiffré/obfusqué (non réimplémenté, différé).

## SDDP (port 1902) — champ table extraite de sddpd (86.11, /sbin/sddpd)
- Tokens .rodata contigus: `SDDP/`, en-têtes `From, Host, Tran, Max-Age, Timeout, Primary-Proxy, Proxies,
  Manufacturer, Model, Driver, Config-URL, Type` ; requêtes `SEARCH`, `IDENTIFY` ; version dans verbe
  `<METHOD> * SDDP/1`.
- Confiance: moyenne (vocabulaire binaire confirmé, ordonnancement exact/casage non vécus; aucun paquet 1902
  capturé passivement jusqu'ici). Non requis par l'app Sonos (protocol Control4) — émetteur optionnel.
- sddpd sous QEMU-user: SEGFAULT après dump netlink (parsed d'adresses non-IPv4 du dump host) — contournement
  par filtrage RECVMSG à étudier (ou oracle sur VM propre).

## Impl v0.4
- BOOTID/X-RINCON-BOOTSEQ: compteur persistant incrémenté à chaque `serve` (comportement observé device réel).
- Queue: service complet minimal (AddURI/Browse/Remove/Reorder/SaveAsSonosPlaylist stub), GENA UpdateID.

## Grouping coordinateur→membre (flux complet, testé inter-instances)
`GroupManagement.AddMember(MemberID,BootSeq)` sur le coordinateur : localise la cible (M-SEARCH ST:uuid:<member>),
POST `BecomeGroupCoordinatorAndSource` vers elle — **verbe observé sur le fw réel** (BGC simple est faulté par
le vrai fw) ; args SCPD BGCAS complets (CurrentCoordinator, CurrentGroupID, OtherMembers csv, CurrentURI,
StreamRestartState=RESTART…), puis étend members + événements.
Confirmé entre 2 instances sonosvm (test_group_two_instances.py) **et** interop bidirectionnel avec l'anacapad
émulé (tools/interop/interop4.py : le fw réel rejoint notre groupe, events GENA vers nous, retrait propre).
Retrait : BecomeCoordinatorOfStandaloneGroup sur le membre (out: DelegatedGroupCoordinatorID=ex-coordinateur,
NewGroupID), et le coordinateur apprend le départ par REMOVE de son propre AddMember-inverse (non observé; à oracle).

## Playback de groupe côté membre — implémentation VIRTUELLE (follow.py, 2026-12-22)
Quand l'invite BGCAS porte `CurrentURI = x-rincon-queue:<coordUuid>#<inst>` (membre ≠ coordinateur) :
`sonosvm/follow.py` (QueueFollower) localise le coordinateur (SSDP), récupère sa file via ContentDirectory
Browse sur le conteneur `x-rincon-queue` (côté coordinateur : `_ctl_ContentDirectory` sert `self.queue`),
puis boucle de sync toutes les 2 s : GetTransportInfo + GetPositionInfo → miroir d'état et d'horloge locale
(`player._t0` recalé, `ffplay -ss` au démarrage, position alignée à la seconde).
**Ce n'est PAS le mécanisme réel — CORRECTION 2026-12-22** (REA_FINDINGS.md §4.2(i)) : le fw réel ne
récupère PAS sa file par Browse UPnP (Browse reste écarté). Mécanisme en 4 briques (niveau chaînes,
confirmation Ghidra pending — callers `ConnectPullPlaybackRequest`/`StateRequest` @0xcb0024/0xcaebfc) :
(1) topics d'état `hm://hwptp/v1/devices/<uuid>/state` + `/state_conflict` (machine à états `state_id`,
PUT/StateResponse, désynchronisation → « Restarting track ») ; (2) `ConnectPullPlaybackRequest` sur
`/pull_playback` ; (3) événement `QUEUE_URI` + résolution AVT du coordinateur (« couldn't determine AVT
control URI of coordinator %s ») ; (4) TSV `hm://hwptp/v1/tsv` (`play_track`/`ms_played`/`playback_id_v3`/
`next_playback_id`). Horloge audio = `libsonos-time-c.so.1` (`sonosClockGetTime`) + SNTP, **pas** hwptp.
`GetCoordinatorSourceInfo` : **0 occurrence** dans anacapad fw86 → le fault 401 du fixture csi.xml est
vraisemblablement une réponse générique du routeur SOAP à action inconnue. Variantes `x-rincon-queue`
(tqueue.cxx) : `#%s` = cloud queue, `#%u` = VLI autoplay, `#0` = repli autoplay. Granularité virtuelle :
secondes. Avance de piste : implémentée par polling TrackURI (commit 8670f45).
Test : test_group_two_instances.py couvre join→play→sync (position ±6 s, état PLAYING, TrackURI résolu)→disband.

## Oracle : déverrouillage en cours (shim v18→v20, patches de chemins)
1. Cause racine #1 du self-exit trouvé: chkshim forwardait ioctl vers **syscall 30 (=utime!) au lieu de 54**;
   chaque ioctl post-LISTEN de NetManager retournait EFAULT → shutdown propre. v18 corrige (54).
2. Cause #2: MDP `ioctl(/dev/mtd/0, MEMGETINFO)` ENOSYS sur fichier régulier → shim v19 synthétise
   mtd_info_user {NAND,64MiB,128KiB efface,2048 écrit,64 oob}.
3. Cause #3: NetManager veut une interface: shim v18 synthétise eth0=169.254.2.2/24 (+lo) pour
   SIOCGIFCONF/FLAGS/ADDR/NETMASK/BRDADDR/HWADDR/INDEX; setsockopt multicast fake (v20) débloque mdnsd.
4. Cause #4: `/var/run` non inscriptible (qemu -L ne réécrit pas sun_path/abs) → substitution binaire
   longueur-identique `/var/run`→`/tmp/svr` dans anacapad(7)/mdnsd(2)/libdns_sd(1)/netstartd(4-6) copies émulées.
5. Cause #5: SEGV sur connect dns-sd refusé → un simple AF_UNIX accepteur (sink) sur /tmp/svr/mdnsd suffit
   à faire survivre anacapad; mdnsd réel nécessite 5353 libre (avahi stoppé) et voit br0 (le script ajoute dummy0
   port pour carrier).
6. Relance attendue (user): `sudo sh tools/br_setup.sh` (br0+169.254.2.2/24+dummy0+avahi stop;
   annuler: `sudo sh tools/br_setup.sh down`). Puis `tools/oracle.sh all`.

## Oracle — état détaillé (shim v20 + patches chemins + dnssd_stub)
- netstartd émulé démarre pleinement: uuid, DTLS register, INIT→RECFG→station, flags /tmp/svr/*. ✓
- anacapad avec v20+hwstub+dnsd_stub: passe chk, mtd, interfaces synth, DNS-SD connection handshake
  (répondre à op=1 avec op=69 ctx écho + body 12B {flags,ifi,err} = ConnectionResponse minimal),
  atteint LISTEN 1400 (Recv-Q 6, backlog) puis SIGSEGV dans sa phase DTLS/NetManager finale —
  les chemins réseau réels (bind multicast réel, interface br0 avec carrier) restent requis
  → `sudo sh tools/br_setup.sh` (br0+dummy0 carrier+avahi stop) est la porte finale; re-run: tools/oracle.sh.
- libdns_sd du donneur = pile moderne (CallbackHeader {cb_flags,cb_interface,cb_err} après ipc_msg_hdr
  28B; reply ops 64..73; async_error=73). ConnectionResponse handler vu FUN_00002bac (dnsd_exec ET_EXEC
  converti pour analyse REA: e_type 3→2, e_machine 0x14).
- Trampoline bcl/-16 = idiom PIC get-PPC-GOT (fausse piste; .branch_lt non impliqué).

## 2026-12-22 (tard) — Oracle : cause racine du crash d'init & NOP worker (run95→run124)
- QEMU_STRACE=chaîne vide active la trace (présence d'env, pas valeur) → oracle.sh corrigé (export conditionnel).
- **Semantique -L de ce build qemu**: un chemin absolu n'est réécrit avec le préfixe sysroot que si le
  fichier (ou répertoire) **existe déjà** sous le préfixe ; une ouverture avec O_CREAT d'un fichier absent
  part sur le chemin hôte nu → ENOENT. Conséquences observées: /jffs/backtrace, /jffs/localsettings.txt.tmp,
  /opt/log/anacapa.trace (DiagFile) échouaient tous → sous-système diag/never-born → worker SIGSEGV.
  Fix: oracle.sh pré-crée les fichiers + re-seed périodique des .tmp (rename les consomme).
- anacapa **réécrit lui-même** /jffs/conf/anacapa.conf en fin d'init et le repasse en 0444 (taille 2454→2380)
  — ne pas se fier à une édition manuelle persistante ; chmod 664 pour redifférencier.
- Chaîne de crash initiale (binaire non patché): frame 0x10197bb8 → helper 0x10a5a104 `lwz r9,0(r4)`
  r4=NULL (vtable load), r4 = membre obj+0x1C60C (r31 worker base +0x20000 −14836) ; membre jamais écrit
  (l'unique `stw r3,-14836(r27)@0x1018b9c8` est un dtor, exécuté 1× — mauvaise piste).
  Le helper 0x10a5a104 = readv-like virtuel (taille=0x20000) ; r24 obj = membre +21736 ; chaîne appelante:
  main@0x10068470→0x1009cb54→0x100a5ce0→0x100a51f4→0x100a8eac→vtable+0x28@0x100b4f44→worker@0x10197608.
- Le worker est une **machine à tâches logger/diag** (mod strings 'removeTrueplayFetchedAssets',
  'backupLogFiles', 'resetBTRecoverState', 'pollWirelessNetworkStatus', 'asyncWorkerModZp') ; il séquence
  des bl vers 0x10a5a104/0x106e66b0/0x106505a0/0x104467f8/0x1064d0d8/0x109ba878... Chaque NOP d'une tâche
  provoque un crash d'épilogue (release/delete sur valeurs pré-stées) → stratégie: NOP les tâches ET tous
  les `bl 100b2ce4`(_M_release)/`bl 108a3f90`(_ZdlPv) dans la fenêtre [0x10197608,0x1019c200) (fuites tolérées),
  MAIS pas les autres 0x1064d0d8 (certains sites sont des *inits* ; NOP global → abort assert dans
  pthread_mutex_lock d'un thread créé 0x109bbcf8). Boucle auto des sites restants: tools/nop_loop.sh.
- Site1 précis: `lis r3,2 ; bl 0x10a5a104` @0x10197bb0/b4 ; task-B `bl 0x104467f8`@0x10198150(+rel@0x10198160,
  +bl@0x101981b4/rel@0x101981bc) ; task via bl@0x101980d0(rel@0x101980e0, bl@0x101980fc) ; bl@0x10198048→0x106e66b0 ;
  bl@0x10197f4c→0x10443774 ; bl@0x10197ebc/dc0→0x109ba878 (thread-push). Voir /tmp/backtrace + run logs.
- avahi inactive (user) → vrai mdnsd peut bind 5353 ; br0 UP 169.254.2.2/24 (user a relancé br_setup.sh).
- gdbstub: qemu-user `-g` N'attend PAS avant d'exécuter → trop tard pour des BP d'init ; cross-gdb Debian
  indisponible (libipt/libsource-highlight/py3.11 manquants) → client RSP python (tools/gdbstub/rsp.py).

## 2026-12-22 soir — ORACLE VIVANT (anacapad fw86.0 stable) + ground truths
### Oracle
- après ~100 NOP de tâches du worker logger (tools/nop_loop.sh, fuite tolérée), anacapad QEMU
  tourne en continu: LISTEN 1400/1443/1843/1410, sert tout en HTTP. Identité de test auto-générée
  (serial TESTAA000000A, MAC 02:AA:00:00:00:0A, zone 'Salon VM', groupe uuid:1).
- **Endpoints capturés** (fixtures/oracle_fw86/, hors git):
  - /status = **menu HTML Diagnostics** (links enetports, leds, wireless, zp, VERSION…)
  - /status/zp = XML ZPSupportInfo complet (modèle/serial/min-compat/HwFlags/MfgLocation…)
  - /status.php = vide; /xml/device_description.xml 9814B rendu; /xml/group_description.xml 820B.
  - SOAP: GetZoneGroupState/Attributes (ZGA = string attributs ZoneGroupName="…" etc.),
    GetDeviceProperties (string attributs DeviceProperties RoomName=… HouseholdID=…
    NetworkInfo="[{'interfaceName':'eth0','networkType':'Wired','macAddress':…,'status':'Connected',"signalInDbm":'-50'}]"),
    GetTransportInfo/PositionInfo/MediaInfo (STOPPED), GetVolume=25, ListAlarms vide.
  - SUBSCRIBE /DeviceProperties/Event → 200 {SID uuid, TIMEOUT, CONTENT-TYPE: text/xml,
    SERVER: Linux UPnP/1.0 Sonos/86.11-82170}; **pas de NOTIFY initial**; body réponse = état
    complet propertyset in-band. Event SetRoomName → NOTIFY headers exacts (SEQ:1,
    CACHE-CONTROL: max-age=1800, CONNECTION: close) — templates.py/http_notify conformes.
  - Control URLs = chemins courts (pas /p/Upnp): /ZoneGroupTopology/Control,
    /MediaRenderer/AVTransport/Control etc. (device_description oracle). Event URLs idem /X/Event.
- ZGS v2 (ZoneGroupMember, 30 attributs, ordre exact) **identique oracle fw86 vs Era fw97** ✓;
  group_description/SpeakerGroup et /status/zp templates == captures byte-identiques (valeurs hormises).

### Era 100 réel (192.0.2.132, RINCON_02000000000301400) — lecture seule autorisée 2026-12-22
- M-SEARCH ZonePlayer: 200 {CACHE-CONTROL 1800, SERVER … (ZPS57), X-RINCON-HOUSEHOLD, X-RINCON-BOOTSEQ 25,
  BOOTID, X-RINCON-VARIANT 1, HOUSEHOLD…, LOCATION…, SECURELOCATION, X-SONOS-HHSECURELOCATION,
  X-SONOS-INFOHASH — ABSENT chez le donateur fw 86 (binaire .orig fw86.0-67170 — chaîne absente, vérifié 22/12 ; émis fw ≥ 87)}. USN = uuid…::urn:schemas-upnp-org:device:ZonePlayer:1.
- device_description S57/A200, apiVersion 1.54.1, fw 97.1-80312; ZGS/Era: groupe coordonné par l'Era,
  ID = RINCON_<ampli>:857309510 (ampli = coordonné absent → VanishedDevices!).
- **VanishedDevices** = <Device UUID ZoneName Reason="UNKNOWN" ModelInfo="S33|ZP120" Mac LastKnownIP
  LastSeenUTC MoreInfo SWGen>.
- ZGA fw97 = éléments enfants <CurrentZoneGroupName>… (vs fw86 attributs — diff de version).
- /status/zp = même squelette (valeurs Era); /xml/group_description.xml 825B (SpeakerGroup).
- Era branché dans le même household que le donateur (hhid `Sonos_…` + location `lc_…` — valeurs
  réelles dans identities/donor.json, gitignoré) : le donateur EST l'ampli 'Salon/bureau' de ce foyer (uuid
  RINCON_02000000000201400 ≠ donateur E6E1E201400 → l'Era est un ampli *différent* du donateur
  mais même foyer; l'ampli donateur actuel = 'Connect:Amp [masqué]' ZP120 mac 02:00:00:00:00:02 — le
  dump est l'ancien ampli E6E1E2, retiré).

### Prochain
- groupe interop: sonosvm (serveur) ↔ oracle anacapad AddMember? (le NOP du worker coupe les tâches
  hwp/audio: OK pour contrôle plan).
- test app officielle sur br0 avec Era: attendre feu vert explicite (volume ≤30%, stop après).

### Tests (2026-12-22 nuit)
- Suite `sonosvm/tests/run_all.sh` **ALL GREEN** avec oracle anacapad vivant en parallèle:
  ports dédiés A=1410/1910/15353, B=1411/1911/15354 (les ports de test doivent bouger car
  anacapad occupe 1400/1900/5353).
- Bugs trouvés au passage: (1) `MDNS.self.port` (bind) était écrasé par 1443 (SRV) — séparé en
  `srv_port`; (2) identity json sans `port` → LOCATION SSDP au port 1400 par défaut (fetch refusé);
  (3) assertions du test de grouping passées en ZGS v2 (ZoneGroupMember, count==2) — le format
  v1 n'est plus émis que pour swGen<2.
- Les tests laissent des children: `pkill -f 'sonosvm serve'` avant chaque run.

### Interop avec l'Era 100 réelle (2026-12-22, autorisation explicite, ≤30% volume, rendue autonome)
- M-SEARCH uuid:… → 200 OK de l'Era (LOCATION 1400, headers complets) ✓ notre browse LAN marche.
- BecomeGroupCoordinator POST sur **1400** → **UPnPError 800** (refus) — même constat pour la
  réponse d'invite du vrai app. *(interprétation mTLS révisée plus bas : refus probablement
  applicatif, pas TLS — l'oracle groupe en clair avec cert auto-signé).*
- **CORRECTION 2026-12-22** : la conclusion « mTLS household requis » n'est PAS démontrée.
  L'oracle (fw86, cert auto-signé état usine, SANS identité CA) groupe en HTTP clair :1400 dans
  les deux sens (interop bidirectionnel prouvé). L'erreur 800 de l'Era est donc plus probablement
  **applicative** : l'invite venait d'un UUID synthétique (RINCON_02AA…) que le foyer de l'Era ne
  connaît pas (le foyer réel contient l'ampli donateur 02:00:00:00:00:01 + Connect:Amp [masqué]).
  Hypothèse à tester (Era rallumée, accord utilisateur) : invite avec un UUID membre réel du
  foyer, ou enregistrement préalable du device dans le foyer. Le donateur ne peut pas fournir
  son vrai cert (corrompu — voir section Identité) ; anacapad en état usine s'auto-signe.
- L'Era est restée autonome après test (volume 10 inchangé, état STOPPED vérifié, coupée ✓).

### Interop réel vs Era 100 (fw 97.1) — verdict (2026-12-22, test coupé après, Era rendue autonome)
- Découverte/lecture: ✓ (M-SEARCH, GET device_description /status/zp /xml/group_description.xml,
  GetZoneGroupState/Attributes — fixtures/era100/).
- **BecomeGroupCoordinator (invite de coordinator virtual→Era): UPnPError 800** sur 1400 ET sur
  1443-TLS (serveur TLS sans client-cert requis, chaine = 'Sonos Device Authentication Root CA'
  CN=020000000003/DC=prod). 1843 alerte handshake 40 = client-cert exigé.
  → *(verdict mTLS révisé le 2026-12-22 : voir CORRECTION ci-dessus — refus 800 probablement
  applicatif (UUID inconnu du foyer), pas une exigence CA démontrée ; cert donateur corrompu
  de toute façon).*
- Nettoyage effectué : BecomeCoordinatorOfStandaloneGroup, Era revenue à son groupe propre,
  STOPPED, volume 10 inchangé (<30% respecté, jamais monté).
- En attendant, interop complet prouvé entre pairs sonosvm (AddMember/BGC/BCOSG) et avec l'oracle.

## RTSP/streaming (client internet-radio) — évidence binaire anacapad (offsets .rodata)
- **CORRECTION 2026-12-22** : cette section était titrée « Audio de groupe ». Les preuves contextuelles
  (User-Agent `WMPlayer/11.0.5721.5145`, `X-Accept-Authentication: Negotiate, NTLM, Digest, Basic`,
  en-tête WMS `a=pgmpu:data:application/vnd.ms.wms-hdr.asfv1;base64,`, métadonnées
  `r:streamContent`/`r:radioShowMd`/`r:radioArtist` près de 0xbc045c, `Accept-Language`) indiquent
  un **client RTSP de streaming internet/radio** (le device comme client), pas le chemin audio de
  groupe. Le vrai chemin audio coordinateur→membre (SonosNet ? RTP dédié ?hwptp ?) reste à
  identifier — analyse REA/Ghidra en cours (voir « Reprise 2026-12-22 »). Les formats ci-dessous
  restent valides comme specs du client radio.
- SETUP client: `SETUP %s%s RTSP/1.0\r\nTransport: RTP/AVP/TCP;unicast;interleaved=0-1;mode=PLAY` @0xbc5e88
  → flux streaming radio = **RTSP sur TCP avec entrelacement RTP (chaînes 0/1)**, PT **96**.
- PLAY: `PLAY %s RTSP/1.0\r\nSession: %s\r\n%sX-Accelerate-Streaming: AccelDuration=18000;AccelBandwidth=2147483647` @0xbc5ef1
- Keepalive: `GET_PARAMETER %s RTSP/1.0\r\nSession: %s` @0xbc5f66 ; réponses serveur `RTSP/1.0 200` @0xbc5d24.
- SDP: `v=0…`, `m=audio 0 RTP/AVP 96` @0xbc5c48, `a=control:rtsp://` @0xbc5c3a (URL session),
  `a=control:` @0xbc5c68 (par média), `a=pgmpu:…wms-hdr.asfv1;base64,` (en-tête WMA).
- Alternatives transport: `rtsp-rtp-udp` @0xbc0451.
- Callbacks média: `onAudioStreamStart (id: %u, type: %d, size: %u, gain: %d)` @0xbcdd5d, `onAudioStreamEnd (id: %u)`;
  `AudioStreamGains` @0xcbd664, `DSPSystemAudioStream` @0xcba941.
- **Clé de contenu audio** via bus hwptp: `%s/content_encryption_key/%s` @0xca9ecb + topics
  `hm://hwptp/v2/resolve/%s/%d/%s` (résolution membre) et `hm://hwptp/v1[/devices|/tsv]`.
  La clé de chiffrement du flux est donc distribuée par hwptp/hwp (couche temps+contrôle SonosNet),
  la sérialisation se fait dans libhwmessagelib (sendMsgToKernel → netlink générique GPL hwevent_queue).
  Prochaine étape oracle: shim sendMsgToKernel qui logge l'hexdump des messages hwp/hwptp pendant un
  grouping (protobuf ? structure proprietary) pour en dériver le schéma.
- Chiffrement flux musique: `track encryption method=%d, uri=%s`, `Effective P2P policy is encrypted`
  (bloc DRM/SMF, séparé de l'audio de groupe).

## Fin de session 2026-12-22 — état complet & reprise

### acquis de la session (résumé exécutif)
1. **Oracle (anacapad fw86.11 sous qemu-user) stable et servant** :
   - Cause racine du crash d'init : qemu `-L` réécrit les chemins absolus **seulement s'ils
     existent déjà** dans le sysroot → `open(O_CREAT)` échoue (DiagFile `/opt/log/anacapa.trace`,
     `/jffs/backtrace`, `*.tmp`). Fix : pré-créer les fichiers (`tools/oracle.sh`) + exporter
     `QEMU_STRACE` seulement s'il est non vide.
   - anacapad **réécrit son propre anacapa.conf et le chmod 0444** lui-même : ServerRoot `/opt`
     (sémantique guest) + `Path htdocs` en chemin absolu.
   - Worker logger (removeTrueplayFetchedAssets etc.) SIGSEGV (sous-système diag jamais initié,
     obj+0x1C60C) : **NOPs chirurgicaux** ~160 `bl`/`bctrl` dans la fenêtre de la tâche worker
     [0x10197608,0x1019c200) + `bl _M_release@0x100b2ce4` + `bl delete@0x108a3f90` de ses
     épisodes, **sans jamais toucher `bl 0x1064d0d8`** (certains sites sont des inits →
     pthread abort 0x109bbcf8 si sur-patché). Boucle auto : `bash tools/nop_loop.sh`
     (parse /tmp/backtrace, saute le frame 0x100a3ccc, NOP pc-4/8/12).
   - État final : LISTEN 1400/1443/1843/1410 (+7010/12300/6980/7070/4444), /status (menu HTML),
     /status/zp (ZPSupportInfo), /status/VERSION, SOAP complet, GENA OK.
   - Lancer : `bash tools/oracle.sh all`. Binaire patché `/tmp/sysroot/jffs/app/install/bin/anacapad`,
     original conservé `anacapad.orig` à côté.
2. **Ground truths capturés** (fixtures git-ignorés — identités de test/donneur, jamais commités) :
   - `sonosvm/fixtures/oracle_fw86/` : ZGS/ZGA/DevProps/device_description/group_description/
     SCPDs/status*/en-têtes SUBSCRIBE/**événement GENA réel** (RoomName)/`capture_final_nop/` (run
     NOP-convergé).
   - `sonosvm/fixtures/era100/` : Era 100 fw97.1-80312 (192.0.2.132) — device_description,
     status*, ZGS/ZGA, SSDP avec en-tête **X-SONOS-INFOHASH**.
   - `/status/zp` ZPSupportInfo reproduit **octet pour octet** (valeurs d'identité exceptées) ;
     ZGS v2 : les 30 attributs dans le même ordre fw86↔fw97 (encodés dans `templates.py`).
3. **Grouping bidirectionnel avec le vrai firmware — PROUVÉ** (`tools/interop/interop4.py`) :
   - oracle coordinateur → membre sonosvm : `BecomeGroupCoordinatorAndSource` reçu, réponse 200 ;
   - sonosvm coordinateur → oracle membre : AddMember → ZGS oracle à 2 membres (+GroupUUIDJoined),
     NOTIFY GENA oracle capturés (bodies 1905B, SEQ depuis 1), sortie propre RemoveMember/BCOSG.
   - Verbe d'invite réel observé sur le fil : **BecomeGroupCoordinatorAndSource** (le BGC simple
     est rejeté fault par le firmware).
4. **Era 100 (matériel S2 réel) — verdict définitif** (`tools/interop/it_tls2.py`) :
   - découverte + lectures OK ; **invite de grouping → UPnPError 800 sur :1400 ET sur :1443-TLS** ;
     :1843 → alerte TLS 40 (certificat client exigé). Le grouping S2 matériel exige le mTLS
     household → déverrouiller la clé privée `cert.xml` (enveloppe ARKqS7, clé MDP2 du dump).
   - Era laissée standalone, volume 10 (jamais monté, règle ≤30% respectée), coupée.
5. **Tests ALL GREEN** (`./sonosvm/tests/run_all.sh`) — ports dédiés 1410/1411/1420/1421,
   SSDP 1910/1911/1912, mDNS 15353/15354 (coexistent avec l'oracle sur 1400).
   Hygiène : `pkill -f 'sonosvm serve'` avant chaque relance.
   Corrections critiques de la session : pointer de compression mDNS **2 octets** `0xC000|off`
   (la version 1 octet plantait l'annonce LAN au-delà de l'offset 255) ; séparation socket bind
   (5353) et port annoncé SRV (1443) dans `MDNS` ; `locate()` apparie les réponses par IP du
   répondeur + fallback s'il ne reste qu'un futur (les réponses unicast LAN viennent de ports
   éphémères).

### Reprise — checklist priorisée
*(révisée 2026-12-22 après-midi (3) — voir les sections « Oracle 2026-12-22 après-midi (2)/(3) »
en fin de document : fix mdnsd /dev/shm, dummy dnssd, toxicité du site fnv1a, breakthrough
no-dummy (BT 842 o, zone 0x439bxx), nop_loop record 3 en cours en mode SKIP_DUMMY)*
1. ~~Unwrap cert.xml (ARKqS7/MDP2)~~ — **périmé** : le cert donateur est corrompu (partiellement
   écrit) et l'hypothèse « mTLS requis » n'est pas démontrée (l'oracle groupe en clair). État :
   (a) chemin audio de groupe réel = **largement répondu** (GHIDRA_ANACAPAD.md 63c4094 : hwptp =
   bus d'état playback, section RTSP reclasée en client radio/streaming, `follow.py` = stand-in
   virtuel du mécanisme pull/replace_state) ; (b) hypothèse applicative du 800 Era (UUID inconnu
   du foyer) à tester avec Era rallumée — **accord utilisateur requis**, volume ≤30%, coupure après ;
   (c) audio de groupe virtuel↔virtuel = **FONCTIONNE** (test_group_two_instances, 3×0).
2. **Schéma hwptp nanopb** : en cours par agent statique → `sonosvm/docs/HWPTP_NANOPB.md`
   (descriptors .rodata + décompilés + champs loggés). L'ancienne piste « shim sendMsgToKernel
   hexdump netlink » est caduque : sous émulation les requêtes hm:// **n'atteignent jamais le fil**
   (routing interne/curl) ; capture fiable = **logs DiagFile d'anacapad**. curl-shim bloqué
   (`as` binutils-ppc 2.44 cassé — ne pas reconstruire les shims déployés).
3. **2ᵉ instance oracle** (2ᵉ sysroot + NOPs) : capture fil coordinateur→membre (AndSource →
   SETUP/PLAY → PT96) — **gate : revival oracle**. nop_loop relancé 13:04 avec sidecar dummy
   dnssd (débloque le hang → BT exploitables) ; surveillance log `/tmp/noploop_run.log`.
   **Sécurité LAN** : mdnsd patché fonctionne → annonces sur ens3 (LAN réel) = interdit sans
   accord ; `oracle.sh` le saute par défaut (`ORACLE_MDNSD=1` seulement réseau isolé) ;
   sidecar sûr = `tools/dummy_mdnsd.py`.
4. SDDP/1902 payloads exacts (table de champs déjà extraite de sddpd) — optionnel (Control4).
5. **Port Rust** : le plan de contrôle est spécifié par PROTOCOL.md + les fixtures ; port
   direct module par module (identity/httpd/soap/ssdp/mdns/events/grouping).
6. Séance d'acceptation avec l'app officielle — **uniquement sur feu vert explicite** de
   l'utilisateur (`--discovery lan` affiche le rappel d'usage).

### Pièges connus (à retenir)
- `/tmp/sysroot/jffs/localsettings.txt` peut être tronqué (~58B vs 425B) par le cycle de save
  d'anacapad : vérifier/restaurer depuis le dump donneur avant une nouvelle session oracle.
- `as` binutils-ppc 2.44 téléchargé rejette des instructions valides (install cassée) :
  **ne pas reconstruire les shims avec** — `libchkshim.so`/`libhwstub.so` déployés sont les bons.
- anacapad normalise anacapa.conf à chaque arrêt (2380B, 0444) : `chmod 664` avant édition.
- Le port hôte :1400 est pris par l'oracle (qemu) : sonosvm en interop utilise 1401+.
- scripts d'archive de session : `tools/interop/` (en-têtes de provenance inclus).

### Pièges outillage (session 22/12)
- `grep` système = **ugrep** : l'alternation `\|` échoue **silencieusement** → toujours `grep -E`.
- Messages de commit via heredoc dans `$(cat <<EOF)` fragiles → Write vers /tmp/fichier
  puis `git commit -F`.
- Race mémoire : relire un fichier avant Edit/Write — un snapshot périmé écrase du
  travail parallèle.
- « → 200 » dans un log ≠ livré : vérifier avec `curl --max-time` (exit 0 requis).
- /tmp volatile : probes, logs, extractions v8611/routerecords peuvent disparaître —
  ne jamais y stocker la seule copie d'une preuve.

## Reprise 2026-12-22 (après wipe de /tmp) — reconstruction de l'environnement oracle
- **/tmp a été vidé** (reboot/nettoyage) : sysroot oracle, captures intermédiaires, binaires NOP
  in-sysroot — tout perdu. Les captures archivées (fixtures/, tools/interop/) ont survécu (repo).
  **Leçon : tout état oracle doit être reconstructible depuis le repo** → `tools/mk_sysroot.sh`.
- **rootfs réel du doneur identifié** : squashfs 4.0 gzip (4,1 MiB, 371 inodes, construit
  2025-07-17) à l'offset **0x360000 de donor_mtd0.bin** → extrait dans `extract/rootfs86/`
  (git-ignoré). Il contient TOUTES les deps de l'anacapad 86.11 : libhwmessagelib.so.1,
  libsonoscrypto.so.2, libsyslib_hal.so.1, libprotobuf-nanopb.so.0, libsmb2.so.1, libdns_sd.so.1,
  libtomlc99.so.1, libwifi.so.1, libnl-3/libnl-genl-3 (netlink hwp), libmpg123, libsbc, mbedtls…
  `extract/rootfs` (= 34.16 S1, .upd ancien) est **insuffisant** pour anacapad 86.11 (deps v1/v2
  manquantes) — ne plus l'utiliser comme base sysroot.
- rootfs86 fournit aussi `sbin/mdnsd`, `sbin/sddpd`, `etc/runsddp`, `etc/runmdns`,
  `etc/sddpd.conf` → chemins oracle.sh restaurés ($SR/sbin/*).
- `donor0_jffs2/` = jffs de travail complet (conf/anacapa.conf 0444 `ServerRoot /tmp/sysroot/opt`
  réécrit par anacapad + conf/anacapa_logger.toml + anacapad NOP-patché + anacapad.orig) ;
  `donor_jffs2/` = même contenu sans conf/. Base jffs du sysroot = donor0.
- **État binaire au wipe** : `donor0_jffs2/app/install/bin/anacapad` (md5 9aa257b8…, 193 mots
  NOPpés → 0x60000000 : fenêtre worker [0x10197608,0x1019c200) + 0x10172d44/0x1017dd3c) =
  **état intermédiaire du NOP loop** (killed en plein run), pas la version convergée servante.
  Sous rootfs86 il crase différemment : 8× `sonosMutexCreate: name length 0` (UnrecoverableError
  16777220) → TrueplayAPIFactory → SIGSEGV sur adresse poubelle 0x841db210, trame
  main(0x10068470)→0x1009cc2c→0x100a0b34→0x10b1ff1c→0x10b21d6c.
- **nop_loop.sh corrigé** : backtrace = `$SR/jffs/backtrace` (plus /tmp/backtrace), exclusion de la
  région handler 0x100a3* (le 1er frame réel est maintenant 0x10b21d6c), MAXIT 400, vérification
  de service sur /status/zp au NO-CRASH, **sauvegarde du binaire convergé dans donor0_jffs2**,
  QEMU_STRACE retiré. La boucle re-converge en arrière-plan ; signature de sur-NOP (tempête
  mutex / crash en boucle sur zones déjà NOPpées) → restaurer anacapad.orig et relancer à zéro.
- mk_sysroot.sh reconstruit : rootfs86 (auto-extraction unsquashfs si absente) + jffs donor0 +
  dev/chk & dev/mtd/0 (block0 donor_mtd0.bin, 16 KiB) + shims pré-buildés tools/shim/*.so +
  ramdisk materialisé (tmp/var/opt.log étaient des symlinks vers /ramdisk — mounts boot) +
  pré-création des fichiers O_CREAT (cause racine qemu -L).
- **Analyse REA/Ghidra en cours** (anacapad.orig, 13,7 Mo) : identifier le chemin audio de groupe
  coordinateur→membre (chaînes onAudioStreamStart/hwptp/sonosnet/AudioStream) — la section RTSP
  ci-dessus étant reclasée en client radio/streaming.

### Reprise 2026-12-22 (matin) — playback de groupe virtuel implémenté + pièges
- `follow.py` (QueueFollower) + câblage `device.py` (`_start_follower`, `member_align`, CD Browse
  `x-rincon-queue`) + `player.py` (`-ss` offset au démarrage) : **suite complète 3×0 failures**
  (test_wire, test_app_loopback, test_group_two_instances avec assertions de sync join→play→disband).
- **Piège charge CPU** : Ghidra + qemu nop_loop peuvent saturer la machine (load ~26 observé) — les
  sleeps fixes des tests (1,8 s) ratent le bind HTTP → connection refused au premier ctl(). Remplacés
  par des polls de readiness (`/status/zp`, timeout 45 s) dans test_group_two_instances et test_app_loopback.
- nop_loop : re-convergence en cours (itération ~22 ; chaîne d'épilogue 0x1017dcxx NOPpée
  instruction par instruction, site suivant 0x101978fc) ; à la première itération sans crash + service
  vérifié (curl /status/zp ×20), le binaire convergé est copié dans donor0_jffs2/app/install/bin/anacapad.
- Ghidra/REA : analyse de anacapad.orig (13,7 Mo) en cours avec startup_timeout_ms=3600000 ; recherche
  de chaînes AudioStreamStart/GetCoordinatorSourceInfo/sonosClock/hwptp lancée (résultat = prochaine
  étape pour le fidelity du chemin audio réel).

### Diagnostic SIGBUS/exit(0) de l'oracle (2026-12-22, QEMU_STRACE=1 sur binaire b9142206, 29 NOP)
- **Le SIGBUS de l'itération 29 est secondaire** : `si_code=1 (BUS_ADRALN)`, `si_addr=0x10dced6e`
  (tas, accès mal aligné) — survient APRÈS `exit(0)` + unlink `/var/run/systemtimeoffset`
  (cleanup pthread/atexit). Le handler backtrace de l'app ne couvre pas SIGBUS → faux « NO-CRASH »
  du nop_loop (fixé : détection 3 cas — crash+BT / crash sans BT (exit 3) / exit(0) propre (exit 4)).
- **L'événement primaire = `exit(0)` volontaire** ~50 ms après le log `TrueplayAPIFactory: Build
  version for TP API is 6` : clone (threads) + rafale clock_gettime (MONOTONIC/BOOTTIME) + cleanup
  (set_robust_list/prctl/sched_setscheduler) + madvise(MADV_DONTNEED, 8M) + exit(0).
- Le serveur HTTP **bind bien** 1400 (LISTEN backlog 360), 1443, 1843, 1410 (syscalls en MAJUSCULES
  dans le strace ppc — `SOCKET/BIND/LISTEN`) ; aucun accept avant l'exit.
- **Le shim réécrit les chemins** (v20 « patches chemins ») : `/jffs/*`→`$SR/jffs/*`, `/dev/chk`,
  `/dev/mtd/0`… vérifié : `/jffs` n'existe pas côté hôte mais les opensguest réussent ;
  `/jffs/backtrace` supprimé par la boucle → ENOENT → fallback app `/tmp/backtrace`.
- Déclarations absentes (ENOENT) candidates pour l'exit : `/dev/audioctl`, `/dev/dsp_dev`,
  `/jffs/VERSION`, `/tmp/device_unlocked_flag` (staté ×4), `/opt/dsp/ZP120*.xml`.
  **Hypothèse dominante : porte réseau** — hôte redémarré ~10:13, `br0`/`dummy0` absents ;
  netstartd logge « Enet ports: 0 link: 0 » ; anacapad bind NETLINK_ROUTE (événements RÉELS de
  l'hôte — le shim ne synthétise que les ioctls SIOCGIF*). L'oracle vivant exigeait
  `sudo sh tools/br_setup.sh` + ~100 NOP worker (on n'en est qu'à 29 — pas convergé).
- NOP manuel du `bl@0x100a0b30` (chaîne Trueplay d'origine) : SANS effet (SIGBUS identique) —
  l'init TP est atteinte aussi par un autre chemin, ou l'exit ne vient pas de TP.

### Reprise 2026-12-22 — après-midi : test br0, pristine + boucle NOP relancée
- **Test br0 : `br0` n'est PAS la cause unique de l'exit(0)**. Avec `tools/br_setup.sh` lancé par
  l'user (br0 UP 169.254.2.2/24 + dummy0, avahi hôte tué → 5353 libre), le binaire 29-NOP
  (md5 b9142206…) fait **toujours SIGBUS + exit(0)**. L'hypothèse « porte réseau » de la section
  diagnostic ci-dessus est donc invalidée telle quelle (le reste de la chaîne exit(0) ~50 ms après
  init Trueplay demeure inexpliqué).
- **Pristine `anacapad.orig` (md5 5a8a347ccb1ebda0a84cfdede5731d83) + br0 UP = crash worker
  canonique** : SIGSEGV `si_code=1` `si_addr=NULL` → le handler backtrace de l'app **est écrit**
  (le sous-système diag fonctionne de nouveau) → **la boucle NOP refonctionne depuis pristine**.
  /tmp/backtrace du run 10:16 : « Segmentation Fault ([0x00000001]:Address not mapped) on
  [0x7c5f6e6f] » ; premier frame utile hors région diag (0x100a3xxx) = **0x1017dd2c**.
- L'état 29-NOP (exit(0) + SIGBUS sans backtrace) était une **impasse pour la boucle** (pas de BT
  à parser) → `nop_loop.sh` a désormais une **détection 3 cas** : exit 0 = SERVED (service vérifié) /
  exit 3 = crash sans BT ni vivant-muet / exit 4 = exit propre sans service.
- **Vers 11:35** (fin de session précédente) : la boucle NOP en arrière-plan a été **tuée avant sa
  première itération** — binaire sysroot intact (md5 identique à orig, 0 octet de diff). Vestige
  trompeur : `donor0_jffs2/app/install/bin/anacapad` (md5 9aa257b8…, 09:46, état intermédiaire
  193-NOP du wipe) **n'est pas utilisé par la boucle** — `oracle.sh` exécute directement
  `/tmp/sysroot/jffs/app/install/bin/anacapad`. Boucle **relancée depuis pristine orig**.
- REA MCP : serveur `node … rea mcp` vivant mais **connexion client impossible**
  (CONNECT_TIMEOUT 30000 ms) → analyse Ghidra différée ; repli CLI `rea` tenté en parallèle
  (autre agent). 4 agents d'analyse parallèles en cours (tables de chaînes hwlib, CLI rea, docs,
  déchiffrement firmware).
- Charge hôte : processus qemu résiduels tués, machine quasi idle — le load ~35 du segment
  précédent était transitoire (Ghidra + qemu).

### Résultats agents RE (2026-12-22 après-midi) — correction hwptp, mécanisme membre réel, REA bloqué
- **Livrables** (tous committés) : `HWMESSAGELIB.md` (03a7532 : tables d'enum HWEVTQ, famille `HW_EVQ`,
  flux socket, corrélation anacapad) ; `REA_FINDINGS.md` (4c4c6dd) ; `FIRMWARE_ENCRYPTION.md` (c6bf52b) ;
  `HWPTP_SCHEMA.md` (esquisse des messages hwptp depuis ~200 chaînes verbatim : 6 commandes reçues —
  `replace_state`, `set_volume`, `log_out`, `observe_state`, `stop_and_observe`, `product_state_change` —
  10 encodeurs émis (StateRequest, StateConflictRequest, DevicesRequest, PlayCommand, ConnectShuffle/
  Repeat/PullPlaybackRequest, AddToQueueCommand, volume, TSV), transport nanopb binaire prouvé,
  machine à états en 5 phases, layouts déduits StateRequest/ReplaceStateCommand/TSV, 10 questions
  ouvertes Ghidra en §7 avec ancres d'offsets).
- **hwptp ≠ horloge** : bus d'état playback dans anacapad (cf. correction « Sync horloge & grouping ») ;
  horloge audio = `libsonos-time-c.so.1` + SNTP. `AudioStreamStart` = contexte délégation Spotify
  (@0xb97ebc) + schéma de stream `spotifyMediaDelivery.onAudioStreamStart(id,type,size,gain)` (@0xbcdd4c).
- **REA/Ghidra bloqué par REA 7.2.0** : sonde java d'admission à deadline **5 s codée en dur**
  (`KunaAdmission` `timeoutMs ?? 5e3`, non overridable) → ETIMEDOUT sous loadavg 38–72 sur 2 cœurs ;
  `REA_GHIDRA_STARTUP_TIMEOUT_MS` jamais atteint (blocage avant démarrage Ghidra). Le MCP
  `CONNECT_TIMEOUT` 30 s a la même cause environnementale (démarrage node sous charge) — enregistrement
  aligned. Commandes CLI exactes à relancer quand la charge baisse : REA_FINDINGS.md §5. Défaut REA à
  signaler en amont si la sonde échoue encore hors charge.
- **Version binaire** : `//VERSION` = 86.0-67170-dev-secbuild-20250717 (les labellisations « 86.11 »/« 85.0 »
  étaient approximatifs — 85.0 = MINCOMPATVER). Carte des chemins sources embarqués (~100 fichiers
  `../anacapa-1.0/oc/zone/zoneplayer/`…) dans REA_FINDINGS.md §4.2 — à utiliser pour orienter Ghidra.
- **Charge machine** : le détecteur de convergence de nop_loop (boucle `curl -m 0.1` ×60000 **sans sleep**,
  setsid) accumulait des watchers — 63 tués d'un coup à 12:03 (la détection `/status/zp` propre du loop
  reste). À corriger dans nop_loop.sh **après** la fin du loop en cours (sleep dans la boucle watcher +
  kill du watcher de l'itération précédente au début de chaque itération).

### Oracle 2026-12-22 après-midi (2) : mort du nop_loop, inventaire binaires, racine mdnsd + fix /dev/shm, dummy dnssd → relance
- **Mort du loop (record 1, log conservé `/tmp/noploop_run.log.death1`)** : depuis pristine, 5 NOP
  (`0x10197bb4`, `0x10662db4`, `0x10662e4c`, `0x10662da8`, `0x1066225c` — le binaire `19aaff2d`
  est réellement **5-NOP**, le suffixe `.6nop.bak` est un misnomer ; décompte vérifié par diff mot
  à mot vs orig : 5 mots `0x60000000`), puis ITER 6 = `NO-CRASH-BUT-NOT-SERVING` → exit 3.
  État : anacapad **vivant**, LISTEN 1400/1443/1410/1843, HTTP mort (curl vides, 5 s), **aucun BT**
  → plus de carburant pour la boucle. Log fini sur `TrueplayAPIFactory` + `dnssd_clientstub
  ConnectToServer: connect() failed path:/var/run/mdnsd … Errno:2`.
- **Inventaire des binaires (diff mot-à-mot vs `anacapad.orig` 5a8a347c, vérifié 13:00)** :
  | binaire | md5 | NOP réels | verdict testé |
  |---|---|---|---|
  | pristine | 5a8a347c | 0 | crash worker `si_addr=NULL` (1er frame utile 0x1017dd2c), BT fonctionnel |
  | 19aaff2d (`/tmp/anacapad.6nop.bak`) | 19aaff2d | **5** | mdnsd absent : hang TrueplayAPI ; **dummy dnssd : SIGSEGV tracé (BT 1018 o)** |
  | 3512eb4b (`/tmp/anacapad.33nop.bak`) | 3512eb4b | 33 | crash fnv1a(0xd0) (§8.4 GHIDRA_ANACAPAD) |
  | 9675d5d2 (`/tmp/anacapad.iter34.bak`) | 9675d5d2 | 34 (= 33 + **0x109b8820 = `bl fnv1a` §8.4**) | **testé 13:00 : SIGSEGV immédiat, BT 0 o, aucun service** — NOPper le `bl` laisse r3 poubelle → inexploitable |
  | b9142206 (`.keep`/`.bak`) | b9142206 | **221** (épilogue 0x172d44–0x17dd3c + worker 0x19771c–0x19c14c + 7× 0x6888xx) | tempête mutex (`sonosMutexCreate length:0` + `UnrecoverableError 16777220` ×9) → mort. **La §490 (« 29 NOP ») était un mauvais étiquetage** |
  | 9aa257b8 (donor0_jffs2) | 9aa257b8 | 193 | même tempête mutex → mort |
  → **aucun binaire servant de l'inventaire**. Sur-NOP ⇒ tempête mutex ; la convergence historique
  réussie (~100 NOP chirurgicaux fenêtre [0x10197608,0x1019c200) + épisodes `_M_release`
  0x100b2ce4/`delete` 0x108a3f90, jamais 0x1064d0d8) n'a jamais été capturée dans un binaire sauvé.
- **Racine mdnsd (QEMU_STRACE 13:00) = bug qemu -L même classe** (ne réécrit que les `open()` sur
  fichiers existants) : `open("/var/run/mdnsd.pid",O_CREAT)` → **EACCES** (chemin hôte root) ;
  `bind(AF_UNIX,"/var/run/mdnsd")` → **EACCES** (bind/jamais réécrit) → `exit_group(-1)` silencieux
  (log 0 o). Pré-créer `$SR/var/run/mdnsd.pid` ne suffit pas (bind non réécrit).
  `open("/opt/log/mdnsd.log",O_CREAT)` → ENOENT, non fatal.
- **Fix /dev/shm — `tools/mdnsd_devshm_patch.py` (testé ✓)** : patch de chaînes **même longueur**
  `/var/run/mdnsd{.pid}\0` → `/dev/shm/mdnsd{.pid}\0` : mdnsd @0x5f9c4/0x5fa0c, **libdns_sd.so.1
  @0x76d9** (c'est la lib qui porte le chemin dnssd — anacapad ne contient PAS la chaîne ; ses
  7 `/var/run/*` sont systemtimeoffset/forceupdate*/netstart_mode/wac_mode/netmanager_extender_flags).
  `/dev/shm` = tmpfs 01777 → chemins hôte directs, sans réécriture qemu. Vérif : mdnsd standalone
  → `BIND(/dev/shm/mdnsd)=0`, `LISTEN(5,100)`, **vivant 10 s** (rc=124), exit 4 propre sur SIGTERM.
  Backups `.orig` à côté + repli `extract/rootfs86` ; script idempotent.
- **Sécurité LAN** : mdnsd fonctionnel + libdns_sd patché ⇒ anacapad **annoncerait** ses services
  mDNS sur ens3 (192.0.2.43/24 = LAN réel, Era 100 @ .132) = **interdit sans accord utilisateur**
  → `oracle.sh` saute mdnsd **par défaut** (`ORACLE_MDNSD=1` pour forcer, réseau isolé uniquement).
  Les runs servants historiques (mdnsd mort silencieusement) prouvent que **mdnsd n'est pas requis
  pour le service HTTP**.
- **Breakthrough « dummy dnssd » (test C, 13:02)** : dummy hôte `tools/dummy_mdnsd.py`
  (accept+ignore, aucune annonce possible) sur `/dev/shm/mdnsd` + anacapad 5-NOP → le hang
  « vivant-muet » **devient un SIGSEGV tracé** (`si_addr=0x0`, BT 1018 o, ~0,7 s après init) :
  `main(0x10068470)→0x1009cb54→0x100a5ce0→0x100a51f4→0x100a8eac→0x100b4f44→`**`0x10198154`
  (fenêtre worker)**`→0x1044692c→0x1043915c→0x10433498→0x109951fc→0x1059d138`.
  Les 6 frames ont un site NOPpable en ret−4 (BL ×4 : 0x59d134/0x446928/0x439158/0x198150,
  BCTRL ×2 : 0x109951f8/0x10433494) — et 0x446928/0x439158/0x59d134 (33-NOP) + 0x198150
  (b9142206) corroborent la chaîne : **la boucle a du carburant**. Le connect dnssd réussi
  pousse le flow dans le chemin d'enregistrement (réponse vide du dummy → crash) ; le hang
  précédent venait du connect échoué, pas de TrueplayAPI en soi.
- **nop_loop.sh adapté + relancé** : sidecar dummy par itération (start/cleanup + trap EXIT +
  exit 5), départ depuis **5-NOP (19aaff2d)** — log `/tmp/noploop_run.log`. L'itération type :
  crash + BT → NOP du premier frame utile hors 0x100a3* → relance. Convergence historique visée :
  fenêtre worker chirurgicale, pas de blanket-NOP.

### Oracle 2026-12-22 après-midi (3) : mort du record 2, toxicité du site fnv1a, breakthrough no-dummy → record 3

- **Record 2 (13:04–13:11, 5-NOP + dummy)** : ITER 1-8 ont NOPpé `0x59d134, 0x59d1d8, 0x59d190,
  0x59d250, 0x4391b8, 0x4391b0, 0x439198, 0x439184` → **13 NOP** (md5 `f46f7933`), **les 13 ⊂
  set historique 33-NOP** (aucun site inventé). ITER 9 : NO-CRASH-BUT-NOT-SERVING → exit 3
  (13:11:24). Log conservé : `/tmp/noploop_run.log.record2`.
- **Forensics du hang 13-NOP+dummy** : LISTEN 1400 avec **Recv-Q 361** (backlog plein, jamais
  d'`accept()`), log = 1 ligne (TrueplayAPI uniquement — le connect dummy avait réussi), 11
  threads idle (futex ×5, poll ×3, sigsuspend ×2, ep_poll ×1). Hypothèse : le client dnssd
  attend une réponse que le dummy (accept+recv+discard) ne donne jamais.
- **Test 33-NOP + dummy** : SIGSEGV **avec** BT 714 o — `Opid: 208` (=0xd0, même valeur orpheline
  que §8.4), `si_addr=0xd0000000`, frame utile `0x109b8824` = **ret-4 de `bl fnv1a` @0x109b8820**
  (site §8.4, PAS dans le 33-NOP qui n'a que le voisin 0x9b89f0). Tous les frames NOPpables ;
  la prochaine action du loop serait NOP 0x109b8820 = état iter34.
- **Test 34-NOP (= 33+0x9b8820) + dummy → site TOXIQUE, voie morte** : SIGSEGV **sans BT**
  (0 octet), 0 listener, log 1 ligne. NOPper `bl fnv1a` ne supprime pas le crash : r3 reste
  poubelle et le déréférencement tue le handler lui-même. Le crash fnv1a exige une **donnée
  valide** (slot logger initialisé), pas l'absence de l'appel. `0x9b8820` = site interdit.
  Backup état : `/tmp/anacapad.34nopdummy.bak` (md5 9675d5d2).
- **Tableau comparatif des flux** (avec/sans dummy) :

  | État | + dummy | − dummy |
  |---|---|---|
  | 5-NOP | SIGSEGV tracé (BT 1018 o) | hang « vivant-muet » |
  | 13-NOP | hang (LISTEN, Recv-Q 361, jamais d'accept) | **SIGSEGV tracé (BT 842 o)** ← nouveau |
  | 33-NOP | SIGSEGV fnv1a (BT 714 o, Opid 208) | SIGSEGV fnv1a (§8.4 historique, si_addr=0xd0) |
  | 34-NOP | SIGSEGV sans BT (site toxique) | SIGSEGV sans BT (iter34 testé) |

- **Breakthrough no-dummy (13:15)** : 13-NOP reconstitué depuis pristine (13 offsets, md5
  `f46f7933` ✓, backup `/tmp/anacapad.13nop.bak`) puis lancé **sans dummy** : le log contient
  désormais la ligne `dnssd_clientstub ConnectToServer: connect() failed path:/dev/shm/mdnsd
  Errno:2` — dnssd échoue **ENOENT immédiatement** (comme à l'époque de la convergence
  historique : `/var/run/mdnsd` inexistant côté hôte, connect non réécrit par qemu). Résultat :
  **plus de hang** — SIGSEGV `si_addr=0x0`, **BT 842 o tracé** : frames utiles
  `0x10439b74 → 0x1044692c → 0x10198154 → 0x100b4f44 → … → 0x10068470 (main)`. Les **8 premiers
  frames sont identiques** au BT 5-NOP+dummy (`main→0x1009cb54→0x100a5ce0→0x100a51f4→
  0x100a8eac→0x100b4f44→0x10198154→0x1044692c`) ; divergence après 0x44692c : no-dummy →
  `0x10439b74`, dummy → `0x1043915c→…→0x1059d138`. Site du frame innermost : **0x439b70 =
  `bl` (0x4bc79175), NOPpable, et ∈ set historique 33-NOP** — zone chaude 0x439bxx (0x439b48,
  0x439b60, 0x439b70, 0x439bf4, 0x439c14, 0x439c3c, 0x439c68 tous `bl` vérifiés). BT conservé :
  `/tmp/bt_13nop_nodummy_842.txt`.
- **Interprétation** : le hang 13-NOP+dummy était **causé par le dummy** (connect dnssd réussi →
  attente d'une réponse jamais émise). Sans dummy, dnssd échoue ENOENT → le flux redevient le
  **flux historique de convergence** et le crash est tracé (BT non vide) = carburant. Le 33-NOP
  reste une voie morte (fnv1a dans les deux flux) ; le 13-NOP no-dummy est la bonne base.
- **nop_loop.sh : mode `SKIP_DUMMY=1`** — cleanup_dummy au lieu de start_dummy (mode dummy
  inchangé par défaut). **Record 3 lancé** depuis 13-NOP (`f46f7933`) en SKIP_DUMMY : log
  `/tmp/noploop_run.log`, première action = NOP 0x439b70. Watcher hôte : notification de fin de
  tâche du loop.

### Oracle 2026-12-22 après-midi (4) : record 3 mort sur hang 14-NOP, diagnostic QEMU_STRACE, « marche » des crashes 0x439bxx → record 4

- **Record 3** (13-NOP → 14-NOP, SKIP_DUMMY) : ITER 1 = NOP `0x439b70` ✓ (diff octet : exactement
  1 mot), ITER 2 = **NO-CRASH-BUT-NOT-SERVING** → exit 3 (~13:41). Log : `/tmp/noploop_run.log.record3`.
- **État hang 14-NOP sans dummy** (processus laissé vivant par l'exit-3, forensics directs) :
  LISTEN 1400 **Recv-Q 361** (jamais d'accept), 1443/1410/1843 bound, log = 2 lignes (TrueplayAPI +
  dnssd ENOENT), BT vide, **12 threads idle** : futex_do_wait ×3, poll_schedule_timeout ×2,
  **sigsuspend ×6**, ep_poll ; fds : listeners 10-13, epoll ×3, eventfd ×5, timerfd, inotify,
  fd 21 → `/tmp/current_play_state` (chemin hôte — absent de `$SR/tmp`, non fatal).
- **Le hang n'est PAS causé par dnssd** : même hang avec dummy (connect réussi, sans réponse) et
  sans dummy (connect ENOENT) → l'hypothèse « attente réponse dnssd » est fausse/incomplète.
  Le crash 0x439b74 masquait le hang.
- **Diagnostic `QEMU_STRACE=1`** (oracle.sh run() le propage ; trace → /tmp/oracle-anacapad.log) :
  le run strace **ne hang pas — il crashe tôt** : `CONNECT(47,AF_UNIX,/dev/shm/mdnsd) = ENOENT`
  (ligne 988), énumération réseau SIOCGIFCONF (**ens3 visible du guest** — sécurité LAN intacte
  car mdnsd sauté), relecture settings, premier `clone` (thread 1369104) que le crash fuit,
  puis **SIGSEGV si_addr=NULL** (ligne 1125) → handler diag écrit le BT dans fd 5 =
  `/jffs/backtrace` (O_CREAT|O_DSYNC) → writev crash-report → `kill(11,…)` ESRCH → rt_sigreturn →
  **2e SIGSEGV non catchée** → mort. Trace = **mono-thread jusqu'au crash** : le timing strace
  change le flow (crash pré-bind au lieu du hang post-bind). BT strace 842 o : innermost
  **`0x10439b64`** (pas 0x10439b74 !) → site **`0x439b60`** (`bl` 0x488ed57d, ∈ set 33-NOP).
  Trace conservée : `/tmp/bt_14nop_strace_842.txt` (BT) ; le log strace complet est volátil (/tmp).
- **« Marche » des crashes dans la région 0x439b4x** — chaque NOP déplace le crash au bl précédent :
  13-NOP → frame 0x10439b74 (site 0x439b70) ; 14-NOP+strace → frame 0x10439b64 (site 0x439b60) ;
  **15-NOP sans strace → crash frame 0x10439b4c (site `0x439b48`, bl 0x4846b76d)**. Les trois sites
  ∈ **set historique 33-NOP** (0x439b48/b60/b70 + voisins 0x439bf4/c14/c3c/c68, tous `bl` vérifiés) :
  le loop **retrace le chemin historique de convergence** par cette région chaude. La même chaîne
  (0x1044692c → 0x10198154 → 0x100b4f44 → … → main) dans les trois BT.
- **Anecdotes trace (qemu -L, même famille que la racine mdnsd)** : `mkdir /jffs/{settings,shadow,shadow2}`
  ENOENT ; `rename localsettings.txt.tmp` ENOENT alors que open(O_CREAT)+write(425) avaient réussi
  (seuls les `open()` sur fichiers EXISTANTS sont réécrits — le .tmp créé part ailleurs, la
  réécriture de localsettings.txt échoue en silence, non fatal) ; `stat /tmp/anacapa-has-run` = 0
  (marqueur d'une run précédente).
- **15-NOP appliqué** (md5 `7fc9a660`, backup `/tmp/anacapad.15nop.bak`) → **record 4 lancé**
  (SKIP_DUMMY, task `bnft03wuq`, log `/tmp/noploop_run.log`) : ITER 1 attendue = NOP 0x439b48.
  Playbook si mur hang (exit 3) : run `QEMU_STRACE=1` manuel → le crash pré-bind donne le BT frais
  (démontré sur 14-NOP).

### Oracle 2026-12-22 après-midi (5) : record 4 = 9 NOPs, playbook strace automatisé, record 5 en marche, schéma hwptp clos

- **Record 4 (15-NOP → 24-NOP)** : 9 iterations toutes en crash+BT, **9 sites ∈ set 33-NOP**, dans
  l'ordre : `0x439b48` (ret 0x10439b4c), puis le cluster 0x4391xx en marche descendante —
  `0x439160/0x439158/0x43914c/0x439138/0x43912c/0x439124/0x43911c` (rets 0x10439164→0x10439120,
  chacun le bl précédent du précédent), puis `0x439c14` (ret 0x10439c18). ITER 10 =
  **NO-CRASH-BUT-NOT-SERVING** → exit 3 (script alors sans playbook : le strace a été fait à la main).
  Log : `/tmp/noploop_run.log.record4`. 24-NOP = md5 `731682b7`.
- **Strace manuel sur 24-NOP** (playbook démontré une 3e fois) : BT frais 842 o, innermost
  **`0x10439c6c`** → site **`0x439c68`** (`bl` 0x4857b6b5, ∈ set 33) → **25-NOP appliqué**
  (md5 `bbe8e419`, backup `/tmp/anacapad.25nop.bak`, installé dans sysroot). BT conservé
  `/tmp/backtrace` → `/tmp/bt_24nop_strace.txt`.
- **Playbook QEMU_STRACE automatisé dans `nop_loop.sh`** (commit `924d7c5`) : sur mur
  NO-CRASH-BUT-NOT-SERVING, le loop fait lui-même stop → pkill → rm BT/log → run
  `QEMU_STRACE=1` → sleep 30 → si BT frais : poursuite de la marche (NOP du site) ; sinon
  exit 3 « mur réel ». Plus besoin d'intervention manuelle pour les hangs.
- **Record 5 lancé** (25-NOP, SKIP_DUMMY + playbook intégré, task `bg0e6oqvz`, log
  `/tmp/noploop_run.log`) : **ITER 1 = NOP `0x439c3c`** (word 0x4bff4341), **ITER 2 = NOP
  `0x439bf4`** (word 0x4847321d) — les deux ∈ set 33-NOP, la marche continue le long du chemin
  historique de convergence. **Sites restants du set 33 (6)** : `0x438fe8`, `0x438ff8`, `0x43908c`,
  `0x439970`, `0x446928` (frame appelant constant 0x1044692c dans tous les BT — le NOPper toute
  la tâche), `0x9b89f0` (région logger, voisin du site toxique 0x9b8820 — prudence).
- **Schéma hwptp clos côté statique** : deliverable agent `HWPTP_NANOPB.md` (commit `ae6dbea`,
  22 messages / 132 champs) + surface d'intégration sonosvm (`HWPTP_SCHEMA.md`, commit `b104193`) +
  **§2.7 RÉSOLU** (commit `924d7c5`) : préfixe de longueur nested/string = **varint** (preuve
  décodeur 0x10AF8C7C→0x10AF8CFC : lecteur déplié `andi. 0x80` + `rlwinm` 0/7/14/21 ; encodeur
  0x10AF9EC8→0x10AF9EDC : classes `cmpldi 0x7f`/`0x3fff`). **Format wire = protobuf standard**
  (tag varint `(fn<<3)|wt`, wt ∈ {0,2}, longueurs varint). La mention « pré-réservation 2 octets »
  = mouline de buffer encodeur, pas le wire.
- **Inventaire binaires mis à jour** : pristine 5a8a347c ; 5-NOP 19aaff2d ; 13-NOP f46f7933 ;
  14-NOP 2f2a6867 ; 15-NOP 7fc9a660 ; 24-NOP 731682b7 ; **25-NOP bbe8e419 (sysroot courant)** ;
  33-NOP 3512eb4b ; 34-NOP 9675d5d2 (toxique — site fnv1a 0x9b8820 interdit).

## REST /api/v1 — schéma réel `discoveryInfo` (capturé Era 100, 2026-12-22 soir)

### Comment on l'a capturé
- L'app officielle (.126, `Sonos/92.1.7` + okhttp/5.4.0) interroge notre `/info` avec l'en-tête
  `x-sonos-api-key: <clé>`. Cette clé est **au niveau foyer** (household-level) : la même valeur
  fonctionne sur l'Era 100 → test décisif (lecture seule, autorisé) :
  `curl -sk https://192.0.2.132:1443/api/v1/players/RINCON_02000000000301400/info -H "x-sonos-api-key: …"`
  → **HTTP 200** avec le JSON réel ci-dessous. Identique sur `/players/local/info` ;
  `/players/local` seul → 404.
- **fw ≥ 97 valide la clé API** (sans elle : 400 `ERROR_API_KEY_VALIDATION_FAILED`). Le donateur
  fw 86.11 est antérieur à cette validation → sonosvm répond 200 quelle que soit la clé.
- La clé elle-même reste **non commitée** (identifiant foyer → gitignoré uniquement).
- **Preuve foyer** : `householdId` et `locationId` de l'Era == identité donateur (valeurs dans
  identities/donor.json) → le dump donateur appartient bien au foyer courant de l'utilisateur.
  Hypothèses « conflit d'uuid / foyer différent » mortes.

### Schéma capturé (Era 100, fw 97.1-80312)
Niveau supérieur — `_objectType: "discoveryInfo"` :

| champ | exemple Era | dérive sonosvm |
|---|---|---|
| `householdId` | `<hhid>.<suffix-muse>` | `i.muse_household_id` |
| `locationId` | `lc_…` | `i.location_id` |
| `playerId` | uuid RINCON_… | `i.uuid` |
| `deviceId` | MAC hex **majuscules sans `:`** | idem |
| `groupId` | `<uuid>:<num>` (Era `RINCON_74CA…:45354066`) | `d.group_id` |
| `websocketUrl` | `wss://<ip>:1443/websocket/api` | idem (sslport 1443) |
| `restUrl` | `https://<ip>:1443/api` | idem |
| `allowGuestAccess` | `true` | `true` |
| `credentialTypeAllowed` | `"API_KEY"` | idem |
| `device` | objet imbriqué ci-dessous | — |

`device` — `_objectType: "deviceInfo"` :

| champ | exemple Era | dérive sonosvm (donateur) |
|---|---|---|
| `id` | uuid | `i.uuid` |
| `serialNumber` | `02-00-00-00-00-03:3` (MAC-tirets + `:` + suffixe) | `02-00-00-00-00-01:G` |
| `deviceId` | MAC hex maj | idem |
| `model` | `S57` (= zp_tag `ZPS57` minus `ZP`) | `120` (ZP120→`120`) ⚠️ dérivation à confirmer fw 86 |
| `modelDisplayName` | `Era 100` | `Connect:Amp` |
| `color` | `White` | absent ⚠️ |
| `capabilities` | `[PLAYBACK, CLOUD, AIRPLAY, LINE_IN, AUDIO_CLIP, VOICE, MICROPHONE_SWITCH, SVC]` | `[PLAYBACK, CLOUD, LINE_IN]` ⚠️ |
| `deviceFeatures` | `[{_objectType:feature,name} ×29]` | `[]` ⚠️ |
| `apiVersion` / `minApiVersion` | `1.54.1` / `1.1.0` | idem (identité donateur) |
| `versions` | `{sdkVersions: controlAPI ["3.7.3","1.54.1"], trueplaySDK ["6"], audioTxProtocol [3], htAudioTxProtocol [7]}` | `{sdkVersions: controlAPI [api_version]}` ⚠️ |
| `name` | nom de zone (« Living Room ») | `i.zone_name` (« Virtual Room ») |
| `websocketUrl` | `wss://…` | idem niveau supérieur |
| `softwareVersion` | `97.1-80312` | `86.11-82170` |
| `hwVersion` | `1.49.1.4-2.1` | absent ⚠️ (donateur : hw_version=23553=0x5C01) |
| `swGen` | `2` | `2` |
| `quarantineReasons` | `[]` | `[]` |

⚠️ = champs incertains pour fw 86.11 au moment de la capture. **Résolution (2026-12-22, agent RE
anacapad TERMINÉ — livrable `docs/API_V1.md`, 480 lignes, non commité)** :
- `model` = **tag COMPLET « ZP120 »** (ground-truth .214 fw 86.10 observé via getGroups de
  l'Era ; l'Era fw 97 épingle « S57 » = différence de génération fw ; corrélation agent RE :
  ZP120 est le codename fw 86). La dérivation « 120 » (removeprefix ZP) était une invention →
  corrigée dans `8743c28`.
- `color` = « White », `hwVersion` = « 1.17.3.1-2.1 », `capabilities` = 4 valeurs
  (+AUDIO_CLIP), `versions` = 4 clés → toutes observées sur .214, `8743c28`.
- Forme `versions` **plate** confirmée par le binaire fw86 (API_V1.md §2.5, builder
  0x1077C96C) : `{_objectType:'sdkVersions', controlAPI, trueplaySDK, audioTxProtocol,
  htAudioTxProtocol}` au MÊME niveau — la notation Era « {sdkVersions: …} » était un shorthand.
- `deviceFeatures` : le builder fw86 l'écrit (tableau `input[184]`, valeurs dynamiques inconnues
  pour ZP120), mais le ground-truth .214 fw 86 **n'a pas cette clé** (présente fw 97 ×29) →
  on ne la sert pas (conforme .214). Le builder fw86 a aussi `primaryDeviceId` +
  `vanishReason` conditionnel (valeurs ZP120 inconnues → non servis ; notre /info actuel est
  empiriquement accepté par l'app).
- **Contradiction schéma plat vs imbriqué : RÉSOLUE.** Le builder plat 36 clés du binaire fw86
  (`0x10735C50`, API_V1.md §2.6) est du **code mort** (vtable orpheline, zéro référence, noms de
  clés incohérents fw86 : playerId/serial/swVersion ≠ id/serialNumber/softwareVersion) → le
  schéma **imbriqué** (wrapper `discoveryInfo` + objet `device` `deviceInfo`, 10 champs wrapper /
  19 clés deviceInfo dans le binaire fw86) est le seul valide (API_V1.md §2.1-2.4).

### Constats app officielle (important pour le debug)
- .126 **ne fetch jamais** `:1400/device_description` (0 occurrence dans les logs) : le
  rendu « Ajouter un produit » dépend **entièrement** du REST `/info`.
- Avec l'ancien schéma **plat** (deviné), l'app fait TLS OK + `/info` → 200 toutes les 15-30 s
  mais le device **n'apparaît jamais** → le schéma plat était inexploitable ; d'où la
  réécriture `httpd.py` (commit ci-dessous) avec le schéma imbriqué réel.
- Le polling `.126` s'arrête quand l'écran « Ajouter un produit » est fermé (silence après
  18:54:29 le 22/12) → il faut rouvrir l'écran pour déclencher un nouveau fetch.
- Music Assistant (.2) tape aussi `/api/v1/players/local/info` (8×) → l'Era sert le même
  `discoveryInfo` sur ce chemin : MA est conçu pour ce schéma, pas de split de chemin nécessaire.

### Piège framing HTTP/1.1 — cause racine « device invisible » (corrigé 2026-12-22 ~19:05)
- **Bug** : `httpd.py` émettait les réponses SANS `Content-Length` (ni chunked ni
  `Connection: close`) en gardant la connexion ouverte (keep-alive). En HTTP/1.1, un corps
  non délimité se lit « jusqu'à fermeture connexion » → **okhttp (app), aiohttp (MA) et curl
  restaient bloqués jusqu'au timeout** : réponse invalide côté client, alors que le log
  serveur affichait « -> 200 » (loggé après `write()`, avant livraison). L'app recevait
  donc un `/info` jamais terminé → device invisible malgré TLS OK + schéma correct.
- **Symptôme typique** : polling app toutes les 9-30 s (= timeout client + retry), 0 POST,
  `curl` qui hang après avoir reçu tout le corps, GENA/MA en retry silencieux.
- **Fix** : `Content-Length: len(out)` ajouté centralement dans `_client` (+ `Connection:
  close` écho si le client le demande). Vérifié : /status 200 exit 0, /info 200 968 o exit 0,
  keep-alive 2 reqs/1 connexion, SOAP POST 200 complet.
- **Leçon** : « -> 200 » dans les logs ne prouve RIEN côté client — toujours valider avec
  `curl --max-time` (exit 0 + taille corps attendue), pas seulement le log serveur.
- Diff structurel ours-vs-Era après fix : **seules** manques = `device.color`,
  `device.hwVersion`, `versions.sdkVersions.{trueplaySDK, audioTxProtocol,
  htAudioTxProtocol}` → **résolu par `8743c28`** (ground-truth .214 fw 86.10 : color
  « White », hwVersion « 1.17.3.1-2.1 », versions 4 clés — voir « Résolution » ci-dessus).
