"""Profils de modèles — « émuler n'importe quel modèle de la gamme ».

Un profil = un fichier JSON dans ``profiles/`` (racine du dépôt, à côté de
``identities/``) : les champs [M] stables de l'identité (MODEL_CATALOG §6.1)
en haut niveau + les constantes de modèle §6.2 dans un bloc ``profile``
(imbrication du squelette §6.3). Voir docs/MODEL_PROFILES.md.

Sélection (``resolve_identity``) : CLI ``--profile`` > clé ``"profile"`` du
fichier d'identité (nom de profil, ou bloc inline §6.2) > défaut
``connect_amp`` si fichier d'identité fourni > aucun profil (``Identity()``
neutre — comportement « serve nu » inchangé).

Priorité de fusion (décision gelée 23/12, « R1 ») : **les champs définis par
le profil priment** sur le fichier d'identité ; sinon défauts dataclass.
C'est ce qui permet à un profil d'imposer les versions firmware du modèle
(ex. connect_amp : software_version 86.10-80260 / display_version 17.2.7,
addendum 23/12) alors que le fichier d'identité épingle autre chose.

``DEFAULT_CONSTS`` miroite les hardcodages Connect:Amp actuels (§6.2) :
valeurs utilisées quand aucun bloc profil n'est attaché (``Identity()`` nu,
tests unitaires) — ``tests/test_profiles.py`` vérifie la dérive avec
``profiles/connect_amp.json``. Chaînes « sentinelle » ``""`` (icon_file /
htdocs) = pas d'override (dérivation historique / fixtures par défaut).
"""
from __future__ import annotations

import json
from pathlib import Path

from .identity import Identity

REPO_ROOT = Path(__file__).resolve().parents[2]        # sonosvm/
PROFILES_DIR = REPO_ROOT / "profiles"
DEFAULT_PROFILE = "connect_amp"
DEFAULT_HTDOCS = REPO_ROOT / "fixtures" / "htdocs8611"

# Clés méta (documentation humaine — jamais des constantes modèle)
_META_KEYS = frozenset({"label", "description", "notes", "fw_gen"})

# Miroir des hardcodages Connect:Amp (MODEL_CATALOG §6.2) — consommés en
# repli quand le bloc ``profile`` d'un modèle ne définit pas la constante.
DEFAULT_CONSTS = {
    # deviceInfo WS/REST (httpd.py)
    "capabilities": ["PLAYBACK", "CLOUD", "LINE_IN", "AUDIO_CLIP"],
    "device_features": ["SUB_OUT", "RCA_LINE_IN", "SPEAKER_OUT", "BUTTON_MUTE",
                        "BUTTON_VOL_ROCKER", "WIFI_2GHZ", "2PORT_SWITCH",
                        "ETHERNET", "WIFI", "EXTENDER", "EQ_BALANCE",
                        "CUSTOM_SATELLITE", "LED_STATUS", "WIRELESS_SONOSNET",
                        "LED_MUTE", "MUST_PAUSE_FOR_AUDIOCLIP",
                        "TUNABLE_CROSSOVER", "LACKS_HI_RES_MUSIC"],
    "color": "White",
    # device.py — états SOAP méd2
    "speaker_settings": ["SpeakerSize", "SubGain", "SubCrossover",
                         "SubPolarity", "SubEnable", "BondedState"],
    "audio_input": {"name": "Audio Component", "icon": "AudioComponent"},
    "line_in_level": "1",
    "vli_volume": "100",
    # templates.py — tokens dd /status / ZGS v2
    "internal_speaker_size": -1,
    "memory_mb": 64,
    "flash_mb": 64,
    "flash_repartitioned": 0,
    "node_proto_versions": "3",
    "hta_frame_versions": "7",
    "trueplay_sdk_versions": "6",
    "audio_tx_ver": "4",
    "htaudio_tx_ver": "2",
    "tpsdk_ver": "3.9.0",
    "zgs": {},          # overrides d'attrs ZoneGroupMember v2 (clé → défaut code)
    # htdocs / icône — "" = pas d'override (dérivation historique)
    "icon_file": "",
    "htdocs": "",
}


