# ANACAPAD_RUNTIME — comportement runtime d'anacapad sous oracle QEMU

Document de suivi runtime (agent RE, 2026-12-22). Alimente la réimplémentation Python
(`sonosvm`) du middleware Sonos Connect:Amp / ZP120 (anacapad, PPC32 MPC8272, fw 86 — donateur :
.orig fw86.0-67170 ; oracle : variante patchée app/install/bin/anacapad).
Règle permanente : documenter au fur et à mesure. Pas de commit (fil principal).

Binaire **UNTRUSTED** : jamais d'exécution hôte, jamais de Ghidra/analyzeHeadless dessus.
Toute exécution = oracle QEMU (`tools/oracle.sh`, qemu-ppc-static, `-cpu e300c2`, sysroot
`/tmp/sysroot`, `LD_PRELOAD=/opt/lib/libchkshim.so`). `QEMU_STRACE=1` autorisé (émulation).

---

## 1. Environnement oracle (rappel vérifié)

- **Shim v18** (`tools/shim/chkshim.s` → `libchkshim.so`, toujours chargé par oracle.sh) :
  - `ioctl` : magique chk (nibble 0xF3) → `*out=0x1996`, ret 0 ; synthétise `eth0`
    (169.254.2.2/24, MAC donateur 02:00:00:00:00:01) + `lo` pour SIOCGIFCONF/FLAGS/ADDR/
    NETMASK/BRDADDR/HWADDR/INDEX ; MEMGETINFO → NAND 64o/128K/2048/64 ; le reste forwardé
    (vrai `__NR_ioctl=54`). **Note** : `ens3`/`br0`/`ath0` ne sont PAS dans la liste de
    synthèse → forwardés = infos RÉELLES hôte (anacapad énumère ens3 du LAN via netlink/ioctl).
  - `tgkill`/`kill`/`raise` : avalent SIGTERM(15)/SIGUSR2(12)/SIGINT(2) vers soi-même.
  - `pthread_kill` → 0. `shutdown` → 0. `close` → forwardé (syscall 6).
  - `setsockopt` : level IPPROTO_IP(0) + optname ∈ {32,33,34,35} → fake ok (0).
  - **`exit` : PARKÉ** (`b .` = boucle infinie). Conséquence : si le processus atteint
    `exit@plt`, il **hang** (CPU ~100 %, processus VIVANT) — il ne meurt PAS proprement.
- **Réseau hôte** (vérifié 14:1x) : `br0` UP 169.254.2.2/24 (isolation oracle), `dummy0` UP,
  `ens3` = **LAN réel 192.0.2.43/24** (DANGER — Era 100 @ 192.0.2.132). `ORACLE_MDNSD=1`
  INTERDIT (annonces mDNS sur le LAN). Sidecar sûr : `tools/dummy_mdnsd.py` (socket
  `/dev/shm/mdnsd`, n'annonce jamais). Le network gate (br0) est satisfait.
- **Sysroot** `/tmp/sysroot` (VOLATIL) : BIN courant = `jffs/app/install/bin/anacapad`.
  oracle.sh pré-cree `/jffs/backtrace`, `*.tmp`, `/opt/log/anacapa.trace` (sémantique `-L`
  de ce build qemu : O_CREAT d'un fichier absent → chemin hôte nu → ENOENT).
- **Candidats persistés** (étape 1, hors /tmp) dans `/home/<user>/ghidra_work/anacapad/bin/` :
  `anacapad.orig` (pristine, md5 5a8a347ccb1ebda0a84cfdede5731d83),
  `anacapad.cand190.a1` (A1, md5 98d0926d6d37e095891e4bf256a6eec8),
  `anacapad.cand220.b1` (B1, md5 1524dd6f02aa53a05bf84ed4f2790f0f),
  backups `.{6,13,15,25,33}nop.bak`, `.34nopdummy.bak`, `.iter34.bak`,
  `.b9142206.{bak,keep}`, `anacapad.donor0-193.bak` (md5 9aa257b87420716844a73a76d33d8bb7,
  sauvegardé avant qu'un futur SERVED de nop_loop ne l'écrase dans donor0_jffs2).
  `anacapad.13nop.bak` = md5 `f46f7933a13769f4662d04e50207d3a4` (base de reprise vérifiée,
  cf. §6/§7).

---

## 2. Verdict de l'expérience décisive A1r + résolution du paradoxe exit(0)

**Expérience** : `bash /tmp/test_cand.sh /tmp/anacapad.cand190.a1 A1r` (A1 = 190-NOP,
sans dummy mdnsd, shim v18 chargé).

**Verdict A1r** : `process anacapad: MORT` — **mais ni hang ni sortie propre** :
- `hit.log` 0 octet, `curl /status/zp` vide, aucun port LISTEN au verdict,
- BT (`/jffs/backtrace`) **0 octet** (handler non déclenché),
- tempête sonosMutexCreate : **0** (pas de tempête mutex),
- log : `TrueplayAPIFactory:l34 Build version for TP API is 6` puis
  `dnssd_clientstub ConnectToServer: connect() failed path:/dev/shm/mdnsd ... Errno:2`
  puis **`qemu: uncaught target signal 7 (Bus error) - core dumped`**.

**Run strace complémentaire** (`QEMU_STRACE=1`, A1, sans dummy ; log complet persisté
`/home/<user>/ghidra_work/anacapad/out/A1r-strace.log`, 1001 lignes) :
- **AUCUN `exit_group`/`exit`/`_exit` dans tout le trace** → le processus ne sort jamais
  proprement par syscall.
- Mort par **`--- SIGBUS {si_signo=SIGBUS, si_code=1, si_addr=0x10dced86} ---`**
  (si_code=1 = **BUS_ADRALN**, adresse mal alignée).

**Run A1 + dummy mdnsd** (sidecar `/dev/shm/mdnsd` actif) : **identique** — MORT, SIGBUS,
BT 0 octet, hit.log 0. Le dummy (dnssd connecte) ne change RIEN : le SIGBUS est
**indépendant de dnssd** et **déterministe**.

### Résolution du paradoxe

Le paradoxe énoncé : « A1 observé sortir proprement par exit_group(0) avec cleanup atexit »
vs « exit parké par le shim + main ne revient jamais ». Les trois résolutions candidates
étaient (a) observation précédente sans shim / mal lue ; (b) l'exit vient d'ailleurs
(appel interne libc contournant le PLT, thread…).

**Preuve apportée par A1r + strace** :
1. Le shim **parque** `exit` (`b .`). Si main avait atteint `exit@plt`, le processus
   tournerait en boucle infinie (VIVANT, spin ~100 % CPU — cf. netstartd résiduel observé
   à 91 % CPU). Verdict A1r = **MORT** → main **n'a pas atteint `exit@plt`** : il meurt
   par SIGBUS *avant* toute sortie.
2. Le strace ne montre **aucun `exit_group`**. La « sortie propre par exit_group(0) »
   n'est **pas reproduite** dans la configuration shim v18 + A1.
3. Les 7 sites exit non explorés (§4) sont des **chemins d'erreur fataux** (malloc /
   version / logger) qui `fwrite` un message puis `exit(1)` — **aucun** de ces messages
   n'apparaît dans le log A1r (qui montre TrueplayAPI + dnssd, pas d'erreur malloc/logger).
   anacapad n'a donc PAS touché ces erreurs : il a démarré (réseau up, threads,
   TrueplayAPI) puis a SIGBUS.

**Conclusion** : le paradoxe se résout par **(a)** — l'observation historique « exit_group(0)
propre » provient d'une **autre configuration** (sans shim, ou mal lue, ou d'un candidat/état
différent). Dans la configuration courante (shim v18 + A1), anacapad **ne sort jamais
proprement** : il SIGBUS avant tout exit. Toute « sortie propre exit_group(0) » sous shim
exigerait un chemin d'exit **non interposé** (alias interne libc, `_exit`, ou syscall
directe) — or le strace ne montre aucun exit_group, donc ce chemin n'est pas exercé ici.
Le « clean exit(0) » documenté par nop_loop.sh (code 4, « network gate ») reste possible
dans d'autres états, mais n'est **pas** le mode de mort d'A1.

