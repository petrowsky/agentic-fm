#!/usr/bin/env python3
"""test_print_pdf_print_options_hr.py — Print PDF keeps its stored print options.

Print PDF can store a password for the PDF it prints, and containers to read
its print options from and save them to, all inside <PrintSettings>:
<Password><Calculation>, <UsePrintOptionsFrom><Field> and
<SavePrintOptionsTo><Field> (a variable or a field reference), each kept only
while its step-level flag (Option, UsePrintOptionsFromEnabled,
SavePrintOptionsToEnabled) is True. The converter reads them as the labeled
``Password:``, ``Use print options from:`` and ``Save print options to:`` slots,
and writes each flag from its value, so a line read from FileMaker's step
converts back to the same options. FileMaker fills in the rest of
<PrintSettings> and the step's <Text/> marker on paste; ``fmSecond`` is
FileMaker's copy of the converted step pasted again, equal to ``fm``. The cases
in agent/fixtures/converter/print-pdf-print-options-fm.json were pasted into
FileMaker Pro 26.0.3 and read back. Mirrors the webviewer
``print-pdf-print-options-hr.test.ts``. Runs under pytest, or standalone.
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
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "print-pdf-print-options-fm.json"),
          encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]


def _options(xml: str) -> dict:
    """The print options the step keeps: each flag and, while it is on, its
    value (a password calculation, a variable or a field name)."""
    out = {}
    for flag, wrap in (("Option", "Password"), ("UsePrintOptionsFromEnabled", "UsePrintOptionsFrom"),
                       ("SavePrintOptionsToEnabled", "SavePrintOptionsTo")):
        on = re.search(rf'<{flag} state="(\w+)"', xml).group(1) == "True"
        m = re.search(rf"<{wrap}>(.*?)</{wrap}>", xml, re.S)
        body = m.group(1) if m and on else ""
        cdata = re.search(r"<!\[CDATA\[(.*?)\]\]>", body, re.S)
        var = re.search(r"<Field>([^<]*)</Field>", body)
        fld = re.search(r'<Field table="([^"]*)" id="\d+" name="([^"]*)"', body)
        out[wrap] = (cdata.group(1) if cdata else var.group(1) if var
                     else f"{fld.group(1)}::{fld.group(2)}" if fld else "")
    return out


def _line(xml: str) -> str:
    (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{xml}</fmxmlsnippet>')
    return line


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def _step(xml: str) -> str:
    return re.search(r"<Step\b.*</Step>", xml, re.S).group(0)


def test_the_line_carries_the_print_options():
    for c in CASES:
        assert _line(c["fm"]) == c["hr"], c["id"]


def test_our_line_converts_back_to_the_stored_options():
    for c in CASES:
        emitted = _step(_emit(c["hr"]))
        assert _options(emitted) == _options(c["fm"]), c["id"]
        assert _line(emitted) == c["hr"], c["id"]


def test_filemakers_copy_of_our_step_is_its_original():
    second = [c for c in CASES if "fmSecond" in c]
    for c in second:
        assert _line(c["fmSecond"]) == _line(c["fm"]), c["id"]
        assert _options(c["fmSecond"]) == _options(c["fm"]), c["id"]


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
