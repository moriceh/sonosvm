# Line-in Connect:Amp — pipe d'injection (scaffolding)

> **État : 2026-12-23 — scaffolding créé, NON câblé.** Aucun fichier
> existant n'a été modifié (le serveur de production, pid 1714025, tourne
> sans ce pipe). Décision user : « prépare juste un pipe, on verra plus
> tard la suite ». Le pipe **ne diffuse rien** tant qu'il n'est pas branché
> sur un moteur audio — et la diffusion elle-même reste gated user.

## 1. Objectif

Le VM émule un Sonos **Connect:Amp** (mode Connect:Amp : description au
format exact du GT ZP120 réel, `modelName` « Sonos Connect:Amp »),
appareil doté d'une **entrée line-in native** (analogue). Les vrais Sonos
expriment cette capacité via :

- les capabilities `LINE_IN` / `RCA_LINE_IN` — déjà publicisées par le VM
  dans la description (`httpd.py` `_device_info` : capabilities
  `["PLAYBACK", "CLOUD", "LINE_IN", …]`, inputs `RCA_LINE_IN`…) ;
- le service UPnP **AudioIn** (`urn:schemas-upnp-org:service:AudioIn:1`)
  et **VirtualLineIn** — déjà déclarés dans `httpd.SVC_TYPES`.

Ce doc couvre le module `src/sonosvm/linein.py` : le **pipe** dans lequel
n'importe quelle source audio peut verser du son (fichier local, stream
HTTP, futur décodeur…), en vue d'une diffusion ultérieure sur les enceintes
Sonos réelles de l'user. Périmètre actuel volontairement étroit :
**scaffolding d'injection** — ni décodage, ni moteur audio, ni re-câblage
complet des modules existants.

## 2. Design — FIFO nominé + injection HTTP

Un **FIFO nominé** (mkfifo) fait office d'« entrée line-in » du VM :

