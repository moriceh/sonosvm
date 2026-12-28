"""hwptp wire codec — nanopb-personnel (compatible protobuf) + schéma de messages.

Source unique : ``docs/HWPTP_NANOPB.md`` (analyse statique anacapad fw86, binaire
UNTRUSTED — jamais exécuté). Format wire §2.7 RÉSOLU le 2026-12-22 (désasm directe
ppcdec.py sur anacapad.orig) :

* tag = varint ``((fn << 3) | wire_type)`` — ``rlwinm <<3`` @0x10AF9D5C, ``ori 2``
  @0x10AF9D64 (encodeur) ; extraction ``wire_type = tag & 7``, ``fn = tag >> 3``
  @0x10AF8BE0-BEC (décodeur).
* wire_type observés : 0 (varint scalaire) et 2 (length-delimited : string/nested/
  blob). Aucun wire type fixe (1/5) dans l'encodeur.
* préfixe de longueur = **varint** (groupes 7 bits, continuation 0x80) — lecteur
  décodeur déplié 0x10AF8C7C→0x10AF8CFC (décalages 0/7/14/21/28), classes encodeur
  ``cmpldi 0x7f``→1 o / ``cmpldi 0x3fff``→2 o / sinon 3 o @0x10AF9EC8-EDC. La
  mention « pré-réservation 2 octets » = mouline de buffer encodeur, PAS le wire.
* string = ``strlen`` + copie (max = ``size``) → sur le wire :Octets sans NUL
  [DÉDUIT — à confirmer par capture dynamique].

Discipline des statuts (cf. HWPTP_NANOPB.md §3) : chaque champ porte le statut
[CONFIRMÉ] (log/assert/arithmétique prouvés) ou [DÉDUIT] (lecture statique). Ce
module n'INVENTE rien : les messages dont le payload est inconnu (StateRequest
PUT /state — Limites §5.9 ; capabilities type 9 — §5.17 ; volume §5.8/§3.19
incertain) ne sont PAS modifiés en canonique — seuls des candidats explicitement
étiquetés UNRESOLVED existent pour le volume.

Sémantique wire des entiers [DÉDUIT — capture dynamique attendue] :
* ``int32`` : valeur encodée en varint sur 32 bits non signés (négatif →
  ``v & 0xFFFFFFFF``, ≤ 5 octets) — cohérent avec le lecteur décodeur déplié
  5 octets (décalages 0/7/14/21/28) ; UN décodage masque 32 bits puis
  re-signe. Pas d'extension de signe 64 bits (10 octets) : le dépli 5 octets
  du firmware ne la supporterait pas.
* ``uint32`` / ``uint64`` : varint plein (≤ 5 / ≤ 10 octets).
* ``bool`` : varint 0/1.

Ordre d'encodage : ordre du schéma (croissant en fn, tel que les tables §3) —
déterministe, comparera utilement avec les captures dynamiques futures.

Intégration sonosvm (HWPTP_SCHEMA.md, commit b104193) : ce module est la couche
codec/topic ; httpd.py/follow.py/device.py l'importeront dans une étape
d'intégration séparée (critère : tests verts dans les deux chemins poll et
hwptp). Rien ici n'importe le code sonosvm existant.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Primitives wire (protobuf-standard, §2.7)
# ---------------------------------------------------------------------------

WT_VARINT = 0  # scalaire (bool/int32/uint32/uint64)
WT_LEN = 2     # length-delimited (string/bytes/nested)

MAX_VARINT_BYTES = 10          # u64 complet
MAX_MESSAGE_BYTES = 1 << 20    # sanity : le plus grand span connu = 0x608C
MAX_DEPTH = 32                 # anti-imbrication malveillante

U32_MAX = 0xFFFFFFFF
U64_MAX = 0xFFFFFFFFFFFFFFFF


class HwptpError(Exception):
    """Erreur de format/ schéma hwptp."""


class HwptpWireError(HwptpError):
    """Données wire malformées (longueur folle, wire-type inattendu…)."""


def encode_varint(value: int) -> bytes:
    """Varint 7-bit groups, continuation 0x80 (§2.7). Valeur non négative."""
    if value < 0:
        raise HwptpError(f"varint négatif interdit: {value}")
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def decode_varint(data: bytes, pos: int = 0) -> tuple[int, int]:
    """Retourne (valeur, nouvelle position). Lève HwptpWireError si >10 octets."""
    result = 0
    shift = 0
    start = pos
    while True:
        if pos >= len(data):
            raise HwptpWireError(f"varint tronqué @ {start}")
        if pos - start >= MAX_VARINT_BYTES:
            raise HwptpWireError(f"varint > {MAX_VARINT_BYTES} octets @ {start}")
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7


def encode_tag(fn: int, wire_type: int) -> bytes:
    """Tag = varint((fn << 3) | wire_type) — fn < 2^61."""
    if fn < 0:
        raise HwptpError(f"fn négatif: {fn}")
    return encode_varint((fn << 3) | wire_type)


def decode_tag(data: bytes, pos: int = 0) -> tuple[int, int, int]:
    """Retourne (fn, wire_type, nouvelle position)."""
    tag, pos = decode_varint(data, pos)
    return tag >> 3, tag & 7, pos


def _skip_field(data: bytes, pos: int, wire_type: int) -> int:
    """Saute un champ inconnu selon son wire type."""
    if wire_type == WT_VARINT:
        _, pos = decode_varint(data, pos)
        return pos
    if wire_type == WT_LEN:
        length, pos = decode_varint(data, pos)
        if pos + length > len(data):
            raise HwptpWireError(f"longueur {length} dépasse la fin du buffer @ {pos}")
        return pos + length
    if wire_type == 1:  # 64-bit fixe
        if pos + 8 > len(data):
            raise HwptpWireError("champ 64-bit tronqué")
        return pos + 8
    if wire_type == 5:  # 32-bit fixe
        if pos + 4 > len(data):
            raise HwptpWireError("champ 32-bit tronqué")
        return pos + 4
    raise HwptpWireError(f"wire_type inconnu {wire_type} @ {pos}")


# ---------------------------------------------------------------------------
# Schéma déclaratif
# ---------------------------------------------------------------------------


class Field:
    """Un champ de message.

    kind: bool | int32 | uint32 | uint64 | string | bytes | msg
    repeated: True → le champ apparaît N fois sur le wire (tableau §2.5 w4).
    max_size: borne C (strncpy/strlen) pour string/bytes — None = non borné.
    item: nom du sous-schéma pour kind=msg.
    """

    __slots__ = ("fn", "name", "kind", "repeated", "max_size", "item", "status")

    def __init__(self, fn: int, name: str, kind: str, *, repeated: bool = False,
                 max_size: int | None = None, item: str | None = None,
                 status: str = "DEDUIT"):
        if kind not in ("bool", "int32", "uint32", "uint64", "string", "bytes", "msg"):
            raise HwptpError(f"kind inconnu {kind} pour {name}")
        self.fn = fn
        self.name = name
        self.kind = kind
        self.repeated = repeated
        self.max_size = max_size
        self.item = item
        self.status = status

    def __repr__(self):  # pragma: no cover — confort debug
        return f"<Field fn={self.fn} {self.name} {self.kind} rep={self.repeated} [{self.status}]>"


CONF = "CONFIRME"
DED = "DEDUIT"

MESSAGES: dict[str, list[Field]] = {}


def _msg(name: str, *fields: Field) -> None:
    MESSAGES[name] = list(fields)


# --- sous-messages ---------------------------------------------------------

# first_state (D=8, span 0xC) — §3.6
_msg("first_state",
     Field(1, "state_index", "int32", status=CONF),
     Field(2, "paused", "bool", status=CONF))

# paire {int32, bool} — layout D=8 utilisé par record.f04 (§3.4/§3.6 ; tension
# « entrée9[5] × 0xC » vs « 5 champs D=8 » notée — modèle retenu : 5 occurrences
# de fn4, chacune un sous-message 0xC {int32, bool}).
_msg("pair",
     Field(1, "value", "int32", status=DED),
     Field(2, "flag", "bool", status=DED))

# state_ref (D=7, span 0x54) — « previous state reference », §3.6
_msg("state_ref",
     Field(1, "state_machine_id", "string", max_size=50, status=DED),
     Field(2, "state_id", "string", max_size=33, status=DED),
     Field(3, "unnamed_bool", "bool", status=DED))

# timing (D=12, span 0x1C) — writes prouvés FUN_10AE8A14, §3.7
_msg("timing",
     Field(1, "unnamed_i32_a", "int32", status=DED),
     Field(2, "timestamp", "int32", status=DED),
     Field(3, "unnamed_u32", "uint32", status=DED),
     Field(6, "unnamed_i32_b", "int32", status=DED),
     Field(7, "available", "bool", status=DED),
     Field(8, "unnamed_i32_c", "int32", status=DED),
     Field(9, "unnamed_i32_d", "int32", status=DED))

# DevicesRequest sub-structures — §3.9 / §3.22
_msg("reg29",  # D=29 {int32, char[65], bool}
     Field(1, "unnamed_i32", "int32", status=DED),
     Field(2, "unnamed_str65", "string", max_size=65, status=DED),
     Field(3, "unnamed_bool", "bool", status=DED))
_msg("reg30",  # D=30 {int32, u64}
     Field(1, "unnamed_i32", "int32", status=DED),
     Field(2, "unnamed_u64", "uint64", status=DED))
_msg("reg2",   # D=2 {bool, bool}
     Field(1, "unnamed_bool_a", "bool", status=DED),
     Field(2, "unnamed_bool_b", "bool", status=DED))

# DevicesResponse fn12 (D=3 {u64, int32}, span 0xC) — §3.10
_msg("devresp3",
     Field(1, "unnamed_u64", "uint64", status=DED),
     Field(2, "unnamed_i32", "int32", status=DED))

# PlayCommand D=20 (span 0x44D : 63+511+511+16) — §3.11
_msg("play20",
     Field(1, "unnamed_str63", "string", max_size=63, status=DED),
     Field(2, "unnamed_str511_a", "string", max_size=511, status=DED),
     Field(3, "unnamed_str511_b", "string", max_size=511, status=DED),
     Field(4, "unnamed_str16", "string", max_size=16, status=DED))

# PlayCommand D=21 (size déclarée 0x188, tiling interne 0x138 — trou §5.5) — §3.11
_msg("play21",
     Field(1, "unnamed_u64", "uint64", status=DED),
     Field(2, "table_a37", "uint32", repeated=True, status=DED),
     Field(3, "table_b37", "uint32", repeated=True, status=DED))

# --- messages playback (périmètre sonosvm) ---------------------------------

# StateResponse (tp_StateResponse, entrée 16) — §3.1. Réponse au PUT /state et au
# ping ; décode dans ctx+0xC10 ; handler dev_firststate FUN_10AEDE04.
_msg("StateResponse",
     Field(4, "state_machine", "msg", item="state_machine", status=CONF),
     Field(5, "first_state", "msg", item="first_state", status=CONF),
     Field(6, "state_ref", "msg", item="state_ref", status=CONF))

# state_machine (D=13, span 0x6018) — §3.3. Tiling prouvé : 0x34 + 12×0x500
# (gate f02) ; 0x3C38 + 37×0xF8 (gate f03) ; +3 → span.
_msg("state_machine",
     Field(1, "state_machine_id", "string", max_size=50, status=CONF),
     Field(2, "items", "msg", repeated=True, item="track_info", status=DED),
     Field(3, "records", "msg", repeated=True, item="state_record", status=DED),
     Field(5, "flags", "bool", repeated=True, status=DED))

# track/item info (entrée 1, span 0x500, 19 champs) — §3.5. Champs cachés
# (num_files @0x360, state_id @0x4E0, compteur @0x4F4) HORS wire.
_msg("track_info",
     Field(10, "unnamed_str128_a", "string", max_size=128, status=DED),
     Field(12, "unnamed_str40_a", "string", max_size=40, status=DED),
     Field(11, "unnamed_str40_b", "string", max_size=40, status=DED),
     Field(16, "unnamed_str128_b", "string", max_size=128, status=DED),
     Field(17, "unnamed_str128_c", "string", max_size=128, status=DED),
     Field(13, "unnamed_str64_a", "string", max_size=64, status=DED),
     Field(15, "unnamed_str64_b", "string", max_size=64, status=DED),
     Field(14, "unnamed_str64_c", "string", max_size=64, status=DED),
     # fn2 : self-nesting D=1, stride 0x34 ×3 (anomalie §5.6 — tension span
     # 0x500 vs stride ; sur le wire : 3 occurrences length-delimited).
     Field(2, "sub_elements", "msg", repeated=True, item="track_info", status=DED),
     Field(3, "blob20", "bytes", max_size=20, status=DED),          # type 0x211
     Field(4, "unnamed_u32", "uint32", status=DED),
     Field(1, "unnamed_i32_a", "int32", status=DED),
     Field(6, "unnamed_i32_b", "int32", status=DED),
     Field(7, "unnamed_i32_c", "int32", status=DED),
     Field(18, "unnamed_str64_d", "string", max_size=64, status=DED),
     Field(19, "unnamed_u32_b", "uint32", status=DED),
     Field(20, "unnamed_u32_c", "uint32", status=DED),
     Field(22, "external_url", "string", max_size=256, status=CONF),
     Field(24, "unnamed_i32_d", "int32", status=DED))

# state record (D=11, span 0xF8) — §3.4.
_msg("state_record",
     Field(1, "state_id", "string", max_size=33, status=CONF),
     Field(2, "unnamed_bool", "bool", status=DED),
     Field(3, "unnamed_u32", "uint32", status=DED),   # passé à FUN_10AE51A8 (position ?)
     Field(4, "pairs", "msg", repeated=True, item="pair", status=DED),
     Field(5, "unnamed_u32_b", "uint32", status=DED),
     Field(6, "table_i32", "uint32", repeated=True, status=DED),  # 10× int32 type 0x202
     Field(7, "unnamed_str33", "string", max_size=33, status=DED),
     Field(8, "unnamed_str65", "string", max_size=65, status=DED))  # URN-ish ?

# ReplaceStateCommand (entrée 14, span 0x608C) — §3.2. Topics reçus replace_state
# / observe_state / stop_and_observe ; décode FUN_10AE5E14. Nom [DÉDUIT] du topic.
_msg("ReplaceStateCommand",
     Field(3, "state_ref", "msg", item="state_ref", status=DED),
     Field(4, "state_machine", "msg", item="state_machine", status=CONF),
     Field(5, "first_state_a", "msg", item="first_state", status=DED),
     Field(6, "unnamed_i32", "int32", status=DED),
     Field(7, "first_state_b", "msg", item="first_state", status=DED),
     Field(8, "unnamed_u32", "uint32", status=DED))

# StateConflictRequest (entrée 17, /state_conflict, type 8) — §3.7.
_msg("StateConflictRequest",
     Field(1, "state_ref", "msg", item="state_ref", status=CONF),
     Field(2, "refs", "msg", repeated=True, item="state_ref", status=DED),
     Field(3, "u64s", "uint64", repeated=True, status=DED),  # timestamps ?
     Field(4, "timing", "msg", item="timing", status=DED),
     Field(5, "unnamed_bool", "bool", status=DED))          # écrit = 1 (prouvé)

# StateConflictResponse (entrée 18) — §3.8. count caché @0 HORS wire.
_msg("StateConflictResponse",
     Field(1, "items", "msg", repeated=True, item="ReplaceStateCommand", status=CONF))

# TSV (table .data 0x10CB00D8, topic hm://hwptp/v1/tsv, type 8) — §3.17.
_msg("TSV",
     Field(1, "play_track", "string", max_size=128, status=CONF),
     Field(2, "ms_played", "uint64", status=CONF),
     Field(3, "unnamed_str16", "string", max_size=16, status=DED),
     Field(4, "unnamed_u64", "uint64", status=DED),
     Field(5, "playback_id_v3", "string", max_size=33, status=CONF),
     Field(6, "next_playback_id", "string", max_size=33, status=CONF),
     Field(7, "unnamed_str32", "string", max_size=32, status=DED),
     Field(8, "unnamed_str30", "string", max_size=30, status=DED))

# SetVolumeCommand (entrée 19, topic reçu « set_volume ») — §3.16. Quirk : fn1/2
# absents, seul fn3 existe. Valeur → raise 0x23.
_msg("SetVolumeCommand",
     Field(3, "volume", "uint32", status=DED))

# ConnectShuffleRequest (entrée 25, /set_shuffle, type 8) — §3.12.
_msg("ConnectShuffleRequest",
     Field(1, "value", "bool", status=DED))

# ConnectRepeatRequest (entrée 26, /set_repeat, type 8) — §3.13.
_msg("ConnectRepeatRequest",
     Field(1, "value", "int32", status=DED))

# ConnectPullPlaybackRequest (entrée 27, /pull_playback, type 8) — §3.14.
_msg("ConnectPullPlaybackRequest",
     Field(1, "unnamed_bool", "bool", status=DED),
     Field(2, "unnamed_u32", "uint32", status=DED))

# AddToQueueCommand (entrée 24, /queue, type 8 prio 4) — §3.15.
_msg("AddToQueueCommand",
     Field(1, "uri", "string", max_size=511, status=DED))

# PlayCommand (entrée 22, /play, type 8) — §3.11. Header « X-Spotify-Connect-
# Disabled: 1 » si ctx+0xE (côté transport, hors codec).
_msg("PlayCommand",
     Field(1, "url", "string", max_size=511, status=DED),
     Field(2, "unnamed_i32_a", "int32", status=DED),
     Field(3, "unnamed_i32_b", "int32", status=DED),
     Field(4, "sub20", "msg", item="play20", status=DED),
     Field(6, "unnamed_u32", "uint32", status=DED),
     Field(7, "unnamed_i32_c", "int32", status=DED),
     Field(8, "sub21", "msg", item="play21", status=DED),
     Field(9, "unnamed_str65", "string", max_size=65, status=DED),  # playback_id-ish ?
     Field(10, "unnamed_i32_d", "int32", status=DED))

# DevicesRequest / register (entrée 31, topic racine hm://hwptp/v1/devices) — §3.9.
# DEUX envois : type 8 (cb DevicesResponse) puis type 7. Span struct ≈ 0x394.
_msg("DevicesRequest",
     Field(1, "unnamed_bool_a", "bool", status=DED),
     Field(2, "unnamed_bool_b", "bool", status=DED),
     Field(3, "unnamed_bool_c", "bool", status=DED),
     Field(5, "unnamed_str65", "string", max_size=65, status=DED),
     Field(7, "unnamed_u64", "uint64", status=DED),
     Field(10, "gated_bool_a", "bool", status=DED),   # type 0x205, gate @0x5C
     Field(11, "unnamed_bool_d", "bool", status=DED),
     Field(12, "unnamed_bool_e", "bool", status=DED),
     Field(15, "unnamed_i32", "int32", status=DED),
     Field(16, "unnamed_bool_f", "bool", status=DED),
     Field(17, "unnamed_bool_g", "bool", status=DED),
     Field(18, "unnamed_u32_a", "uint32", status=DED),
     Field(19, "unnamed_bool_h", "bool", status=DED),
     Field(20, "unnamed_bool_i", "bool", status=DED),
     Field(21, "unnamed_bool_j", "bool", status=DED),
     Field(22, "unnamed_u32_b", "uint32", status=DED),
     Field(23, "unnamed_bool_k", "bool", status=DED),
     Field(25, "d29_items", "msg", repeated=True, item="reg29", status=DED),
     Field(27, "gated_bool_b", "bool", status=DED),   # gate @0x2D0
     Field(28, "d30_items", "msg", repeated=True, item="reg30", status=DED),
     Field(29, "unnamed_u64_b", "uint64", status=DED),
     Field(31, "unnamed_bool_l", "bool", status=DED),
     Field(34, "d2_items", "msg", repeated=True, item="reg2", status=DED),
     Field(35, "unnamed_bool_m", "bool", status=DED))

# DevicesResponse (entrée 4) — §3.10. Header spécial A=0xFC (span), B=0x0100
# (inconnu §5.15) — hors wire. registered = byte +3 (C-struct).
_msg("DevicesResponse",
     Field(1, "unnamed_u64_a", "uint64", status=DED),
     Field(2, "unnamed_u64_b", "uint64", status=DED),
     Field(3, "unnamed_str128", "string", max_size=128, status=DED),  # device id ?
     Field(4, "unnamed_str32_a", "string", max_size=32, status=DED),
     Field(5, "unnamed_i32", "int32", status=DED),
     Field(6, "unnamed_str32_b", "string", max_size=32, status=DED),
     Field(10, "gated_bool", "bool", status=DED),      # gate @0xD8
     Field(11, "unnamed_u64_c", "uint64", status=DED),
     Field(12, "sub3", "msg", item="devresp3", status=DED),
     Field(21, "unnamed_u32", "uint32", status=DED))   # C=5 → 3600

# Error response (entrée 23, décode sur erreurs HTTP in_r5 ∈ [−1998,−999]) — §3.18.
_msg("ErrorResponse",
     Field(1, "error_code", "int32", status=DED),
     Field(2, "message_a", "string", max_size=64, status=DED),
     Field(3, "message_b", "string", max_size=96, status=DED),
     Field(4, "message_c", "string", max_size=96, status=DED))

# --- UNRESOLVED (volume §3.19 / Limites §5.8) -------------------------------
# Deux candidats de layout (entrées e28/e30), sémantique exacte NON résolue
# (chaîne e21..e31 + decode e23 inexpliquée). NE PAS utiliser en production sans
# confirmation par capture dynamique. Payload ≤ 17 octets (fenêtre auStack_50..3F).
_msg("VolumeRequest_e28_CANDIDATE",
     Field(1, "volume", "uint32", status="UNRESOLVED"),
     Field(2, "timestamp_u64", "uint64", status="UNRESOLVED"))
_msg("VolumeRequest_e30_CANDIDATE",
     Field(1, "volume", "int32", status="UNRESOLVED"),
     Field(2, "timestamp_u64", "uint64", status="UNRESOLVED"))

# Non modélisés (payload/descripteur inconnus — ne pas inventer) :
#  * StateRequest (PUT /state, type 7, FUN_10AEA930) — Limites §5.9.
#  * Capabilities (annonce racine /devices, type 9, payload 0x88 via FUN_10AE52FC)
#    — Limites §5.17, descripteur non identifié.
#  * content_encryption_key (§3.20, hors périmètre playback).


# ---------------------------------------------------------------------------
# Encode / decode
# ---------------------------------------------------------------------------


def _s32(v: int) -> int:
    v &= U32_MAX
    return v - (1 << 32) if v >> 31 else v


def _encode_scalar(out: bytearray, field: Field, value) -> None:
    if field.kind == "bool":
        out += encode_varint(1 if value else 0)
    elif field.kind == "int32":
        iv = int(value)
        if not (-2**31 <= iv < 2**31):
            raise HwptpError(f"{field.name}: int32 hors plage {iv}")
        out += encode_varint(iv & U32_MAX)
    elif field.kind == "uint32":
        uv = int(value)
        if not (0 <= uv <= U32_MAX):
            raise HwptpError(f"{field.name}: uint32 hors plage {uv}")
        out += encode_varint(uv)
    elif field.kind == "uint64":
        uv = int(value)
        if not (0 <= uv <= U64_MAX):
            raise HwptpError(f"{field.name}: uint64 hors plage {uv}")
        out += encode_varint(uv)
    else:  # pragma: no cover — guarded by caller
        raise HwptpError(f"{field.name}: kind scalaire attendu")


def _encode_one(out: bytearray, field: Field, value, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise HwptpError("profondeur d'imbrication maximale dépassée")
    if field.kind in ("string", "bytes"):
        raw = value.encode("utf-8") if field.kind == "string" else bytes(value)
        if field.max_size is not None and len(raw) > field.max_size:
            raise HwptpError(
                f"{field.name}: {len(raw)} o > max {field.max_size} (strncpy size)")
        out += encode_tag(field.fn, WT_LEN)
        out += encode_varint(len(raw))
        out += raw
    elif field.kind == "msg":
        payload = encode(field.item, value, depth + 1)
        out += encode_tag(field.fn, WT_LEN)
        out += encode_varint(len(payload))
        out += payload
    else:
        out += encode_tag(field.fn, WT_VARINT)
        _encode_scalar(out, field, value)


def encode(name: str, obj: dict, depth: int = 0) -> bytes:
    """Encode un message (dict {nom_de_champ: valeur}) vers le wire.

    Champ absent / None → non encodé (sémantique présence nanopb simplifiée).
    Repeated : liste (vide → rien). Ordre : ordre du schéma. ``depth`` =
    profondeur d'imbrication interne (garde MAX_DEPTH).
    """
    try:
        schema = MESSAGES[name]
    except KeyError:
        raise HwptpError(f"message inconnu: {name}") from None
    out = bytearray()
    for field in schema:
        value = obj.get(field.name)
        if value is None:
            continue
        if field.repeated:
            if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
                raise HwptpError(
                    f"{field.name}: champ repeated — liste attendue, "
                    f"reçu {type(value).__name__}")
            for item in value:
                _encode_one(out, field, item, depth)
        else:
            if isinstance(value, (list, tuple)):
                raise HwptpError(f"{field.name}: champ non-repeated reçu une liste")
            _encode_one(out, field, value, depth)
    if len(out) > MAX_MESSAGE_BYTES:
        raise HwptpError(f"message {name}: {len(out)} o > limite {MAX_MESSAGE_BYTES}")
    return bytes(out)


def _decode_one(data: bytes, pos: int, field: Field, wt: int, depth: int):
    """Retourne (valeur python, nouvelle position) pour une occurrence."""
    if depth > MAX_DEPTH:
        raise HwptpError("profondeur d'imbrication maximale dépassée")
    if field.kind in ("string", "bytes", "msg"):
        if wt != WT_LEN:
            raise HwptpWireError(
                f"{field.name}: wire_type {wt} inattendu (length-delimited attendu)")
        length, pos = decode_varint(data, pos)
        if pos + length > len(data):
            raise HwptpWireError(f"{field.name}: payload {length} o hors buffer")
        raw = data[pos:pos + length]
        pos += length
        if field.kind == "bytes":
            return raw, pos
        if field.kind == "string":
            try:
                return raw.decode("utf-8"), pos
            except UnicodeDecodeError as exc:
                raise HwptpWireError(f"{field.name}: utf-8 invalide") from exc
        return decode(field.item, raw, depth + 1), pos
    # scalaire
    if wt != WT_VARINT:
        raise HwptpWireError(
            f"{field.name}: wire_type {wt} inattendu (varint attendu)")
    v, pos = decode_varint(data, pos)
    if field.kind == "bool":
        return bool(v), pos
    if field.kind == "int32":
        return _s32(v), pos
    if field.kind == "uint32":
        return v & U32_MAX, pos
    return v, pos  # uint64


def decode(name: str, data: bytes, depth: int = 0) -> dict:
    """Décode un message wire vers dict. Champs inconnus sautés (robustesse).

    Un champ répété absent du wire → clé absente du dict (pas de liste vide) ;
    présent → liste dans l'ordre d'apparition. Un champ singulier apparu deux
    fois → la **dernière** occurrence gagne (struct C firmware : écrasement à
    chaque décode ; sémantique protobuf pour scalaires singuliers).
    ``depth`` = profondeur d'imbrication interne (garde MAX_DEPTH).
    """
    try:
        schema = MESSAGES[name]
    except KeyError:
        raise HwptpError(f"message inconnu: {name}") from None
    if len(data) > MAX_MESSAGE_BYTES:
        raise HwptpWireError(f"message {name}: {len(data)} o > limite")
    by_fn = {}
    for field in schema:
        by_fn.setdefault(field.fn, field)
    obj: dict = {}
    pos = 0
    while pos < len(data):
        fn, wt, pos = decode_tag(data, pos)
        field = by_fn.get(fn)
        if field is None:
            pos = _skip_field(data, pos, wt)
            continue
        value, pos = _decode_one(data, pos, field, wt, depth)
        if field.repeated:
            obj.setdefault(field.name, []).append(value)
        else:
            obj[field.name] = value  # dernière occurrence gagnante
    return obj


# ---------------------------------------------------------------------------
# Topics (§1.1) et dispatch des topics reçus (§1.3)
# ---------------------------------------------------------------------------

HWPTP_V1 = "hm://hwptp/v1"


def topic_devices_root() -> str:
    """Racine devices — topic d'enregistrement (DevicesRequest, type 8 puis 7)."""
    return f"{HWPTP_V1}/devices"


