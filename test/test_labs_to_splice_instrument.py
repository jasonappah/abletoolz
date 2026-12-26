"""LABS patches into Splice INSTRUMENT: the numbered slots, what stays in ARTIC, what is said or refused.

The files in ``state_fixtures/labs`` are native: two devices LABS saved, and what Splice INSTRUMENT saved in Live
after opening each one converted (see its ``manifest.json``). The other patches are synthetic, to reach the settings
and the damage those two do not have.
"""

from __future__ import annotations

import pathlib
import plistlib
import struct
from collections.abc import Mapping
from xml.etree import ElementTree as ET

import pytest

from abletoolz.plugins.converters import labs as conversion
from abletoolz.plugins.identity.ids import AuId, AuRegistration, PluginKind
from abletoolz.plugins.plan.machine import Machine
from abletoolz.plugins.plan.model import Route
from abletoolz.plugins.plan.targets import mapped_targets
from abletoolz.plugins.state import juce_xml, spitfire_audio, splice
from abletoolz.plugins.state.all_plugins import CATALOG
from abletoolz.plugins.state.errors import StateTransformError
from abletoolz.plugins.state.framings import JUCE_PRIVATE_DATA_TAG
from abletoolz.plugins.state.measured import StateEvidence
from abletoolz.plugins.state.plugin_map import FormatState, PluginMap

FIXTURES = pathlib.Path(__file__).parent / "state_fixtures" / "labs"
PRESETS = {"soft-piano": 6, "warm-bass": 10}  # and how many controls Splice INSTRUMENT's version has

# What LABS writes for a preset that leaves every control alone: its 53 controls, nine with a CC of LABS's own.
AT_REST = {
    **dict.fromkeys(conversion.CONTROLS, "0.0"),
    **{"g_gain": "1.0", "g_pan": "0.5", "i_expression": "1.0", "i_vibrato": "1.0", "i_mixsimple": "0.5"},
    **{"s_pan": "0.5", "s_width": "0.5", "i_pedDyn": "0.5", "i_envsus": "1.0", "i_envrel": "2.0"},
    **{"m_main": "1.0", "m_alt1": "0.0", "m_alt2": "0.0", "m_alt3": "0.0"},
}
OWN_CC = {
    **{"g_gain": "7", "g_pan": "10", "i_expression": "11", "i_dynamics": "1", "i_release": "17"},
    **{"i_reverb": "19", "i_tight": "18", "i_vibrato": "21", "i_variation": "20"},
}
DECLARATION = '<?xml version="1.0" encoding="UTF-8"?> '


def _map(name: str) -> PluginMap:
    found = CATALOG.by_map_id(name)
    assert found is not None
    return found


def pack(text: str) -> bytes:
    data = (DECLARATION + text).encode()
    return b"VC2!" + struct.pack("<I", len(data)) + data + b"\x00"


def patch(*controls: tuple[str, str], cc: str | Mapping[str, str] | None = None, root: str = "Labs") -> bytes:
    """A patch holding ``controls`` by name and value text, with the MIDI CC ``cc`` or LABS's own."""
    ccs = {name: cc for name, _ in controls} if isinstance(cc, str) else cc or OWN_CC
    parameters = "".join(f'<PARAM id="{name}" value="{value}" cc="{ccs.get(name, "-1")}"/>' for name, value in controls)
    return pack(
        f'<{root}><META library:scroll:presets="0.5" name="Test Preset"/>'
        '<ARTICS><ARTIC><SETTING id="i_reverb" value="0.25"/><MIX><SETTING micId="1" id="m_main" value="0.75"/>'
        '<SETTING micId="4" id="m_alt3" value="0.0"/></MIX></ARTIC></ARTICS>'
        f"<PARAMETERS>{parameters}</PARAMETERS></{root}>"
    )


def slots(converted: bytes) -> dict[str, tuple[str, str]]:
    found = juce_xml.parse(converted, splice.ROOT).find("PARAMETERS")
    assert found is not None
    return {p.attrib["id"]: (p.attrib["value"], p.attrib["cc"]) for p in found}


