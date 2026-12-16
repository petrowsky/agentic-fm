#!/usr/bin/env python3
"""test_portal_row_dialog_hr.py — a By calculation portal row with no dialog stated.

A Go to Portal Row inserted from the Script Workspace step list copies back
``<NoInteract state="False"/>`` (dialog On), unlike Go to Record/Request/Page's
True, and FileMaker's own line always draws ``With dialog:`` for By
calculation (FileMaker Pro 26.1.1, inserted, pasted and read back). HR that
leaves it out therefore converts to the dialog, which waits for someone to
answer it, so the RowPageLocation ``valueNeeds`` rule reports it while still
writing FileMaker's default. Mirrors the webviewer
``portal-row-dialog-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_xml_source_profile_hr import _emit_warned  # noqa: E402


def test_by_calculation_without_dialog_is_reported():
    for hr in (
        "Go to Portal Row [ $n ]",
        "Go to Portal Row [ By calculation ; $n ]",
        "Go to Portal Row [ Select: On ; $n ]",
    ):
        xml, warned = _emit_warned(hr)
        assert '<NoInteract state="False"/>' in xml, (hr, xml)
        assert '<RowPageLocation value="ByCalculation"/>' in xml, (hr, xml)
        assert len(warned) == 1 and "With dialog: On" in warned[0], (hr, warned)


def test_stated_dialog_and_presets_stay_silent():
    for hr in (
        "Go to Portal Row [ With dialog: Off ; $n ]",
        "Go to Portal Row [ Select: On ; With dialog: On ; $n ]",
        "Go to Portal Row [ By calculation ; $n ; With dialog: Off ]",
        "Go to Portal Row [ First ]",
        "Go to Portal Row [ Select: On ; Next ; Exit after last: Off ]",
        "Go to Record/Request/Page [ $n ]",
    ):
        _, warned = _emit_warned(hr)
        assert not warned, (hr, warned)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except AssertionError as e:
                failed += 1
                print("FAIL", name, e)
    sys.exit(1 if failed else 0)
