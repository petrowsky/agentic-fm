#!/usr/bin/env python3
"""test_unknown_value_blanks.py — an enum value FileMaker draws as a blank menu is refused.

The catalog marks Loop's ``FlushType`` and the ``DataSourceType`` of Read from Data
File and Write to Data File ``unknownValueBlanks``: FileMaker does not coerce a value
outside ``enumValues`` to one of its choices, it draws the menu blank
(``Read from Data File [ … ; Read as: ]``), and copying that step out of the Script
Workspace crashes FileMaker (FileMaker Pro 26.0.3). The XML match is exact. HR -> XML
and SaXML -> XML refuse such a value instead of writing it; FMLint S016 fails it in
XML and HR, and a missing element of an ``absentValueBlanks`` param in XML. Mirrors
the webviewer ``unknown-value-blanks-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import sys
import warnings
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import (
    EmptyResolver,
    MenuValueRefused,
    StepRefused,
    convert_step_with_catalog,
    match_param_values,
)
from catalog_grammar import load_catalog
from fm_xml_to_snippet import tx_engine, tx_loop

from agent.fmlint import lint
from agent.fmlint.formats.hr_parser import parse_hr

CATALOG = os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")
_BY_NAME = {e.name: e for e in load_catalog(CATALOG)}

_READ = "Read from Data File [ File ID: $id ; Amount (bytes): 10 ; Target: $x ; Read as: {} ]"
_WRITE = "Write to Data File [ File ID: $id ; Data source: $x ; Write as: {} ]"

# (HR line, the XML value written) for tokens that name a choice: a display label, a
# value, either in any case, or nothing (the default).
ACCEPTED = [
    (_READ.format("UTF-8"), "2"),
    (_READ.format("bytes"), "3"),
    (_READ.format("1"), "1"),
    (_READ.format(""), "3"),
    (_WRITE.format("UTF-16"), "1"),
    (_WRITE.format("2"), "2"),
]
# (HR line, the refused value): tokens that name no choice, as FileMaker would draw them blank.
REFUSED = [
    (_READ.format("Latin-1"), "Latin-1"),
    (_READ.format("0"), "0"),
    (_WRITE.format("Bytes"), "Bytes"),
    (_WRITE.format("3"), "3"),
]


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _BY_NAME[pl.step_name]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params),
                                         EmptyResolver())


def test_hr_choices_convert():
    for hr, value in ACCEPTED:
        assert f'<DataSourceType value="{value}"/>' in _emit(hr), hr


def test_hr_unknown_value_is_refused():
    for hr, value in REFUSED:
        try:
            out = _emit(hr)
        except MenuValueRefused as e:
            msg = str(e)
            assert isinstance(e, StepRefused)
            assert f'"{value}" (XML <DataSourceType value="{value}"/>) is not a choice' in msg, msg
            assert "empty menu" in msg and "UTF-16 (XML 1), UTF-8 (XML 2)" in msg, msg
        else:
            raise AssertionError(f"{hr} was emitted: {out}")


def _saxml_read(encoding_type: str) -> ET.Element:
    return ET.fromstring(
        '<Step id="193" name="Read from Data File" enable="True"><Options>49154</Options>'
        '<ParameterValues membercount="2"><Parameter type="id"><Calculation datatype="2" '
        'position="0"><Calculation><Text>$id</Text></Calculation></Calculation></Parameter>'
        '<Parameter type="size"><Calculation datatype="2" position="1"><Calculation>'
        "<Text>10</Text></Calculation></Calculation></Parameter>"
        f'<Encoding type="{encoding_type}" name="X"/></ParameterValues></Step>'
    )


def _saxml_loop(flush: str) -> ET.Element:
    return ET.fromstring(
        '<Step id="71" name="Loop" enable="True"><ParameterValues membercount="1">'
        f'<Parameter type="List"><List name="{flush}"/></Parameter></ParameterValues></Step>'
    )


def test_saxml_unknown_value_is_a_comment_step():
    stats = {"unknown": 0, "unsupported": 0}
    assert '<DataSourceType value="2"/>' in tx_engine(_saxml_read("2"), stats)
    out = tx_engine(_saxml_read("7"), stats)
    assert 'name="# (comment)"' in out and "[NOT CONVERTED: Read from Data File]" in out, out
    assert "DataSourceType" not in out.split("<Text>")[0], out
    assert stats["refused"] == 1, stats
    assert '<FlushType value="Min"/>' in tx_loop(_saxml_loop("Minimum"))
    out = tx_loop(_saxml_loop("Sometimes"))
    assert "[NOT CONVERTED: Loop]" in out and "<FlushType" not in out, out


def _s016(content: str, fmt: str) -> list:
    result = lint(content, fmt=fmt, catalog_path=CATALOG, config={"max_tier": 1})
    return [d for d in result.diagnostics if d.rule_id == "S016"]


def _xml(steps: str) -> str:
    return '<fmxmlsnippet type="FMObjectList">' + steps + "</fmxmlsnippet>"


def test_fmlint_xml():
    read = '<Step enable="True" id="193" name="Read from Data File">{}</Step>'
    loop = ('<Step enable="True" id="71" name="Loop"><Restore state="False"/>{}</Step>'
            '<Step enable="True" id="73" name="End Loop"/>')
    bad = {
        "Latin-1": read.format('<DataSourceType value="Latin-1"/>'),
        "empty": read.format('<DataSourceType value=""/>'),
        "label": read.format('<DataSourceType value="UTF-8"/>'),
        "absent": read.format(""),
        "case": loop.format('<FlushType value="min"/>'),
    }
    for case, step in bad.items():
        (d,) = _s016(_xml(step), "xml")
        assert d.severity.value == "error" and "empty menu" in d.message, (case, d)
    (d,) = _s016(_xml(bad["absent"]), "xml")
    assert '<DataSourceType value="3"/>' in d.message, d.message
    good = [read.format('<DataSourceType value="2"/>'), loop.format('<FlushType value="Min"/>'),
            loop.format("")]
    for step in good:
        assert _s016(_xml(step), "xml") == [], step


def test_fmlint_hr():
    for hr, value in REFUSED:
        (d,) = _s016(hr, "hr")
        assert f'"{value}" is not a choice FileMaker has' in d.message, d.message
    (d,) = _s016("Loop [ Flush: Sometimes ]\nEnd Loop", "hr")
    assert "Always, Minimum, Defer" in d.message, d.message
    for hr, _value in ACCEPTED:
        assert _s016(hr, "hr") == [], hr
    assert _s016("Loop [ Flush: Minimum ]\nEnd Loop", "hr") == []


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
