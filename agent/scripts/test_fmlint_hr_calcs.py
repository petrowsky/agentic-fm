#!/usr/bin/env python3
"""test_fmlint_hr_calcs.py — FMLint reads only an HR line's calculations, never its options.

FMLint C001-C003 check, and C004 evaluates, each calculation of a script.
C001-C003 used to read an HR line's whole bracket as one calculation, so the
``Amount (bytes):`` label of Read from Data File read as a call of an unknown
function ``Amount``. C004 used to take
the last param of every HR step line as the calculation, so it evaluated
`Table: “Clients”` (Truncate Table), `Read as: UTF-8` or `Value: 1 + 1` with the
label, which FileMaker rejects, and failed valid steps. ``agent.fmlint.hr_calcs``
picks the calculations from the step catalog instead. Checked here against the
converters' own HR matcher (``catalog_emit.match_param_values``) over every HR
line in the converter fixtures: a token the picker returns must be a value the
matcher assigns to a calculation param. Runs under pytest, or standalone.
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import match_param_values
from catalog_grammar import load_catalog

from agent.fmlint import lint
from agent.fmlint.formats.hr_parser import parse_hr
from agent.fmlint.hr_calcs import CALC_TYPES, hr_calculations
import agent.fmlint.rules.live_eval as live_eval

CATALOG = os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")
with open(CATALOG, encoding="utf-8") as _f:
    RAW = {e["name"]: e for e in json.load(_f)}
ENTRIES = {e.name: e for e in load_catalog(CATALOG)}

# (HR line, the calculations in it)
CASES = [
    ("Truncate Table [ With dialog: Off ; Table: “Clients” ]", []),
    ("Truncate Table [ With dialog: Off ; Table: <Current Table> ]", []),
    ("Set Variable [ $x ; Value: 1 + 1 ]", ["1 + 1"]),
    ("If [ $x = 2 ]", ["$x = 2"]),
    ("Exit Script [ Text Result: $x ]", ["$x"]),
    ("Exit Script [ $x + 1 ]", ["$x + 1"]),
    ("Set Variable [ $x ; $y * 2 ]", ["$y * 2"]),
    ("Set Variable [ $x[$i] ; Value: 1 ; Repetition: 2 ]", ["$i", "1", "2"]),
    ("Read from Data File [ File ID: $id ; Amount (bytes): 10 ; Target: $x ; Read as: UTF-8 ]",
     ["$id", "10"]),
    ("Go to Layout [ “Invoices” ; Animation: None ]", []),
    ('Show Custom Dialog [ "Title" ; "Message " & $x ]', ['"Title"', '"Message " & $x']),
    ("Set Field [ Invoices::Total ; $a + $b ]", ["$a + $b"]),
    ('Perform Script [ Specified: By name ; "Sand" & "box" ; Parameter: 1 ]', ['"Sand" & "box"', "1"]),
    ("Perform Script [ “Sandbox” ; Specified: From list ; Parameter:    ]", []),
    ("Perform JavaScript in Web Viewer [ Object Name: <Active Object> ; Function Name: \"f\" ]",
     ['"f"']),
    ('Insert from URL [ Select ; With dialog: Off ; Target: $r ; "https://x" ; Verify SSL Certificates ]',
     ['"https://x"']),
    # FileMaker draws a calculated repetition as a subscript on the name: two calculations.
    ('Set Variable by Name [ "$x"[$i] ; Value: "v" ]', ['"$x"', "$i", '"v"']),
    ('Set Variable by Name [ $name[$i + 1] ; Value: "a;b" ]', ["$name", "$i + 1", '"a;b"']),
    ('Set Variable by Name [ "$x"["]"] ; Value: 1 ]', ['"$x"', '"]"', "1"]),
    ('Set Variable by Name [ "$x" ; Value: 1 ; Repetition: 2 ]', ['"$x"', "1", "2"]),
]


def _calcs(hr: str) -> list[str]:
    (pl,) = parse_hr(hr)
    return hr_calculations(pl.step_name, pl.params or [], RAW)


def test_picks_the_calculations():
    for hr, want in CASES:
        assert _calcs(hr) == want, (hr, _calcs(hr))


def test_c004_evaluates_only_calculations():
    sent = []

    def fake_eval(_config, expression, layout=None):
        sent.append(expression)
        return {"success": True, "error_code": 0, "result": "1"}

    saved = live_eval._evaluate_expression, live_eval.LiveEvalError._get_odata_config
    live_eval._evaluate_expression = fake_eval
    live_eval.LiveEvalError._get_odata_config = lambda self, context: {"base_url": "stub"}
    try:
        result = lint("\n".join(hr for hr, _ in CASES), fmt="hr", catalog_path=CATALOG,
                      config={"max_tier": 3})
    finally:
        live_eval._evaluate_expression, live_eval.LiveEvalError._get_odata_config = saved
    assert not [d for d in result.diagnostics if d.rule_id == "C004"]
    assert sorted(set(sent)) == sorted({c for _, want in CASES for c in want}), sent


# (HR line, the C001-C003 findings on it)
SYNTAX_CASES = [
    ("Read from Data File [ File ID: $id ; Amount (bytes): 10 ; Target: $x ; Read as: UTF-8 ]", []),
    ("Export Records [ With dialog: Off ; Create folders: On ; “$path” ; Unicode (UTF-8) ]", []),
    ("Pause/Resume Script [ Duration (seconds): 10 ]", []),
    ('Insert Text [ Select ; Target: T::f ; "abc (" ]', []),
    # A slip inside a calculation still flags, labeled or bare.
    ("Read from Data File [ File ID: $id ; Amount (bytes): Left ( 10 ; Target: $x ; Read as: UTF-8 ]",
     ["C002"]),
    ('Read from Data File [ File ID: "abc ; Amount (bytes): 10 ; Target: $x ; Read as: UTF-8 ]', ["C001"]),
    ("Pause/Resume Script [ Duration (seconds): Ceiling ( 2 ]", ["C002"]),
    ('Set Variable [ $x ; "abc ]', ["C001"]),
    ("Exit Script [ Left ( 1 ]", ["C002"]),
    ("Set Field [ T::f ; Bar ( $x ) ]", ["C003"]),
    ('Show Custom Dialog [ "Title" ; "Message ]', ["C001"]),
]


def test_c001_c003_read_only_calculations():
    for hr, want in SYNTAX_CASES:
        result = lint(hr, fmt="hr", catalog_path=CATALOG, config={"max_tier": 1})
        got = [d.rule_id for d in result.diagnostics if d.rule_id in ("C001", "C002", "C003")]
        assert got == want, (hr, [d.message for d in result.diagnostics])


def _fixture_lines() -> list[str]:
    lines: list[str] = []

    def harvest(o):
        if isinstance(o, str):
            for line in o.split("\n"):
                m = re.match(r"^\s*([A-Za-z/ ]+?) \[", line)
                if m and m.group(1).strip() in RAW:
                    lines.append(line)
        elif isinstance(o, dict):
            for v in o.values():
                harvest(v)
        elif isinstance(o, list):
            for v in o:
                harvest(v)

    paths = glob.glob(os.path.join(REPO_ROOT, "webviewer", "test", "fixtures", "*.json"))
    paths += glob.glob(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "*.json"))
    for path in paths:
        with open(path, encoding="utf-8") as f:
            harvest(json.load(f))
    return sorted(set(lines))


def test_picks_only_what_the_converters_read_as_calculations():
    hand_coded = {"If", "Else If", "Exit Loop If", "Set Variable", "Exit Script"}
    checked = 0
    for text in _fixture_lines():
        for pl in parse_hr(text):
            entry = ENTRIES.get(pl.step_name or "")
            if pl.is_comment or entry is None or pl.step_name in hand_coded:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                values = match_param_values(entry, pl.params or [])
            calcs = {v.strip() for p, v in zip(entry.params, values) if p.type in CALC_TYPES}
            extra = [c for c in hr_calculations(pl.step_name, pl.params or [], RAW) if c not in calcs]
            assert not extra, (text, extra)
            checked += 1
    assert checked > 500, checked


if __name__ == "__main__":
    failed = 0
    for fname, fn in sorted(globals().items()):
        if fname.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {fname}")
            except (AssertionError, ValueError) as e:
                failed += 1
                print(f"FAIL {fname}: {e!r}")
    sys.exit(1 if failed else 0)