- **producteur** (n'importe quoi) écrit dans le FIFO : `cat morceau.flac > fifo`,
  un démon de capture, un futur décodeur… ;
- **VM** manipule le pipe via `LineInPipe` : `feed(data)` côté injection,
  `open_reader()` côté consommateur ;
- **injection HTTP** : helper `http_inject_handler()` agnostique du
  framework, prêt à brancher sur `PUT /line-in/inject`.

Pourquoi un FIFO : standard POSIX (observable avec `cat`, `ls -l`,
`strace`…), zéro dépendance (stdlib uniquement), backpressure naturelle
(le producteur ralentit si le consommateur est lent), et découplage total
producteur/consommateur — le moteur audio futur (n'importe quel langage)
n'aura qu'à ouvrir le même chemin.

Sémantique retenue dans `linein.py` :

- open écriture en `O_NONBLOCK` : sans lecteur connecté →
  `LineInNotConnected` (ENXIO) plutôt qu'un blocage ; lecteur parti en
  cours d'écriture → `LineInNotConnected` (EPIPE) ;
- open lecture en `O_RDONLY|O_NONBLOCK` : ne bloque jamais, même sans
  writer (les `read` peuvent lever `BlockingIOError` si rien n'est prêt) ;
- `feed()` applique la backpressure classique (attente de writabilité via
  `select`, garde-fou de timeout `_WRITE_TIMEOUT` = 30 s) ;
- `cleanup()` ne supprime que le FIFO **créé par ce pipe** (jamais un
  chemin non-FIFO ni un FIFO préexistant) ;
- compteur `bytes_fed` : octets injectés avec succès depuis la
  construction du pipe.

### API publique (`sonosvm.linein`)

| Élément | Rôle |
|---|---|
| `LineInPipe(path)` | le pipe ; `path` = chemin du FIFO |
| `.ensure_fifo()` | mkfifo (parent créé), idempotent, refuse d'écraser un non-FIFO |
| `.feed(data: bytes) -> int` | injecte des octets ; `LineInNotConnected` si aucun lecteur ; backpressure + timeout |
| `.feed_chunks(iterable)` / `.feed_file(chemin)` | injection par chunks sync / par fichier disque |
| `.open_reader()` | contexte : lecture côté consommateur (O_NONBLOCK, open non bloquant) |
| `.reader_attached() -> bool` | un lecteur est-il connecté (probe sans effet de bord) |
| `.bytes_fed` (prop) / `.status() -> dict` | compteur d'octets ; état `{fifo, exists, bytes_fed, open}` |
| `.cleanup() -> bool` | suppression du FIFO créé par ce pipe |
| `with LineInPipe(…) as p:` | `ensure_fifo()` à l'entrée, `cleanup()` à la sortie |
| `http_inject_handler(pipe, body=None, stream=None)` | coroutine → `(code, headers, corps)` au format `_route()` : 200 / 503 / 500 |
| `LineInError` / `LineInNotConnected` | erreurs du module |
| `DEFAULT_CHUNK` | bloc lecture/écriture par défaut (64 Kio ≈ capacité pipe Linux) |

## 3. Exemples d'usage prévus

```bash
# 1. injection directe dans le FIFO (backpressure naturelle comme tout FIFO)
cat morceau.flac > /tmp/sonosvm-linein.fifo

# 2. injection HTTP — route future PUT /line-in/inject (§4)
curl -X PUT --data-binary @morceau.flac http://<vm>:1400/line-in/inject
# → 200 « line-in: N octets injectés » ; 503 si aucun lecteur connecté

# 3. état — route future GET /line-in/status (pipe.status())
curl http://<vm>:1400/line-in/status
# → {"fifo": "...", "exists": true, "bytes_fed": 12345, "open": false}
```

```python
# depuis Python (test / outil de debug) :
from sonosvm.linein import LineInPipe

pipe = LineInPipe("/tmp/sonosvm-linein.fifo")
pipe.ensure_fifo()
with pipe.open_reader() as r:      # côté « line-in » (consommateur futur)
    pipe.feed(b"...")              # injection
    print(pipe.status())
pipe.cleanup()
```

## 4. Plan de câblage futur (~10 lignes — esquisse, NON appliquée)

Deux points d'intégration, aucun autre fichier à toucher :

**`__main__.py`** — flag CLI + cycle de vie du FIFO :

```python
# main() :
ap.add_argument("--linein-pipe", metavar="CHEMIN",
                help="active le pipe line-in Connect:Amp : crée le FIFO à ce "
                     "chemin et monte PUT /line-in/inject (docs/LINE_IN_PIPE.md)")

# amain() :
from .linein import LineInPipe
pipe = LineInPipe(args.linein_pipe) if args.linein_pipe else None
if pipe:
    pipe.ensure_fifo()
srv = Server(dev, htdocs, events)
srv.linein = pipe        # Server.__init__ : self.linein = None par défaut
...
finally:
    if pipe:
        pipe.cleanup()   # suppression du FIFO à l'arrêt
```

**`httpd.py`** — route dans `Server._route()` (avant le fallback 404) :

```python
# Server.__init__(self, device, htdocs, events=None) :  # + self.linein = None

if meth == "PUT" and path == "/line-in/inject" and self.linein is not None:
    from .linein import http_inject_handler
    return await http_inject_handler(self.linein, body=body)
```

Notes de câblage :

- `_read_req()` lit déjà le PUT complet en mémoire (Content-Length) →
  `body=body` suffit pour le branchage minimal ; pour du chunked
  streaming, passer `stream=` (itérateur async de chunks) ;
- sous backpressure (lecteur lent), `feed()` est bloquant : pour un gros
  flux, envelopper l'appel dans `asyncio.to_thread()` afin de ne pas
  bloquer la boucle asyncio ;
- le FIFO est créé en mode 0600 (propriétaire uniquement) : la VM et les
  outils lancés par le même user peuvent y injecter ;
- aucun impact sur les routes existantes tant que `--linein-pipe` n'est
  pas passé (`self.linein is None` → route inactive) ;
- un futur `GET /line-in/status` (même pattern, `return 200, json_hdrs,
  json.dumps(self.linein.status()).encode()`) est trivial à ajouter.

## 5. Tests

`tests/test_linein.py` — **offline** (filesystem tmpdir uniquement ;
aucun réseau, aucun port bindé, aucun processus lancé) :

```bash
python3 tests/test_linein.py        # ou : python3 -I tests/test_linein.py
```

Couvre : création mkfifo (+ répertoire parent), roundtrip
écriture/lecture, comptage d'octets, `reader_attached` / `status()`,
handler HTTP avec faux streams in-memory (body octets / chunks async /
chunks sync / fichier ouvert), 503 sans lecteur, 500 FIFO absent,
backpressure → timeout, `feed_file`, refus d'une `str`, `cleanup`
(FIFO créé uniquement, jamais un non-FIFO), contexte `with`.

## 6. Phases suivantes

- **Phase 1 — état « line-in »** : émulation de l'état AVTransport /
  RenderingControl / AudioIn en entrée line-in (transport INFO cohérent
  avec une source LINE_IN, variables AudioIn, GENA cohérents) pour que
  l'app officielle et les controllers voient un Connect:Amp dont la
  source courante est la line-in.
- **Phase 2 — moteur audio → diffusion** : branchement du pipe sur un
  moteur (décodage + rendu) puis diffusion sur le groupe Sonos réel.
  **GATED USER** — règle projet : *aucune musique ne doit être
  produite/diffusée sans feu vert explicite de l'user*. Le pipe préparé
  ici ne diffuse RIEN tant qu'on ne le branche pas sur un moteur, et même
  branché, la diffusion exige un go explicite.

## 7. Contraintes respectées par ce scaffolding

- nouveaux fichiers uniquement (`src/sonosvm/linein.py`, ce doc,
  `tests/test_linein.py`) — aucun fichier existant modifié, aucun commit ;
- stdlib uniquement, Python 3.14 ; aucun accès réseau (pas de bind, pas
  de paquet) ;
- serveur de production (pid 1714025) intouché ;
- données firmware untrusted (`upd_re/`, `sub/`, `donor0_jffs2/`,
  `anacapad`) et `DEVICE_CERT.md` : non touchés.