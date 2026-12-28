# `libhwmessagelib.so.1` — bus de messages matériel Sonos (analyse statique)

> Reverse engineering autorisé d'un firmware extrait du propre appareil Sonos de l'utilisateur.
> Analyse **100 % statique** : aucun code guest exécuté, aucune réseau. Scripts d'analyse dans
> `/tmp/hwlib_analysis/` (`parse_so.py`, `extract_tables.py`), exécutés avec `python3 -I`, chemins passés en arguments.
> Cible : `<repo>/extract/rootfs86/lib/libhwmessagelib.so.1` (donnée non fiable, jamais exécutée).

---

## 0. Identification et méthodologie

| Élément | Valeur |
|---|---|
| Format | ELF 32-bit **MSB** PowerPC, shared object, **stripped** |
| Taille | 67 008 octets |
| Toolchain | `GCC: (crosstool-NG crosstool-ng-1.22.0 - allen.antony@sonos.com) 5.2.0` (section `.comment`) |
| Debuglink | `.gnu_debuglink` → `libhwmessagelib.so.1`, CRC `d3451354` (symboles non fournis) |
| Dépendances (`DT_NEEDED`) | `libnl-3.so.200`, `libnl-genl-3.so.200`, `libc.so.6` → **Generic Netlink** via libnl |
| Raison d'être | File d'attente d'événements matériel (**HWEVTQ** = *Hardware EVent Queue*) exposée comme famille **Generic Netlink**, à laquelle les démons (anacapad) s'abonnent en multidiffusion pour recevoir les événements bas niveau (boutons, capteurs, audio, batterie, température…). |

**Méthodologie d'extraction des tables.** L'hôte ne dispose ni de `capstone`, ni de `pyelftools`, ni d'`objdump` PowerPC
(`objdump` est x86-only ici), ni de réseau pour les installer. L'attribution enum → chaînes a donc été obtenue **sans
désassemblage complet**, de façon déterministe :

1. Parsing ELF32 maison (`struct`) : sections, `.dynsym`, `.rela.dyn`, `.rela.plt`, `.dynamic`, chaînes `.rodata`/`.dynstr`.
2. Les fonctions `enumStr_*` / `enumStrFxd_*` sont des **tables de saut** PPC PIC. Le linker les décrit par des runs de
   relocs `R_PPC_RELATIVE` (type 22) dans `.rela.dyn` ; chaque slot `.got2` pointe vers la chaîne C de l'enum.