---

## 3. Analyse strace d'A1 (séquence syscall runtime)

Log persisté : `/home/<user>/ghidra_work/anacapad/out/A1r-strace.log`. Séquence extraite :

1. **Chargement** : `brk(NULL)=0x10d50000` (début heap) ; `open /opt/lib/libchkshim.so` →
   mmap `0x0ffcf000` ; ld.so cache `0x3ffa9000` ; `/lib/libwifi.so.1` → mmap `0x0ff9e000` ;
   `/lib/tls/libwifi.so.1` absent (ENOENT, normal).
2. **Fichiers** : `open /jffs/backtrace` (fd 5, `O_WRONLY|O_CREAT|O_DSYNC|O_TRUNC`) ;
   `/jffs/conf/anacapa.conf` (fd 8) ; `/jffs/netsettings.txt`, `/jffs/localsettings.txt` ;
   `read localsettings.txt → 425 octets` dans `0x10d6f2f0` (buffer BSS aligné).
3. **Handlers signal** (`rt_sigaction`) :
   - SIGTERM/SIGINT/SIGUSR2/SIGQUIT/SIGHUP/SIGFPE → `0x407fefc4`
   - SIGSEGV/SIGIOT/SIGILL → `0x407ff0f4` (handler backtrace de l'app)
   - **SIGBUS : AUCUN handler** → d'où la mort non tracée (BT vide) sur BUS_ADRALN.
4. **Réseau** (bind+listen) :
   - `1410` bind(fd8) + **listen(8, 2)** (backlog 2)
   - `1400` bind(fd10) + **listen(10, 360)** ← HTTP
   - `1443` bind(fd11) + listen(11, 360) ← HTTPS
   - `1843` bind(fd12) + listen(12, 360)
   - socket `AF_NETLINK` bind (fd 13) — événements route (réels, le shim ne synthétise pas netlink)
   - bind seuls (pas listen) : `7010`, `12300`, `6980`, `7070`, `4444`
   - `ioctl SIOCGIFCONF` (shim → eth0+lo) ; `SIOCGIFFLAGS`/`SIOCGIFNETMASK` pour `lo` et
     **`ens3`** (forwardé = réel : anacapad énumère ens3 du LAN hôte via netlink/ioctl).
5. **Threads/événements** : 9 × `clone` (threads), `epoll_wait`, `futex` (WAIT/WAKE).
6. **dnssd** : `CONNECT /dev/shm/mdnsd` → ENOENT (sans dummy) ; message
   `dnssd_clientstub ConnectToServer ... Errno:2` ; `close`.
7. **Fin de vie** : `unlink /var/run/systemtimeoffset` → ENOENT ; puis
   **SIGBUS si_code=1 si_addr=0x10dced86**.

**Constat** : anacapad monte TOUT le plan d'écoute (1400/1443/1843/1410 + 5 ports bind),
crée ses threads, entre en boucle epoll — puis SIGBUS **tard** (après init complète,
~50 ms après le LISTEN selon l'historique), **sans jamais accept()** de connexion.

### Le SIGBUS @ 0x10dced86 (analyse — blocage spécifique aux états sur-NOP, cf. §7)

- `si_code=1` = **BUS_ADRALN** (accès données mal aligné). `si_addr=0x10dced86` (non
  multiple de 4 → un `lwz`/`stw` word sur cette adresse trappe sur e300c2).
- Localisation : segment LOAD #2 `RWE` (va `0x10d184e8`, filesz `0x0be90` → fini fichier
  `0x10d24378`, memsz `0x37788` → fini `0x10d4fc70`). `0x10dced86` ∈ `[0x10d24378,
  0x10d4fc70]` = **BSS** (pas de contenu fichier). Au-delà de `.plt` NOBITS
  (`0x10D26174`–`0x10D285B0`). C'est donc un **global BSS** accédé de façon mal alignée.
- **Le strace qemu-user ne donne PAS le PC du fault** (seulement si_addr). Le handler
  backtrace de l'app ne couvre pas SIGBUS → BT vide → nop_loop ne peut pas extraire de site.
- **Racine non déterminée statiquement** à ce jour (voir §7). Hypothèse :
  un NOP lourd de la fenêtre worker (§5) laisse une structure/task descripteur incohérente
  en BSS, qu'un thread accède ensuite avec un pointeur mal aligné. À confirmer par le PC.

---

## 4. Cartographie de main (FUN_1006832c) et des 11 sites exit

**main = FUN_1006832c @ 0x1006832c** (décompilation Ghidra `crash_init1`, partiellement
trompeuse — voir note). Prologue `stwu r1,-64` ; `r26=argc(r3)`, `r31=argv(r4)`,
`r30=envp(r5)`.

Flux réel (décodage ppcdec, cible bl vraie = `vaddr + (li<<2)`, ppcdec imprime `true+4`) :
- `0x10068374 bl 0x10b1fa70` (init) ; si retour ≠ 0 → `0x10068380` = **« bl mort lk=0 »**
  (branche sur soi / mal analysée par Ghidra en `while(true)`). En pratique l'init retourne
  0 et anacapad poursuit (il monte le réseau) → ce hang n'est **pas** déclenché.
- Collecte argv → `DAT_10d4fc64`, envp → `DAT_10d4fc58` (via `FUN_10099480`).
- Parseur d'options : `-C` (caps), `-c` (config), `-u` (user), `-h` (help), switch sur
  `pcVar2[1]-0x43`.
- **4 sites exit dans main** (tous `bl` → vraie cible `0x10D26484` = `exit@plt`, sym#92
  @GLIBC_2.0 ; ppcdec imprime `0x10D26488`) :
  | site | arg | chemin |
  |---|---|---|
  | `0x10068488` | exit(**0**) | teardown `FUN_1009e510/1009c8b4(config)/1009e628/100993bc×2` après échec `sonos_auth_become_capable` |
  | `0x100684f0` | exit(**1**) | usage (argument non-option vu, `bVar3`) après printf usage |
  | `0x10068514` | exit(**1**) | (2e chemin usage/erreur) |
  | `0x10068540` | exit(**0**) | `-h` : banner + usage |
- main **ne revient jamais** (zéro `blr` dans `0x1006832c`–`0x100685c0`) ; il contient des
  `bl lk=0` piégés (0x10068380, 0x1006850c) que Ghidra/le décodeur analysent mal. Dans le flux
  normal (service), main **n'atteint pas** ces sites exit : il bloque/sert (boucle epoll,
  threads) — cohérent avec le strace (pas d'exit_group).

**Les 7 sites exit NON explorés** (tous `bl` → `0x10D26484` exit, mais **tous exit(1)**
sauf mention) = **chemins d'erreur fataux**, PAS le chemin de service :

| site | pré-ambule (vérifié) | message / fonction |
|---|---|---|
| `0x1009fe38` | `bl 0x1009fcdc` (local) | (struct arg construit sur pile) → exit(1) |
| `0x100a7fd8` | `bl fwrite` (vrai `0x10d2689c`) | `"Ouch!  malloc failed in malloc_block()\n"` (39 o) → **échec malloc** |
| `0x100a9cc0` | `bl 0x10d275cc` (PLT) | → exit(1) |
| `0x100a9e14` | `bl`/fwrite | `"Please contact the vendor for the correct version.\n"` (51 o) → **erreur version** |
| `0x100aa95c` | `bl fwrite` | `"Failed to setup anacapad logger\n"` (32 o) → **échec setup logger** |
| `0x1082deb4` | `bl 0x10d264a4` ×3 (r3=1,2,1) | (cleanup) → exit(1) |
| `0x10ac0ac0` | boucle complexe | → exit(1) |

Le flux d'écriture est `fwrite(buf, 1, len, stream)` avec `stream = *(0x10d2901c)` (global
BSS, `FILE*` initialisé au runtime). **Aucun** de ces messages n'apparaît dans le log A1r :
anacapad n'a pas touché ces erreurs fatales (il a démarré puis SIGBUS).

---

## 5. Composition des candidats NOP et stratégie worker

