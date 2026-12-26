"""Spitfire Audio LABS patches into Splice INSTRUMENT, which plays the same packs.

The two patches are one format but for the root element's name and how
``PARAMETERS`` names its controls: LABS by a word (``i_reverb``), Splice
INSTRUMENT by a number (``g_general_param_7``). Both store a control in the same
unit, so each value and its MIDI CC is copied as it is written.

Splice INSTRUMENT reads a LABS patch under its own root element without help,
but only the few controls LABS repeats in ``ARTIC``: gain, pan, tune and the
envelope come up at the preset's defaults. That is why the slots are written.

The slots follow the order LABS lists its controls to a host. Slots 1 to 8, 12
to 15, 18, 19, 23 and 35 were each seen in a preset, at the place that order
gives them; the rest are placed by the order alone, since no preset at hand has
a control for them.

Splice INSTRUMENT names slot 14 "Release" and slot 15 "Sustain", and has the two
names swapped: rendered through Opia's Piano Granular, 14 sets the level a held
note settles at and 15 how long it rings after.

Checked on a Mac with LABS 3.7.29 and Splice INSTRUMENT 3.3.12. All 74 distinct
LABS patches of one library loaded, with each control their presets have at the
value and CC converted. A converted Soft Piano and Warm Bass - DI rendered sample
for sample as the same presets set up in Splice INSTRUMENT. Live 12.4 opened and
saved both with those values, and a listener found both right there, as VST3.
"""

from __future__ import annotations

import datetime
import math
from xml.etree import ElementTree as ET

from abletoolz.plugins.converters import limitation
from abletoolz.plugins.state import juce_xml, spitfire_audio, splice
from abletoolz.plugins.state.catalog import Converted, converter
from abletoolz.plugins.state.errors import StateTransformError
from abletoolz.plugins.state.measured import MeasuredState, StateEvidence, StateRung

# Every LABS control by its Splice INSTRUMENT slot, from slot 1.
CONTROLS = (
    "g_gain",
    "g_pan",
    "g_tune",
    "i_expression",
    "i_dynamics",
    "i_release",
    "i_reverb",
    "i_tight",
    "i_vibrato",
    "i_mixsimple",
    "s_pan",
    "i_envatt",
    "i_envdec",
    "i_envsus",
    "i_envrel",
    "s_flip",
    "s_width",
    "i_variation",
    "i_delay",
    "i_amount",
    "i_distort",
    "i_lushVerb",
    "i_pedvol",
    "i_pedDyn",
    "i_length",
    "i_timeMachine",
    "i_stretch",
    "i_softPedal",
    "i_response",
    "i_mallet",
    "i_stopeMute",
    "i_direction",
    "i_lpFilter",
    "i_portamento",
    *(f"i_meta[{number}]" for number in range(18, 27)),
    "i_speed",
    "meta_a[9]",
    "i_scale",
    "i_intensity",
    "noisefx",
    "i_meta[27]",
)
SLOTS = {name: number for number, name in enumerate(CONTROLS, start=1)}
MEASURED = frozenset({*range(1, 9), *range(12, 16), 18, 19, 23, 35})

# The microphones have no slot: Splice INSTRUMENT reads their levels from each ``ARTIC``'s ``MIX``.
MICROPHONES = frozenset({"m_main", "m_alt1", "m_alt2", "m_alt3"})

# What LABS holds for a control its preset does not use; 0 for the rest.
_REST = {
    "i_vibrato": 1.0,
    "i_mixsimple": 0.5,
    "s_pan": 0.5,
    "s_width": 0.5,
    "i_pedDyn": 0.5,
    "i_envrel": 2.0,
}

# The MIDI CCs LABS assigns by itself, the same in every patch; "-1" is none.
_NO_CC = "-1"
_LABS_CC = {
    "g_gain": "7",
    "g_pan": "10",
    "i_expression": "11",
    "i_dynamics": "1",
    "i_release": "17",
    "i_reverb": "19",
    "i_tight": "18",
    "i_vibrato": "21",
    "i_variation": "20",
}

NOTE = (
    "Splice INSTRUMENT needs the same LABS pack: one already installed for LABS works, or get it in Splice. "
    "Only Soft Piano and Warm Bass - DI have been heard in Live, as VST3: audition anything else."
)


def _number(name: str, text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise StateTransformError(f"LABS's {name} is no number: {text!r}")
    return value


def _microphone(root: ET.Element, name: str, value: float, cc: str, notices: list[str] | None) -> None:
    """Say what a microphone's control holds that its level in each ``MIX`` does not."""
    levels = [item.get("value", "") for item in root.iterfind("ARTICS/ARTIC/MIX/SETTING") if item.get("id") == name]
    if any(_number(name, level) != value for level in levels) or (not levels and value):
        limitation(notices, f"LABS's microphone {name} at {value:.4g} is not the level its articulation plays")
    if cc != _NO_CC:
        limitation(notices, f"LABS's microphone {name} loses its MIDI CC {cc}: it has no control to hold one")


def convert_patch(patch: bytes, notices: list[str] | None = None) -> bytes:
    """A LABS patch as a Splice INSTRUMENT patch.

    A setting that may not carry is refused without ``notices``, or said there.
    """
    root = spitfire_audio.document(patch)
    root.tag = splice.ROOT
    parameters = root.find("PARAMETERS")
    assert parameters is not None  # spitfire_audio.document refuses a patch without them
    unplaced = []
    for parameter in list(parameters):
        name = parameter.get("id", "")
        value = _number(name, parameter.get("value", ""))
        cc = parameter.get("cc", _NO_CC)
        slot = SLOTS.get(name)
        if slot is None:
            parameters.remove(parameter)
            if name in MICROPHONES:
                _microphone(root, name, value, cc, notices)
            else:
                limitation(notices, f"LABS's control {name} has no known place in Splice INSTRUMENT; left out")
            continue
        parameter.set("id", splice.SLOT.format(slot))
        assigned = "" if cc == _LABS_CC.get(name, _NO_CC) else f" on MIDI CC {cc}"
        used = bool(assigned) or value != _REST.get(name, 0.0)
        if slot not in MEASURED and used:
            unplaced.append(f"{name} at {value:.4g}{assigned}")
        if name == "i_envrel" and used:
            limitation(
                notices,
                f"the envelope's {value:.3g} s release carries only to presets with a control for it; Splice "
                "INSTRUMENT's Bass Guitar and Electric Guitars have none and play their own",
            )
    if unplaced:
        limitation(notices, f"carried by the order of LABS's controls, not measured: {', '.join(unplaced)}")
    return juce_xml.encode(root)


@converter(
    "spitfire-audio.labs",
    "splice.instrument",
    MeasuredState(StateRung.RE_ENCODE, (StateEvidence.EAR, StateEvidence.HOSTED), datetime.date(2026, 12, 26)),
)
def convert(patch: bytes, program: int | None = None) -> Converted:
    """A LABS patch as a Splice INSTRUMENT patch. ``program`` is not used: LABS keeps one."""
    notices = [NOTE]
    converted = convert_patch(patch, notices)
    return Converted(converted, tuple(notices))
