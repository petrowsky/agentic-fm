#!/usr/bin/env python3
"""test_gtrl_animation.py — Go to List of Records' Animation through the
converters, against FileMaker's own copies.

``agent/fixtures/converter/gtrl-animation-fm.json`` holds the step pasted with
every animation FileMaker offers, with None, an empty value and no
``<Animation>``, and with New window on, each copied back with FileMaker's drawn
line; plus the same steps as Save a Copy as XML exported them. FileMaker Pro
26.0.3 writes the animation's value and draws its label; with no animation it
writes no element and draws ``Animation: None``; with New window on it keeps the
animation and draws none. Runs under pytest, or standalone.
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

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "gtrl-animation-fm.json"),
          encoding="utf-8") as fh:
    _FIXTURE = json.load(fh)
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))}
_ENTRY = _ENTRIES["Go to List of Records"]


def _animation(xml: str) -> list:
    """Every <Animation> of the step, with its attributes."""
    root = ET.fromstring(xml if "<fmxmlsnippet" in xml else "<fmxmlsnippet>" + xml + "</fmxmlsnippet>")
    return [sorted(a.attrib.items()) for a in root.find("Step").findall("Animation")]


def _hr_to_xml(line: str) -> str:
    inner = line[line.index("[") + 1:line.rindex("]")].strip()
    params = [t.strip() for t in inner.split(" ; ")] if inner else []
    return convert_step_with_catalog(_ENTRY, False, match_param_values(_ENTRY, params),
                                     EmptyResolver())


def test_filemakers_copies_round_trip_the_animation():
    cases = _FIXTURE["cases"]
    assert len(cases) == 15
    for c in cases:
        hr = snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + c["fm"] + "</fmxmlsnippet>")[0]
        assert _animation(_hr_to_xml(hr)) == _animation(c["fm"]), (c["id"], hr)


def test_filemakers_line_reads_back_as_the_stored_step():
    """``Animation: None`` is no element; a New window line draws no animation."""
    for c in _FIXTURE["cases"]:
        want = [] if c["id"].startswith("FN-") else _animation(c["fm"])
        assert _animation(_hr_to_xml(c["fmLine"])) == want, c["id"]


def test_saxml_reads_filemakers_value():
    """Save a Copy as XML names the animation by its label, None for none."""
    decoded = 0
    for s in _FIXTURE["saxml"]:
        if s["id"].startswith("SN-"):
            continue  # New window: declined (WindowReference), as test_gtrr_new_window shows
        disabled, values, resolver = saxml_read.read_saxml_step(_ENTRY, ET.fromstring(s["saxml"]))
        got = convert_step_with_catalog(_ENTRY, disabled, values, resolver)
        assert _animation(got) == _animation(s["fmCopy"]), s["id"]
        decoded += 1
    assert decoded == 12


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
