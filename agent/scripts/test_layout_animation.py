#!/usr/bin/env python3
"""test_layout_animation.py — Go to Layout's and Go to Related Record's
Animation through the converters, against FileMaker's own copies.

``agent/fixtures/converter/layout-animation-fm.json`` holds both steps pasted
with every animation FileMaker offers, with None, an empty value and no
``<Animation>``, and Go to Related Record with New window on, each copied back
with FileMaker's drawn line. FileMaker Pro 26.1.1 writes the animation's value
and draws its label; with no animation it writes no element, and Go to Layout
draws ``Animation: None`` where Go to Related Record draws nothing; with New
window on Go to Related Record keeps the animation and draws none. Runs under
pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT, os.path.join(REPO_ROOT, "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402
import saxml_read  # noqa: E402

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "layout-animation-fm.json"),
          encoding="utf-8") as fh:
    _FIXTURE = json.load(fh)
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))}


def _entry(case_id: str):
    return _ENTRIES["Go to Layout" if case_id.startswith("L") else "Go to Related Record"]


def _animation(xml: str) -> list:
    """Every <Animation> of the step, with its attributes."""
    root = ET.fromstring(xml if "<fmxmlsnippet" in xml else "<fmxmlsnippet>" + xml + "</fmxmlsnippet>")
    return [sorted(a.attrib.items()) for a in root.find("Step").findall("Animation")]


def _hr_to_xml(entry, line: str) -> str:
    inner = line[line.index("[") + 1:line.rindex("]")].strip()
    params = [t.strip() for t in inner.split(" ; ")] if inner else []
    return convert_step_with_catalog(entry, False, match_param_values(entry, params),
                                     EmptyResolver())


def test_filemakers_copies_round_trip_the_animation():
    cases = _FIXTURE["cases"]
    assert len(cases) == 34
    for c in cases:
        hr = snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + c["fm"] + "</fmxmlsnippet>")[0]
        assert _animation(_hr_to_xml(_entry(c["id"]), hr)) == _animation(c["fm"]), (c["id"], hr)


def test_filemakers_line_reads_back_as_the_stored_step():
    """Go to Layout's ``Animation: None`` is no element; a New window line draws no animation."""
    for c in _FIXTURE["cases"]:
        want = [] if c["id"].startswith("RN-") else _animation(c["fm"])
        assert _animation(_hr_to_xml(_entry(c["id"]), c["fmLine"])) == want, c["id"]


def test_saxml_reads_filemakers_value():
    """Go to Layout's Save a Copy as XML names the animation by its label, None for none
    (FileMaker Pro 26.0.3 export; the labels are the ones Go to List of Records exports)."""
    entry = _ENTRIES["Go to Layout"]
    step = ('<Step index="1" id="6" name="Go to Layout" enable="True"><Options>2</Options>'
            '<ParameterValues membercount="2"><Parameter type="LayoutReferenceContainer">'
            '<LayoutReferenceContainer value="1"><Label>original layout</Label></LayoutReferenceContainer>'
            '</Parameter><Parameter type="Animation">{}</Parameter></ParameterValues></Step>')
    for anim, want in (('<Animation name="None" value="0"></Animation>', []),
                       ('<Animation name="Slide in from Left" value="1"></Animation>',
                        [[("value", "SlideFromLeft")]]),
                       ('<Animation name="Cross Dissolve" value="19"></Animation>',
                        [[("value", "CrossDissolve")]])):
        disabled, values, resolver = saxml_read.read_saxml_step(entry, ET.fromstring(step.format(anim)))
        assert _animation(convert_step_with_catalog(entry, disabled, values, resolver)) == want, anim


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
