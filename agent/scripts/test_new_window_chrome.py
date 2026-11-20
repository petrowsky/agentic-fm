#!/usr/bin/env python3
"""test_new_window_chrome.py — New Window's default window chrome, per style.

Each case in ``agent/fixtures/converter/new-window-chrome-fm.json`` is a step
FileMaker Pro 26.0.3 made: from its options dialog per Window Style, from a
type-ahead insert, or pasted and copied back. FileMaker never draws the chrome
in its line, so the converter's ``Controls:`` clause appears only when the
chrome differs from the style's default, and each style's default is what the
dialog sets: Document and Floating Document all six controls, Dialog all but
Minimize, Card Close and Dim parent window. FileMaker reads only the
``Styles`` integer, so a toggle attribute the element leaves out reads as the
integer's bit. Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "new-window-chrome-fm.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))}


def _xml_to_hr(step: str) -> str:
    return snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + step + "</fmxmlsnippet>")[0]


def _styles(xml: str) -> str:
    m = re.search(r'\bStyles="(\d+)"', xml)
    return m.group(1) if m else ""


def _hr_to_xml(line: str) -> str:
    inner = line[line.index("[") + 1:line.rindex("]")].strip()
    params = [t.strip() for t in inner.split(" ; ")] if inner else []
    entry = _ENTRIES["New Window"]
    return convert_step_with_catalog(entry, False, match_param_values(entry, params),
                                     EmptyResolver())


def test_xml_to_hr_prints_controls_only_off_the_style_default():
    for c in _CASES:
        assert _xml_to_hr(c["fm"]) == c["hr"], c["id"]
        if "pasted" in c:
            assert _xml_to_hr(c["pasted"]) == c["hr"], c["id"]


def test_filemakers_line_writes_the_dialogs_default_chrome():
    for c in _CASES:
        if c["id"].startswith("DIALOG-"):
            assert _styles(_hr_to_xml(c["fmLine"])) == _styles(c["fm"]), c["id"]


def test_converter_line_writes_filemakers_integer():
    for c in _CASES:
        if not c["id"].startswith("FRESH-"):
            assert _styles(_hr_to_xml(c["hr"])) == _styles(c["fm"]), c["id"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