def test_the_converter_joins_the_two_maps_and_was_heard_and_hosted() -> None:
    found = CATALOG.converter("spitfire-audio.labs", "splice.instrument")
    assert found is not None and found.measured.evidence == (StateEvidence.EAR, StateEvidence.HOSTED)
    for identity in (spitfire_audio.LABS_VST2, spitfire_audio.LABS_VST3, spitfire_audio.LABS_AU):
        assert CATALOG.find(identity) is CATALOG.by_map_id("spitfire-audio.labs")
    for identity in (splice.INSTRUMENT_VST3, splice.INSTRUMENT_AU):
        assert CATALOG.find(identity) is CATALOG.by_map_id("splice.instrument")


@pytest.mark.parametrize(
    ("name", "slot"),
    [
        ("g_gain", 1),
        ("g_pan", 2),
        ("g_tune", 3),
        ("i_expression", 4),
        ("i_dynamics", 5),
        ("i_release", 6),
        ("i_reverb", 7),
        ("i_tight", 8),
        ("i_envatt", 12),
        ("i_envdec", 13),
        ("i_envsus", 14),
        ("i_envrel", 15),
        ("i_variation", 18),
        ("i_delay", 19),
        ("i_pedvol", 23),
        ("i_meta[18]", 35),
    ],
)
def test_each_measured_control_takes_its_slot_with_its_value_text_and_cc(name: str, slot: int) -> None:
    text = "0.3000000119209290"
    assert slots(conversion.convert(patch((name, text), cc="74")).patch) == {f"g_general_param_{slot}": (text, "74")}
    assert slot in conversion.MEASURED


def _native(name: str) -> FormatState:
    return FormatState((FIXTURES / f"{name}.vst3.state").read_bytes(), b"")


@pytest.mark.parametrize("preset", PRESETS)
def test_a_device_labs_saved_converts_to_what_splice_instrument_kept_of_it(preset: str) -> None:
    source, target = _map("spitfire-audio.labs"), _map("splice.instrument")
    converted = conversion.convert(source.lift(_native(f"{preset}.labs"), PluginKind.VST3)).patch
    kept = slots(target.lift(_native(f"{preset}.splice"), PluginKind.VST3))
    assert len(kept) == PRESETS[preset] and len(slots(converted)) == len(conversion.CONTROLS)
    for slot, (value, cc) in kept.items():
        written, written_cc = slots(converted)[slot]
        assert (float(written), written_cc) == (pytest.approx(float(value)), cc), slot


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize(
    ("suffix", "map_id", "root"),
    [("labs", "spitfire-audio.labs", "Labs"), ("splice", "splice.instrument", splice.ROOT)],
)
def test_a_native_save_is_framed_and_spelled_byte_for_byte(preset: str, suffix: str, map_id: str, root: str) -> None:
    native, plugin = _native(f"{preset}.{suffix}"), _map(map_id)
    held = plugin.lift(native, PluginKind.VST3)
    assert plugin.lower(held, PluginKind.VST3) == native
    assert juce_xml.encode(juce_xml.parse(held, root)) == held


def test_every_slot_holds_the_control_labs_lists_at_its_place() -> None:
    assert conversion.CONTROLS == (
        *("g_gain", "g_pan", "g_tune", "i_expression", "i_dynamics", "i_release", "i_reverb", "i_tight"),
        *("i_vibrato", "i_mixsimple", "s_pan", "i_envatt", "i_envdec", "i_envsus", "i_envrel", "s_flip", "s_width"),
        *("i_variation", "i_delay", "i_amount", "i_distort", "i_lushVerb", "i_pedvol", "i_pedDyn", "i_length"),
        *("i_timeMachine", "i_stretch", "i_softPedal", "i_response", "i_mallet", "i_stopeMute", "i_direction"),
        *("i_lpFilter", "i_portamento", "i_meta[18]", "i_meta[19]", "i_meta[20]", "i_meta[21]", "i_meta[22]"),
        *("i_meta[23]", "i_meta[24]", "i_meta[25]", "i_meta[26]", "i_speed", "meta_a[9]", "i_scale", "i_intensity"),
        *("noisefx", "i_meta[27]"),
    )


