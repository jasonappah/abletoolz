"""The patch of a JUCE plugin that saves XML: ``VC2!``, the text's byte count, the text and a NUL.

It is what JUCE's ``AudioProcessor::copyXmlToBinary`` writes. The text is one
line, spelled JUCE's way: a space after the declaration, no space before
``/>``, and a character outside a short list of safe ones as ``&#code;``.
Written that way, all 159 distinct LABS and Splice INSTRUMENT patches found in
a Mac library re-serialise byte for byte.

JUCE knows no namespaces, and Splice INSTRUMENT names attributes such as
``library:scroll:presets``, which a namespace-aware parser refuses. A colon is
read here as any other character of a name.
"""

from __future__ import annotations

import string
import struct
from xml.etree import ElementTree as ET
from xml.parsers import expat

from abletoolz.plugins.state.errors import StateTransformError
from abletoolz.plugins.state.framings import JUCE_MAGIC

_HEADER = struct.Struct("<4sI")
_DECLARATION = '<?xml version="1.0" encoding="UTF-8"?> '
# XmlOutputFunctions::LegalCharacters, and the four characters JUCE names instead of numbering.
_SAFE = frozenset(string.ascii_letters + string.digits + " .,;:-()_+=?!$#@[]/|*%~{}\\'")
_NAMED = {"&": "&amp;", '"': "&quot;", "<": "&lt;", ">": "&gt;"}


def _refuse_doctype(*_: object) -> None:
    raise StateTransformError("this patch's XML declares a document type, which JUCE never writes")


def parse(patch: bytes, root: str) -> ET.Element:
    """The document in ``patch``, whose outermost element must be ``root``."""
    if len(patch) < _HEADER.size + 1:
        raise StateTransformError("this patch is too short to be JUCE XML")
    magic, size = _HEADER.unpack_from(patch)
    if magic != JUCE_MAGIC or len(patch) != _HEADER.size + size + 1 or patch[-1]:
        raise StateTransformError("this patch is not JUCE XML: its header does not describe it")
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate()
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    # An entity a document type leaves undefined would vanish from the text without an error.
    parser.StartDoctypeDeclHandler = _refuse_doctype
    try:
        parser.Parse(patch[_HEADER.size : -1], True)
    except StateTransformError:
        raise
    # An encoding Python does not know fails in the codec lookup, a multi-byte one in expat's own check.
    except (expat.ExpatError, LookupError, ValueError) as error:
        raise StateTransformError(f"this patch's XML does not parse: {error}") from None
    document = builder.close()
    if document.tag != root:
        raise StateTransformError(f"this patch holds a <{document.tag}>, not a <{root}>")
    return document


def _escaped(text: str) -> str:
    return "".join(c if c in _SAFE else _NAMED.get(c) or f"&#{ord(c)};" for c in text)


def _spell(element: ET.Element) -> str:
    if (element.text or "").strip() or any((child.tail or "").strip() for child in element):
        raise StateTransformError(f"<{element.tag}> holds text, which no measured patch does")
    attributes = "".join(f' {name}="{_escaped(value)}"' for name, value in element.attrib.items())
    if not len(element):
        return f"<{element.tag}{attributes}/>"
    return f"<{element.tag}{attributes}>{''.join(map(_spell, element))}</{element.tag}>"


def encode(document: ET.Element) -> bytes:
    """``document`` as the patch JUCE writes for it."""
    try:
        text = (_DECLARATION + _spell(document)).encode("utf-8")
    except RecursionError:
        raise StateTransformError("this patch's XML nests far deeper than any measured patch") from None
    return _HEADER.pack(JUCE_MAGIC, len(text)) + text + b"\x00"
