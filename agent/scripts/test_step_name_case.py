#!/usr/bin/env python3
"""test_step_name_case.py — a step name in another letter case is the same step.

FileMaker changes a step name's casing between releases: step 147 is ``Set Field
By Name`` on FileMaker 19.6 through 26.0 and ``Set Field by Name`` on 26.1 (its
clipboard copy, its drawn line and its Save a Copy as XML export). The catalog spells it
as 26.1 does. Every converter finds a step by its exact name, else by
``catalog_grammar.step_name_key`` (edge whitespace trimmed, ASCII letters lowered),
and writes the catalog's own name. Mirrors the webviewer ``step-name-case.test.ts``.
Runs under pytest, or standalone.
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

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import CatalogEntry, StepIndex, load_catalog, step_name_key
from fm_xml_to_snippet import tx_engine
from snippet_to_hr import snippet_to_hr

from agent.fmlint.catalog import StepCatalog
from agent.fmlint.formats.hr_parser import parse_hr

CATALOG_PATH = os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")
INDEX = StepIndex(load_catalog(CATALOG_PATH))
SPELLINGS = ("Set Field by Name", "Set Field By Name")
LINE = "Set Field by Name [ $fName ; $fValue ]"


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = INDEX[pl.step_name]
    values = match_param_values(entry, pl.params)
    return convert_step_with_catalog(entry, pl.disabled, values, EmptyResolver())


def _snippet(name: str) -> str:
    return (
        '<fmxmlsnippet type="FMObjectList">'
        f'<Step enable="True" id="147" name="{name}">'
        "<TargetName><Calculation><![CDATA[$fName]]></Calculation></TargetName>"
        "<Result><Calculation><![CDATA[$fValue]]></Calculation></Result>"
        "</Step></fmxmlsnippet>"
    )


def _saxml(name: str) -> ET.Element:
    # FileMaker's export of the step (agent/fixtures/converter/saxml/set-field-by-name.xml).
    return ET.fromstring(
        f'<Step id="147" name="{name}" enable="True"><Options>134234112</Options>'
        '<ParameterValues membercount="3">'
        '<Parameter type="Boolean"><Boolean type="Specify target field" id="134217728" value="True"/></Parameter>'
        '<Parameter type="Calculation"><Calculation datatype="1" position="1"><Calculation>'
        "<Text>$fName</Text></Calculation></Calculation></Parameter>"
        '<Parameter type="Calculation"><Calculation datatype="1" position="0"><Calculation>'
        "<Text>$fValue</Text></Calculation></Calculation></Parameter>"
        "</ParameterValues></Step>"
    )


def test_key_trims_and_lowers_ascii_only():
    assert step_name_key("  Set Field By Name ") == "set field by name"
    assert step_name_key("Ä") == "Ä"


def test_index_finds_either_casing_and_keeps_the_catalog_name():
    for name in SPELLINGS + ("set field by name", " SET FIELD BY NAME "):
        assert INDEX.get(name).id == 147, name
        assert INDEX.get(name).name == "Set Field by Name"
    assert INDEX.get("Set Fields by Name") is None


def test_index_refuses_names_differing_only_by_case():
    a = CatalogEntry.from_dict({"name": "Set Field By Name", "id": 147, "params": []})
    b = CatalogEntry.from_dict({"name": "Set Field by Name ", "id": 9147, "params": []})
    try:
        StepIndex([a, b])
    except ValueError as ex:
        assert "differ only in letter case" in str(ex)
    else:
        raise AssertionError("a case-only collision must be refused")


def test_hr_to_xml_either_casing():
    lower = _emit(LINE)
    upper = _emit("Set Field By Name [ $fName ; $fValue ]")
    assert lower == upper
    assert 'id="147" name="Set Field by Name"' in lower


def test_xml_to_hr_either_casing():
    for name in SPELLINGS:
        assert snippet_to_hr(_snippet(name)) == [LINE], name


def test_saxml_to_xml_either_casing():
    for name in SPELLINGS:
        stats = {"unknown": 0, "unsupported": 0, "refused": 0}
        xml = tx_engine(_saxml(name), stats)
        assert stats["unknown"] == 0 and stats["unsupported"] == 0, (name, stats)
        assert 'id="147" name="Set Field by Name"' in xml, xml
        assert snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>") == [LINE]


def test_fmlint_catalog_get_either_casing():
    catalog = StepCatalog(__import__("pathlib").Path(CATALOG_PATH))
    for name in SPELLINGS:
        assert catalog.get(name)["id"] == 147, name
        assert catalog.has_step(name)


if __name__ == "__main__":
    failures = 0
    for fn_name, fn in sorted(globals().items()):
        if fn_name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {fn_name}")
            except AssertionError as ex:
                failures += 1
                print(f"FAIL {fn_name}: {ex}")
    sys.exit(1 if failures else 0)
