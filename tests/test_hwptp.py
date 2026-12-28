"""Tests du codec hwptp (round-trip wire, schéma §3, topics §1).

Run: python3 tests/test_hwptp.py
Référence : sonosvm/docs/HWPTP_NANOPB.md (§2.7 wire résolu = protobuf standard ;
§3 tables de messages ; Limites §5 respectées — rien d'inventé).
"""
import sys
sys.path.insert(0, "src")
from sonosvm.hwptp import (
    HwptpError, HwptpWireError,
    encode_varint, decode_varint, encode_tag, decode_tag,
    encode, decode, MESSAGES,
    topic_devices_root, topic_tsv, topic_state, topic_pull_playback,
    topic_suffix, decode_topic, encode_topic,
    RECEIVED_TOPIC_MESSAGES,
)

FAIL = []
def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


# --- 1. varint -------------------------------------------------------------

for v in (0, 1, 127, 128, 300, 16382, 16383, 16384, 2**31 - 1, 2**32 - 1,
          2**63, 2**64 - 1):
    b = encode_varint(v)
    back, pos = decode_varint(b)
    ck(back == v and pos == len(b), f"varint round-trip {v} ({len(b)} o)")

ck(encode_varint(300) == b"\xac\x02", "varint 300 = 0xAC 0x02 (protobuf standard)")
ck(encode_varint(16383) == b"\xff\x7f", "varint 16383 = 0xFF 0x7F (2 o, classe <16384)")
ck(len(encode_varint(16384)) == 3, "varint 16384 = 3 o (classe >16383)")
ck(len(encode_varint(2**32 - 1)) == 5, "varint u32 max = 5 o (dépli décodeur 0/7/14/21/28)")
try:
    encode_varint(-1)
    ck(False, "varint négatif refusé")
except HwptpError:
    ck(True, "varint négatif refusé")

# --- 2. tags -----------------------------------------------------------------

for fn in list(range(1, 36)):
    for wt in (0, 2):
        t = encode_tag(fn, wt)
        f2, w2, pos = decode_tag(t)
        ck((f2, w2) == (fn, wt) and pos == len(t), f"tag round-trip fn={fn} wt={wt}")

# tag fn=4 wt=2 → (4<<3)|2 = 34 = 0x22 (table §3.1 StateResponse)
ck(encode_tag(4, 2) == b"\x22", "tag fn4/wt2 = 0x22 (§3.1)")
ck(encode_tag(5, 2) == b"\x2a", "tag fn5/wt2 = 0x2A (§3.1 first_state)")
ck(encode_tag(6, 2) == b"\x32", "tag fn6/wt2 = 0x32 (§3.1 state_ref)")

# --- 3. round-trips par message ----------------------------------------------

def rt(name, obj):
    data = encode(name, obj)
    back = decode(name, data)
    ck(back == obj, f"{name} round-trip ({len(data)} o)")
    return data

rt("first_state", {"state_index": 5, "paused": True})
rt("first_state", {"state_index": -1, "paused": False})   # int32 négatif → u32 varint 5 o
rt("pair", {"value": 150, "flag": False})
rt("state_ref", {"state_machine_id": "RINCON_5D5C7E012345_012", "state_id": "abc123",
                 "unnamed_bool": True})
rt("timing", {"unnamed_i32_a": 0, "timestamp": 1703000000, "unnamed_u32": 7,
              "unnamed_i32_b": -2, "available": True, "unnamed_i32_c": 3,
              "unnamed_i32_d": 1000})
rt("SetVolumeCommand", {"volume": 30})
rt("ConnectShuffleRequest", {"value": True})
rt("ConnectRepeatRequest", {"value": 1})
rt("ConnectPullPlaybackRequest", {"unnamed_bool": False, "unnamed_u32": 42})
rt("AddToQueueCommand", {"uri": "x-rincon-queue:RINCON_5D5C7E012345_012#0"})
rt("ErrorResponse", {"error_code": -1403, "message_a": "m1", "message_b": "m2",
                     "message_c": "m3"})
rt("TSV", {"play_track": "spotify:track:4cOdK2wGLEJWK6zt2FBRew", "ms_played": 61000,
           "unnamed_str16": "s16", "unnamed_u64": 2**40,
           "playback_id_v3": "PID3abcdefghij", "next_playback_id": "PID4xyz",
           "unnamed_str32": "s32", "unnamed_str30": "s30"})

