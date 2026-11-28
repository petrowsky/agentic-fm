#!/usr/bin/env python3
"""test_layout_name_calc_hr.py — a layout chosen by calculation keeps its
destination through XML → HR → XML, against FileMaker's own copies.

``agent/fixtures/converter/layout-name-calc-fm.json`` holds Go to Layout, Go to
List of Records, Go to Related Record and New Window, each pasted into FileMaker
Pro 26.1.1 with a named layout and with layout-by-calculation targets (a quoted
literal, a function, a field reference, a concatenation, a quoted variable) and
by number, then copied back. FileMaker draws a name-by-calculation as the bare
calculation; printed that way, a quoted literal or a field reference reads back as
the named layout and a quoted ``"$var"`` as the variable, so those print with the
``by name:`` keyword. Mirrors webviewer/test/layout-name-calc-hr.test.ts. Runs
under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "layout-name-calc-fm.json"),
          encoding="utf-8") as fh:
    _FIXTURE = json.load(fh)
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))}


class _IndexResolver(EmptyResolver):
    """An index that knows the Invoices Details layout as id 34, as the file does."""

    def resolve_layout(self, name: str) -> tuple[int, str]:
        return (34, name) if name == "Invoices Details" else (0, name)


def _target(xml: str) -> tuple:
    """The step's LayoutDestination and its <Layout>: id and name, or calculation."""
    root = ET.fromstring(xml if "<fmxmlsnippet" in xml else "<fmxmlsnippet>" + xml + "</fmxmlsnippet>")
    step = root.find("Step")
    dest = step.find("LayoutDestination").get("value")
    lay = step.find("Layout")
    if lay is None:
        return dest, None
    calc = lay.find("Calculation")
    if calc is not None:
        return dest, "calc", calc.text or ""
    return dest, lay.get("id"), lay.get("name")


def _hr_to_xml(line: str) -> str:
    name = line[:line.index("[")].strip()
    inner = line[line.index("[") + 1:line.rindex("]")].strip()
    params = [t.strip() for t in inner.split(" ; ")] if inner else []
    entry = _ENTRIES[name]
    return convert_step_with_catalog(entry, False, match_param_values(entry, params), _IndexResolver())


def test_filemakers_copies_keep_their_layout_target():
    cases = _FIXTURE["cases"]
    assert len(cases) == 28
    for c in cases:
        hr = snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + c["fm"] + "</fmxmlsnippet>")[0]
        assert _target(_hr_to_xml(hr)) == _target(c["fm"]), (c["id"], hr)


def test_only_an_ambiguous_calculation_carries_the_keyword():
    for c in _FIXTURE["cases"]:
        hr = snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + c["fm"] + "</fmxmlsnippet>")[0]
        keyword = c["id"].endswith(("-lit", "-fld", "-qvar"))
        assert ("by name: " in hr) == keyword, (c["id"], hr)


if __name__ == "__main__":
    test_filemakers_copies_keep_their_layout_target()
    test_only_an_ambiguous_calculation_carries_the_keyword()
    print("ok")