3. `extract_tables.py` relit chaque run `.got2` (plages d'adresses connues), résout l'addend d'une reloc `R_PPC_RELATIVE`
   en adresse cible, puis **lit la chaîne C à cette vaddr** (convention `v2o` : `v < 0x5a0c → v` ; `0x1fa50 ≤ v < 0x21000 → v-0x10000`).
   → mapping **indice → chaîne exact**, fusion de queue (*tail merging*) gérée implicitement.
4. Validation croisée : les 222 mots des 4 tables de saut `.rodata` (cibles PC-relatives) retombent tous dans les plages
   des 4 fonctions `enumStr`. Attributions **certaines** (pas d'adjacence heuristique).

Les valeurs numériques retournées par les getters `multicast_group_*` et la politique `nla` exacte restent des
**questions ouvertes** (§5) : elles dépendent d'une base registre `r30` non repliée statiquement.

---

## 1. Tableau des symboles

### 1.1 Comptage réel (rectification du « 61 »)

`.dynsym` contient **71 entrées**. Le « 61 fonctions » de l'énoncé correspond au **nombre total de symbols de type
`FUNC`** (définies **+** importées), pas aux seules fonctions exportées :

| Catégorie | Nombre | Détail |
|---|---:|---|
| `FUNC` **définies** (exportées) | **29** | 27 fonctions API réelles + `_init` + `_fini` |
| `FUNC` **importées** (UND) | **32** | imports libnl / libc |
| **Total `FUNC`** | **61** | ← le « 61 » de l'énoncé |
| `OBJECT` défini | 1 | `hwevtq_mcgrp_names` |
| `NOTYPE` marqueurs | 3 | `__bss_start`, `_edata`, `_end` |
| `NOTYPE` faibles (UND) | 5 | `__gmon_start__`, `_ITM_deregisterTMCloneTable`, `_ITM_registerTMCloneTable`, `__cxa_finalize`, `_Jv_RegisterClasses` |

→ **27 fonctions API exportées** (+ `_init`/`_fini`). Le reste sont des imports.

### 1.2 Fonctions exportées (27) — nom, adresse, taille, rôle inféré

| Symbole | Adresse | Taille (o) | Rôle inféré |
|---|---|---:|---|
| `hwmessagelib_connection_init` | `0x2ab0` | 944 | Ouvre un socket netlink, se connecte (`genl_connect`), résout la famille (`genl_ctrl_resolve`), rejoint les groupes multicast ; journalise `nlS/familyId/traceLevel`. |
| `hwmessagelib_connection_destroy` | `0x2e64` | 152 | Libère le socket (`nl_socket_free`), journalise `nlS/familyId/traceLevel`. |
| `hwmessagelib_connection_forceUninitializedState` | `0x2efc` | 32 | Remet la connexion en état « non initialisée » (reset interne). |
| `hwmessagelib_connection_getReadFD` | `0x2f1c` | 8 | Renvoie le descripteur de lecture du socket (`nl_socket_get_fd`) — pour `select`/`poll` par l'appelant. |
| `hwmessagelib_connection_readNextMsg` | `0x33d0` | 1380 | Boucle de réception : `recvmsg`, validation en-tête, dispatch `NLMSG_DONE/NOOP/OVERRUN/ERROR`, sinon parsing. |
| `hwmessagelib_parseRawNetlinkMessage` | `0x2f28` | 1188 | Décode un message brut : `genlmsg_data` → `nla_parse` (politique) → extraction source/info/timestamp → `IS_VALID_HWEVENT`. |
| `hwmessagelib_connection_sendMsgToKernel` | `0x3938` | 476 | Envoi vers le noyau : `nlmsg_alloc` → `genlmsg_put` → `nla_put_string` → `nl_send_auto` → `nlmsg_free`. |
| `hwmessagelib_hwevtq_policy_get` | `0x3b18` | 56 | Renvoie le pointeur de politique `nla_policy` (données `.data` §3.5). |
| `enumStr_HWEVTQ_EventInfo` | `0x3b54` | 488 | Table de saut → nom lisible de `HWEVTQ_EventInfo`. |
| `enumStrFxd_HWEVTQ_EventInfo` | `0x3d40` | 488 | Idem, format « fixe » (6 car., abréviations). |
| `enumStr_HWEVTQ_EventSource` | `0x3f2c` | 584 | Table de saut → nom lisible de `HWEVTQ_EventSource`. |
| `enumStrFxd_HWEVTQ_EventSource` | `0x4178` | 584 | Idem, format fixe. |
| `enumStr_hwmessage_messageType` | `0x43c4` | 180 | Table de saut → nom de `hwmessage_messageType`. |
| `enumStrFxd_hwmessage_messageType` | `0x447c` | 180 | Idem, format fixe. |
| `enumStr_hwmessage_multicastGroupAddFailure` | `0x2940` | 180 | Table de saut → nom de `hwmessage_multicastGroupAddFailure`. |
| `enumStrFxd_hwmessage_multicastGroupAddFailure` | `0x29f8` | 180 | Idem, format fixe. |
| `hwmessagelib_multicast_group_AUDIO` | `0x26ac` | 56 | Getter → identifiant du groupe `hwevtq_audio`. |
| `hwmessagelib_multicast_group_BATTERY` | `0x26e8` | 56 | Getter → `hwevtq_battery`. |
| `hwmessagelib_multicast_group_BUTTON` | `0x2724` | 56 | Getter → `hwevtq_button`. |
| `hwmessagelib_multicast_group_BUTTON_POWER` | `0x2760` | 56 | Getter → `hwevtq_btnpwr`. |
| `hwmessagelib_multicast_group_CAPZONE` | `0x279c` | 56 | Getter → `hwevtq_capzone` (capteur capacitif). |
| `hwmessagelib_multicast_group_HT` | `0x27d8` | 56 | Getter → `hwevtq_ht` (Home Theater). |
| `hwmessagelib_multicast_group_LED` | `0x2814` | 56 | Getter → `hwevtq_led`. |
| `hwmessagelib_multicast_group_SENSOR` | `0x2850` | 56 | Getter → `hwevtq_sensor`. |
| `hwmessagelib_multicast_group_TEMP` | `0x288c` | 56 | Getter → `hwevtq_temp` (température). |
| `hwmessagelib_multicast_group_WAKEUP` | `0x28c8` | 56 | Getter → `hwevtq_wakeup` (réveil). |
| `hwmessagelib_multicast_group_SWITCH` | `0x2904` | 56 | Getter → `hwevtq_switch`. |

> Les 11 getters font tous 56 o et chargent une constante via `lwz r3, off(r30)` ; la valeur numérique exacte dépend de
> la base `r30` (question ouverte §5). L'ordre des adresses suit l'ordre logique des groupes.

### 1.3 Données et marqueurs exportés

| Symbole | Adresse | Taille | Type | Rôle |
|---|---|---:|---|---|
| `hwevtq_mcgrp_names` | `0x20030` | 48 | `OBJECT` | Table de **12 pointeurs** `char*` vers les noms de groupes (§2.5). |
| `_init` / `_fini` | — | — | `FUNC` | init/fini standard (PASD2). |
| `__bss_start`, `_edata`, `_end` | — | — | `NOTYPE` | Marqueurs de section. |

### 1.4 Imports notables (32 `FUNC` UND) — regroupés

| Groupe libnl/système | Symboles |
|---|---|
| Socket netlink | `nl_socket_alloc`, `nl_socket_free`, `nl_socket_get_fd`, `nl_socket_add_membership`, `nl_socket_disable_seq_check`, `nl_socket_disable_auto_ack`, `nl_socket_get_msg_buf_size` |
| Contrôleur générique | `genl_connect`, `genl_ctrl_resolve`, `genl_ctrl_resolve_grp` |
| Construction/lecture msg | `nlmsg_alloc`, `nlmsg_free`, `nlmsg_ok`, `nlmsg_data`, `nlmsg_valid_hdr`, `genlmsg_put`, `genlmsg_hdr`, `genlmsg_data`, `genlmsg_len`, `genlmsg_valid_hdr`, `nl_send_auto`, `recvmsg` |
| Attributs (nla) | `nla_parse`, `nla_put_string`, `nla_get_u16`, `nla_get_u64` |
| libc / horloge | `clock_gettime`, `usleep`, `__errno_location`, `__vsnprintf_chk`, `__snprintf_chk` |

---

## 2. Tables de chaînes d'énumération (verbatim)

Convention : `idx` = indice de l'énumération ; `<SENTINEL>` = valeur inconnue/fin de table ; `<PLACEHOLDER>` =
entrée de remplissage. Les variantes **`Fxd`** (« fixe ») tronquent/aérobent les noms pour tenir en 6 caractères.
Les grandes tables sont listées **une entrée par ligne** (indice → chaîne) pour garantir le verbatim.

### 2.1 `hwmessage_multicastGroupAddFailure`

| idx | `enumStr` (lisible) | `enumStrFxd` (6 car.) |
|---:|---|---|
| 0 | `SUCCESS` | `SUCESS` *(sic — faute d'origine, un « C » manquant)* |
| 1 | `EARLY_FAILURE` | `E_FAIL` |
| 2 | `FAILED_TO_RESOLVE` | `F_TO_R` |
| 3 | `ADD_MEMBERSHIP_FAILURE` | `A_FAIL` |
| 4 | `UNKNOWN_hwmessage_multicastGroupAddFailure` `<SENTINEL>` | `U_MGAF` `<SENTINEL>` |

Sémantique : code de résultat de l'ajout d'un groupe multicast (`connection_init`). `0` = succès, `1..3` = échecs
(démarrage anticipé / résolution famille / `add_membership`), sentinelle = inconnu.

### 2.2 `HWEVTQ_EventInfo` — nature de l'événement

**`enumStr_HWEVTQ_EventInfo`** — 51 entrées (indices 0–50) :

```
 0  NO_EVENT              17  VERTICAL_WALL          34  UPDATE              48  MOVE_RIGHT
 1  PRESSED               18  VERTICAL_LEFT_WALL    35  MOTION_DETECTED      49  '#'                <PLACEHOLDER>
 2  RELEASED              19  VERTICAL_RIGHT_WALL   36  MOTION_SETTLED       50  UNKNOWN_HWEVTQ_EventInfo <SENTINEL>
 3  REPEATED              20  FACEDOWN              37  HW_FAULT
 4  CONNECTED             21  INVERTED              38  WAKEUP
 5  DISCONNECTED          22  INVALID               39  ON_BATTERY
 6  SWIPED                23  QUEUE_OVERRUN         40  ON_CHARGER
 7  HORIZONTAL            24  TIMEOUT               41  LOW_BATTERY
 8  TABLE                 25  CLIP                  42  CRIT_BATTERY
 9  VERTICAL              26  HW_ERROR              43  ALARM
10  VERTICAL_LEFT         27  HW_OK                 44  INVALID_CHARGER
11  VERTICAL_RIGHT        28  TEMP_WARNING          45  SWITCH_ON
12  WALL_ABOVE            29  TEMP_FAULT            46  SWITCH_OFF
13  WALL_BELOW            30  TEMP_OK               47  MOVE_LEFT
14  HORIZONTAL_WALL       31  AMP_HI_RAIL
15  HORIZONTAL_LEFT       32  AMP_LO_RAIL
16  HORIZONTAL_RIGHT      33  AMP_OFF
```

**`enumStrFxd_HWEVTQ_EventInfo`** — 48 entrées (indices 0–47) :

```
 0  NO_EVT        12  O_WL_B      24  _CLIP_      36  ON_BAT      45  MRIGHT
 1  PRESSD        13  O_H_WL      25  HW_ERR      37  ON_CHG      46  '######'   <PLACEHOLDER>
 2  RELESD        14  O_HZ_L      26  HW_OK_      38  LOWBAT      47  U_HWEI     <SENTINEL>
 3  REPEAT        15  O_HZ_R      27  T_WARN      39  CRTBAT
 4  CONNCT        16  O_V_WL      28  T_FALT      40  ALARM_
 5  DISCNN        17  V_VLWL      29  T_OK__      41  INVCHG
 6  O_HRZN        18  V_VRWL      30  AMP_HR      42  SW_ON_
 7  O_TABL        19  O_FDWN      31  AMP_LR      43  SW_OFF
 8  O_VIRT        20  O_INVR      32  AMP_OF      44  M_LEFT
 9  O_VRTL        21  O_INVA      33  MOTDET
10  O_VRTR        22  Q_OVRN      34  MOTSET
11  O_WL_A        23  TIME_O      35  HW_FLT
```

> **Omissions `Fxd` (confirmées par mapping sémantique des abréviations)** : la version pleine compte 49 valeurs
> nommées (0–48) + placeholder + sentinelle ; la version `Fxd` compte 46 valeurs nommées (0–45) + placeholder +
> sentinelle. Les **3 valeurs absentes** du `Fxd` sont : **`SWIPED`** (pleine idx 6), **`UPDATE`** (pleine idx 34),
> **`WAKEUP`** (pleine idx 38). Ex. : `O_HRZN` (Fxd 6) ↔ `HORIZONTAL` (pleine 7) donc `SWIPED` sauté ; `AMP_OF`
> (Fxd 32) ↔ `AMP_OFF` (pleine 33) puis `MOTDET` (Fxd 33) ↔ `MOTION_DETECTED` (pleine 35) donc `UPDATE` sauté ;
> `HW_FLT` (Fxd 35) ↔ `HW_FAULT` (pleine 37) puis `ON_BAT` (Fxd 36) ↔ `ON_BATTERY` (pleine 39) donc `WAKEUP` sauté.
> Placeholder `[46] = '######'`, sentinelle `[47] = U_HWEI`.

### 2.3 `HWEVTQ_EventSource` — source de l'événement

**`enumStr_HWEVTQ_EventSource`** — 62 entrées (indices 0–61) :

```
 0  NO_SOURCE             21  DAC                   42  MICMUTE_SWITCH        61  UNKNOWN_HWEVTQ_EventSource <SENTINEL>
 1  AMP                   22  ADC                   43  LEAN_UI_JOIN
 2  LEDS                  23  CPU                   44  LEAN_UI_OPENAP_DIAG
 3  IR                    24  SOC                   45  LEAN_UI_PREV       (queue-merged : 'IR'@0x5870, 'BATTERY'@0x5364,
 4  HEADPHONE             25  SONGLE                46  LEAN_UI_NEXT          'CHARGER'@0x538c = suffixes de
 5  SUBWOOFER             26  POWER                 47  LEAN_UI_SLIDER        chaînes plus longues voisines)
 6  ORIENTATION           27  AVTRIGGER             48  SCI_BOARD
 7  BUTTON_PLAYPAUSE      28  LIGHT_SENSOR          49  PSOC
 8  BUTTON_VOL_UP         29  LINEOUT               50  CEC
 9  BUTTON_VOL_DN         30  SPDIF_OUT             51  UART
10  BUTTON_JOIN           31  HDMI                  52  PMU
11  BUTTON_MODE           32  BANANA_PLUG           53  MCU1_AMP_L
12  BUTTON_POWER          33  NFC                   54  MCU1_AMP_R
13  BUTTON_MICMUTE        34  MOTION_DETECTOR       55  MCU2_AMP_L
14  BUTTON_PAIRING        35  BLE                   56  MCU2_AMP_R
15  CAPZONEA              36  WIFI                  57  MCU3_AMP_L
16  CAPZONEB              37  LAN                   58  MCU3_AMP_R
17  CAPZONEC              38  BATTERY               59  MCU4_AMP_L
18  CAPZONEM              39  CHARGER               60  MCU4_AMP_R
19  CAPZONECAT            40  RTC
20  LINEIN                41  FUEL_GAUGE
```

> **Notes :** (a) **fusion de queue** — `IR` (idx 3), `BATTERY` (idx 37) et `CHARGER` (idx 39) sont des **suffixes** de
> chaînes plus longues voisines (le linker les a stockés comme pointeurs intra-chaîne : `IR`@`0x5870`, `BATTERY`@`0x5364`,
> `CHARGER`@`0x538c`) ; ce sont de vraies valeurs d'enum, pas des artefacts. (b) 61 valeurs nommées (0–60) + sentinelle (61).

**`enumStrFxd_HWEVTQ_EventSource`** — 54 entrées (indices 0–53) :

```
 0  NO_SRC       14  B_PAIR     28  SPDIFO     42  L_PREV
 1  _AMP__       15  CAPZNA     29  _HDMI_     43  L_NEXT
 2  _LEDS_       16  CAPZNB     30  BNNAPL     44  L_SLDR
 3  __IR__       17  CAPZNC     31  __NFC_     45  MCU1AL
 4  HEADPH       18  CAPZNM     32  _BLE__     46  MCU1AR
 5  SUBWFR       19  CAPZCT     33  _WIFI_     47  MCU2AL
 6  ORIENT       20  _DAC__     34  _LAN__     48  MCU2AR
 7  B_PYPS       21  _ADC__     35  BATTRY     49  MCU3AL
 8  B_VLUP       22  _CPU__     36  CHARGR     50  MCU3AR
 9  B_VLDN       23  _SOC__     37  _RTC__     51  MCU4AL
10  B_JOIN       24  POWER_     38  FLGAUG     52  MCU4AR
11  B_MODE       25  AVTRGR     39  MICSWI     53  U_HWES  <SENTINEL>
12  B_POWR       26  LT_SEN     40  LUI_JN
13  B_MICM       27  LINEOT     41  LUI_OD
```

> **Omissions `Fxd` (confirmées par mapping sémantique)** : la version pleine compte 61 valeurs nommées (0–60) ;
> la version `Fxd` compte 53 valeurs nommées (0–52). Les **8 valeurs absentes** du `Fxd` sont : **`LINEIN`** (pleine 20),
> **`SONGLE`** (pleine 25), **`MOTION_DETECTOR`** (pleine 34), **`SCI_BOARD`** (pleine 48), **`PSOC`** (pleine 49),
> **`CEC`** (pleine 50), **`UART`** (pleine 51), **`PMU`** (pleine 52). Ex. : `_DAC__` (Fxd 20) ↔ `DAC` (pleine 21)
> donc `LINEIN` sauté ; `POWER_` (Fxd 24) ↔ `POWER` (pleine 26) donc `SONGLE` sauté ; `__NFC_` (Fxd 31) ↔ `NFC`
> (pleine 33) puis `_BLE__` (Fxd 32) ↔ `BLE` (pleine 35) donc `MOTION_DETECTOR` sauté ; `L_SLDR` (Fxd 44) ↔
> `LEAN_UI_SLIDER` (pleine 47) puis `MCU1AL` (Fxd 45) ↔ `MCU1_AMP_L` (pleine 53) donc `SCI_BOARD`/`PSOC`/`CEC`/`UART`/`PMU` sautés.
> Sentinelle `[53] = U_HWES`.

### 2.4 `hwmessage_messageType` — type de message applicatif

| idx | `enumStr` | `enumStrFxd` |
|---:|---|---|
| 0 | `NOOP` | `_NOOP_` |
| 1 | `OVERFLOW` | `OVRFLW` |
| 2 | `EVENT` | `EVENT_` |
| 3 | `UNKNOWN_hwmessage_messageType` `<SENTINEL>` | `U_HWMT` `<SENTINEL>` |

Sémantique : type de charge utile du bus. `EVENT` = un événement matériel ; `OVERFLOW` = file d'événements saturée
(correspond à `QUEUE_OVERRUN` côté `EventInfo` et au message `NLMSG_OVERRUN`) ; `NOOP` = sans opération.

### 2.5 `hwevtq_mcgrp_names` — noms des groupes multicast (table exportée, 12 entrées)

Table de pointeurs `OBJECT` @ `0x20030` (48 o = 12 × 4). Chaque entrée pointe vers une chaîne `.rodata` :

| idx | nom de groupe | vaddr chaîne | Groupe Sonos |
|---:|---|---|---|
| 0 | `reserved` | `0x4dd4` | réservée (id 0 inutilisé) |
| 1 | `hwevtq_audio` | `0x4768` | AUDIO |
| 2 | `hwevtq_battery` | `0x4778` | BATTERY |
| 3 | `hwevtq_button` | `0x4788` | BUTTON |
| 4 | `hwevtq_btnpwr` | `0x4798` | BUTTON_POWER |
| 5 | `hwevtq_capzone` | `0x47a8` | CAPZONE (capteur capacitif) |
| 6 | `hwevtq_ht` | `0x47b8` | HT (Home Theater) |
| 7 | `hwevtq_led` | `0x47c4` | LED |
| 8 | `hwevtq_sensor` | `0x47d0` | SENSOR |
| 9 | `hwevtq_temp` | `0x47e0` | TEMP (température) |
| 10 | `hwevtq_wakeup` | `0x47ec` | WAKEUP (réveil) |
| 11 | `hwevtq_switch` | `0x47fc` | SWITCH |

> L'index dans cette table correspond très vraisemblablement à l'identifiant de groupe renvoyé par le getter
> `hwmessagelib_multicast_group_*` homonyme (id 1 = AUDIO … id 11 = SWITCH ; id 0 = `reserved`). **Valeurs numériques
> exactes non repliées** (question ouverte §5).

---

## 3. Observations NETLINK (Generic Netlink via libnl)

### 3.1 Famille et groupes

- **Nom de famille** : la chaîne **`HW_EVQ`** (`.rodata` @ `0x48e8`) est référencée par le slot `.got2` `0x1fb18`
  (reloc `R_PPC_RELATIVE`), positionné immédiatement avant le message d'erreur
  `'ERROR: genl_ctrl_resolve(%s) failed [%d]'` (`0x48f0`) dans `connection_init`. → **`HW_EVQ` est le nom de famille
  Generic Netlink** passé à `genl_ctrl_resolve` (et journalisé en cas d'échec). *Convention famille/groupe exacte
  (préfixe `hwevtq_` vs famille `HW_EVQ`) : inférée, à confirmer (§5).*
- **Groupes multicast** : les 11 noms `hwevtq_*` (§2.5) sont passés à `genl_ctrl_resolve_grp` puis
  `nl_socket_add_membership`. Journal : `'hwmessagelib_connection_init(%s) %s == %d added to nlS:%d rT:%d'` (`0x49cc`).
- **Échec d'ajout** : codé par `hwmessage_multicastGroupAddFailure` (§2.1), consommé par anacapad via
  `enumStr_hwmessage_multicastGroupAddFailure`.

### 3.2 Cycle de vie du socket (flux inféré depuis imports + chaînes)

```
connection_init(label, ...)
  ├─ nl_socket_alloc → nl_socket_disable_seq_check → nl_socket_disable_auto_ack
  ├─ genl_connect(nl_sock)                         [err: 'ERROR: genl_connect() failed [%d]']
  ├─ genl_ctrl_resolve(nl_sock, "HW_EVQ") → familyId
  │                                                 [err: 'ERROR: genl_ctrl_resolve(%s) failed [%d]']
  │                                                 [log: '...connection_init(%s) nlS:%d familyId:%d traceLevel:%d']
  └─ pour chaque groupe g (hwevtq_mcgrp_names[1..11]) :
        genl_ctrl_resolve_grp(nl_sock, <famille>, g) → grpId
        nl_socket_add_membership(nl_sock, grpId)    [err: 'ERROR: NetLink multicastGrp init failure [%s] %s' côté anacapad]
                                                     [log: '...%s == %d added to nlS:%d rT:%d']

getReadFD(conn) → nl_socket_get_fd(conn->nl_sock)   // l'appelant fait select/poll sur ce FD

readNextMsg(conn, ...)
  ├─ recvmsg(...)                                   [err: 'ERROR: recvmsg() failed [%d]' / '... on too big msg [%d]']
  ├─ log 'RCV len:%d type:0x%04X flags:0x%04X seq:%d pid:%d'  (+ 'recvmsg BEG' / 'recvmsg END - %d mL:%zd')
  ├─ nlmsg_ok / nlmsg_valid_hdr / genlmsg_valid_hdr / genlmsg_hdr / genlmsg_len / genlmsg_data
  ├─ dispatch par type : NLMSG_DONE (non supporté), NLMSG_NOOP, NLMSG_OVERRUN, NLMSG_ERROR
  └─ sinon → parseRawNetlinkMessage(msg, ...)

sendMsgToKernel(conn, ...)
  ├─ nlmsg_alloc → genlmsg_put → nla_put_string → nl_send_auto → nlmsg_free
  └─ [err: 'ERROR: genlmsg_put() failed [%d]' / 'ERROR: nla_put_string() failed [%d]']

destroy(conn) → nl_socket_free ; forceUninitializedState(conn) → reset état interne
```

### 3.3 Décodage d'un message (`parseRawNetlinkMessage`)

- `genlmsg_data` → **`nla_parse`** avec la politique renvoyée par `hwevtq_policy_get` (§3.5)
  [err : `'ERROR: nla_parse() failed [%d]'`, `'WARNING: unexpected non-Sonos generic netlink message [%d]'`].
- Extraction d'attributs via **`nla_get_u16`** (source/info probable) et **`nla_get_u64`** (horodatage).
- Validation : `'ERROR: not all fields found in received message [0x%04X]'` (`0x4b2c`) → masque d'attributs requis ;
  `'ERROR: IS_VALID_HWEVENT() failed for received event'` (`0x4bc8`) → contrôle de cohérence événement.
- **Horodatage** : `'TIMESTAMP final:[e:%llu n:%llu d:%lli] sec:[e:%llu n:%llu d:%lli] usec:[e:%llu n:%llu d:%lli]'`
  (`0x4b68`) → chaque événement porte un timestamp **sec + usec**, chacun décomposé en trois champs
  (`e` / `n` / `d` ; probablement *epoch* / *nano* / *delta* — sémantique exacte ouverte §5). `clock_gettime` est importé
  (probablement pour l'horodatage de réception / le logging).

### 3.4 Types de message netlink gérés

| Chaîne (.rodata) | Rôle |
|---|---|
| `'ERROR: Received message of type NLMSG_DONE - not supported'` (`0x4c70`) | fin de dump — non gérée |
| `'Received message of type NLMSG_NOOP [%d]'` (`0x4cac`) | no-op ignoré |
| `'WARNING: Received message of type NLMSG_OVERRUN  !?!'` (`0x4cd8`) | surdimension → corrèle `hwmessage_messageType::OVERFLOW` |
| `'WARNING: Received message of type NLMSG_ERROR  !?!'` (`0x4d10`) | erreur netlink |
| `'RCV len:%d type:0x%04X flags:0x%04X seq:%d pid:%d'` (`0x4bfc`) | log d'en-tête `nlmsghdr` |

### 3.5 Politique `nla` (données `.data`, non repliées)

`.data` @ `0x20000..0x2002c` contient de petites constantes entières
(`0x00000005`, `0x00000100`, `0x00040000`, `0x00080004`, `0x00000008`, `0x00020000`, `0x00020002`, `0x00000002`,
`0x00030000`, `0x00040000`), et le slot `.got2` `0x1fb44` pointe vers `0x20004`. `hwmessagelib_hwevtq_policy_get`
(`0x3b18`) charge un pointeur de politique via `lwz r3, 0x80b0(r30)`. → **candidate : tableau `nla_policy`** décrivant
les attributs du message HWEVTQ (types/longueurs). **Layout exact et IDs d'attributs non repliés statiquement**
(base `r30` inconnue) — question ouverte §5.

---

## 4. Corrélation avec `anacapad`

Cible : `<repo>/donor0_jffs2/app/install/bin/anacapad.orig` (ELF32 EXEC PPC, 13 716 120 o, stripped).

### 4.1 Lien binaire confirmé

`DT_NEEDED` d'anacapad inclut **`libhwmessagelib.so.1`** (avec `libsonoscrypto`, `libsonos-mdp`, `libsonos-time-c`,
`libwifi`, `libmbedtls`, etc.). Anacapad importe depuis la bibliothèque :

- Cycle de vie : `hwmessagelib_connection_init`, `hwmessagelib_connection_destroy`, `hwmessagelib_connection_getReadFD`,
  `hwmessagelib_connection_readNextMsg`.
- Reporting : `enumStr_hwmessage_multicastGroupAddFailure` (journalise les échecs d'abonnement).
- **9 getters de groupes** : `AUDIO`, `BATTERY`, `BUTTON`, `CAPZONE`, `HT`, `LED`, `SENSOR`, `SWITCH`, `TEMP`.
  → **anacapad ne souscrit PAS à `WAKEUP` ni `BUTTON_POWER`** (2 des 11 groupes ignorés).

### 4.2 Consommateur : `RHWEvtHandlerZP`

Strings d'anacapad : `RHWEvtHandlerZP::readEvent()`, `hwevt_handler`, `hwEvtHandler`, `hw_events`,
`selthrd.RHWEvtHandlerZP.{data,except,reset,timeout}` (thread sélectionnable), et surtout :

```
'ERROR: hwmessagelib_connection_init() failed [%d]'
'ERROR: NetLink multicastGrp init failure [%s] %s'
'RHWEvtHandlerZP::readEvent() hwmessagelib_connection_readNextMsg() ERROR [%d]'
'RHWEvtHandlerZP::readEvent() ERROR overflow'
'RHWEvtHandlerZP::readEvent() unknown [%d]'
```

→ Anacapad instantiate une connexion HWEVTQ, rejoint ses 9 groupes, puis boucle sur `readNextMsg` dans un thread dédié
(`RHWEvtHandlerZP`), gérant le débordement (`OVERFLOW`/`NLMSG_OVERRUN`) et les types inconnus (`unknown [%d]`).
C'est le **pont entre le bus matériel netlink et le reste d'anacapad** (zone player, événements UPnP, etc.).

### 4.3 HWPTP (`hm://hwptp`) — **pas** la synchro d'horloge audio

Strings trouvées : `Got %s from hwptp`, `Got unknown command from HWPTP: %s`, `Will try again to register in HWPTP in %lu ms`,
`hm://hwptp/v1`, `hm://hwptp/v1/`, `hm://hwptp/v1/devices`, `hm://hwptp/v1/tsv`, `hm://hwptp/v2/resolve/%s/%d/%s`,
`hm://hwp-events/v1/log_event`, `HWP_VERSION`, `TSV: play_track: %s ** ms_played: %llu ** playback_id_v3: %s ** next_playback_id: %s`,
`Failed to send tsv (error %d)`, `Storage full, TSV lost!`, `Error encoding TSV!`.

→ Ces chaînes vivent dans la **région SDK Spotify Connect (`esdk`)** d'anacapad (à proximité de chemins
`/var/lib/spotify/buildagent`, `SpPumpEvents`, `SP_EVENT_*`, timers de position de lecture). **HWPTP ressemble à un
protocole d'enregistrement d'appareil + état de lecture (TSV)**, via le bus de messages `hm://` — **ce n'est pas
évidemment le PTP (Precision Time Protocol) d'horloge audio**. L'hypothèse « hwptp = synchro d'horloge » n'est **pas
confirmée** par les preuves statiques (voir §5).

### 4.4 Synchro d'horloge audio — sous-système **distinct**

Anacapad contient un sous-système d'horloge **indépendant** du bus HWEVTQ :

- Sources : `../anacapa-1.0/oc/zone/common/sntp.cxx`, `zoneplayer/sntppoll.cxx`, `zoneplayer/sntpsrv.cxx`,
  `zoneplayer/chsrc.cxx`.
- Chaînes : `DAC Clock (VCXO/SRC)`, `Audio rate adjusted by Hardware-VCXO`, `Latest SRC clock slope`, `Latest VCXO rate`,
  `Clock pull hit the bottom/top rail`, `clock quality suspect. Sdev: %f`, `Clock transition into PCM/system time`,
  `cannot install/remove virtual clock on port(s)`, `BecomeGroupCoordinator installClock`,
  `ChangeCoordinator installClock`, `large adjustment to system clock detected`, `missing cloud/household vector clock`,
  `sysclock_state`, `Play time off by %d ms. Resync SNTP`, `Created SNTP Server, port: %hu clock: %s`.

→ La synchro d'horloge de lecture (groupe) repose sur **SNTP + VCXO/SRC + horloge virtuelle**, installée quand un
nœud devient **coordonnateur de groupe** (`BecomeGroupCoordinator installClock`). **Ce sous-système n'est pas alimenté
par le bus HWEVTQ** selon les preuves statiques : il n'y a pas de chaîne reliant directement un événement `hwevtq_*`
à l'ajustement VCXO/SRC.

### 4.5 Bilan du lien bus hw ↔ horloge

| Hypothèse de l'énoncé | Verdict statique |
|---|---|
| Le bus hw (`libhwmessagelib`) transporte des événements horodatés | **Oui** — attribut `TIMESTAMP` sec/usec (`e/n/d`) dans `parseRawNetlinkMessage`. |
| `hwptp` = synchro d'horloge Sonos | **Non confirmé** — `hm://hwptp` semble être un protocole d'enregistrement/appareil + état de lecture (région SDK Spotify). |
| Le bus hw alimente la synchro d'horloge de lecture | **Non établi** — la synchro d'horloge (SNTP/VCXO/SRC/horloge virtuelle, `installClock`) est un sous-système séparé d'anacapad. |
| anacapad fait le pont | **Oui** — `RHWEvtHandlerZP` consomme le bus HWEVTQ ; mais son usage pour l'horloge reste à démontrer. |

---

## 5. Questions ouvertes

1. **Base `r30` et valeurs des getters.** Les 11 `multicast_group_*` et `hwevtq_policy_get` chargent via
   `lwz r3, off(r30)` ; la base `r30` (et donc les IDs de groupe / pointeur de politique numériques) n'est pas repliée.
   → confirmer les IDs exacts (table §2.5 = indices 1..11 ?) et l'adresse de la politique `nla`.
2. **Layout `nla_policy` / IDs d'attributs.** Les constantes `.data` `0x20000..0x2002c` sont candidates à une politique
   `nla`, mais le mapping attribut→type/longueur n'est pas determiné. Quels sont les IDs d'attributs du message HWEVTQ
   (source, info, timestamp, …) et leur format (`u16`/`u64`) ?
3. **Placeholders `#` / `######`.** Entrées `[49]`/`[46]` avant sentinelle dans les tables `EventInfo` — rôle exact
   (marqueurs de fin ? alignement ?) inconnu.
4. **Omissions `Fxd` — identifiées.** `EventInfo Fxd` omet `SWIPED`, `UPDATE`, `WAKEUP` ; `EventSource Fxd` omet
   `LINEIN`, `SONGLE`, `MOTION_DETECTOR`, `SCI_BOARD`, `PSOC`, `CEC`, `UART`, `PMU` (mapping sémantique §2.2/§2.3).
   Reste à confirmer par désassemblage ligne à ligne si Besoin.
5. **Convention famille/groupe.** `HW_EVQ` comme nom de famille vs préfixe `hwevtq_` des groupes : arguments exacts de
   `genl_ctrl_resolve` / `genl_ctrl_resolve_grp` à confirmer.
6. **Sémantique `TIMESTAMP e/n/d`.** Interprétation des trois champs (`epoch`/`nano`/`delta` ?) et de leur usage
   (calage temporel ? latence ?) — pista vers un lien horloge, non prouvé.
7. **Lien hwptp ↔ horloge.** Clarifier la nature de `hwptp` (enregistrement/appareil Spotify vs PTP matériel) et
   l'existence éventuelle d'un chemin événement-hw → ajustement d'horloge.
8. **Groupes `WAKEUP`/`BUTTON_POWER`.** Anacapad ne les souscrit pas ; qui les consomme (autre démon ? le noyau ?) ?
9. **9 groupes suffisants pour la synchro de groupe ?** Le bus HWEVTQ d'anacapad couvre audio/bouton/capteur/etc., mais
   la synchro de lecture de groupe passe par `BecomeGroupCoordinator installClock` (SNTP/VCXO) — le bus contribue-t-il
   à la coordination de groupe, ou n'est-il que de la télémétrie matériel ?

---

*Généré par analyse statique (script : `/tmp/hwlib_analysis/extract_tables.py`, sortie verbatim :
`/tmp/hwlib_analysis/tables_verbatim.txt`). Aucune exécution de code firmware, aucune réseau.*