rec = {"state_id": "state-0001", "unnamed_bool": True, "unnamed_u32": 99,
       "pairs": [{"value": i, "flag": bool(i % 2)} for i in range(5)],
       "unnamed_u32_b": 12, "table_i32": list(range(10)),
       "unnamed_str33": "s33", "unnamed_str65": "u" * 65}
rt("state_record", rec)

track = {"unnamed_str128_a": "a" * 128, "unnamed_str40_a": "b" * 40,
         "unnamed_str40_b": "c" * 40, "unnamed_str128_b": "d" * 128,
         "unnamed_str128_c": "e" * 128, "unnamed_str64_a": "f" * 64,
         "unnamed_str64_b": "g" * 64, "unnamed_str64_c": "h" * 64,
         "sub_elements": [{"unnamed_i32_a": 1}, {"unnamed_i32_a": 2}],
         "blob20": bytes(range(20)), "unnamed_u32": 3, "unnamed_i32_a": -1,
         "unnamed_i32_b": -1, "unnamed_i32_c": 4, "unnamed_str64_d": "i" * 64,
         "unnamed_u32_b": 30000, "unnamed_u32_c": 0,
         "external_url": "file-media/rincon_track.mp3", "unnamed_i32_d": 7}
rt("track_info", track)

sm = {"state_machine_id": "RINCON_5D5C7E012345_012", "items": [track, track],
      "records": [rec], "flags": [True, False, True]}
rt("state_machine", sm)

rt("StateResponse", {"state_machine": sm, "first_state": {"state_index": 0,
                                                          "paused": False},
                     "state_ref": {"state_machine_id": "RINCON_5D5C7E012345_012",
                                   "state_id": "state-0001", "unnamed_bool": False}})

rsc = {"state_ref": {"state_machine_id": "RINCON_X_012", "state_id": "s1",
                     "unnamed_bool": True},
       "state_machine": sm, "first_state_a": {"state_index": 1, "paused": True},
       "unnamed_i32": -5, "first_state_b": {"state_index": 2, "paused": False},
       "unnamed_u32": 88}
rt("ReplaceStateCommand", rsc)

scr = {"state_ref": {"state_machine_id": "RINCON_X_012", "state_id": "s1",
                     "unnamed_bool": True},
       "refs": [{"state_machine_id": "RINCON_X_012", "state_id": f"s{i}",
                 "unnamed_bool": False} for i in range(3)],
       "u64s": [1703000001, 1703000002, 1703000003],
       "timing": {"unnamed_i32_a": 0, "timestamp": 1703000000, "unnamed_u32": 0,
                  "unnamed_i32_b": 0, "available": True, "unnamed_i32_c": 0,
                  "unnamed_i32_d": 1000},
       "unnamed_bool": True}
rt("StateConflictRequest", scr)

rt("StateConflictResponse", {"items": [rsc, dict(rsc, unnamed_i32=3)]})

rt("DevicesResponse", {"unnamed_u64_a": 2**50, "unnamed_u64_b": 7,
                       "unnamed_str128": "dev-id" * 10, "unnamed_str32_a": "s32a",
                       "unnamed_i32": 19, "unnamed_str32_b": "s32b",
                       "gated_bool": True, "unnamed_u64_c": 9,
                       "sub3": {"unnamed_u64": 2**33, "unnamed_i32": -7},
                       "unnamed_u32": 3600})

rt("DevicesRequest", {"unnamed_bool_a": True, "unnamed_bool_b": False,
                      "unnamed_bool_c": True, "unnamed_str65": "z" * 65,
                      "unnamed_u64": 5, "gated_bool_a": True,
                      "unnamed_bool_d": False, "unnamed_bool_e": True,
                      "unnamed_i32": 2, "unnamed_bool_f": True,
                      "unnamed_bool_g": False, "unnamed_u32_a": 11,
                      "unnamed_bool_h": True, "unnamed_bool_i": False,
                      "unnamed_bool_j": True, "unnamed_u32_b": 12,
                      "unnamed_bool_k": False,
                      "d29_items": [{"unnamed_i32": 1, "unnamed_str65": "q",
                                     "unnamed_bool": True},
                                    {"unnamed_i32": 2, "unnamed_str65": "r",
                                     "unnamed_bool": False}],
                      "gated_bool_b": True,
                      "d30_items": [{"unnamed_i32": 3, "unnamed_u64": 2**40},
                                    {"unnamed_i32": 4, "unnamed_u64": 2**41}],
                      "unnamed_u64_b": 6, "unnamed_bool_l": True,
                      "d2_items": [{"unnamed_bool_a": True, "unnamed_bool_b": False},
                                   {"unnamed_bool_a": False, "unnamed_bool_b": True}],
                      "unnamed_bool_m": False})

