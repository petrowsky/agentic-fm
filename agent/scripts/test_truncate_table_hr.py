#!/usr/bin/env python3
"""test_truncate_table_hr.py — Truncate Table's table name drawn the way FileMaker draws it.

FileMaker Pro 26.0.3 draws a named table quoted, ``Table: “Line Items”``, and the
current table bare, ``Table: <Current Table>``. It never escapes the name it
displays, so a name holding a curly quote shows as ``“QFC“Probe”``; XML -> HR writes
that one as an escaped literal (``“QFC\\“Probe”``) so it reads back unambiguously.
The (stored step, FileMaker's displayed line) pairs below were pasted into FileMaker
and read back. XML -> HR must print FileMaker's line (or its escaped form), and
both FileMaker's line and ours must convert back to the same table, from the
clipboard reader and from the SaXML reader. Mirrors the webviewer
``truncate-table-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

import warnings

from catalog_emit import (
    EmptyResolver,
    ReferenceRefused,
    RosterResolver,
    base_table_roster,
    convert_step_with_catalog,
    esc_xml,
    match_param_values,
)
from catalog_grammar import load_catalog
from saxml_read import read_saxml_step
from snippet_to_hr import snippet_to_hr

from agent.fmlint.formats.hr_parser import parse_hr

_ENTRY = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}["Truncate Table"]

# (stored id, stored name, FileMaker's displayed line, our line)
CASES = [
    ("143", "Testing", "Truncate Table [ With dialog: Off ; Table: “Testing” ]", None),
    ("138", "Line Items", "Truncate Table [ With dialog: Off ; Table: “Line Items” ]", None),
    ("301", "QFC¶Pil", "Truncate Table [ With dialog: Off ; Table: “QFC¶Pil” ]", None),
    ("300", "QFC“Probe", "Truncate Table [ With dialog: Off ; Table: “QFC“Probe” ]",
     "Truncate Table [ With dialog: Off ; Table: “QFC\\“Probe” ]"),
    ("-1", "<Current Table>", "Truncate Table [ With dialog: Off ; Table: <Current Table> ]", None),
]


def _snippet(tid: str, name: str) -> str:
    return (
        '<fmxmlsnippet type="FMObjectList"><Step enable="True" id="182" name="Truncate Table">'
        '<NoInteract state="True"/><BaseTable id="' + tid + '" comment="" name="' + esc_xml(name)
        + '"/></Step></fmxmlsnippet>'
    )


def _saxml(tid: str, name: str) -> ET.Element:
    return ET.fromstring(
        '<Step id="182" name="Truncate Table" enable="True"><Options>138</Options>'
        '<ParameterValues membercount="2"><Parameter type="Boolean">'
        '<Boolean type="With dialog" id="128" value="False"/></Parameter>'
        '<Parameter type="List"><List name="' + esc_xml(name) + '" value="1">'
        '<BaseTableReference id="' + tid + '" name="' + esc_xml(name) + '"/></List></Parameter>'
        "</ParameterValues></Step>"
    )


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    return convert_step_with_catalog(_ENTRY, pl.disabled, match_param_values(_ENTRY, pl.params), EmptyResolver())


def _base_table(tid: str, name: str) -> str:
    if tid == "-1":
        return '<BaseTable id="-1" name="' + esc_xml(name) + '" comment=""/>'
    return '<BaseTable name="' + esc_xml(name) + '" comment=""/>'


def test_xml_to_hr_prints_filemakers_line():
    for tid, name, fm, ours in CASES:
        assert snippet_to_hr(_snippet(tid, name)) == [ours or fm], name


def test_both_lines_convert_back_to_the_table():
    for tid, name, fm, ours in CASES:
        for line in (fm, ours or fm):
            assert _base_table(tid, name) in _emit(line), (line, _emit(line))


def test_saxml_reads_the_table():
    for tid, name, _fm, _ours in CASES:
        disabled, values, resolver = read_saxml_step(_ENTRY, _saxml(tid, name))
        out = convert_step_with_catalog(_ENTRY, disabled, values, resolver)
        assert _base_table(tid, name) in out, (name, out)



# FileMaker resolves the name against the file's base tables. A table occurrence
# name (``Clients Primary``, of base table ``Clients``) or a name the file lacks
# pastes as <Current Table> (copied back id="-1"), and the step run then empties
# the current layout's table (FileMaker Pro 26.1.1, measured 2026-12-05). The
# catalog marks the reference ``refuseUnknownName``: a complete roster that lacks
# the name refuses the step; a partial one, or none, warns.
_INDEX = [
    ["Clients Primary", "1065091", "Clients", "131", "Local", ""],
    ["Clients Secondary", "1065108", "Clients", "131", "Local", ""],
    ["Line Items", "1065092", "Line Items", "132", "Local", ""],
]
_CONTEXT = {"tables": {"Clients Primary": {"base_table": "Clients", "to": "Clients Primary"}}}


def _emit_with(line: str, resolver) -> tuple[str, list[str]]:
    (pl,) = parse_hr(line)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        out = convert_step_with_catalog(_ENTRY, pl.disabled, match_param_values(_ENTRY, pl.params), resolver)
    return out, [str(w.message) for w in caught]


def _line(name: str) -> str:
    return "Truncate Table [ With dialog: Off ; Table: “" + name + "” ]"


def test_complete_roster_refuses_a_name_the_file_lacks():
    resolver = RosterResolver({"Table": base_table_roster(None, _INDEX)})
    for name in ("Clients Primary", "No Such Table"):
        try:
            _emit_with(_line(name), resolver)
        except ReferenceRefused as e:
            msg = str(e)
            assert '"' + name + '" is not a base table in this file' in msg, msg
            assert "<Current Table>" in msg and '"Clients", "Line Items"' in msg, msg
        else:
            raise AssertionError(name + " was emitted")
    try:
        _emit_with(_line("Clients Primary"), resolver)
    except ReferenceRefused as e:
        assert '"Clients Primary" is a table occurrence of base table "Clients"' in str(e), str(e)


def test_complete_roster_takes_the_files_spelling():
    resolver = RosterResolver({"Table": base_table_roster(None, _INDEX)})
    out, warned = _emit_with(_line("clients"), resolver)
    assert _base_table("", "Clients") in out and not warned, (out, warned)
    out, warned = _emit_with("Truncate Table [ With dialog: Off ; Table: <Current Table> ]", resolver)
    assert _base_table("-1", "<Current Table>") in out and not warned, (out, warned)


def test_partial_or_no_roster_warns_and_emits():
    for resolver in (RosterResolver({"Table": base_table_roster(_CONTEXT, None)}), RosterResolver()):
        out, warned = _emit_with(_line("Clients Primary"), resolver)
        assert _base_table("", "Clients Primary") in out, out
        assert any('"Clients Primary" could not be checked against the base tables' in w for w in warned), warned


def test_a_resolver_without_rosters_checks_nothing():
    out, warned = _emit_with(_line("Clients Primary"), EmptyResolver())
    assert _base_table("", "Clients Primary") in out and not warned, (out, warned)

if __name__ == "__main__":
    failed = 0
    for fname, fn in sorted(globals().items()):
        if fname.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {fname}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {fname}: {e}")
    sys.exit(1 if failed else 0)
