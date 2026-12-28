"""Tests système de profils modèle (offline — résout l'identité + construit
un Device par profil). Pas de multicast, pas de réseau.

Run: python3 tests/test_profiles.py
"""
import sys
sys.path.insert(0, "src")
from sonosvm.profiles import (resolve_identity, list_profiles, load_profile,
                              DEFAULT_PROFILE, _META_KEYS)
from sonosvm.identity import Identity
from sonosvm.device import Device

FAIL = []
def ck(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)

DONOR = "tests/fixtures_identity.json"
HTD = "fixtures/htdocs8611"

# Champs clés EXPLICITES par profil (capture 23/12 — smoke vérifié).
# `disp` pinné seulement quand explicite dans le JSON profil : sub/zp90 ne
# posent pas display_version → fallback sur l'identité de base (non pinné ici,
# « n'invente rien »).
#
# Profils « catalogue seul » (MODEL_CATALOG §2, ajout 23/12) : `disp` = la
# troncature de software_version, car ces profils posent explicitement
# display_version "" (sentinelle « pas de GT » — identity.py:58-63).
EXPECTED = {
    # --- profils GT (capture réelle / donateur) ---
    "connect_amp": dict(zp_tag="ZP120", model=17, sw="86.10-80260", disp="17.2.7"),
    "era_100":     dict(zp_tag="S57",   model=49, sw="97.1-80312",  disp="18.8"),
    "sub":         dict(zp_tag="Sub",   model=8,  sw="86.12-83150", disp=None),
    "zp90":        dict(zp_tag="ZP90",  model=17, sw="86.12-83150", disp=None),
    # --- famille 8 FENWAY / 9 LIMELIGHT / 12 FILLMORE / 13 ENCORE (fw 86) ---
    "play1":       dict(zp_tag="S1",    model=8,  sw="86.12-83150", disp="86.12"),
    "playbar":     dict(zp_tag="S9",    model=9,  sw="86.12-83150", disp="86.12"),
    "play3":       dict(zp_tag="S3",    model=12, sw="86.12-83150", disp="86.12"),
    "play5":       dict(zp_tag="S6",    model=13, sw="86.12-83150", disp="86.12"),
    # --- famille 23 ELREY/ELRAY … 52 GAMBIT (fw 98) ---
    "beam":           dict(zp_tag="S14", model=23, sw="98.1-83231", disp="98.1"),
    "amp":            dict(zp_tag="S16", model=24, sw="98.1-83231", disp="98.1"),
    "move":           dict(zp_tag="S17", model=25, sw="98.1-83231", disp="98.1"),
    "sonos_one_gen2": dict(zp_tag="S18", model=26, sw="98.1-83231", disp="98.1"),
    "arc":            dict(zp_tag="S19", model=27, sw="98.1-83231", disp="98.1"),
    "arc_sl":         dict(zp_tag="S34", model=27, sw="98.1-83231", disp="98.1"),
    "arc_ultra":      dict(zp_tag="S45", model=41, sw="98.1-83231", disp="98.1"),
    "five":           dict(zp_tag="S24", model=30, sw="98.1-83231", disp="98.1"),
    "sub_gen3":       dict(zp_tag="Sub", model=32, sw="98.1-83231", disp="98.1"),
    "roam":           dict(zp_tag="S27", model=33, sw="98.1-83231", disp="98.1"),
    "roam_sl":        dict(zp_tag="S35", model=33, sw="98.1-83231", disp="98.1"),
    "roam_2":         dict(zp_tag="S54", model=33, sw="98.1-83231", disp="98.1"),
    "beam_gen2":      dict(zp_tag="S31", model=35, sw="98.1-83231", disp="98.1"),
    "ray":            dict(zp_tag="S36", model=36, sw="98.1-83231", disp="98.1"),
    "era_100_optimo": dict(zp_tag="S39", model=38, sw="98.1-83231", disp="98.1"),
    "era_300":        dict(zp_tag="S41", model=38, sw="98.1-83231", disp="98.1"),
    "era_100_pro":    dict(zp_tag="S48", model=38, sw="98.1-83231", disp="98.1"),
    "move_2":         dict(zp_tag="S44", model=40, sw="98.1-83231", disp="98.1"),
    "era_100_sl":     dict(zp_tag="S62", model=49, sw="98.1-83231", disp="98.1"),
    "play":           dict(zp_tag="S58", model=51, sw="98.1-83231", disp="98.1"),
    "beam_ultra":     dict(zp_tag="S59", model=52, sw="98.1-83231", disp="98.1"),
}