play = {"url": "x-sonos-http:track.mp3", "unnamed_i32_a": -1, "unnamed_i32_b": -1,
        "sub20": {"unnamed_str63": "s63", "unnamed_str511_a": "u" * 511,
                  "unnamed_str511_b": "v" * 511, "unnamed_str16": "s16"},
        "unnamed_u32": 4, "unnamed_i32_c": -1,
        "sub21": {"unnamed_u64": 2**32, "table_a37": list(range(37)),
                  "table_b37": list(range(37, 74))},
        "unnamed_str65": "pid-ish", "unnamed_i32_d": -1}
rt("PlayCommand", play)

rt("play20", play["sub20"])
rt("play21", play["sub21"])
rt("reg29", {"unnamed_i32": 1, "unnamed_str65": "s", "unnamed_bool": True})
rt("reg30", {"unnamed_i32": 2, "unnamed_u64": 3})
rt("reg2", {"unnamed_bool_a": True, "unnamed_bool_b": False})
rt("devresp3", {"unnamed_u64": 4, "unnamed_i32": 5})
rt("VolumeRequest_e28_CANDIDATE", {"volume": 25, "timestamp_u64": 1703000000})
rt("VolumeRequest_e30_CANDIDATE", {"volume": -1, "timestamp_u64": 1703000000})

# --- 4. sémantique wire ciblée ------------------------------------------------

# first_state {state_index: 150, paused: True} → 08 96 01 10 01 (protobuf standard)
data = encode("first_state", {"state_index": 150, "paused": True})
ck(data == bytes([0x08, 0x96, 0x01, 0x10, 0x01]),
   f"first_state bytes attendus 08 96 01 10 01, obtenu {data.hex(' ')}")

# int32 -1 → varint u32 (FF FF FF FF 0F), 5 octets — pas d'extension signe 64 bits
data = encode("ConnectRepeatRequest", {"value": -1})
ck(data[1:6] == bytes([0xFF, 0xFF, 0xFF, 0xFF, 0x0F]),
   f"int32 -1 → varint u32 5 o, obtenu {data.hex(' ')}")
ck(decode("ConnectRepeatRequest", data) == {"value": -1}, "int32 -1 round-trip signé")

# champs absents → clés absentes au décodage ; repeated vide → rien
ck(decode("first_state", encode("first_state", {"state_index": 1})) == {"state_index": 1},
   "champ absent non encodé")
ck("paused" not in decode("first_state", encode("first_state", {"state_index": 1})),
   "paused absent du décodé")
ck(encode("state_machine", {"state_machine_id": "x", "items": [], "records": []})
   == encode_tag(1, 2) + encode_varint(1) + b"x", "liste repeated vide → rien sur le wire")

# déterminisme : même objet → mêmes octets
ck(encode("TSV", {"play_track": "t", "ms_played": 5}) == encode("TSV", {"play_track": "t", "ms_played": 5}),
   "encodage déterministe")

# --- 5. robustesse : champs inconnus sautés -----------------------------------

# wire: fn99 wt0 (varint 300) + fn98 wt2 (b"skip") + first_state connu
wire = (encode_tag(99, 0) + encode_varint(300)
        + encode_tag(98, 2) + encode_varint(4) + b"skip"
        + encode_tag(1, 0) + encode_varint(7))
ck(decode("first_state", wire) == {"state_index": 7}, "champs inconnus fn99/fn98 sautés")

# --- 6. erreurs ----------------------------------------------------------------

try:
    encode("AddToQueueCommand", {"uri": "u" * 512})
    ck(False, "string > max_size refusée")
except HwptpError:
    ck(True, "string > max_size refusée")
try:
    decode("first_state", b"\x08")          # varint tronqué
    ck(False, "varint tronqué → HwptpWireError")
except HwptpWireError:
    ck(True, "varint tronqué → HwptpWireError")
try:
    encode("MessageInexistant", {})
    ck(False, "message inconnu → HwptpError")
except HwptpError:
    ck(True, "message inconnu → HwptpError")
try:
    decode("first_state", encode_tag(2, 0) + encode_varint(1))  # wt inattendu pour bool? non — bool est varint; testons string
    ck(True, "bool accepte wt0 (corrige)")
except HwptpWireError:
    ck(False, "bool wt0 inattendu")
