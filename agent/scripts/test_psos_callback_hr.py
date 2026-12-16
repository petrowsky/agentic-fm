#!/usr/bin/env python3
"""test_psos_callback_hr.py — Perform Script on Server with Callback round-trips.

The cases in ``agent/fixtures/converter/psos-callback-fm.json`` were pasted into
FileMaker Pro 26.0.3 and read back: the main script From list or By name, the
callback script From list (``<CallbackScript><ScriptName>``) or By name
(``<CallbackScript><Calculated>``), with and without parameters, in every
callback state. FileMaker's copy-out converts to HR and back to FileMaker's
step. Converted with no solution context, a script reference keeps its name
and writes id 0, which FileMaker resolves by name on paste, and the empty
``<CallbackScript>`` FileMaker writes for a step with no callback is left out.
Mirrors the webviewer ``psos-callback-hr.test.ts``. Runs under pytest, or
standalone.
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

from test_attrgroup_defaults_hr import _canon, _emit, _line  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "psos-callback-fm.json"),
    encoding="utf-8",
) as fh:
    CASES = json.load(fh)["cases"]


def _comparable(xml: str) -> str:
    """The step with script ids 0 and no empty <CallbackScript>."""
    xml = re.sub(r'(<Script(?:Name)? id=")\d+"', r'\g<1>0"', xml)
    return _canon(xml.replace("<CallbackScript></CallbackScript>", ""))


def test_fixture_holds_every_case():
    assert len(CASES) == 11
    assert sum("<CallbackScript><Calculated>" in c["fm"] for c in CASES) == 2


def test_filemakers_copy_back_round_trips():
    for c in CASES:
        assert _comparable(_emit(_line(c["fm"]))) == _comparable(c["fm"]), c["id"]


def test_a_by_name_callback_prints_its_calculation():
    for c in CASES:
        m = re.search(r"<CallbackScript><Calculated><Calculation><!\[CDATA\[(.*?)\]\]>", c["fm"])
        if m:
            assert f"Callback script: Specified={m.group(1)}" in _line(c["fm"]), c["id"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