def topic_tsv() -> str:
    return f"{HWPTP_V1}/tsv"


def _device_base(uuid: str) -> str:
    return f"{HWPTP_V1}/devices/{uuid}"


def topic_device_root(uuid: str) -> str:
    """Racine %s/devices/%s (annonce capabilities, type 9 — payload inconnu)."""
    return _device_base(uuid)


def topic_state(uuid: str) -> str:
    """PUT/GET état (%s/devices/%s/state)."""
    return f"{_device_base(uuid)}/state"


def topic_state_conflict(uuid: str) -> str:
    return f"{_device_base(uuid)}/state_conflict"


def topic_volume(uuid: str) -> str:
    return f"{_device_base(uuid)}/volume"


def topic_play(uuid: str) -> str:
    return f"{_device_base(uuid)}/play"


def topic_set_shuffle(uuid: str) -> str:
    return f"{_device_base(uuid)}/set_shuffle"


def topic_set_repeat(uuid: str) -> str:
    return f"{_device_base(uuid)}/set_repeat"


def topic_pull_playback(uuid: str) -> str:
    return f"{_device_base(uuid)}/pull_playback"


def topic_queue(uuid: str) -> str:
    return f"{_device_base(uuid)}/queue"


# Topics reçus (dispatcher FUN_10aee5e8, strcmp — §1.3). Mapping documenté :
# replace_state / observe_state / stop_and_observe → ReplaceStateCommand (§3.2) ;
# set_volume → SetVolumeCommand (§3.16). log_out / ping / product_state_change :
# message NON documenté statiquement → pas de mapping (ne pas inventer).
RECEIVED_TOPIC_MESSAGES = {
    "replace_state": "ReplaceStateCommand",
    "observe_state": "ReplaceStateCommand",
    "stop_and_observe": "ReplaceStateCommand",
    "set_volume": "SetVolumeCommand",
}