try:
    decode("AddToQueueCommand", encode_tag(1, 0) + encode_varint(5))  # string attend wt2
    ck(False, "string avec wt0 → HwptpWireError")
except HwptpWireError:
    ck(True, "string avec wt0 → HwptpWireError")

# --- 6bis. profondeur, doublons, repeated ---------------------------------------

# Imbrication malveillante : track_info.sub_elements (fn2, self-nesting) —
# > MAX_DEPTH niveaux → HwptpError propre (pas RecursionError).
payload = encode("track_info", {"unnamed_i32_a": 1})
for _ in range(40):
    payload = encode_tag(2, 2) + encode_varint(len(payload)) + payload
try:
    decode("track_info", payload)
    ck(False, "imbrication > MAX_DEPTH → HwptpError")
except HwptpError:
    ck(True, "imbrication > MAX_DEPTH → HwptpError")
except RecursionError:
    ck(False, "imbrication > MAX_DEPTH → RecursionError (garde profondeur cassée)")

# doublon de champ singulier : dernière occurrence gagnante (struct C firmware)
wire = encode_tag(1, 0) + encode_varint(11) + encode_tag(1, 0) + encode_varint(22)
ck(decode("first_state", wire) == {"state_index": 22}, "doublon fn1 → dernière gagne")

# repeated : un str (itérable piégeux) est refusé proprement
try:
    encode("state_machine", {"items": "abc"})
    ck(False, "repeated ← str refusé")
except HwptpError:
    ck(True, "repeated ← str refusé")

# --- 7. topics ------------------------------------------------------------------

ck(topic_devices_root() == "hm://hwptp/v1/devices", "topic racine devices")
ck(topic_tsv() == "hm://hwptp/v1/tsv", "topic tsv")
ck(topic_state("UUID1") == "hm://hwptp/v1/devices/UUID1/state", "topic state")
ck(topic_pull_playback("UUID1") == "hm://hwptp/v1/devices/UUID1/pull_playback",
   "topic pull_playback")

ck(topic_suffix("hm://hwptp/v1/devices/UUID1/replace_state") == "replace_state",
   "suffix replace_state")
ck(topic_suffix("hm://hwptp/v1/tsv") == "tsv", "suffix tsv nu")
ck(topic_suffix("hm://other/v1/x") is None, "topic non-hwptp → None")

payload = encode("ReplaceStateCommand", rsc)
got = decode_topic("hm://hwptp/v1/devices/UUID1/replace_state", payload)
ck(got is not None and got[0] == "ReplaceStateCommand" and got[1] == rsc,
   "decode_topic replace_state → ReplaceStateCommand round-trip")
got = decode_topic("hm://hwptp/v1/devices/UUID1/set_volume",
                   encode("SetVolumeCommand", {"volume": 22}))
ck(got == ("SetVolumeCommand", {"volume": 22}), "decode_topic set_volume")
ck(decode_topic("hm://hwptp/v1/devices/UUID1/ping", b"") is None,
   "topic ping non mappé → None (non documenté statiquement)")
ck("log_out" not in RECEIVED_TOPIC_MESSAGES and "ping" not in RECEIVED_TOPIC_MESSAGES,
   "log_out/ping/product_state_change sans mapping (ne pas inventer)")

ck(encode_topic("hm://hwptp/v1/devices/UUID1/queue",
                {"uri": "x-rincon-queue:UUID1#0"})
   == encode("AddToQueueCommand", {"uri": "x-rincon-queue:UUID1#0"}),
   "encode_topic queue → AddToQueueCommand")
ck(encode_topic("hm://hwptp/v1/devices", {}) == encode("DevicesRequest", {}),
   "encode_topic devices racine → DevicesRequest")

# --- 8. schéma -------------------------------------------------------------------

ck(len(MESSAGES) >= 24, f"registre de messages complet ({len(MESSAGES)} entrées)")
# cohérence interne : chaque item référencé existe
for name, schema in MESSAGES.items():
    for f in schema:
        if f.item is not None:
            ck(f.item in MESSAGES, f"{name}.{f.name} → item {f.item} existe")
        ck(f.fn >= 1, f"{name}.{f.name} fn >= 1")

print()
if FAIL:
    print(f"{len(FAIL)} ÉCHEC(S): " + "; ".join(FAIL))
    sys.exit(1)
print("TEST HWPTP OK — codec protobuf-standard conforme §2.7/§3 (round-trips, topics, robustesse)")