def test_the_rest_of_the_patch_is_kept_and_only_the_root_and_the_ids_change() -> None:
    source = patch(("g_gain", "1.0"), ("i_reverb", "0.5"))
    assert conversion.convert(source).patch == patch(
        ("g_general_param_1", "1.0"),
        ("g_general_param_7", "0.5"),
        cc={"g_general_param_1": "7", "g_general_param_7": "19"},
        root=splice.ROOT,
    )


def test_a_microphone_leaves_the_controls_without_a_word_and_stays_in_the_mix() -> None:
    converted = conversion.convert(patch(("g_gain", "1.0"), ("m_main", "0.75"), ("m_alt3", "0.0")))
    assert set(slots(converted.patch)) == {"g_general_param_1"} and converted.notices == (conversion.NOTE,)
    mix = juce_xml.parse(converted.patch, splice.ROOT).findall("ARTICS/ARTIC/MIX/SETTING")
    assert [(item.get("id"), item.get("value")) for item in mix] == [("m_main", "0.75"), ("m_alt3", "0.0")]


@pytest.mark.parametrize(
    ("control", "cc", "said"),
    [
        (("m_main", "0.75"), "74", "m_main loses its MIDI CC 74"),
        (("m_main", "0.2"), "-1", "m_main at 0.2 is not the level"),
        (("m_alt1", "0.2"), "-1", "m_alt1 at 0.2 is not the level"),
        (("i_vibrato", "1.0"), "1", "not measured: i_vibrato at 1 on MIDI CC 1"),
        (("i_envrel", "2.0"), "72", "2 s release"),
    ],
)
def test_a_cc_or_a_microphone_level_that_may_not_carry_is_said(control: tuple[str, str], cc: str, said: str) -> None:
    with pytest.raises(StateTransformError, match=said):
        conversion.convert_patch(patch(control, cc=cc))
    notices = conversion.convert(patch(control, cc=cc)).notices
    assert len(notices) == 2 and said in notices[1]


@pytest.mark.parametrize(
    ("control", "said"),
    [
        (("i_envrel", "6.8"), "6.8 s release"),
        (("i_vibrato", "0.25"), "not measured: i_vibrato at 0.25"),
        (("i_stretch", "0.5"), "not measured: i_stretch at 0.5"),
        (("i_unheard_of", "0.5"), "i_unheard_of has no known place"),
    ],
)
def test_what_may_not_carry_is_refused_directly_and_said_by_the_converter(control: tuple[str, str], said: str) -> None:
    with pytest.raises(StateTransformError, match=said):
        conversion.convert_patch(patch(control))
    notices = conversion.convert(patch(control)).notices
    assert notices[0] == conversion.NOTE and len(notices) == 2 and said in notices[1]


def test_a_patch_at_rest_carries_all_49_slots_with_the_note_alone() -> None:
    source = patch(*AT_REST.items()).replace(b'id="m_main" value="0.75"', b'id="m_main" value="1.00"')
    converted = conversion.convert(source)
    assert converted.notices == (conversion.NOTE,)
    assert set(slots(converted.patch)) == {f"g_general_param_{slot}" for slot in range(1, 50)}


@pytest.mark.parametrize("value", ["", "loud", "nan", "inf"])
def test_a_control_that_is_no_number_is_refused(value: str) -> None:
    with pytest.raises(StateTransformError, match="g_gain is no number"):
        conversion.convert(patch(("g_gain", value)))


@pytest.mark.parametrize(
    "data",
    [
        b"",
        patch(("g_gain", "1.0"))[:-1],
        patch(("g_gain", "1.0")).replace(b"VC2!", b"VC3!"),
        patch(("g_gain", "1.0"), root=splice.ROOT),
        pack("<Labs><META/></Labs>"),
        pack("<Labs><META/>"),
        patch().replace(b"UTF-8", b"UTF-0"),
        patch().replace(b"UTF-8", b"UTF-7"),
        pack('<!DOCTYPE Labs SYSTEM "x"><Labs><META name="a&b;"/><PARAMETERS/></Labs>'),
    ],
)
def test_a_patch_labs_did_not_write_is_refused(data: bytes) -> None:
    assert not spitfire_audio.is_patch(data)
    with pytest.raises(StateTransformError):
        conversion.convert(data)


