#!/usr/bin/env python3
"""test_kept_enum_values_hr.py — enum values FileMaker keeps that the catalog did not list.

FileMaker Pro 26.1.1 writes and keeps Set Web Viewer Action ``Reload`` and
``Reset``, Configure AI Account LLMType ``Google``, Send Mail
``SMTPAuthenticationCramMD5`` and Save Records as PDF appearance
``WithPlaceholderText`` (drawn ``Blank record, with placeholder text``). While the
catalog did not list them, CramMD5 converted back as SMTPAuthenticationNone and
WithPlaceholderText as a records-being-browsed PDF.

The cases in agent/fixtures/converter/kept-enum-values-fm.json were
pasted into FileMaker Pro 26.1.1 and read back; a case's ``saxml`` is the same
step as FileMaker's Save a Copy as XML exported it. Mirrors the webviewer
``kept-enum-values-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import load_catalog
from saxml_read import read_saxml_step
from snippet_to_hr import snippet_to_hr

from agent.fmlint.formats.hr_parser import parse_hr

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                       "kept-enum-values-fm.json"), encoding="utf-8") as _fh:
    CASES = json.load(_fh)["cases"]


def _shape(xml: str) -> list:
    """Every element under the step with its sorted attributes and text;
    DisableStepCollapsed (editor state) left out."""
    step = ET.fromstring(re.search(r"<Step\b.*</Step>", xml, re.S).group(0))
    rows = []

    def walk(el, path):
        for c in el:
            if c.tag == "DisableStepCollapsed":
                continue
            p = f"{path}/{c.tag}"
            rows.append(p + " " + " ".join(sorted(f"{k}={v}" for k, v in c.attrib.items()))
                        + "|" + (c.text or "").strip())
            walk(c, p)
    walk(step, "")
    return sorted(rows)


def _line(xml: str) -> str:
    (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{xml}</fmxmlsnippet>')
    return line


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_is_the_recorded_line():
    for c in CASES:
        assert _line(c["xml"]) == c["hr"], c["case"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        assert _shape(_emit(_line(c["xml"]))) == _shape(c["xml"]), c["case"]


def test_the_export_reads_as_filemakers_copy():
    exported = [c for c in CASES if "saxml" in c]
    assert exported
    for c in exported:
        step = ET.fromstring(c["saxml"])
        entry = _CATALOG[step.get("name")]
        disabled, values, resolver = read_saxml_step(entry, step)
        assert _shape(convert_step_with_catalog(entry, disabled, values, resolver)) == _shape(c["xml"]), c["case"]


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    sys.exit(1 if failed else 0)