class ProfileError(RuntimeError):
    """Profil introuvable ou sélection invalide."""


def list_profiles() -> list[str]:
    """Noms des profils disponibles (souches des JSON de profiles/)."""
    if not PROFILES_DIR.is_dir():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def load_profile(name: str) -> dict:
    """Charge profiles/<name>.json — ProfileError si absent."""
    f = PROFILES_DIR / f"{name}.json"
    if not f.is_file():
        avail = ", ".join(list_profiles()) or "(aucun)"
        raise ProfileError(f"profile {name!r} absent ({f}) — disponibles : {avail}")
    return json.loads(f.read_text())


def profile_of(idn) -> dict:
    """Bloc de constantes profil attaché à une identité ({} si aucun profil)."""
    return getattr(idn, "profile", None) or {}


def pget(idn, key):
    """Constante profil ``key`` — sinon DEFAULT_CONSTS[key]."""
    p = profile_of(idn)
    return p[key] if key in p else DEFAULT_CONSTS[key]


def _coerce(v):
    # Identity.load() convertit les listes en tuples (features…) — pareil ici.
    return tuple(v) if isinstance(v, list) else v


def apply_profile(idn: Identity, prof: dict, name: str | None) -> None:
    """Attache le profil à l'identité + fusionne les champs [M] (priorité R1).

    - Champs de haut niveau du profil (hors méta et bloc ``profile``) qui
      sont des champs dataclass d'Identity → appliqués à ``idn`` (le profil
      prime sur la valeur du fichier d'identité — R1 gelée 23/12).
    - Bloc ``profile`` (constantes §6.2) → attaché en ``idn.profile``,
      consommé via ``pget()``/``profile_of()``.
    - ``idn.profile_name`` = nom du profil (None si bloc inline / aucun).

    Attributs hors dataclass : invisibles pour ``asdict()``/``save()`` (le
    fichier d'identité n'est pas pollué par les constantes modèle).
    """
    idn.profile = prof.get("profile") or {}
    idn.profile_name = name
    fields = Identity.__dataclass_fields__
    for k, v in prof.items():
        if k in _META_KEYS or k == "profile":
            continue
        if k in fields:
            setattr(idn, k, _coerce(v))


def resolve_identity(identity_path=None, profile_arg: str | None = None) -> Identity:
    """Identité + profil — entrée unique de ``serve`` et des tests.

    ``identity_path`` : fichier d'identité JSON (None = identité neutre).
    ``profile_arg`` : override CLI ``--profile``. Clé ``"profile"`` du
    fichier d'identité : nom de profil (str) ou bloc constants inline (dict,
    forme §6.3 — sans champs [M]).
    """
    raw = {}
    if identity_path:
        raw = json.loads(Path(identity_path).read_text())
    sel = profile_arg or raw.get("profile")
    if isinstance(sel, dict):
        prof, name = {"profile": sel}, None       # bloc inline (constantes seules)
    elif isinstance(sel, str) and sel:
        prof, name = load_profile(sel), sel
    elif sel is not None:
        raise ProfileError(
            "sélection de profil invalide (nom attendu, ex. 'era_100' ; "
            f"disponibles : {', '.join(list_profiles()) or '(aucun)'}) — reçu {sel!r}")
    elif identity_path:
        prof, name = load_profile(DEFAULT_PROFILE), DEFAULT_PROFILE
    else:
        prof, name = {}, None                     # Identity() nu — inchangé
    idn = Identity.load(identity_path) if identity_path else Identity()
    apply_profile(idn, prof, name)
    return idn


def resolve_htdocs(htdocs_arg: str | None, idn) -> str:
    """htdocs actifs : --htdocs > bloc profil ``htdocs`` > fixtures/htdocs8611.

    Chemin du profil relatif → résolu depuis la racine du dépôt (REPO_ROOT).
    """
    if htdocs_arg:
        return htdocs_arg
    h = pget(idn, "htdocs")
    if h:
        p = Path(h)
        return str(p if p.is_absolute() else REPO_ROOT / p)
    return str(DEFAULT_HTDOCS)