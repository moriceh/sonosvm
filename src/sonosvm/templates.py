"""Render the device's XML documents.

device_description.xml / group_description.xml are served *verbatim* from the
htdocs fixtures with #TOKEN# substitution (fixtures/htdocs8611 — firmware
86.11, extraction éphémère /tmp/v8611 disparue : provenance à confirmer), so
the token vocabulary below is ground truth
(docs/PROTOCOL.md "device_description tokens").
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import quoteattr

from .identity import Identity
from .profiles import pget

HtdocsDir = Path


def _icon_name(model: int) -> str:
    # htdocs ships icon-ZP90 / icon-ZP120 / icon-S5; url = /img/icon-#MODEL#.png
    return f"ZP{model}"


def token_map(idn: Identity, group=None) -> dict[str, str]:
    g = group  # GroupState if provided, for coordinator-dependent tokens
    return {
        "HOST": idn.host,
        "VENDOR_NAME": idn.vendor_name,
        "DISPLAY_NAME": idn.display_name,
        "UUID": idn.uuid,
        "MODEL": idn.product_model,  # modelNumber retail (GT ZP120 23/12 : « ZP120 », pas 17)
        "SW_VERSION": idn.software_version,
        "SW_GENERATION": str(idn.sw_generation),
        "HW_VERSION": idn.hw_version_str or (f"{idn.hw_version}" if not isinstance(idn.hw_version, int) or idn.hw_version < 16 else hex(idn.hw_version)),
        "SERIAL_NUM": idn.serial,
        "MAC_ADDRESS": idn.mac,
        "SW_MINCOMPATVER": idn.min_compatible_version,
        "SW_LEGACYCOMPATVER": idn.legacy_compatible_version,
        "API_VERSION": idn.api_version,
        "MIN_API_VERSION": idn.min_api_version,
        "DISPLAY_VERSION": idn.display_version_effective,  # champ explicite ou troncature
        "EXTRA_VERSION": idn.extra_version,   # GT ZP120 23/12 : « OTP: 1.1.1(1-17-3-2.1) »
        "NS_VERSION": idn.ns_version,         # GT ZP120 fw86.10 23/12 : « 42 »
        # GT ZP120 23/12 — <version>N</version> IMBRIQUÉ, entier seul.
        # audioTxProtocol = « node proto » (compat-check RE 0x10d67490,
        # GROUPING_REFUSAL_RE §12.4 — « node proto compatibility »).
        # Constantes de modèle → profil (DEFAULT_CONSTS = miroir Connect:Amp).
        "NODE_PROTO_VERSIONS": pget(idn, "node_proto_versions"),
        "HTA_FRAME_VERSIONS": pget(idn, "hta_frame_versions"),
        "MUSE_API_VERSIONS": idn.api_version,     # GT controlAPI = apiVersion (1.54.1)
        "TRUEPLAY_SDK_VERSIONS": pget(idn, "trueplay_sdk_versions"),
        "NAME": idn.zone_name,
        # zone_type profil (era_100 « 58 » GT) ; "" = logique historique
        # (ZP120 C100 → « 3 », GT numérique 23/12).
        "ZONETYPE": idn.zone_type or ("3" if idn.series_id == "C100" else ""),
        "FEATURE1": idn.features[0], "FEATURE2": idn.features[1],
        "FEATURE3": idn.features[2], "FEATURE4": idn.features[3],
        "SERIESID": idn.series_id,
        "VARIANT": str(idn.variant),
        # Constantes dd → profil (valeurs GT ZP120 23/12 en DEFAULT_CONSTS ;
        # era_100 : 12 / 2048 / 8192 / 0 — fixture Era).
        "INT_SPEAKER_SIZE": str(pget(idn, "internal_speaker_size")),
        "MEMORY": str(pget(idn, "memory_mb")),
        "FLASH": str(pget(idn, "flash_mb")),
        "FLASH_REPARTITIONED": str(pget(idn, "flash_repartitioned")),
        "AMP_ONTIME": str(idn.amp_on_time),
        "RETAIL_MODE": str(idn.retail_mode),
        "SSL_PORT": "1443",
        "HHSSL_PORT": "1843",
        "MEDIASERVER_NAMESPACE": "urn:schemas-upnp-org:device:MediaServer:1",
        "CD_NAMESPACE": "urn:schemas-upnp-org:service:ContentDirectory:1",
        "QPLAY_SUPPORT": "",
    }


def _render(text: str, m: dict[str, str]) -> str:
    for k, v in m.items():
        text = text.replace(f"#{k}#", v)
    return text


def device_description(htdocs: HtdocsDir, idn: Identity, group=None) -> str:
    raw = (Path(htdocs) / "xml" / "device_description.xml").read_text()
    return _render(raw, token_map(idn, group))


def group_description(htdocs: HtdocsDir, idn: Identity, group_name: str, group_uuid: str | None = None) -> str:
    """Group device: advertised on the *coordinator* (captured NOTIFY LOCATION)."""
    raw = (Path(htdocs) / "xml" / "group_description.xml").read_text()
    m = token_map(idn)
    m["GROUP_NAME"] = group_name
    m["UUID"] = group_uuid or idn.uuid
    return _render(raw, m)


# --------------------------------------------------------------------------
# ZoneGroupState — schema required by anacapad's parser (strings):
# "invalid ZoneGroupState XML - missing UDN, Location, Title, or Icon"
# fragments @0xc1103c: <ZoneGroupState><ZoneGroups><ZoneGroup Coordinator= ID=>
def zone_group_state_xml(idn: Identity, members, coordinator_uuid: str,
                         location: str, group_id: str) -> str:
    """members: iterable of (uuid, zone_name, icon_url)."""
    out = ['<ZoneGroupState><ZoneGroups>']
    out.append(f'<ZoneGroup Coordinator="{coordinator_uuid}" ID="{group_id}">')
    for mem in members:
        mu, mname, micon, mloc = (mem + (location,))[:4] if isinstance(mem, tuple) \
            else (mem, "", "", location)
        is_co = "true" if mu == coordinator_uuid else "false"
        out.append(f'<ZonePlayer uuid="{mu}" isCoordinator="{is_co}">')
        out.append(f'<ZoneName xml:lang="x-default">{mname}</ZoneName>')
        out.append(f'<Location>{mloc}</Location>')   # http://ip:1400/xml/device_description.xml
        out.append('<Icon>')
        out.append('<MimeType>image/png</MimeType><Width>79</Width><Height>79</Height>'
                   '<Depth>24</Depth>')
        out.append(f'<URL>{micon}</URL>')
        out.append('</Icon>')
        out.append('</ZonePlayer>')
    out.append('</ZoneGroup></ZoneGroups></ZoneGroupState>')
    return ''.join(out)


# --------------------------------------------------------------------------
# /status — printf templates @0xc11260..0xc114c0 (docs/PROTOCOL.md).
def status_xml(idn: Identity, *, wirelessmode=1, ethlink=1, ssdp=1, mdns=1,
               location='http://%s:%d/xml/device_description.xml',
               group=None, prevgroup=None, vli_group='') -> str:
    if group is None:
        group = f"{idn.uuid}:0"
    ver = idn.software_version
    return (
        "<?xml version=\"1.0\"?>\n"
        "<ZonePlayers>\n"
        f"<ZonePlayer group='{quoteattr(group)}' prevgroup='{quoteattr(prevgroup or group)}' "
        f"virtuallineingroupid='{quoteattr(vli_group)}' "
        f"wirelessmode='{wirelessmode}' channelfreq='0' behindwifiext='0' "
        f"wifienabled='{wirelessmode}' ethlink='{ethlink}' ssdp='{ssdp}' mdns='{mdns}' "
        f"location='{location % (idn.host, idn.port)}' inbondedzone='false' inhtconfig='false' "
        f"model='{idn.model}' modeldisplayname='{idn.display_name}' "
        f"serialnumber='{idn.serial}' hwversion='{idn.hw_version}' version='{ver}' "
        f"audiotxver='{pget(idn, 'audio_tx_ver')}' "
        f"htaudiotxver='{pget(idn, 'htaudio_tx_ver')}' "
        f"tpsdkver='{pget(idn, 'tpsdk_ver')}' swgen='{idn.sw_generation}' "
        f"quarantinereason='' mincompatibleversion='{idn.min_compatible_version}' "
        f"legacycompatibleversion='{idn.legacy_compatible_version}' compatible='1' "
        f"apiversions='{idn.api_version}' idle='0' uuid='{idn.uuid}'>\n"
        "</ZonePlayer>\n"
        "</ZonePlayers>\n"
    )


# --------------------------------------------------------------------------
# S2 (swGen 2) ZoneGroupState — ground truth from Era 100 fw 97.1-80312
# (fixtures/era100/era_ZGS.xml, captured 2026-12-22 read-only): attribute set
# and order below are exact; values default to the local identity.
_ZGS_MEMBER_ATTRS = [
    "UUID", "Location", "ZoneName", "Icon", "Configuration", "SoftwareVersion",
    "SWGen", "MinCompatibleVersion", "LegacyCompatibleVersion", "BootSeq",
    "TVConfigurationError", "HdmiCecAvailable", "WirelessMode", "ConnectionType",
    "ChannelFreq", "BehindWifiExtender", "WifiEnabled", "EthLink", "Orientation",
    "RoomCalibrationState", "SecureRegState", "VoiceConfigState", "MicEnabled",
    "HeadphoneSwapActive", "AirPlayEnabled", "LineInActiveMask", "IdleState",
    "MoreInfo", "SSLPort", "HHSSLPort",
]


def zone_group_state_xml_v2(idn: Identity, members, coordinator_uuid: str,
                            location: str, group_id: str, vanished=()) -> str:
    """members: iterable of dicts with keys uuid,name,location,icon,... overrides."""
    # Overrides d'attrs par défaut via le bloc profil « zgs » (era_100 : GT
    # fixture Era — wireless 1/5/5220, eth 0, orientation 3, roomcal 1,
    # voice 2, airplay 1) ; {} (connect_amp) = défauts câblés/amplificateur.
    zg = pget(idn, "zgs")
    out = ["<ZoneGroupState><ZoneGroups>"]
    out.append(f'<ZoneGroup Coordinator="{coordinator_uuid}" ID="{group_id}">')
    for mem in members:
        d = dict(mem)
        mu = d.get("uuid", idn.uuid)
        base = {
            "UUID": mu,
            "Location": d.get("location") or location,
            "ZoneName": d.get("name", idn.zone_name),
            "Icon": "",  # GT ZP120/Era 23/12 : les réels publient Icon="" en ZGS
            "Configuration": d.get("config", 1),
            "SoftwareVersion": d.get("swversion") or idn.software_version,
            "SWGen": d.get("swgen", idn.sw_generation),
            "MinCompatibleVersion": d.get("mincompat") or idn.min_compatible_version,
            "LegacyCompatibleVersion": d.get("legacy") or idn.legacy_compatible_version,
            "BootSeq": d.get("bootseq", idn.boot_seq),
            "TVConfigurationError": d.get("tverr", 0),
            "HdmiCecAvailable": d.get("hdmi", 0),
            # Defaults câblés/amplificateur — GT ZP120 (ZGS 23/12 00:24) :
            # WirelessMode=0 ConnectionType=1 ChannelFreq=2412 EthLink=1
            # Orientation=0 RoomCalibrationState=4 VoiceConfigState=0 AirPlay=0.
            # Surchargeables par modèle via le bloc profil « zgs » (era_100 :
            # GT fixture Era 22/12 — 1/5/5220, EthLink=0, Orientation=3,
            # RoomCalibrationState=1, VoiceConfigState=2, AirPlay=1).
            # (Les attrs par membre externe restent un gap — §8.7 GROUPING.md.)
            "WirelessMode": d.get("wirelessmode", zg.get("wirelessmode", 0)),
            "ConnectionType": d.get("conntype", zg.get("conntype", 1)),
            "ChannelFreq": d.get("channelfreq", zg.get("channelfreq", 2412)),
            "BehindWifiExtender": d.get("behindext", zg.get("behindext", 0)),
            "WifiEnabled": d.get("wifi", zg.get("wifi", 1)),
            "EthLink": d.get("eth", zg.get("eth", 1)),
            "Orientation": d.get("orientation", zg.get("orientation", 0)),
            "RoomCalibrationState": d.get("roomcal", zg.get("roomcal", 4)),
            "SecureRegState": d.get("secrg", zg.get("secrg", 3)),
            "VoiceConfigState": d.get("voice", zg.get("voice", 0)),
            "MicEnabled": d.get("mic", zg.get("mic", 0)),
            "HeadphoneSwapActive": d.get("hpswap", zg.get("hpswap", 0)),
            "AirPlayEnabled": d.get("airplay", zg.get("airplay", 0)),
            "LineInActiveMask": d.get("linein", 0),
            "IdleState": d.get("idle", 1),
            "MoreInfo": d.get("moreinfo", ""),
            "SSLPort": d.get("sslport", 1443),
            "HHSSLPort": d.get("hhsslport", 1843),
        }
        attrs = " ".join('%s="%s"' % (k, base[k]) for k in _ZGS_MEMBER_ATTRS)
        out.append(f"<ZoneGroupMember {attrs}/>")
    out.append("</ZoneGroup></ZoneGroups>")
    out.append("<VanishedDevices>")
    for v in vanished:
        out.append(f'<Device UUID="{v["uuid"]}" ZoneName="{v.get("name","")}" '
                   f'Reason="UNKNOWN" ModelInfo="{v.get("modelinfo","")}" '
                   f'Mac="{v.get("mac","")}" LastKnownIP="{v.get("ip","")}" '
                   f'LastSeenUTC="{v.get("seen","")}" MoreInfo="" SWGen="{v.get("swgen",2)}"/>')
    out.append("</VanishedDevices></ZoneGroupState>")
    return "".join(out)


def group_description_v2(idn: Identity, group_name: str, group_uuid=None) -> str:
    """S2 group device doc — byte-shape of Era 100 capture (era_group_description.xml)."""
    return (
        '<?xml version="1.0"?>\n'
        '<root xmlns="urn:schemas-upnp-org:device-1-0">\n'
        '  <specVersion>\n    <major>1</major>\n    <minor>0</minor>\n  </specVersion>\n'
        '  <device>\n'
        '    <deviceType>urn:smartspeaker-audio:device:SpeakerGroup:1</deviceType>\n'
        f'    <friendlyName>{group_name}</friendlyName>\n'
        '    <manufacturer>SONOS</manufacturer>\n'
        f'    <UDN>uuid:{group_uuid or idn.uuid}</UDN>\n'
        f'    <apiVersion>{idn.api_version}</apiVersion>\n'
        f'    <minApiVersion>{idn.min_api_version}</minApiVersion>\n'
        '    <serviceList>\n      <service>\n'
        '        <serviceType>urn:smartspeaker-audio:service:SpeakerGroup:1</serviceType>\n'
        '        <serviceId>urn:smartspeaker-audio:serviceId:SpeakerGroup</serviceId>\n'
        '        <controlURL>/ssdp/notfound</controlURL>\n'
        '        <eventSubURL>/ssdp/notfound</eventSubURL>\n'
        '        <SCPDURL>/ssdp/notfound</SCPDURL>\n'
        '      </service>\n    </serviceList>\n'
        '  </device>\n</root>\n'
    )


# /status on S2 = HTML menu; the ZPInfo XML lives at /status/zp (Era 100 capture).
_STATUS_MENU = (
    '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN">\n'
    '<head><title>Diagnostics</title></head>\n<body>\n'
    '<h2 align="center">Options</h2>\n'
    '<a href=/status/enetports>enetports</a><br>\n'
    '<a href=/status/leds>leds</a><br>\n'
    '<a href=/status/wireless>wireless</a><br>\n'
    '<a href=/status/zp>zp</a><br>\n'
    '<a href=/status/VERSION>VERSION</a><br>\n'
    '<a href=/status/proc/ath_rincon/status>proc/ath_rincon/status</a><br>\n'
    '<a href=/status/ifconfig>ifconfig</a><br>\n'
    '<a href=/status/showstp>showstp</a><br>\n'
    '</body></html>'
)


def status_zp_xml(idn: Identity, *, host_ip: str, serial_dash: str,
                  sw_date="2026-08-31 19:20:37.284322", sw_scm="d5c75ed5c78",
                  hw_version="1.49.1.4-2.1", dsp_version="0.25.3",
                  copyright_="© 2003-2026, Sonos, Inc. All rights reserved.") -> str:
    hh = idn.muse_household_id or idn.household_id
    return (
        '<?xml version="1.0" ?>\n'
        '<?xml-stylesheet type="text/xsl" href="/xml/review.xsl"?>'
        '<ZPSupportInfo><ZPInfo>'
        f'<ZoneName>{idn.zone_name}</ZoneName><ZoneIcon></ZoneIcon>'
        '<Configuration>1</Configuration>'
        f'<LocalUID>{idn.uuid}</LocalUID><SerialNumber>{serial_dash}</SerialNumber>'
        f'<SoftwareVersion>{idn.software_version}</SoftwareVersion><BuildType>release</BuildType>'
        f'<SWGen>{idn.sw_generation}</SWGen>'
        f'<SoftwareDate>{sw_date}</SoftwareDate><SoftwareScm>{sw_scm}</SoftwareScm>'
        f'<HHSwgenState>auto:{idn.sw_generation}</HHSwgenState>'
        f'<MinCompatibleVersion>{idn.min_compatible_version}</MinCompatibleVersion>'
        f'<LegacyCompatibleVersion>{idn.legacy_compatible_version}</LegacyCompatibleVersion>'
        f'<HardwareVersion>{hw_version}</HardwareVersion><DspVersion>{dsp_version}</DspVersion>'
        f'<SeriesID>{idn.series_id}</SeriesID><MfgLocation>11</MfgLocation><DateCode>0</DateCode>'
        '<HwFlags>0x30</HwFlags><HwFeatures>0x0</HwFeatures>'
        f'<Variant>{idn.variant}</Variant><GeneralFlags>0x0</GeneralFlags>'
        f'<IPAddress>{host_ip}</IPAddress><MACAddress>{idn.mac}</MACAddress>'
        f'<Copyright>{copyright_}</Copyright><ExtraInfo></ExtraInfo>'
        '<HTAudioInCode>0</HTAudioInCode><HTSNKPipelineVer>1</HTSNKPipelineVer>'
        f'<IdxTrk></IdxTrk><MDP2Ver>5</MDP2Ver><MDP3Ver>2</MDP3Ver><RelBuild>1</RelBuild>'
        '<AllowlistBuild>0x0</AllowlistBuild><ProdUnit>1</ProdUnit><FuseCfg>OK</FuseCfg>'
        '<RevokeFuse>0x1</RevokeFuse><AuthFlags>0x0</AuthFlags><SwFeatures>0x0</SwFeatures>'
        f'<HouseholdControlID>{hh}</HouseholdControlID><LocationId>{idn.location_id}</LocationId>'
        '</ZPInfo><!-- SDT: 1 ms --></ZPSupportInfo>'
    )
