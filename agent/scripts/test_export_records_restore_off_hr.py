#!/usr/bin/env python3
"""test_export_records_restore_off_hr.py — Export Records keeps its export
options with Restore off.

With Restore off ("Specify export order" unchecked) FileMaker keeps the
character set and FormatUsingCurrentLayout a step is given, and draws none of
them; the HR shows the options after ``Specify export order: Off`` (the
catalog's ``hrOffKeepsGated``) and HR -> XML reads that token as the state. The
cases in ``agent/fixtures/converter/export-records-restore-off-fm.json`` were
pasted into FileMaker Pro 26.0.3 and copied back; XML -> HR -> XML of
FileMaker's copy keeps the whole step (field ids and tables aside: unresolved
without the file). Mirrors the webviewer
``export-records-restore-off-hr.test.ts``. Runs under pytest, or standalone.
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
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "export-records-restore-off-fm.json"),
    encoding="utf-8",
) as fh:
    _FIXTURE = json.load(fh)
CASES = _FIXTURE["cases"]
BY_ID = {c["id"]: c for c in CASES}


def _unresolved(xml: str) -> str:
    """The step with no field id or table: unresolved without the file."""
    xml = re.sub(r'(<Field\b[^>]*?) (?:id|table)="[^"]*"', r"\1", xml)
    xml = re.sub(r'(<Field\b[^>]*?) (?:id|table)="[^"]*"', r"\1", xml)
    return _canon(xml)


def test_fixture_holds_every_case():
    assert len(CASES) == 16


def test_filemakers_copy_back_round_trips():
    for c in CASES:
        assert _unresolved(_emit(_line(c["fm"]))) == _unresolved(c["fm"]), c["id"]


def test_restore_off_prints_the_options_after_the_token():
    line = _line(BY_ID["ROFF-BOTH"]["fm"])
    assert "Create folders: On ; Specify export order: Off ; " in line, line
    assert "; Macintosh ; Export options: FormatUsingCurrentLayout=True ;" in line, line
    # The default character set prints no token; the body still prints.
    line = _line(BY_ID["ROFF-STD"]["fm"])
    assert "Specify export order: Off" in line and "Unicode (UTF-8)" not in line, line
    assert "Specify export order" not in _line(BY_ID["RON-ODD"]["fm"])
    assert "Specify export order" not in _line(
        '<Step enable="True" id="36" name="Export Records"><Restore state="False"/></Step>'
    )


def test_token_sets_the_state():
    xml = _emit("Export Records [ Specify export order: Off ; Macintosh ]")
    assert '<Restore state="False"' in xml and 'CharacterSet="Macintosh"' in xml, xml
    xml = _emit("Export Records [ Specify export order: On ]")
    assert '<Restore state="True"' in xml, xml


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