def test_juce_s_spelling_round_trips_a_colon_in_a_name_and_the_characters_it_escapes() -> None:
    source = pack('<Labs a:b:c="x &amp; &quot;y&quot; &lt;&gt; &#233;&#10;~"><META/><EMPTY/></Labs>')
    document = juce_xml.parse(source, "Labs")
    assert document.attrib == {"a:b:c": 'x & "y" <> \u00e9\n~'}
    assert juce_xml.encode(document) == source


def test_xml_holding_text_is_not_written() -> None:
    element = ET.Element("Labs")
    element.text = "words"
    with pytest.raises(StateTransformError, match="holds text"):
        juce_xml.encode(element)


def test_xml_nested_beyond_any_patch_is_refused() -> None:
    deep = pack("<Labs><META/><PARAMETERS/>" + "<A>" * 5000 + "</A>" * 5000 + "</Labs>")
    with pytest.raises(StateTransformError, match="nests"):
        conversion.convert(deep)


def test_both_plugins_carry_the_identities_their_devices_save() -> None:
    assert spitfire_audio.LABS_VST2.unique_id == int.from_bytes(b"SfLb")
    assert spitfire_audio.LABS_VST3.uid_fields == (1448301651, 1716281964, 1633841920, 0)
    assert splice.INSTRUMENT_VST3.uid_fields == (1448301641, 1853060211, 1886153059, 1696622958)
    assert spitfire_audio.LABS_AU == AuId((0x61756D75, 0x53664C62, 0x53704669))
    assert splice.INSTRUMENT_AU == AuId((0x61756D75, 0x496E7374, 0x53706C63))
    assert _map("spitfire-audio.labs").formats[PluginKind.AU].registration == AuRegistration("Spitfire Audio", 0)
    assert _map("splice.instrument").formats[PluginKind.AU].registration == AuRegistration("Splice", 0)


def test_labs_frames_its_patch_as_each_format_saves_it() -> None:
    source = _map("spitfire-audio.labs")
    held = patch(("g_gain", "1.0"))
    assert source.lower(held, PluginKind.VST).state == held
    vst3 = source.lower(held, PluginKind.VST3)
    assert vst3.state[:4] == b"VstW" and vst3.state[32:36] == b"SfLb" and vst3.controller == b""
    assert struct.unpack(">2I", vst3.state[36:44]) == (0x3071D, 1)
    assert vst3.state.endswith(JUCE_PRIVATE_DATA_TAG)
    assert plistlib.loads(source.lower(held, PluginKind.AU).state)["jucePluginState"] == held
    for kind in (PluginKind.VST, PluginKind.VST3, PluginKind.AU):
        assert source.lift(source.lower(held, kind), kind) == held


def test_the_patch_lowers_to_a_one_program_vst3_bank_and_juce_s_au_key() -> None:
    converted = conversion.convert(patch(("g_gain", "1.0"))).patch
    target = _map("splice.instrument")
    vst3 = target.lower(converted, PluginKind.VST3)
    assert vst3.state[:4] == b"VstW" and vst3.state[32:36] == b"Inst" and vst3.controller == b""
    assert struct.unpack(">2I", vst3.state[36:44]) == (0x3030C, 1)
    assert vst3.state.endswith(JUCE_PRIVATE_DATA_TAG)
    assert target.lift(vst3, PluginKind.VST3) == converted
    assert target.lift(target.lower(converted, PluginKind.AU), PluginKind.AU) == converted


@pytest.mark.parametrize("kind", [PluginKind.VST, PluginKind.VST3, PluginKind.AU])
def test_a_plan_offers_splice_instrument_for_every_labs_format(kind: PluginKind) -> None:
    source = _map("spitfire-audio.labs")
    machine = Machine(vst2=(), vst3={}, au=lambda identifier: True, loadable=lambda info: False)
    targets = {target.id: target for target in mapped_targets(source, kind, machine)}
    assert {"splice_instrument_vst3", "splice_instrument_au"} <= set(targets)
    assert targets["splice_instrument_vst3"].route is Route.CONVERTER
