#!/usr/bin/env python3
"""test_fm_line_empty_values.py — FileMaker's own line for a step holding an
empty value converts back to the step FileMaker stores.

FileMaker draws an empty value with a placeholder rather than leaving its slot
out: Perform Script's ``<unknown>`` script and ``Specified: From list``,
``Object Name: <Active Object>``, Save a Copy as XML's ``Destination file:
<unknown>``; an empty field reference as its label alone (``Messages:``); and
Perform Semantic Find's condition 0 as ``Cosine similarity condition:``. A
by-name script is drawn ``Specified: By name ; <calculation>``. The catalog
names these spellings (``fmLineEmptyAs``, ``fmLineDrawEmpty``, a
``fmLineTokenWhen`` entry naming the param itself, ``fmLineLead`` with an empty
``fmLineLabel``), and HR -> XML reads each back as FileMaker's empty value.

``agent/fixtures/converter/fm-line-empty-values-fm.json`` holds FileMaker Pro
26.0.3's copies of the steps with the lines it drew. Every element the
converter writes for a line must be one FileMaker's copy holds, and FileMaker's
copy may hold only what FileMaker itself adds on paste. Mirrors the webviewer
``fm-line-empty-values.test.ts``. Runs under pytest, or standalone.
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

from agent.fmlint.formats.hr_parser import parse_hr  # noqa: E402

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "fm-line-empty-values-fm.json"),
          encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]

# What FileMaker writes on paste that no line carries: the step's collapsed
# state, Perform JavaScript in Web Viewer's empty <Parameters>, and Save a Copy
# as XML's default JSON options.
_ADDED_BY_FILEMAKER = ("/DisableStepCollapsed", "/Parameters", "/SaXML")


def _elements(xml: str) -> list:
    """Every element under the step as (path, attributes but id, text)."""
    xml = re.sub(r"<\?xml[^>]*\?>", "", xml)
    if "<fmxmlsnippet" not in xml:
        xml = "<fmxmlsnippet>" + xml + "</fmxmlsnippet>"
    out = []

    def walk(node, path):
        for ch in node:
            p = path + "/" + ch.tag
            attrs = tuple(sorted((k, v) for k, v in ch.attrib.items() if k != "id"))
            out.append((p, attrs, (ch.text or "").strip()))
            walk(ch, p)

    walk(ET.fromstring(xml).find("Step"), "")
    return out


def _emit(line: str) -> str:
    (pl,) = parse_hr(line)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_filemakers_line_reads_back_as_the_stored_step():
    assert len(CASES) == 16
    for c in CASES:
        got, fm = _elements(_emit(c["fmLine"])), _elements(c["fm"])
        # An empty element with nothing in it FileMaker drops on paste.
        misread = [e for e in got if e not in fm and (e[1] or e[2] or any(
            g[0].startswith(e[0] + "/") and (g[1] or g[2]) for g in got))]
        assert not misread, (c["id"], misread)
        lost = [e[0] for e in fm if e not in got and not e[0].startswith(_ADDED_BY_FILEMAKER)]
        assert not lost, (c["id"], lost)


def test_placeholders_are_not_values():
    """The placeholder never becomes a script, calculation or path of that name."""
    for c in CASES:
        out = _emit(c["fmLine"])
        for placeholder in ("From list", "By name", "&lt;Active Object&gt;", "&lt;unknown&gt;"):
            assert placeholder not in out, (c["id"], placeholder)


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
