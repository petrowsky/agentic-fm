#!/usr/bin/env python3
"""test_excel_profile_hr.py — an Excel source keeps its file name, worksheet and sheet.

An Excel ``<Profile>`` (DataType ``XLSX`` or ``"XLS "``) on Import Records,
Export Records and Convert File also holds FileName, WorksheetName and
SelectedSheet. FileMaker keeps the values it is given, writes ``""``, ``""``
and ``0`` for any left out, and drops all three from any other source. The
cases in ``agent/fixtures/converter/excel-profile-fm.json`` were pasted into
FileMaker Pro 26.0.3 and read back. HR -> XML leaves out an empty FileName or
WorksheetName, which FileMaker writes back on paste, so the comparison drops
those two; Import Records' field mapping is not in the fixture and its table id
is left out. Mirrors the webviewer ``excel-profile-hr.test.ts``. Runs under
pytest, or standalone.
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

from test_attrgroup_defaults_hr import _emit, _line  # noqa: E402
from test_convert_file_xml_source_hr import _canon  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "excel-profile-fm.json"),
    encoding="utf-8",
) as fh:
    CASES = json.load(fh)["cases"]


def _comparable(xml: str) -> tuple:
    """The step without an empty FileName / WorksheetName and with no table id."""
    xml = re.sub(r'\s(?:FileName|WorksheetName)=""', "", xml)
    xml = re.sub(r'(<Table\b[^>]*?\bid=")[^"]*(")', r"\1\2", xml)
    return _canon(xml)


def test_fixture_holds_every_case():
    assert len(CASES) == 23
    assert sum("WorksheetName=" in c["fm"] for c in CASES) == 22


def test_filemakers_copy_back_round_trips():
    for c in CASES:
        assert _comparable(_emit(_line(c["fm"]))) == _comparable(c["fm"]), c["id"]


def test_the_line_prints_the_worksheet_and_sheet():
    for c in CASES:
        line = _line(c["fm"])
        sheet = re.search(r'SelectedSheet="([^"]*)"', c["fm"])
        if sheet:
            assert f"SelectedSheet={sheet.group(1)}" in line, (c["id"], line)
        name = re.search(r'WorksheetName="([^"]+)"', c["fm"])
        if name and '&' not in name.group(1):
            assert f"WorksheetName={name.group(1)}" in line, (c["id"], line)
        if "FileName=" not in c["fm"]:
            assert "FileName=" not in line, (c["id"], line)


def test_a_worksheet_with_a_semicolon_and_quotes_round_trips():
    (c,) = [c for c in CASES if c["id"] == "X-SPECIAL"]
    xml = _emit(_line(c["fm"]))
    assert 'WorksheetName="Q1; &quot;a&quot; &amp; b"' in xml, xml
    assert 'SelectedSheet="3"' in xml, xml


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
