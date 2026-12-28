"""Zone-player identity for sonosvm.

Identity values are NOT hardcoded here: each virtual speaker's identity lives in
a separate JSON file (e.g. ``identities/my_speaker.json`` — gitignored, mode 600),
loaded via ``Identity.load(path)`` or ``sonosvm serve --identity <file>``.
Dataclass defaults are a neutral deterministic placeholder (fake locally
administered MAC / household — zero values, no donor data), so unit tests never
carry a real identity. ``Identity.fresh()`` mints a random fake identity.
See docs/IDENTITY.md.

Les constantes de modèle (au-delà des champs [M] ci-dessous : capabilities,
deviceFeatures, ZGS, mémoire/flash…) vivent dans les profils ``profiles/*.json``
— fusion via ``profiles.resolve_identity()`` ; voir docs/MODEL_PROFILES.md.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field, asdict
from pathlib import Path


def mac_to_uuid(mac: str) -> str:
    """Sonos UDN body = RINCON_<MAC-hex-uppercase>01400 (observed donor + NOTIFY)."""
    return "RINCON_" + mac.replace(":", "").upper() + "01400"


@dataclass
class Identity:
    serial: str = "020000000001G"       # neutral placeholder — donor: identities/donor.json
    mac: str = "02:00:00:00:00:01"      # locally administered, unicast — fake by design
    uuid: str = ""                      # RINCON_...01400, derived from mac
    model: int = 17
    submodel: int = 3
    revision: int = 1
    series_id: str = "C100"
    zone_type: str = ""                 # #ZONETYPE# dd — "" = logique historique
                                        # (« 3 » si series_id C100, sinon « ») ;
                                        # profil : era_100 « 58 » (GT fixture)
    hw_version: int = 0x5c01            # Connect:Amp family (donor 'hardwareVersion')
    region: int = 2
    hwfeatures: str = "0x20"
    hw_version_str: str = ""           # forme announcement retail — GT ZP120 23/12: "1.17.3.1-2.1"
    extra_version: str = ""            # GT ZP120 23/12: "OTP: 1.1.1(1-17-3-2.1)"
    ns_version: str = ""               # GT ZP120 fw86.10 23/12: "42"
    port: int = 1400
    zone_name: str = "SonosVM"                          # neutral placeholder
    display_name: str = "Connect:Amp"                   # #DISPLAY_NAME# (model-generic)
    vendor_name: str = "Sonos"
    host: str = "127.0.0.1"                            # rendered per-interface at runtime
    household_id: str = "Sonos_0000000000000000000000"  # neutral fake — donor: identities/donor.json
    muse_household_id: str = "Sonos_0000000000000000000000.00000000000000000000"
    household_name: str = "Sonos"                 # nom du foyer (WS museHHName) —
                                                  # réel : identities/donor.json (gitignoré)
    location_id: str = "lc_00000000000000000000000000000000"
    # Software versions — observed in donor artefacts (device_description / syssettings)
    software_version: str = "86.11-82170"
    display_version: str = ""           # version courte « display » EXPLICITE
                                        # (champ profil/identité — addendum
                                        # 23/12 : connect_amp 17.2.7, era_100
                                        # 18.8 = GT réels) ; "" = fallback
                                        # troncature software_version (voir
                                        # display_version_effective)
    sw_generation: int = 2
    infohash: str = ""              # mDNS TXT `infohash=` (b64url 32 o ; capture donateur
                                    # 24 fév. : varie selon le nom d'instance, formule
                                    # inconnue — PAS un sha256 pur des htdocs, testé) +
                                    # SSDP X-SONOS-INFOHASH seulement si fw ≥ 87 (l'Era
                                    # fw 97.1 l'émet, le donateur fw 86 non — binaire .orig fw86.0-67170,
                                    # chaîne INFOHASH absente, vérifié 22/12).
                                    # ⚠️ GT live 22/12 : le ZP120 réel fw 86.10 l'ÉMET
                                    # (ZonePlayer:1 uniquement, 43 car. b64url) — la gate
                                    # ≥87 contredit donc ce GT ; gardée en l'état car la
                                    # formule de la valeur est inconnue (« n'invente rien »).
                                    # En SSDP la VM ne l'attache qu'à ZonePlayer:1 (MED-5).
                                    # "" = omit partout.
    min_compatible_version: str = "80.0"
    legacy_compatible_version: str = "58.1"
    api_version: str = "1.54.1"
    min_api_version: str = "1.1.0"
    boot_seq: int = 1                  # increments each boot; X-RINCON-BOOTSEQ
    variant: int = 1
    # SSDP SERVER comment tag; "ZP120" observed on the same-household S2-gen
    # Connect:Amp (capture 2026-12-22). Adjust per target model.
    zp_tag: str = "ZP120"
    ssdp_tag: str = ""                  # tag entre parenthèses du SERVER SSDP/HTTP
                                        # — "" = fallback zp_tag (convention fw86 :
                                        # chaîne produit complète) ; profil fw97 :
                                        # era_100 « ZPS57 » (« Z »+modelNumber, GT)
    amp_on_time: int = 0
    retail_mode: int = 1
    features: tuple = ("74:90:150:178:180", "200:211:212:213:214",
                       "215:216:217:218:219:220:221:222", "223:224")

    def __post_init__(self):
        if not self.uuid:
            self.uuid = mac_to_uuid(self.mac)

    @property
    def display_version_effective(self) -> str:
        """Version courte « display » — rendue dans dd <displayVersion>
        (#DISPLAY_VERSION#, templates.py) ET GetZoneInfo DisplaySoftwareVersion :
        chez les réels les DEUX sont égales (ZP120 fw86.10 → 17.2.7, Era fw97.1
        → 18.8 — live review 22/12 20:49 ; formule dérivée matérielle propre,
        inconnue). Source de vérité = le champ EXPLICITE ``display_version``
        (profil modèle — connect_amp 17.2.7, era_100 18.8 ; addendum 23/12 —
        ou fichier d'identité) ; repli (identité neutre, modèles sans GT) =
        troncature de software_version au « - » (comportement historique :
        86.11-82170 → 86.11, capture oracle dd fixtures/oracle_fw86).
        ⚠️ À distinguer de la version embarquée du binaire donateur .orig
        (86.0-67170-dev-secbuild — PROTOCOL.md « Cibles RE »)."""
        return self.display_version or self.software_version.split("-")[0]

    @property
    def product_model(self) -> str:
        """modelNumber retail — GT ZP120 23/12 : la description, le modelURL
        et l'icône annoncent la chaîne produit (« ZP120 »), PAS l'id modèle
        interne (17)."""
        return self.zp_tag or f"ZP{self.model}"

    @property
    def icon_url(self) -> str:
        # Bloc profil attaché (profiles.apply_profile) : icon_file explicite
        # (ex. « img/icon-S57.png ») ; sinon dérivation historique par tag.
        f = (getattr(self, "profile", None) or {}).get("icon_file")
        return f"/{f}" if f else f"/img/icon-{self.product_model}.png"

    # -- persistence ------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str) -> "Identity":
        d = json.loads(Path(path).read_text())
        d.pop("note", None); d.pop("dcofs", None); d.pop("source", None)
        for k, v in list(d.items()):
            if isinstance(v, list):
                d[k] = tuple(v)
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})

    def save(self, path: Path | str) -> None:
        p = Path(path)
        d = asdict(self)
        try:  # preserve non-dataclass keys (source/note/dcofs) across serve rewrites
            for k, v in json.loads(p.read_text()).items():
                if k not in d:
                    d[k] = v
        except (OSError, ValueError):
            pass
        p.write_text(json.dumps(d, indent=1))
        p.chmod(0o600)      # identity files are sensitive (mac/serial/hhid)

    @staticmethod
    def random_mac() -> str:
        b = bytearray(secrets.token_bytes(6))
        b[0] = (b[0] & 0xFC) | 0x02          # locally administered
        return ":".join(f"{x:02X}" for x in b)

    @classmethod
    def fresh(cls, zone_name: str = "SonosVM", **overrides) -> "Identity":
        """Mint a fresh FAKE identity (random locally-administered MAC, serial and
        uuid derived from it). For tests/runs that must not carry donor identity."""
        mac = cls.random_mac()
        base = {"mac": mac, "serial": mac.replace(":", "").upper() + "G",
                "uuid": "", "zone_name": zone_name}
        base.update(overrides)
        return cls(**base)