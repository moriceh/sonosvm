# NOTIFY GENA sortante :1843 — RST TLS identifié + fix mTLS (23/12/2026)

## Symptôme
Depuis le 23/12 (~00:26), la livraison des NOTIFY GENA sortants de la VM vers
les callbacks `https://<sonos>:1843/notify` des vrais Sonos échouait :
`ConnectionResetError` systématique côté Python. `openssl s_client` « passait »
(TLSv1.2 AES128-GCM-SHA256, ×7). Hypothèse initiale (commentaire http_notify.py) :
« différence au niveau hello, OpenSSL ancien côté PPC » — **RÉFUTÉE** ci-dessous.

## Diagnostic (23/12 matin)
Méthode : strace complet (`-f -e trace=all`), captures/replays octets du
ClientHello, variantes openssl (ciphers forcés, cert client), contrôles croisés.

Faits établis :
1. **Le ClientHello Python n'est PAS le problème** : le serveur fw86 y répond
   EN ENTIER — ServerHello (62 o) + Certificate (~1808 o) + CertificateRequest
   (178 o, CA demandée : « Sonos Device Authentication Root CA ») +
   ServerHelloDone. strace : `write(1533)` hello → flight serveur complet reçu
   (lignes 709-721 de /tmp/st_full.txt).
2. **Le RST arrive APRÈS le flight 3 client** (Certificate vide +
   ClientKeyExchange RSA 256 o + CCS + Finished) : `poll → POLLERR|POLLHUP`
   puis `read = ECONNRESET` (strace lignes 727-730). Le flight 3 Python prouve
   que le serveur avait choisi un cipher **RSA key-transport** (CKE à modulus
   256 o).
3. **Sélection de cipher non déterministe par le hello** : le serveur choisit
   0x009c (TLS_RSA_WITH_AES_128_CBC_SHA) pour Python ET pour le replay de
   hello_ossl.hex (l'hello capturée d'openssl live !), mais 0xC02C
   (ECDHE-RSA-AES128-GCM-SHA256) pour openssl live — hellos pourtant
   byte-identiques (même OpenSSL 3.5.5 des deux côtés, 30 ciphers même ordre,
   mêmes extensions, key_share identique X25519MLKEM768+x25519). Quirk serveur
   fw86 non résolu — **sans impact sur le fix** (les deux chemins passent avec
   la cert device).
4. **Le déclencheur du RST = Certificate client VIDE sur le chemin RSA** :

   | Client | Cipher | Cert client | Résultat |
   |---|---|---|---|
   | openssl défaut | 0xC02C (serveur choisit) | vide | OK ×7 (chemin ECDHE-GCM tolère cert vide) |
   | openssl `-cipher AES128-SHA` | 0x009c forcé | vide | **RST (errno=104) ×3** |
   | openssl `-cipher AES128-SHA` + cert donor | 0x009c forcé | donor | **OK ×3** |
   | openssl défaut + cert donor | 0xC02C | donor | OK ×2 |
   | Python (ssl module) | 0x009c (serveur choisit) | vide | **KO ×13** (contrôle : KO ×3) |
   | Python + `load_cert_chain(donor)` | 0xC02C | donor | **OK ×5** |
   | Python + cert + `set_ciphers('AES128-SHA')` | 0x009c | donor | **OK ×3** |
   | Python vs Era fw97 (.132) + cert | TLSv1.3 | donor | OK ×2 (non-régression) |

   Lecture : fw86 envoie un `CertificateRequest` et **rejette le Certificate
   vide sur le chemin RSA-CBC (RST au flight 3)** ; le chemin ECDHE-GCM le
   tolérait — d'où « openssl passait » (il négociait 0xC02C) pendant que
   Python (0x009c) était RST. Era fw97 (TLSv1.3) n'avait jamais le problème.

## Fix : mTLS avec la cert device
Les vrais Sonos présentent leur **cert device** en client auth — le serveur
demande justement une cert de sa propre CA (« Sonos Device Authentication
Root CA »). La VM possède la cert device recoverée du donor
(`cert_recovered/certB.pem` + `donor-key.pem`, CN=020000000002, émise par cette
CA) — déjà servie en entrée sur :1443/:1843.

- `http_notify.py` : `_CLIENT_CERT` + `configure_client_cert(certfile, keyfile)`
  + `_client_ssl_ctx()` — `load_cert_chain` sur le contexte TLS sortant ;
  fallback gracieux (warn once + NOTIFY sans mTLS) si cert inutilisable.
- `__main__.py` : `http_notify.configure_client_cert(args.tls_cert, args.tls_key)`
  au démarrage quand --tls-cert/--tls-key sont fournis.
- Commentaire http_notify.py:29-35 corrigé (hypothèse « hello différent »
  remplacée par le diagnostic réel).

## Vérification (23/12 matin)
- TLS brut : voir tableau ci-dessus (5/5 + 3/3 + non-régression Era 2/2,
  contrôle sans cert toujours KO ×3 → le cert est bien LE facteur).
- **Bout en bout via le vrai chemin de code** (08:33:51) :
  `http_notify.notify('https://192.0.2.214:1843/notify', SID invalide, seq=0,
  GroupManagement)` → **`gena NOTIFY -> 192.0.2.214:1843/notify … status=200`**
  — le vrai ZP120 fw86 a répondu HTTP 200 au POST NOTIFY en TLS mTLS.
  (Avant fix : ConnectionResetError à la connexion.)

## Contexte livraison GENA (état 23/12 08:33)
- Les vrais Sonos s'abonnent actuellement à la VM avec
  `cb=http://<ip>:1400/notify` (**clair**, pas :1843) — livraison déjà OK avant
  ce fix : `status=200` pour Era (.132) et ZP120 (.214), y compris
  GroupManagement seq=1 déclenché par le re-join (08:33:10).
- Le chemin `https://:1843` (vu au GT 23/12 00:26) est désormais fonctionnel
  grâce au fix mTLS — il sera utilisé dès que les appareils souscriront avec
  un callback TLS. Les deux chemins de livraison sont donc opérationnels.

## Déploiement
- serve redémarré 08:33:05 (pid 1714025) avec le fix ; re-join ZP120 exécuté
  08:33:10 → groupe [ZP120 coord, VM] gid `RINCON_02000000000201400:857309522`.

## Quirk non résolu (sans impact)
Pourquoi le serveur fw86 choisit 0x009c pour Python/replay et 0xC02C pour
openssl live alors que les hellos sont byte-identiques — non expliqué (état
interne du serveur ? segmentation/timing TCP ?). Sans impact : avec la cert
device, les DEUX chemins de chiffrement passent.