# Topics émis → message (pour l'outil de capture / test d'interop) :
SENT_TOPIC_MESSAGES = {
    "state": "ReplaceStateCommand",        # PUT /state : StateRequest payload INCONNU (§5.9) —
                                           # la réponse est StateResponse (§3.1) ; le PUT lui-même
                                           # n'est PAS encodable (Limites).
    "state_conflict": "StateConflictRequest",
    "play": "PlayCommand",
    "set_shuffle": "ConnectShuffleRequest",
    "set_repeat": "ConnectRepeatRequest",
    "pull_playback": "ConnectPullPlaybackRequest",
    "queue": "AddToQueueCommand",
    "devices": None,                        # DevicesRequest (register)
    "tsv": "TSV",
}


def topic_suffix(topic: str) -> str | None:
    """Extrait le suffixe connu d'un topic hwptp (ex. « replace_state », « tsv »).

    Formes (§1.1) : ``hm://hwptp/v1/<nu>`` (tsv), ``…/devices`` (racine
    enregistrement), ``…/devices/<uuid>/<suffix>``. ``…/devices/<uuid>`` (racine
    capabilities, payload inconnu §5.17) et tout topic non-hwptp → None.
    """
    if not topic.startswith(HWPTP_V1):
        return None
    rest = topic[len(HWPTP_V1):].lstrip("/")
    parts = [p for p in rest.split("/") if p]
    if not parts:
        return None
    if parts[0] == "devices":
        if len(parts) == 1:
            return "devices"       # racine nue — topic d'enregistrement
        if len(parts) == 2:
            return None            # /devices/<uuid> — racine capabilities
        return parts[-1]           # /devices/<uuid>/<suffix>
    return parts[-1]


def decode_topic(topic: str, payload: bytes) -> tuple[str, dict] | None:
    """Décode un payload reçu sur un topic hwptp. None si topic non mappé."""
    suffix = topic_suffix(topic)
    if suffix is None:
        return None
    name = RECEIVED_TOPIC_MESSAGES.get(suffix)
    if name is None:
        return None
    return name, decode(name, payload)


def encode_topic(topic: str, obj: dict) -> bytes:
    """Encode un payload à émettre sur un topic hwptp (émetteur côté sonosvm)."""
    suffix = topic_suffix(topic)
    if suffix is None:
        raise HwptpError(f"topic hwptp non reconnu: {topic}")
    name = SENT_TOPIC_MESSAGES.get(suffix)
    if name is None:
        if suffix == "devices":
            name = "DevicesRequest"
        else:
            raise HwptpError(f"pas de message émettable pour /{suffix}")
    return encode(name, obj)