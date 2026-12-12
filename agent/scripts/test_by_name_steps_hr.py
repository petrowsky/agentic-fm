#!/usr/bin/env python3
"""test_by_name_steps_hr.py — Replace Field Contents by Name and Set Variable by
Name, new in FileMaker Pro 26.1, through HR and through Save a Copy as XML.

The cases in ``agent/fixtures/converter/by-name-steps-fm.json`` were pasted into
FileMaker Pro 26.1.1 and read back: the stored step (``xml``), the line FileMaker
drew (``fmLine``), the converter's line (``hr``) and the step's Save a Copy as XML
export (``saxml``). Set Variable by Name's repetition is labeled on the converter's
line and drawn by FileMaker as a subscript on the name (``"$x"[2]``); both read
back. ``hrDrops`` / ``fmLineDrops`` / ``saxmlDrops`` name what a line or an export
does not carry, each with its reason. Mirrors the webviewer
``by-name-steps-hr.test.ts``. Runs under pytest, or standalone.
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

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from saxml_read import read_saxml_step, saxml_emit_entry  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402

from agent.fmlint.formats.hr_parser import parse_hr  # noqa: E402

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                       "by-name-steps-fm.json"), encoding="utf-8") as _fh:
    CASES = json.load(_fh)["cases"]


def _shape(xml: str, drops: list[str] = ()) -> list:
    """Every element under the step with its sorted attributes and text, plus the
    step's id; DisableStepCollapsed (editor state) and what ``drops`` names
    (``Elem``: a top-level element, ``Elem@attr``: one of its attributes) left out."""
    step = ET.fromstring(re.search(r"<Step\b.*</Step>", xml, re.S).group(0))
    rows = ["@id=" + step.get("id", "")]

    def walk(el, path):
        for c in el:
            if c.tag == "DisableStepCollapsed" or (not path and c.tag in drops):
                continue
            p = f"{path}/{c.tag}"
            attrs = sorted(f"{k}={v}" for k, v in c.attrib.items() if f"{c.tag}@{k}" not in drops)
            rows.append(p + " " + " ".join(attrs) + "|" + (c.text or "").strip())
            walk(c, p)
    walk(step, "")
    return sorted(rows)


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_is_the_recorded_line():
    assert len(CASES) == 17
    for c in CASES:
        (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{c["xml"]}</fmxmlsnippet>')
        assert line == c["hr"], c["case"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        drops = c.get("hrDrops", [])
        assert _shape(_emit(c["hr"]), drops) == _shape(c["xml"], drops), c["case"]


def test_filemakers_line_converts_back_to_the_stored_step():
    for c in CASES:
        drops = c.get("fmLineDrops", [])
        assert _shape(_emit(c["fmLine"]), drops) == _shape(c["xml"], drops), c["case"]


def test_the_export_reads_as_filemakers_copy():
    for c in CASES:
        step = ET.fromstring(c["saxml"])
        entry = _CATALOG[step.get("name")]
        disabled, values, resolver = read_saxml_step(entry, step)
        drops = c.get("saxmlDrops", [])
        emitted = convert_step_with_catalog(saxml_emit_entry(entry), disabled, values, resolver)
        got = _shape(emitted, drops)
        assert got == _shape(c["xml"], drops), c["case"]
        # An export with `Skip auto-enter options` False does not carry
        # PerformAutoEnter: the read writes none rather than the catalog default.
        if '"Skip auto-enter options" value="False"' in c["saxml"]:
            assert "PerformAutoEnter=" not in emitted, c["case"]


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
