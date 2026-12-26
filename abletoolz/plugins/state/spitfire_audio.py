"""Spitfire Audio LABS, which Splice took over and no longer updates.

A JUCE plugin whose patch is XML (:mod:`abletoolz.plugins.state.juce_xml`)
under ``<Labs>``: ``META`` names the pack and the preset, ``ARTICS`` holds an
``ARTIC`` per layer with the patch it plays, and ``PARAMETERS`` holds the same
53 controls for every preset, each a ``PARAM`` with its value and MIDI CC. The
samples are found by those names; the patch holds no path.

``ARTIC`` repeats a few of the controls (``i_dynamics``, ``i_reverb``...).
Loaded with the two disagreeing, LABS 3.7.29 plays ``PARAMETERS`` and rewrites
the ``ARTIC`` to match, so ``PARAMETERS`` is where a control is read.

The VST2 chunk and the Audio Unit's ``jucePluginState`` are the patch as it is;
the VST3 holds it with JUCE's trailer in a ``VstW`` bank.
"""

from __future__ import annotations

import datetime
from xml.etree import ElementTree as ET

from abletoolz.plugins.container.controller import NO_CONTROLLER_STATE
from abletoolz.plugins.identity.ids import AuId, AuRegistration, Vst2Id, Vst3Id
from abletoolz.plugins.state import juce_xml
from abletoolz.plugins.state.audio_unit import JuceClassInfo
from abletoolz.plugins.state.catalog import register
from abletoolz.plugins.state.errors import StateTransformError
from abletoolz.plugins.state.framings import VERBATIM, JuceVstw
from abletoolz.plugins.state.measured import MeasuredState, StateEvidence, StateRung
from abletoolz.plugins.state.plugin_map import Layout, PluginFormat, PluginMap

LABS_VST2 = Vst2Id(0x53664C62)  # SfLb
LABS_VST3 = Vst3Id((1448301651, 1716281964, 1633841920, 0))
LABS_AU = AuId.of("aumu", "SfLb", "SpFi")
_VERSION_CODE = 0x3071D  # 3.7.29
_ROOT = "Labs"


def document(patch: bytes) -> ET.Element:
    """A LABS patch's XML; refused when it is another plugin's or has no controls."""
    root = juce_xml.parse(patch, _ROOT)
    if root.find("META") is None or root.find("PARAMETERS") is None:
        raise StateTransformError("this LABS patch names no preset or holds no controls")
    return root


def is_patch(patch: bytes) -> bool:
    try:
        document(patch)
    except StateTransformError:
        return False
    return True


@register
def labs() -> PluginMap:
    on = datetime.date(2026, 12, 26)
    # The VST2 and AU were read from devices in saved sets; the VST3 was hosted.
    verbatim = MeasuredState(StateRung.VERBATIM, (StateEvidence.STRUCTURAL,), on)
    reframed = MeasuredState(StateRung.REFRAME, (StateEvidence.STRUCTURAL,), on)
    return PluginMap(
        id="spitfire-audio.labs",
        name="LABS",
        version="3",
        scope="3.7.29 in VST3, hosted on a Mac; VST2 and AU by the bytes of devices in saved sets",
        vendor="Spitfire Audio",
        vst2=PluginFormat(LABS_VST2, "LABS", VERBATIM, verbatim, plan_name="labs_vst2"),
        vst3=PluginFormat(
            LABS_VST3,
            "LABS",
            JuceVstw(LABS_VST2.unique_id, _VERSION_CODE, program_count=1),
            MeasuredState(StateRung.REFRAME, (StateEvidence.HOSTED,), on),
            NO_CONTROLLER_STATE,
            plan_name="labs_vst3",
        ),
        au=PluginFormat(
            LABS_AU,
            "LABS",
            JuceClassInfo(LABS_AU.identifier),
            reframed,
            registration=AuRegistration("Spitfire Audio", 0),
            plan_name="labs_au",
        ),
        layouts=(Layout("Labs document", is_patch),),
    )