Outil : `scripts/diff_nops.py <pristine> <patched...>` (formule bl vérifiée contre
`0x439b70`/`0x4bc79175`→`0x100b2ce4`). NOP = mot `0x60000000`. Fenêtre worker
`WORKER_WIN = [0x10197608, 0x1019c200)` ; épisodes `_M_release = 0x100b2ce4`,
`delete = 0x108a3f90` ; `MUTEX_INIT = 0x1064d0d8` (**INTERDIT** de NOPper).

| candidat | NOP | répartition | mutex NOP |
|---|---|---|---|
| **A1** (`cand190.a1`) | 190 | **100 % WORKER** : 95 `_M_release` + 66 `bl→task` + 27 `delete` + 2 `bctrl` | **aucun** |
| **B1** (`cand220.b1`) | 220 | A1 (190) + 16 EPILOGUE bl + 6 EPILOGUE `_M_release` + 3 X6888 bl + 3 other bl + 1 X6888 bctrl + 1 X6888 release | aucun (mais tempête historique) |
| **donor0** (`donor0_jffs2/.../anacapad`) | 193 | 95 release + 59 task + 27 delete + 2 bctrl (worker 183) + 3 X6888 bl + 3 other bl + 1 EPILOGUE bl + 1 X6888 bctrl + 1 X6888 release | **1 MUTEX-INIT ⚠️INTERDIT** |

