#!/usr/bin/env python3
"""test_print_pdf_source_hr.py — Print PDF keeps the PDF source container.

Print PDF prints a PDF from a file path or from a source container (a field or
a variable holding the PDF). FileMaker stores no discriminator between the two:
it keeps <Text/><Field>$c</Field> (or a field reference) beside or without a
<UniversalPathList>, draws ``From: File ; “a.txt”`` while a path is stored and
``From: Source ; Source: $c`` otherwise. The converter reads the container as
its labeled ``Source:`` slot, so a line read from FileMaker's step converts back
to the same path, source and dialog state. The cases in
agent/fixtures/converter/print-pdf-source-fm.json were pasted into FileMaker
Pro 26.0.3 and read back. Mirrors the webviewer ``print-pdf-source-hr.test.ts``.
Runs under pytest, or standalone.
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
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "print-pdf-source-fm.json"), encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]


def _shape(xml: str) -> dict:
    """What the step stores: its path, its source container and its dialog
    state. FileMaker drops an empty <UniversalPathList> on paste, so it does
    not count; a field's id is the resolver's, so only its name counts."""
    path = re.search(r"<UniversalPathList[^>]*>([^<]*)</UniversalPathList>", xml)
    var = re.search(r"<Field>([^<]*)</Field>", xml)
    fld = re.search(r'<Field table="([^"]*)" id="\d+" name="([^"]*)"', xml)
    return {
        "path": path.group(1) if path else "",
        "source": var.group(1) if var else (f"{fld.group(1)}::{fld.group(2)}" if fld else ""),
        "dialog": re.search(r'<NoInteract state="(\w+)"', xml).group(1),
    }


def _line(xml: str) -> str:
    (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{xml}</fmxmlsnippet>')
    return line


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_carries_the_source():
    for c in CASES:
        assert _line(c["xml"]) == c["hr"], c["case"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        assert _shape(_emit(_line(c["xml"]))) == _shape(c["xml"]), c["case"]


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
