"""Fix 2 (23/12) — pin de non-régression : description retail conforme fw86.10.

Le commit c104a3d a aligné la description sur le retail ZP120 (Connect:Amp,
model 17, fw 86.10). Ce sont les champs qui laissent passer les gates de
compatibilité description du vrai fw (AddMember 800/806 → 807 SUCCESS,
observé 23/12 00:26:47, log code 185 — RAPPORT_GROUPEMENT_NUIT_2026-12-23).
Ce test pince la description RENDUE (tokens templates.py + fixture
htdocs8611) pour les identités minimale et donor.

⚠️ Aucun secret de l'identité n'est imprimé : seules des valeurs retail
génériques (modelNumber, versions…) et des noms de tokens sont affichés.

Run: python3 tests/test_description.py
"""
import os, re, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))

from sonosvm.identity import Identity
from sonosvm import templates

HTD = os.path.join(HERE, "fixtures", "htdocs8611")

FAIL = []
def ck(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)

TOKEN_RE = re.compile(r"#[A-Z][A-Z0-9_]*#")


def check_xml(xml, label):
    try:
        ET.fromstring(xml)
        ck(True, f"{label} : description parse en XML valide")
    except ET.ParseError as e:
        ck(False, f"{label} : erreur de parse XML ({e})")
    toks = sorted(set(TOKEN_RE.findall(xml)))
    ck(not toks, f"{label} : aucun #TOKEN# non résolu ({toks[:5]})")


def main():
    # 1. Identité minimale (défauts) — conforme structurelle
    xml_min = templates.device_description(HTD, Identity())
    check_xml(xml_min, "minimale")

    # 2. Identité de référence synthétique (ZP120 retail) — sans donnée perso
    donor = os.path.join(HERE, "tests", "fixtures_identity.json")
    if not os.path.exists(donor):
        print("SKIP : tests/fixtures_identity.json absent")
    else:
        idn = Identity.load(donor)
        xml = templates.device_description(HTD, idn)
        ck("<modelNumber>ZP120</modelNumber>" in xml,
           "donor : <modelNumber>ZP120</modelNumber> (zp_tag)")
        ck("<zoneType>3</zoneType>" in xml,
           "donor : <zoneType>3</zoneType> (series C100)")
        ck("<audioTxProtocol><version>3</version></audioTxProtocol>" in xml,
           "donor : audioTxProtocol version 3 (imbriqué)")
        ck("<nsVersion>42</nsVersion>" in xml,
           "donor : <nsVersion>42</nsVersion>")
        ck("<hardwareVersion>1.17.3.1-2.1</hardwareVersion>" in xml,
           "donor : hardwareVersion 1.17.3.1-2.1")
        ck("<displayVersion>17.2.7</displayVersion>" in xml,
           "donor : displayVersion 17.2.7")
        check_xml(xml, "donor")

    print()
    if FAIL:
        print(f"{len(FAIL)} FAILURE(S):")
        for m in FAIL:
            print(" - " + m)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()