**Stratégie worker** (PROTOCOL.md « run95→run124 ») : le worker est une **machine à tâches
logger/diag** (mods : `removeTrueplayFetchedAssets`, `backupLogFiles`, `resetBTRecoverState`,
`pollWirelessNetworkStatus`, `asyncWorkerModZp`). Chaîne de crash non patché :
`main@0x10068470 → 0x1009cb54 → 0x100a5ce0 → 0x100a51f4 → 0x100a8eac → vtable+0x28@0x100b4f44
→ worker@0x10197608` ; helper `0x10a5a104` (readv-like virtuel) `lwz r9,0(r4)` r4=NULL
(vtable load). Chaque NOP d'une tâche provoque un crash d'épilogue (release/delete sur
valeurs pré-stées) → stratégie : **NOPper les tâches ET tous les `_M_release`/`delete` de
la fenêtre** (fuites tolérées), MAIS pas les autres `0x1064d0d8` (certains sont des *inits* ;
NOP global → abort assert `pthread_mutex_lock` d'un thread créé `0x109bbcf8`).

**A1 = application maximale de cette stratégie** (toute la fenêtre worker, sans mutex/epilogue).
Problème : A1 SIGBUS @ 0x10dced86 (§3).

### 5.1 Verdict empirique donor0-193 (test 14:17, `test_cand.sh`) — sur-NOP confirmé

`bash /tmp/test_cand.sh donor0_jffs2/.../anacapad donor0-193` → **MORT**, mais avec un
mode de mort **différent d'A1** et un BT **non vide** :

- **SIGSEGV (signal 11)** sur `0x7c5f6e6f` (`si_code=1` SEGV_MAPERR « Address not mapped »)
  — pas de SIGBUS. L'adresse `0x7c5f6e6f` = octets ASCII `6f 6e 5f 7c` (« on_| ») :
  **des données texte déréférencées comme pointeur** = pointeur/vtable corrompu, cohérent
  avec un sur-NOP qui laisse des objets à moitié initialisés.
- **BT = 796 octets** (handler app déclenché — SIGSEGV est couvert, SIGBUS ne l'est pas) :
  pile innermost→outermost = `0x100a3d58` (région handler diag, sautée par nop_loop),
  `[0x3ffbd008]` (trampoline stable, présent aussi dans le BT 13-NOP no-dummy),
  **`0x1017dd2c`** (région EPILOGUE `[0x10172d44,0x1017dd3c]`), **`0x101978fc`** (dans
  WORKER_WIN), puis `0x100b4f44 → 0x100a8eac → 0x100a51f4 → 0x100a5ce0 → 0x1009cb54 →
  0x10068470 (main)` → libc. **La chaîne de crash historique est reproduite à l'identique**
  (PROTOCOL.md run95→run124) : le worker tourne encore dans donor0 et son crash propage
  par la région épilogue.
- **Tempête mutex ×9** : `sonosMutexCreate: Mutex name too long or too short: (length:0)`
  + `Unrecoverable error 16777220 in sonosMutexCreate ()` — **signature de sur-NOP explicite**
  (nop_loop.sh lignes 9-10 : « sonosMutexCreate name length 0 storms → restore anacapad.orig »).
  Confirme empiriquement que le **1 MUTEX-INIT NOP (0x1064d0d8) de donor0 est interdit** :
  un mutex non initialisé → `sonosMutexCreate` avec nom vide → erreur unrecoverable en boucle.
- Séquence log : tempête mutex (14665.341→.348) → `TrueplayAPIFactory:l34 Build version
  for TP API is 6` → SIGSEGV. Même position de mort qu'A1r (après TrueplayAPI), mais
  cause différente (pointeur corrompu vs accès BSS mal aligné).
- `hit.log` 0 octet, jamais de service. Artefacts persistés : `out/donor0-193.bt`,
  `out/donor0-193.log`.

**Conclusion donor0** : 193-NOP (avec site mutex interdit) = **voie morte**, même famille
que b9142206 (221-NOP, tempête historique). Le sur-NOP massif de la fenêtre worker
(A1 190 / donor0 193 / b9142206 221) ne converge PAS vers le service ; la convergence
historique (~100 NOP **chirurgicaux**) passe par la boucle BT-guidée depuis une petite
base (13-NOP), pas par un NOP global.

---

## 6. Historique de convergence et état « servant » (PROTOCOL.md)

- **ORACLE VIVANT atteint historiquement** : « après ~100 NOP de tâches du worker logger
  (nop_loop.sh, fuite tolérée), anacapad QEMU tourne en continu : LISTEN
  1400/1443/1843/1410, **sert tout en HTTP** ». Identité test auto-générée
  (serial TESTAA000000A, MAC 02:AA:00:00:00:0A, zone « Salon VM », groupe uuid:1).
- **Captures de l'état convergé** : `sonosvm/fixtures/oracle_fw86/` +
  `capture_final_nop/` (hors git) : `device_description.xml`/`rootDesc.xml` (9814 o),
  `zgs.xml` (1239 o ZoneGroupState), `zga.xml`, `status.xml`, `alarms/mediainfo/posinfo/
  transinfo/volume/roomname/devprops/group_description/groupinfo/protocolinfo/services/csi`,
  `zgt_subscribe_headers.txt`. Endpoints : `/status` (menu HTML Diagnostics), `/status/zp`
  (XML ZPSupportInfo), SOAP GetZoneGroupState/Attributes, GetDeviceProperties,
  GetTransportInfo/PositionInfo/MediaInfo, GetVolume, ListAlarms ; SUBSCRIBE/NOTIFY GENA
  (ROOMNAME, SEQ:1, max-age=1800). **Ces captures sont le ground truth pour sonosvm.**
- **Inventaire vérifié 13:00 (PROTOCOL.md) : AUCUN binaire servant sauvegardé.** Tableau :
  pristine (0 NOP) → crash worker si_addr=NULL (1er frame utile 0x1017dd2c, BT fonctionnel) ;
  5-NOP `19aaff2d` → hang sans dummy / SIGSEGV tracé BT 1018 o avec dummy ; 33-NOP `3512eb4b`
  → crash fnv1a (0xd0, voie morte) ; 34-NOP `9675d5d2` (= 33 + `bl fnv1a` @0x109b8820) →
  SIGSEGV **sans BT**, site TOXIQUE ; b9142206 (221 NOP) → tempête mutex → mort ;
  donor0 `9aa257b8` (193 NOP) → même tempête → mort (**reconduit empiriquement ce soir,
  §5.1**). Sur-NOP ⇒ tempête mutex ; la convergence historique (~100 NOP chirurgicaux
  fenêtre worker + épisodes `_M_release`/`delete`, **jamais** 0x1064d0d8) n'a jamais été
  capturée dans un binaire sauvé → **il faut la régénérer par la boucle**.
- **Breakthrough no-dummy (13:15, PROTOCOL.md)** : 13-NOP (md5 `f46f7933`, 13 offsets ⊂
  set historique 33-NOP : 4× HOTZONE-59, 3× 43/44 bl, 1× 43/44 bctrl, 3× other bl,
  1× WORKER 0x10197bb4→0x10a5a104) lancé **sans dummy** : dnssd connect échoue ENOENT
  immédiatement (= flux historique de convergence) → **plus de hang**, SIGSEGV si_addr=0
  **tracé BT 842 o** : frames utiles `0x10439b74 → 0x1044692c → 0x10198154 → 0x100b4f44 →
  … → 0x10068470 (main)`. Site du frame innermost : **0x439b70 = `bl` (0x4bc79175),
  NOPpable, ∈ set 33-NOP** — zone chaude 0x439bxx. Verdict PROTOCOL.md : « **le 13-NOP
  no-dummy est la bonne base** ». BT persisté : `out/bt_13nop_nodummy_842.txt`.
- **Runs de boucle précédents** : record 2 (5-NOP + dummy, 13:04–13:11) → 13-NOP puis
  NO-CRASH-BUT-NOT-SERVING (hang dummy : LISTEN Recv-Q 361, jamais d'accept) exit 3 ;
  run `/tmp/noploop_run.log` (base 25-NOP + 9 sites : 0x439c3c, 0x439bf4, 0x439970,
  0x43908c, 0x438ff8, 0x438fe8, 0x446928, 0x9b89f0, **0x9b8820 toxique**) → ITER 10
  CRASH-NO-BT exit 3. Les deux sont périmés ; la reprise documentée = 13-NOP no-dummy.
- **nop_loop.sh** codes de sortie : 0=SERVED (sauve dans donor0), 2=pas de site,
  3=crash sans BT (SIGBUS bypasse le handler → strace), 4=clean exit(0) sans servir
  (network gate br0/dummy0), 5=dummy dnssd manquant.

---

## 7. Stratégie de convergence (reprise 14:2x) — le SIGBUS A1 n'est plus le chemin

**Repositionnement** : le SIGBUS @ 0x10dced86 d'A1 est un blocage **propre aux états
sur-NOP** (A1 190 / donor0 193 / b9142206 221). Il n'est **pas** sur le chemin de
convergence : la boucle BT-guidée part d'une **petite base chirurgicale (13-NOP)** et
n'invente aucun site — elle NOPpe un `bl`/`bctrl` par crash tracé, dans les zones déjà
validées historiquement (hotzone 43/44, 59, worker). Les causes probables du SIGBUS A1
restent valables comme diagnostic sur-NOP :
1. **Sur-NOP de la fenêtre worker** : NOPper *tous* les épisodes `_M_release`/`delete`
   laisse un descripteur de tâche / structure BSS incohérente (refcount non décrementé,
   pointeur obsolète) qu'un thread accède ensuite.
2. **Accès BSS mal aligné** : 0x10dced86 = global BSS ; pointeur corrompu/obsolète →
   `lwz`/`stw` word trappe (BUS_ADRALN). donor0 montre la variante SIGSEGV : pointeur
   corrompu = données ASCII (`0x7c5f6e6f` = « on_| ») déréférencé (§5.1).
3. **Spécificité qemu e300c2** : les accès non alignés trappe ; le matériel réel les
   tolérait peut-être (ou n'exerçait pas ce chemin).

**Record 6 — RÉSULTAT (nop_loop 13-NOP no-dummy, log persisté `out/noploop_record6.log`)** :
la boucle a NOPpé **21 sites BT-guidés** par-dessus la base 13-NOP (ITER 1→21), tous dans
la hotzone `0x1043 8fxx-9cxx` + `0x10446928` + région logger `0x109b89f0` :

| ITER | site NOP | word | zone |
|---|---|---|---|
| 1-3 | `0x10439b70`, `0x10439b60`, `0x10439b48` | 0x4bc79175, 0x488ed57d, 0x4846b76d | hotzone 43/44 (bl) |
| 4-10 | `0x10439160`, `0x10439158`, `0x1043914c`, `0x10439138`, `0x1043912c`, `0x10439124`, `0x1043911c` | (bl) | même fonction, descente |
| 11-18 | `0x10439c14`, `0x10439c68`, `0x10439c3c`, `0x10439bf4`, `0x10439970`, `0x1043908c`, `0x10438ff8`, `0x10438fe8` | (bl) | hotzone 43/44 |
| 19 | `0x10446928` | 0x4bff2669 | bl |
| 20 | `0x109b89f0` | 0x4bfffd39 | région logger (survit !) |
| 21 | `0x109b8820` | 0x4836e525 = `bl strHash-fnv1a` | **TOXIQUE** |
| 22 | — | — | **CRASH-NO-BT → exit 3** (mort prévue par §7) |

ITER 4 a d'abord donné « NO-CRASH-BUT-NOT-SERVING » puis le playbook QEMU_STRACE a sorti
un BT frais (`ret@0x10439164`) — la marche a continué. **ITER 21 = la boucle elle-même a
tombé sur le site toxique prédit** (NOP de `bl 0x109b8820` → SIGSEGV sans BT, r3 = résultat
de strHash resté poubelle) → **voie morte confirmée de nouveau**. Total = 34 sites
(13 base + 21), soit le set `iter34`/34-NOP historiquement mort.

**Verdict** : la boucle BT-guidée pure (sans wrapguard) **ne peut pas passer la famille
logger** : les crashes `ret@0x109b88xx` (strHash/fnv1a sur nom invalide) se NOPpent mal
(toxique) ou pas (ITER 20 survit mais ITER 21 recrise). **Percée parallèle = wrapguard**
(§9) : boucher le logger en amont (stub au wrapper A) au lieu de NOPper strHash.

**Record 7 (2026-12-22 16:02→17:0x) — trois phases : mur de port, percée partielle,
supervision** :

*Phase A (16:02–16:05) — le mur EADDRINUSE.* `nop_loop.sh SKIP_DUMMY=1 MAXIT=80` sur
wrapguard13 (v4) : ITER 1 « NO-CRASH », playbook QEMU_STRACE sans BT → exit 3. Le strace
montre : `SOCKET → setsockopt(SOL_SOCKET,SO_REUSEADDR) → BIND(1410)=0 → LISTEN(8,2)=0`
puis `BIND(1400, 0.0.0.0) = -1 EADDRINUSE (98) → close → exit(0)` = **reproduction
VIVANTE du paradoxe exit(0) (§2) : échec de bind → sortie propre en 0, sans signal, sans BT**.
Cause : **`sonosvm serve --discovery lan` du fil principal** (pid 1498836, 16:02:20,
pairing app officielle, ESTAB depuis 192.0.2.2) écoute déjà 0.0.0.0:1400 — QEMU
user-mode transparence les bind → **exclusion mutuelle** anacapad/réimplémentation sur
1400/1443/1843/1410. Processus du fil principal JAMAIS tué (travail légitime).

*Phase B (16:53–16:55) — port libre 90 s, la vraie comportement apparaît.* Waiter v1
détecte :1400 LIBRE à 16:53:28 → relance la boucle. **ITER 1 = crash `ret@0x10439b74`**
→ NOP de `bl 0x10439b70` (mot `0x4bc79175`, cible vraie **`0x100b2ce4` = `_M_release`**
— épisode worker documenté ; ppcdec imprime `0x100b2ce8` = true+4) = **même site que
record 6 ITER 1**. Et surtout : `/tmp/hit.log` (+ copie `noploop_hits/status_iter1.txt`,
persisté `out/status_page_wg13_iter1.txt`) contient **la vraie page Diagnostics
d'anacapad** (`/status/enetports`, `/status/leds`, `/status/zp`… = fixture `status.xml`)
→ **anacapad a BIND 1400, servi du HTTP, puis crashé** : le « 0 crash jusqu'au bind » de
la phase A était un **artefact** (mort précoce à l'EADDRINUSE avant d'atteindre ce point).
Avec port libre, wrapguard13 rejoue la marche record 6 — et le HTTP **fonctionne déjà**.
ITER 2 démarre ~16:54 ; le fil principal **relance son serve en TLS** (pid 1504887,
--tls-cert/--tls-key, tient 1400+1443+1843) et la boucle reçoit **SIGTERM 16:55:14**
(rc 143, probablement reclaim machine par le fil principal). 3 qemu orphelins sysroot
(netstartd ×2 + anacapad, 77-87 % CPU) tués par l'agent ; binaire sysroot dérivé
snapshotté **`anacapad.wg13n1.bak`** (md5 `a1dccd8e`, = v4 + NOP@0x10439b70, stub intact,
record json).

*Phase C (dès ~17:0x) — supervision.* `tools/nop_loop.sh` durci contre les **faux
positifs SERVED** : serve répond 200 sur `/status` ET `/status/zp` → l'ancien test (code
curl seul) pouvait déclarer SERVED et polluer donor0_jffs2. SERVED exige maintenant
(a) listener de :1400 = `qemu` (`ss -tlnp`) et (b) corps contenant `ZPSupportInfo` ;
diagnostics « holder :1400 + grep BIND/EADDRINUSE » ajoutés aux branches exit 3/4.
**Supervisor v2** `/tmp/noploop_waiter.sh` (background task `bycasucsh`, budget 2 h,
6 lances max) : garde d'intégrité stub (pas md5 — dérive saine par NOP), anti-rebond
(port libre ×2 sondages = 60 s, évite de grapper un redémarrage du serve), relance auto
de la boucle à chaque fenêtre libre, nettoyage des orphelins qemu après chaque loop,
exit 0 sur SERVED. Logs `/tmp/noploop_waiter.log` (+ copie `out/`). Relance manuelle :
`cd "<repo>" && SKIP_DUMMY=1 MAXIT=80 bash tools/nop_loop.sh`.

*Phase D (17:00→18:59) — résultat du supervisor v2 : record 7 EN PAUSE.* Supervisor
détecte :1400 LIBRE à 17:00:30 (2 sondages = anti-rebond OK) → loop #1. **ITER 1 = crash
`ret@0x10439b64`** → NOP de `bl 0x10439b60` (mot `0x488ed57d`, cible décodée **`0x105270dc`**
— site ADJACENT au `0x10439b70`/`_M_release` de record 6-7 ITER 1, même hotzone 43/44) ;
**ITER 2 = NO-CRASH mais NOT-SERVING** ; playbook QEMU_STRACE : `BIND(1410)=0` puis
`BIND(1400) = -1 EADDRINUSE (98)` (holder :1400 = `python3` serve du fil principal,
pid 1507137 à l'époque ; 1626968 depuis le redéploiement 18:49) → **mur réel de
contention de port, pas un crash app** (le processus ITER 2 « tourne » encore = état
post-bind-échoué, cf. §2) → loop terminée **rc=3** à 17:03:06. Ensuite :1400 jamais
libéré (serve tenu en LISTEN 1400/1443/1843 jusqu'à la fin) → supervisor **TIMEOUT 2 h
à 18:59:52, exit 3 = record 7 EN PAUSE** par conception (budget épuisé). Aucun orphelin
qemu résiduel ; binaire sysroot dérivé = wg13n1 + NOP@0x10439b60, snapshotté
**`anacapad.wg13n2.bak`** (md5 `50051c83…`, stub 10 mots intact vérifié, record json).
**Condition de reprise** : :1400 libre (serve du fil principal arrêté — ne jamais le
tuer soi-même) puis relance manuelle ci-dessus ; ne PAS relancer le supervisor en
boucle d'attente tant que le serve tient le port (2 h d'attente inutile + contention CPU
machine 2 cœurs).

**Verdict record 7 (final — état « en pause »)** : wrapguard13 (+1 ou 2 NOP) = anacapad
**bind, sert du HTTP réel et survit** jusqu'au premier épisode worker NOP-able ; la marche
record 6 (0x10439xxx…) reprend aux sites 1-3 (0x10439b70 puis 0x10439b60 NOPpés) ; le seul
mur externe est le **port hôte 1400** (QEMU user-mode transmet les bind → exclusion
mutuelle avec le serve du fil principal, structurel tant que le pairing LAN tourne). Sur
2 h de budget, une seule fenêtre libre exploitable (16:53, 90 s) + une fenêtre de 2
sondages (17:00) : le timing du fil principal (relances serve) dominateur. Trajectoire
inchangée : la boucle doit enchaîner les sites de la marche record 6 (ITER 1-18
historiques) — la famille logger toxique (0x109b88xx, record 6 ITER 21-22) étant
neutralisée par le stub au lieu de NOPs.

**Prochaines étapes après SERVED** :
1. Vérifier la stabilité : LISTEN 1400/1443/1843/1410, `curl /status`, `/status/zp`,
   survie > 5 min sans crash.
2. Recapturer les réponses protocole (`curl` + SOAP/GENA) → diff vs
   `fixtures/oracle_fw86/` → alimenter sonosvm.
3. Persister le binaire convergé (déjà fait par nop_loop dans donor0_jffs2) + md5 +
   liste des sites NOP (diff_nops.py vs pristine) dans `bin/` et ce document.
4. (Optionnel, diagnostic A1) cartographier le global 0x10dced86 et obtenir le PC du
   fault SIGBUS (gdbstub `tools/gdbstub/rsp.py` — `qemu -g` n'attend pas avant l'exécution ;
   ou recherche statique `addis rX,r0,0x10dc` + offset) — seulement si un état SIGBUS
   redevient pertinent.

**Sécurité LAN** : ens3 = LAN réel. ne jamais `ORACLE_MDNSD=1`. anacapad voit ens3 via
netlink/ioctl forwardé (bind 0.0.0.0 → écoute sur ens3 passivement) — fenêtre d'exposition
courte (processus meurt vite) ; mDNSd sauté = aucune annonce. Le dummy `/dev/shm/mdnsd` est
l'alternative sûre si dnssd doit connecter.

---

## 8. Artefacts persistés (hors /tmp)

- `/home/<user>/ghidra_work/anacapad/bin/` : candidats + backups (§1), dont
  `anacapad.donor0-193.bak` et `anacapad.13nop.bak` (base de reprise), **plus les
  wrapguard** : `anacapad.wrapguard.bak` (v3, md5 `8493d7accf1682196c5f01a08121ebd3`)
  et `anacapad.wrapguard13.bak` (v4 = v3 + 13-NOP, md5
  `1bc8e630c3123ada25f508dba62f5ff5`), chacun avec son `*.record.json` (mots du stub,
  chirurgie phdr, notes).
- `/home/<user>/ghidra_work/anacapad/out/A1r-strace.log` : strace complet A1 (1001 lignes,
  séquence syscall + SIGBUS si_addr=0x10dced86).
- `/home/<user>/ghidra_work/anacapad/out/donor0-193.bt` (796 o, SIGSEGV 0x7c5f6e6f, pile
  worker→épilogue) + `out/donor0-193.log` (tempête mutex ×9 + TrueplayAPI).
- `/home/<user>/ghidra_work/anacapad/out/bt_13nop_nodummy_842.txt` : BT du 13-NOP no-dummy
  (SIGSEGV si_addr=0, frames 0x10439b74→…→main) — carburant de la reprise.
- `out/noploop_record6.log` : log complet de la boucle record 6 (ITER 1→22, mort toxique
  0x109b8820). `out/v3_inasm_extract.txt` : extrait du log `-d in_asm` du run wrapguard v3
  (décodages QEMU du stub + TB du crash worker).
- `out/noploop_wg13_record7.log` : log record 7 phase A (ITER 1 NO-CRASH-BUT-NOT-SERVING →
  mur strace → exit 3 ; diagnostic complet §7 : BIND 1400 EADDRINUSE à cause de
  `sonosvm serve` du fil principal).
- `out/status_page_wg13_iter1.txt` : **vraie page Diagnostics `/status` servie par
  anacapad** sous wrapguard13 (record 7 ITER 1, 16:54, md5 `81b2ec16…`) — preuve que la
  stack HTTP bind/sert avant le crash worker ; identique à la fixture `status.xml`.
- `out/noploop_waiter.log` : timeline COMPLÈTE waiter v1 + supervisor v2 (16:11→18:59,
  persistée depuis /tmp — WAITER 23 lignes + SUPERVISOR 35 lignes).
- `out/bycasucsh_supervisor_v2.output` : sortie intégrale de la tâche background du
  supervisor v2 (lancement loop #1 17:00:30 → TIMEOUT 2 h 18:59:52, exit 3).
- `bin/anacapad.wg13n1.bak` (+ `.record.json`) : état sysroot après record 7 ITER 1 =
  wrapguard13 + NOP@0x10439b70 (`bl _M_release 0x100b2ce4`), md5 `a1dccd8e…`, stub intact.
- `bin/anacapad.wg13n2.bak` (+ `.record.json`) : état sysroot après loop #1 supervisor
  (ITER 1) = wg13n1 + NOP@0x10439b60 (`bl 0x105270dc`, mot orig `0x488ed57d`), md5
  `50051c83…`, stub intact vérifié (10 mots @ fichier `0xd185b0` = cave VA `0x10d285b0`).
- Décodeurs : `scripts/ppcdec.py` (imprime cible bl/bc = true+4), `scripts/dec_std.py`
  (encodage standard libc/ld.so — vérifié fonctionnel), `scripts/diff_nops.py` (diff NOP
  catégorisé, formule bl vérifiée).

---

## 9. wrapguard — concept, cave, chirurgie phdr

### 9.1 Concept

La famille de crashes logger (33-NOP « fnv1a 0xd0 », ITER 21 record 6, v2 §10) vient d'un
**nom de log invalide** (NULL ou pointeur poubelle `0xd0xxxxxx`) qui atteint
`get-or-create` (FUN_109b8788) puis `strHash` (PLT `0x10d26d44` → `0x0fe3b8b8` dans
libsonosminiutils, qui deref `lbz r10,0(r3)` immédiatement). Le site `bl 0x109b8820`
(appel strHash dans get-or-create) est **toxique à NOPper** (résultat requis → SIGSEGV sans
BT). **wrapguard** = patch chirurgical au **wrapper A** `FUN_109b5068` (entrée LOG
universelle, 7247 sites `bl`) : rediriger l'entrée vers un stub dans une cave, qui
**rejette en amont** les noms invalides (NULL, octet haut `0xd0`) en retournant NULL —
sans jamais appeler get-or-create/strHash. `bl 0x109b8820` reste INTACT (noms valides →
strHash OK → logger fonctionnel = visibilité protocole préservée).

Sécurité sémantique vérifiée : le motif LOG des call-sites est
`bl wrapperA; cmpwi cr7,r3,0; beq/bne cr7 skip; ...; bl logEmit` — **retourner NULL de
wrapper A est sûr** (le site saute le log). Disassembly complet du wrapper A (ppcdec) :
prologue `stwu/mflr r0/stw r29,r20(r1)/mr r29,r3` (r3=name, r4=niveau→r31), puis
`bl 0x109b4f7c` (r3=r29, r4=r31) → résultat r3 ; `lwz r9,4(r3)`/`lwz r4,0x24(r3)` ;
`mtlr r0` ; **tail-call `bctrl`** (virtuel slot sur l'objet résultat). **Reprise à
`0x109b506c` (après stwu) = sûre** : r9/r10 sont morts (r9 rechargé à 0x109b508c après
l'appel), le stub ne touche ni r0 ni LR.

### 9.2 La cave : gap `0x10d285b0`–`0x10d29000`

Entre la fin de `.plt` (`0x10d26174`+`0x243c` = `0x10d285b0`, NOBITS) et le début de
`.bss` (`0x10d29000`) : **0xA50 octets**, dans LOAD#2 RWE, **au-delà de la fin fichier
originale** (zero-fill au load). Preuve d'inutilisation (scan complet) : 0 pointeur de
données, 0 relocation, **0 branchement** sur 205 054 `bl` + 75 862 `b` + 223 137 `bc`
décodés (formule vraie, cf. §11). Attention piège : la région `0x10000181`–`0x100678a8`
(gros gap apparent) n'est PAS une cave — pleine de données dynlink vivantes
(.gnu.hash/.dynsym/.dynstr/.gnu.version/.rela.plt).

### 9.3 Chirurgie phdr (rendre la cave writable-fichier)

La cave étant zero-fill (pas de fichier), il faut **étendre LOAD#2** :
- `p_filesz` `0xbe90` → `0x100f0` (phdr offset `e_phoff+3*32+16` = `0xa4`) ;
- zéro-ficher l'ancienne queue de header fichier `0xd14378`–`0xd14a98` (elle mappe le
  début de `.sbss` — doit rester zéro) ;
- ajouter des zéros `0xd14a98`–`0xd185b0` (reste .sbss + région .plt) puis le stub à
  `0xd185b0` ; `p_memsz` inchangé (`0x37788`, fin `0x10d4fc70` > stub+40 ✓).
- **Vérifié indolore** : `.plt` devient file-backed (zéros) mais **ld.so le remplit
  quand même au load** (in_asm montre `0x10d26d44: b 0xfe3b8b8` exécuté = strHash
  joint ✓). Le stub s'exécute sans casser le dynamic linking.

### 9.4 Le stub (10 mots @ `0x10d285b0`, fichier `0xd185b0`)

```
+0  0x2f830000  cmpwi cr7,r3,0          ; nom NULL ?
+4  0x419e001c  beq cr7 -> +32          ; [S_FAIL]
+8  0x39400018  li r10,24
+12 0x7c695430  srw r9,r3,r10           ; r9 = hi(r3)  (layout QEMU, cf. §11.2 !)
+16 0x2f8900d0  cmpwi cr7,r9,0xd0       ; octet haut = 0xd0 (poubelle Opid) ?
+20 0x419e000c  beq cr7 -> +32          ; [S_FAIL]
+24 0x9421ffe0  stwu r1,-32(r1)         ; copie verbatim de l'entrée wrapper A
+28 0x4bc8caa0  b 0x109b506c            ; reprise wrapper A après stwu
+32 0x38600000  li r3,r0,0              ; [S_FAIL] return NULL
+36 0x4e800020  blr
```
Entrée patchée @ `0x109b5068` (fichier `0x9b5068`) : `0x9421ffe0` → `0x48373548`
(`b 0x10d285b0`, formule vraie). Encodages vérifiés par round-trip + **QEMU in_asm**.

Empirique (run v3) : le stub s'exécute, **S_FAIL jamais pris** (aucun nom NULL/0xd0 dans
ce flux) → tous les noms passent → le logger fonctionne → l'app progresse jusqu'au crash
worker connu (§5) = le wrapguard ne casse rien, il débloque juste la famille logger.

---

## 10. Historique wrapguard v1→v4

- **v1 — SIGILL @ `0x10d285ac`** : mot d'entrée encodé avec la convention ppcdec
  (`a+4+(LI<<2)`) → QEMU (formule vraie `va+signext(imm<<2)`, **sans +4**) décode la
  cible 4 octets plus tôt → tombe sur des zéros → SIGILL. Corrigé en v2 (entrée
  `0x48373548`). Leçon : **toujours revérifier un encodage avec QEMU in_asm**, jamais
  avec l'arithmétique mentale (récurrence d'erreurs hexa cette session : 10<<11 = 0x5000,
  décalages de cibles ±4, négatifs Python `&`).
- **v2 — SIGSEGV** : `0x7d235430` décodé par QEMU comme **`srw r3,r9,r10`** (INVERSÉ
  vs l'intention `srw r9,r3,r10`) → r3 (le nom) corrompu par `r9>>24` → wrapper A
  reprend avec r3 poubelle → get-or-create → strHash deref → SIGSEGV. Cause racine :
  **layout de champs X-form non standard pour XO=536 chez QEMU** (§11.2).
- **v3 (md5 `8493d7ac`)** : srw corrigé en `0x7c695430` → QEMU décode
  `srw r9,r3,r10` ✓ (in_asm vérifié). Résultat : **logger vivant** (TrueplayAPIFactory +
  dnssd_clientstub loggés), S_FAIL jamais pris, crash **worker connu** :
  `worker@0x10197xx (bl 0x10197bb4) → helper 0x10a5a104` — `lwz r9,0(r4)` sur r4
  corrompu (`lwz r4,-0x39f4(r28)` charge le mot `0x10d1c60c` = pointeur vers une chaîne
  typeinfo `St13basic_fstreamIwSt11char_traitsIwEE` dans .rodata — **des données texte
  déréférencées comme pointeur**, même signature que donor0 §5.1). **C'est la chaîne de
  crash documentée §5** — le 13-NOP historique la neutre en NOPpant `bl 0x10197bb4`.
  BT du run v3 (fichier `/jffs/backtrace`, handler app) : frames `0x100a3d58` (handler
  diag), `[0x3ffbd008]` (trampoline stable), `[0x407fde58]`, `0x10197bb8` (retour après
  le bl worker), `0x100b4f44 → 0x100a8eac → 0x100a51f4 → 0x100a5ce0 → 0x1009cb54 →
  0x10068470 (main)` — **chaîne historique reproduite à l'identique**.
- **v4 « wrapguard13 » (md5 `1bc8e630`)** = v3 + **les 13 sites du set historique
  13-NOP** (`f46f7933`, extraits par diff vs pristine : WORKER `0x10197bb4`, hotzone
  43/44 `0x10439184/98/b0/b8`, zone 59 `0x1059d134/90/d8/0x1059d250`, zone 662
  `0x1066225c/0x10662da8/0x10662db4/0x10662e4c`). premier run v4 : crash **sans BT** —
  cause identifiée : **socket périmée `/dev/shm/mdnsd`** (dummy tué mais fichier laissé)
  → dnssd `connect()` échoue en **ECONNREFUSED (errno 111)** au lieu de l'**ENOENT
  (errno 2)** = flux historique de convergence. **Leçon** : `rm -f /dev/shm/mdnsd` avant
  tout run no-dummy (nop_loop.sh le fait via `cleanup_dummy`).
- **Record 7** : run 16:02 = **conflit de port hôte** (BIND 1400 EADDRINUSE causé par
  `sonosvm serve` LAN du fil principal → exit(0) paradoxe) — le mur n'est pas l'app.
  Relancé via waiter dès port libre (16:53) : **ITER 1 = bind OK + `/status` servi pour
  de vrai + crash ret@0x10439b74 (`bl _M_release` @0x100b2ce4)** → NOP ; loop tuée par
  SIGTERM en ITER 2 (relance serve TLS par le fil principal) → orphelins qemu tués,
  binaire snapshotté `wg13n1` (md5 `a1dccd8e`). Supervisor v2 (2 h, garde stub,
  anti-rebond) relance la loop dès que :1400 est libre ; loop durcie (SERVED = holder
  qemu + `ZPSupportInfo`). **Supervisor v2 : loop #1 lancée 17:00:30 (fenêtre libre) →
  ITER 1 NOP 0x10439b60 (`bl 0x105270dc`) → ITER 2 no-crash mais BIND(1400) EADDRINUSE
  (holder = serve fil principal) → rc=3 à 17:03 ; :1400 jamais repris → TIMEOUT 2 h
  18:59:52 → RECORD 7 EN PAUSE**, binaire snapshotté `wg13n2` (md5 `50051c83`, 2 NOP
  hotzone 43/44). Détails §7 Phase D. (Le wrapper A stub et les NOP du loop ne se
  marchent pas dessus : stub en cave du segment RWX, NOP en .text.)

---

## 11. QEMU in_asm = vérité terrain (décodages + leçons)

Méthode : `qemu-ppc-static -d in_asm,int -D log` — le décodage QEMU **est** le sémantique
runtime. Outil de vérification unique fiable pour tout encodage maison (ppcdec a ses
conventions propres ; gdbstub ABANDONNÉ — cf. §11.4).

### 11.1 Formules de branchement (vérifiées vs in_asm)

- **cible vraie bl/b = `va + disp` — SANS +4** (ppcdec IMPRIME `true+4`). Deux formes
  équivalentes, à ne jamais mélanger : (a) **en place** —
  `disp = w & 0x03FFFFFC; si disp & 0x02000000: disp -= 0x04000000; cible = va + disp`
  (disp est DÉJÀ scalé ×4 ; c'est la forme de tous les scripts de scan : ppc_callers,
  hosts_callers, mat_dump, reg_census, reg_probe2/4) ; (b) **LI24** —
  `li = (w>>2) & 0xFFFFFF; si li & 0x800000: li -= 0x1000000; cible = va + (li << 2)`
  (diff_nops.py). **Piège découvert record 7 (22/12) : ne JAMAIS re-`<<2` la forme (a)** —
  mot `0x4bc79175` @ `0x10439b70` = `bl 0x100b2ce4` (`_M_release` ; ppcdec imprime
  `0x100b2ce8` = true+4, recoupé) ; un double décalage donne l'absurde `0x0f61e140`
  (hors binaire). (L'ancienne « preuve » `0x409e001c → va+0x1c` était un exemple `bc` —
  d'où l'erreur passé inaperçue.)
- `bc` : BD = `sx14((w>>2)&0x3FFF)`, cible = va+(BD<<2). **BO=12 → beq** (branch si CR
  vrai), **BO=4 → bne/bgt…** (branch si CR faux) — polarité confirmée in_asm
  (`0x409d0044` → `ble cr7`, `0x419e00xx` → `beq cr7`).

### 11.2 Layouts de champs QEMU (Décodages empiriques du run v2/v3)

| mot | décodage QEMU in_asm | leçon |
|---|---|---|
| `0x2f830000` | `cmpwi cr7,r3,0` | op11 : **reg = bits 11-15**, champ CR = bits 6-10 (28→cr7), EQ = bit 30 |
| `0x2b840004` | `cmplwi cr7,r4,4` | idem (L=bit 8) |
| `0x7d235430` | `srw r3,r9,r10` | **XO=536 : dest = bits 11-15, src1 = bits 6-10, src2 = bits 16-20 — INVERSÉ vs add** |
| `0x7fc0f214` | `add r30,r0,r30` | XO=266 : layout STANDARD (dest = bits 6-10) |
| `0x7c7c1b79` | `or r3,r28,r3` | **pas de point → ne set PAS CR** → le garde NULL de get-or-create (`or` + `beq` sur CR périmé) est CASSÉ sous QEMU |
| `0x4e800421` | `bctrl` | |
| `0x39400018` | `li r10,0x18` | addi rA,r0,imm affiché « li » |

**Règle operative** : pour XO=536 (srw) mettre dest dans bits 11-15 et src dans bits
6-10 → `srw r9,r3,r10` = `(31<<26)|(3<<21)|(9<<16)|(10<<11)|(536<<1)` = `0x7c695430`
(vérifié in_asm v3). Pour d'autres ops X-form (sraw XO=792, slw XO=26…) **toujours
vérifier par in_asm** avant usage — ne pas supposer.

### 11.3 .plt rempli au runtime

`.plt` (`0x10d26174`, NOBITS, zero-fill au load originnaire) est **rempli par ld.so au
démarrage** : in_asm montre `0x10d26d44: 4b114b74 b 0xfe3b8b8` (stub strHash →
libsonosminiutils) exécuté normalement — y compris avec le `.plt` file-backed (zéros)
de la chirurgie phdr v3/v4. Les zones `.plt` zero-fichées ne cassent pas le linking.

### 11.4 gdbstub ABANDONNÉ (définitif)

Probes (`tools/gdbstub/`) : `?` → T05 immédiat ; `c` → aucun stop breakpoint (timeouts
30 s) ; `g` → état mort (w96=0x3ffd7bb4) ; seul `m` lit la mémoire réelle. Le stub
gdb de ce build qemu est **unusable pour le tracing** → toute la diagnostic passe par
`-d in_asm,int`, le fichier `/jffs/backtrace` (handler app : couvre SIGSEGV/SIGIOT/SIGILL,
**pas SIGBUS** → BT vide sur BUS_ADRALN) et QEMU_STRACE. Ne plus investir dans rsp.py.

### 11.5 adresses runtime observées (cartographie partielle)

- `0x0ffcf000` = **libchkshim.so** (mmap au load, strace §3) → le stub syscall
  `kill` @ `0x0ffcf590` (`li r0,0x25; sc`) observé in_asm = forwarding du shim.
- `0x3ffbd000`/`0x3fffe834` = régions hautes (proches du cache ld.so `0x3ffa9000`) :
  stubs syscall (`li r0,0xac; sc` @ `0x3ffbd008` — trampoline « stable » déjà vu dans
  les BT §5.1/§10-v3) et trampolines `blrl`.
- `0xfe3b8b8` = strHash dans libsonosminiutils.so.1 (cible PLT `0x10d26d44`).
- Frames BT non-nommées `[0x3ffbd008]`, `[0x407fde58]` = trampolines/régions hautes
  (pas du .text app).

## 12. Annexe NAND (22/12) — zone config/app `0xD80000-0x317FFFF` : extraction + characterisation

Tâche user : Connect:Amp cassé (zone NAND corrompue), récupération d'un firmware propre de la
zone JFFS2 config/app (36 Mio) depuis le dump donateur, en vue de flash.

### 12.1 Inventaire des sources (tout dans `Connect_amp/`, gitignoré)

| Fichier | Taille | Rôle |
|---|---|---|
| `fwdump/donor_mtd0.bin` | 64 Mio (md5 `2125742c…`) | dump complet donateur sain (07/11 11:00) — **source d'extraction** |
| `fwdump/bricked_mtd0_64MB.bin` | 64 Mio (md5 `536e31c5…`) | dump appareil cassé (07/11 17:31) |
| `fwdump/transplant_fixed.bin` | 64 Mio (md5 `13bcb2a9…`) | image transplant 07/11 18:22 — **zone identique au donateur (vérifié octet pour octet)** |
| `part_table.bin` | 16 Kio (md5 `3f50407e…`) | table de partitions @`0x4000` (magic `653503e4`) |
| `part_system.bin` | `0xD40000` o (md5 `160df044…`) | boot image `0x40000-0xD80000` (GUARD0+Kernel0+GUARD1+Rootfs0+GUARD2 `0xD70000-0xD7C000`) |
| `donor_sh.uImage` | 1 593 000 o (md5 `187b259b…`) | noyau recovery bootargs patchés (`root=/dev/mtdblock3 init=/bin/sh`) |
| `fwdump/jffs_zone_donor.bin` | 36 Mio (**md5 `1baf4ada8a110e4de3bee29bc86ba0fe`**, sha256 `1e4ca5d8…`, mode 600) | **zone extraite** (`dd bs=4096 skip=3456 count=9216` depuis donor_mtd0) |

### 12.2 Layout de la zone (dump donateur)

- 30 runs non-FF (64 KiB) sur 576 blocs ; amas denses : `0x1440000-0x17b0000` (92 %),
  `0x18f0000-0x1c80000` (96 %), `0x22e0000-0x2560000` (88 %) ; reste épars (24-55 %).
- La zone commence en FF @`0xD80000` ; GUARD « # NAND GUARD V1 # » @`0x3180000-0x318C000`
  (début banque S1) ; GUARD amont @`0xD70000-0xD7C000` **dans part_system.bin**.
- Dump = **data area seule** (U-Boot `nand read` saute l'OOB) → tout métadonnée OOB propriétaire
  (séquences `0x7419`) n'est pas dans le dump.

### 12.3 Format : PAS du JFFS2 standard (correction importante)

- Scan intégral : **0** magic JFFS2 32-bit `19 85 03 13` ; le couple `19 85` apparaît 7 790 fois
  (en-têtes `1985e001`/`1985e002`), 7 689 avec totlen plausible, mais **0/7 689 ne passent pas
  le hdr_crc** (CRC32 JFFS2 standard, testé sur 8 et 12 octets + variantes totlen) → ce ne sont
  pas des nœuds JFFS2 valides. `tools/jffs2_extract.py` → « nodes scanned: 0 » sur la zone.
- Champs records (donateur vs bloc survivant cassé @`0x2350000`) :
  `[1985e002][totlen][w2 inconnu][w3][w4][mode][00000000][taille?]` — le mot 5 est un **mode
  inode** (`0x81ed`=S_IFREG|0755, `0x8180`=0600, `0x81a4`=0644, `0x81ff`=0777) → enregistrements
  d'inodes façon JFFS2 mais **variante Sonos** (nodetype `e0xx` non standard, CRC non standard).
- Contenu récupérable : **5 525 flux zlib** (~18,8 Mio décompressés, records majoritairement de
  4 096 o) ; 3 flux XML `sonos-key-and-cert` = cert PÉRIMÉ tronqué ×2 (`<OLD_CERT_SERIAL>`, @zone
  `0xff3b48`/`0x132bc50`) + **cert courant VALIDE** `<CERT_SERIAL>` (@zone `0x1f7caa4` = abs
  `0x2cfcaa4`, cohérent avec DEVICE_CERT.md §3.2) ; 16 flux citant `anacapad` ; 4 flux débutant
  ELF (binaire app présent, découpé/compressé).
- `donor_jffs2/` (arbres 22/12 00:03) = extraction par **scan zlib brut** (pas parsing JFFS2) ;
  contient un artefact `dropout_triggered.xml` de 4,29 Gio **sparse** (376 blocs disque) + le
  cert périmé tronqué (§3.1 DEVICE_CERT.md). Le cert courant est dans `cert_recovered/` (600).

### 12.4 État de l'appareil cassé (dump 07/11) — correction

La zone cassée n'est pas « tout FF » : **8 blocs de records survivent** @`0x2340000-0x2ad0000`
(mêmes en-têtes `1985e002`), 9/576 blocs non-FF au total ; GUARD amont `0xD70000` et aval
`0x3180000` effacés (FF) ; kernel @`0x50000` = garbage. La récupération passe donc par le
dump donateur, pas par l'appareil cassé.

### 12.5 Flash — procédure et avertissements (non exécutable depuis cette machine)

Aucune interface de flash physique ici (il faut la console U-Boot série + TFTP de l'appareil,
outillage : `Connect_amp/tftp_server.py`, `connApp_u-boot_dumper_working.bin`).

1. **Chemin prouvé (guide unbrick)** : U-Boot TFTP `part_table.bin`→`0x4000`,
   `part_system.bin`→`0x40000` (resture les GUARD amont) ; TFTP boot `donor_sh.uImage`
   (recovery `init=/bin/sh`) ; shell live → **`upgrade http://update-firmware.sonos.com/firmware/Prod/JFFS_Static_Link/connectx.upd`**
   qui recrée la zone « proprement » (libflash.so.1, OOB `0x7419` officiel, déploie anacapad
   dans `/jffs/app/install/bin/`) → autoboot autonome.
   - Réserve : les sections .upd 86.11-82170 archivées (`data/raw/*.json`) = preinstall/kernel/
     rootfs/device-payload — **pas de section zone JFFS** ; la recréation est côté appareil
     (ou `connectx.upd` ≠ .upd archivés). URL CDN potentiellement morte pour du vieux firmware.
2. **Écriture brute de la zone** (`jffs_zone_donor.bin` → `0xD80000`) : déconseillée sans
   précaution — `nand write` U-Boot ne calcule pas l'OOB propriétaire vérifié par nandboot ;
   ne pas toucher aux GUARD `0xD70000-0xD7C000` / `0x3180000-0x318C000` ; format de zone non
   JFFS2 standard (§12.3) → risque que le driver JFFS2 de l'appareil ne la monte pas telle quelle.
3. **Identité** : la zone porte l'identité donateur (cert `CN=020000000001`, serial
   `02-00-00-00-00-01-G`, hhid, config). Si l'appareil cassé EST le donateur → restauration de
   sa propre identité (correct). Si c'est un autre appareil → il démarrera comme donateur
   (**conflit d'identité** avec l'émulation sonosvm sur le LAN, `RINCON_02000000000101400`
   @192.0.2.43, pairing app officielle en cours — NE PAS connecter l'appareil restauré au
   même LAN sans arbitrage user).