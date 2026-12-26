"""Splice INSTRUMENT, which plays Spitfire Audio's LABS packs and Splice's own.

It is built on LABS's engine and its patch is the same XML under
``<SpliceINSTRUMENT>``, except that ``PARAMETERS`` numbers its controls:
``g_general_param_7`` is the reverb in every preset. A preset saves only the
slots it has a control for, and the plugin drops any other slot on load, so a
patch may set slots its preset lacks.

Where a slot and the same control in an ``ARTIC`` disagree, 3.3.12 plays the
slot. With no slots it falls back on the ``ARTIC``, which has no gain, pan,
tune or envelope: those become the preset's defaults. A state under any other
root element is ignored whole, the patch before it staying loaded.

The VST3 holds the patch with JUCE's trailer in a ``VstW`` bank, and the Audio
Unit holds it as ``jucePluginState``. There is no VST2.
"""

from __future__ import annotations

import datetime

from abletoolz.plugins.container.controller import NO_CONTROLLER_STATE
from abletoolz.plugins.identity.ids import AuId, AuRegistration, Vst3Id
from abletoolz.plugins.state import juce_xml
from abletoolz.plugins.state.audio_unit import JuceClassInfo
from abletoolz.plugins.state.catalog import register
from abletoolz.plugins.state.errors import StateTransformError
from abletoolz.plugins.state.framings import JuceVstw
from abletoolz.plugins.state.measured import MeasuredState, StateEvidence, StateRung
from abletoolz.plugins.state.plugin_map import Layout, PluginFormat, PluginMap

INSTRUMENT_VST3 = Vst3Id((1448301641, 1853060211, 1886153059, 1696622958))
INSTRUMENT_AU = AuId.of("aumu", "Inst", "Splc")
_BANK_ID = 0x496E7374  # Inst
_VERSION_CODE = 0x3030C  # 3.3.12
ROOT = "SpliceINSTRUMENT"
SLOT = "g_general_param_{}"


def is_patch(patch: bytes) -> bool:
    try:
        juce_xml.parse(patch, ROOT)
    except StateTransformError:
        return False
    return True


@register
def instrument() -> PluginMap:
    reframed = MeasuredState(StateRung.REFRAME, (StateEvidence.HOSTED,), datetime.date(2026, 12, 26))
    return PluginMap(
        id="splice.instrument",
        name="Splice INSTRUMENT",
        version="3",
        scope="3.3.12 in VST3 and AU, hosted on a Mac",
        vendor="Splice",
        vst3=PluginFormat(
            INSTRUMENT_VST3,
            "Splice INSTRUMENT",
            JuceVstw(_BANK_ID, _VERSION_CODE, program_count=1),
            reframed,
            NO_CONTROLLER_STATE,
            plan_name="splice_instrument_vst3",
        ),
        au=PluginFormat(
            INSTRUMENT_AU,
            "Splice INSTRUMENT",
            JuceClassInfo(INSTRUMENT_AU.identifier),
            reframed,
            registration=AuRegistration("Splice", 0),
            plan_name="splice_instrument_au",
        ),
        layouts=(Layout("SpliceINSTRUMENT document", is_patch),),
    )
