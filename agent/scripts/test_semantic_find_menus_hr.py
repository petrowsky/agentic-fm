#!/usr/bin/env python3
"""test_semantic_find_menus_hr.py — Perform Semantic Find never writes a menu FileMaker draws empty.

FileMaker draws `Query by:`, `Record set:` and `Cosine similarity condition:`
with no choice for any value outside the param's enumValues, the empty one
included. A step FileMaker inserts new holds Query and Records 1 and no
<Condition>, and draws no condition. The catalog gives Query and Records that
default and marks Condition ``omitWhenEmpty``, so a line that leaves them out
writes FileMaker's new step instead of an empty menu. The cases in
agent/fixtures/converter/semantic-find-menus-fm-lines.json were converted from
``hr``, pasted into FileMaker Pro 26.0.3 and read back. Mirrors the webviewer
``semantic-find-menus-hr.test.ts``. Runs under pytest, or standalone.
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
with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "semantic-find-menus-fm-lines.json"),
    encoding="utf-8",
) as fh:
    CASES = json.load(fh)["cases"]

_MENUS = ("Query", "Records", "Condition")


def _menus(xml: str) -> dict:
    """The type of each menu element the step holds (None when it holds none)."""
    out = {}
    for el in _MENUS:
        m = re.search(rf'<{el} type="([^"]*)"', xml)
        out[el] = m.group(1) if m else None
    return out


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_converts_to_the_stored_menus():
    for c in CASES:
        assert _menus(_emit(c["hr"])) == _menus(c["xml"]), c["hr"]


def test_our_line_converts_back_to_the_stored_menus():
    for c in CASES:
        (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{c["xml"]}</fmxmlsnippet>')
        assert _menus(_emit(line)) == _menus(c["xml"]), line


def test_no_menu_is_written_without_a_choice():
    entry = _CATALOG["Perform Semantic Find"]
    allowed = {p.xml_element: set(p.enum_values) for p in entry.params if p.xml_element in _MENUS}
    for c in CASES:
        for el, v in _menus(_emit(c["hr"])).items():
            assert v is None or v in allowed[el], (c["hr"], el, v)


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