def test_list_profiles():
    names = list_profiles()
    ck(set(EXPECTED) <= set(names), f"list_profiles() ⊇ attendu : {names}")
    ck(DEFAULT_PROFILE == "connect_amp",
       f"DEFAULT_PROFILE = connect_amp (got {DEFAULT_PROFILE})")


def test_no_untested_profile():
    # Tout profil présent dans profiles/ doit être pinné dans EXPECTED
    # (évite un JSON ajouté sans couverture).
    orphans = sorted(set(list_profiles()) - set(EXPECTED))
    ck(not orphans, f"aucun profil non pinné dans EXPECTED (orphelins : {orphans})")


def test_profile_fields():
    for name, exp in EXPECTED.items():
        idn = resolve_identity(DONOR, name)
        ck(idn.zp_tag == exp["zp_tag"],
           f"{name}: zp_tag={exp['zp_tag']} (got {idn.zp_tag})")
        ck(int(idn.model) == exp["model"],
           f"{name}: model={exp['model']} (got {idn.model})")
        ck(idn.software_version == exp["sw"],
           f"{name}: software_version={exp['sw']} (got {idn.software_version})")
        if exp["disp"] is not None:
            ck(idn.display_version_effective == exp["disp"],
               f"{name}: display_version_effective={exp['disp']} "
               f"(got {idn.display_version_effective})")


def test_profile_overrides_donor():
    # R1 priorité : les champs du profil priment sur le fichier d'identité.
    # donor = connect_amp (ZP120/17/86.10) ; era_100 doit imposer S57/49/97.1.
    base = resolve_identity(DONOR, None)
    ck(base.zp_tag == "ZP120" and base.software_version == "86.10-80260",
       f"donor défaut (connect_amp) ZP120/86.10 "
       f"(got {base.zp_tag}/{base.software_version})")
    era = resolve_identity(DONOR, "era_100")
    ck(era.zp_tag == "S57" and int(era.model) == 49,
       f"era_100 overrides donor → S57/49 (got {era.zp_tag}/{era.model})")
    ck(era.software_version == "97.1-80312",
       f"era_100 overrides donor fw → 97.1-80312 (got {era.software_version})")


def test_device_builds():
    for name in EXPECTED:
        try:
            idn = resolve_identity(DONOR, name)
            dev = Device(idn, HTD)
            ck(dev.player is not None, f"{name}: Device construit (player ok)")
        except Exception as e:
            ck(False, f"{name}: Device construit — {type(e).__name__}: {e}")


def test_load_profile_meta():
    for name in EXPECTED:
        prof = load_profile(name)
        ck("label" in prof and "fw_gen" in prof,
           f"{name}: profil JSON a label + fw_gen")


def test_profile_shape():
    """Garde-fous « n'invente rien » sur la forme des profils.

    - toute clé de haut niveau est soit méta, soit un champ réel d'Identity
      (une faute de frappe passerait sinon inaperçue — apply_profile l'ignore) ;
    - fw_gen cohérent avec le major de software_version ;
    - chaque profil cite la ligne de MODEL_CATALOG qui le fonde ;
    - display_version "" (sentinelle) ⇒ troncature de software_version.
    """
    fields = set(Identity.__dataclass_fields__)
    for name in EXPECTED:
        prof = load_profile(name)
        unknown = sorted(k for k in prof
                         if k not in fields and k not in _META_KEYS
                         and k != "profile")
        ck(not unknown, f"{name}: aucune clé de haut niveau inconnue "
                        f"(inconnues : {unknown})")
        sw = prof["software_version"]
        ck(prof["fw_gen"] == int(sw.split(".")[0]),
           f"{name}: fw_gen {prof['fw_gen']} == major de software_version {sw}")
        ck(any("MODEL_CATALOG" in n for n in prof.get("notes", [])),
           f"{name}: notes citent MODEL_CATALOG (traçabilité GT)")
        idn = resolve_identity(DONOR, name)
        if prof.get("display_version") == "":
            ck(idn.display_version_effective == sw.split("-")[0],
               f"{name}: display_version \"\" → troncature {sw.split('-')[0]} "
               f"(got {idn.display_version_effective})")


if __name__ == "__main__":
    for fn in (test_list_profiles, test_no_untested_profile,
               test_profile_fields, test_profile_overrides_donor,
               test_device_builds, test_load_profile_meta, test_profile_shape):
        print("==", fn.__name__)
        fn()
    print("\n%d failures" % len(FAIL))
    sys.exit(1 if FAIL else 0)