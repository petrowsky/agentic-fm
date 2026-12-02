#!/usr/bin/env python3
"""test_absent_field_hr.py — single-field steps keep FileMaker's no-field state.

FileMaker keeps a single-field step with no <Field> (the active field, or none)
and draws no field token for it: ``Set Field [ 1 ]``, ``Copy [ Select ]``,
``Replace Field Contents [ With dialog: Off ; "value" ]``. The empty reference
<Field table="" id="0" name=""/> is a different step, drawn ``<Table Missing>``.
The labeled field params behave the same way (Configure Machine Learning Model
``From``, Perform Semantic Find ``Target field``, Insert Embedding / Insert
Image Captions in Found Set ``Source Field`` and ``Target Field``).
The catalog marks those field params ``omitWhenEmpty``: no field token writes no
<Field>, and a line short of tokens leaves a token without a field's shape to
the next param. The cases in agent/fixtures/converter/absent-field-fm-lines.json
were pasted into FileMaker Pro 26.0.3 and read back. Mirrors the webviewer
``absent-field-hr.test.ts``. Runs under pytest, or standalone.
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

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import load_catalog
from snippet_to_hr import snippet_to_hr

from agent.fmlint.formats.hr_parser import parse_hr

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "absent-field-fm-lines.json"), encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]


def _field(xml: str) -> list[tuple[str, str]] | None:
    """The step's field references at any depth in document order, or None for
    a step stored with no <Field> (Insert Embedding in Found Set keeps its
    Source Field inside <LLMBulkEmbedding>)."""
    refs = re.findall(r'<Field table="([^"]*)" id="\d+" name="([^"]*)"', xml)
    return refs or None


def _calcs(xml: str) -> list[str]:
    """The step's non-empty calculations (FileMaker drops an empty one on paste)."""
    return [c for c in re.findall(r"<Calculation><!\[CDATA\[(.*?)\]\]></Calculation>", xml, re.S) if c]


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def _without_empty_save_result(xml: str) -> str:
    """Our line cannot tell an empty <SaveResult> (Perform Semantic Find) from
    none: both read without a Save result, which writes no <SaveResult>, the way
    FileMaker's own new step holds it. So the empty one is not expected back."""
    return re.sub(r'<SaveResult><Field table="" id="0" name=""(?:/>|></Field>)</SaveResult>', "", xml, count=1)


def _snippet(step_xml: str) -> str:
    return f'<fmxmlsnippet type="FMObjectList">{step_xml}</fmxmlsnippet>'


def test_filemakers_line_converts_back_to_the_stored_step():
    for c in CASES:
        if c.get("lineAmbiguous"):
            continue
        xml = _emit(c["fmLine"])
        assert _field(xml) == _field(c["xml"]), c["fmLine"]
        assert _calcs(xml) == _calcs(c["xml"]), c["fmLine"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        (line,) = snippet_to_hr(_snippet(c["xml"]))
        # An absent field draws no empty slot, except before a calculation that
        # reads as a field, which the slot keeps out of the field.
        if _field(c["xml"]) is None and not c.get("lineAmbiguous"):
            assert "[  ;" not in line, line
        xml = _emit(line)
        assert _field(xml) == _field(_without_empty_save_result(c["xml"])), line
        assert _calcs(xml) == _calcs(c["xml"]), line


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
