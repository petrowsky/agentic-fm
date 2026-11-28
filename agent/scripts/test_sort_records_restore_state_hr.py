#!/usr/bin/env python3
"""test_sort_records_restore_state_hr.py — Sort Records keeps a Restore flag that
its stored sort order does not imply.

FileMaker stores Restore on with no sort order and Restore off with a kept sort
order as pasted, and the two run differently (with dialog off, Restore on with
no sort order leaves the found set unsorted; Restore off re-sorts by the last
sort order and ignores a kept one). The HR names the state in those two cases,
``Specify sort order: On|Off`` (the catalog's ``hrOffKeepsGated`` on Restore),
and HR -> XML reads that token as the state. The cases in
``agent/fixtures/converter/sort-records-restore-state-fm.json`` were pasted into
FileMaker Pro 26.1.1 and copied back; XML -> HR -> XML of FileMaker's copy keeps
the whole step (field ids and tables aside: unresolved without the file).
Mirrors the webviewer ``sort-records-restore-state-hr.test.ts``. Runs under
pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_attrgroup_defaults_hr import _emit, _line  # noqa: E402
from test_export_records_restore_off_hr import _unresolved  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "sort-records-restore-state-fm.json"),
    encoding="utf-8",
) as fh:
    CASES = json.load(fh)["cases"]


def test_fixture_holds_every_case():
    assert len(CASES) == 8


def test_filemakers_copy_back_prints_the_hr():
    for c in CASES:
        assert _line(c["fm"]) == c["hr"], c["id"]


def test_filemakers_copy_back_round_trips():
    for c in CASES:
        assert _unresolved(_emit(_line(c["fm"]))) == _unresolved(c["fm"]), c["id"]


def test_the_bare_restore_token_beside_the_state_is_consumed():
    xml = _emit("Sort Records [ Restore ; Specify sort order: On ; With dialog: Off ]")
    assert '<Restore state="True"/>' in xml, xml
    assert "<SortList" not in xml, xml


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
