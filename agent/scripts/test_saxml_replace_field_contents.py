#!/usr/bin/env python3
"""test_saxml_replace_field_contents.py — the Save as XML reading of Replace Field
Contents' serial number options and replacement type.

Each case in ``agent/fixtures/converter/saxml-replace-field-contents-fm26.json`` is one
Replace Field Contents step pasted into FileMaker Pro 26.1.1, copied back (``fm``) and
exported with Save a Copy as XML (``saxml``). The export carries
``<SerialNumbers PerformAutoEnter>`` only as ``Skip auto-enter options``, True exactly
for Restore True with PerformAutoEnter False; with Restore False the exports of
PerformAutoEnter True and False are identical. The converted step must hold no
PerformAutoEnter the export did not carry, so its ``Serial number options`` never
print a guessed value. With None exports with the name of Current contents, so the
read takes the replace ``<List value>``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import convert_step_with_catalog  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from saxml_read import UnsupportedSaXML, read_saxml_step, saxml_emit_entry  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                 "saxml-replace-field-contents-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRY = next(e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name == "Replace Field Contents")


def _decode(saxml: str) -> str:
    disabled, values, resolver = read_saxml_step(_ENTRY, ET.fromstring(saxml))
    return convert_step_with_catalog(saxml_emit_entry(_ENTRY), disabled, values, resolver)


def _step(xml: str) -> ET.Element:
    xml = re.sub(r"<\?xml[^>]*>", "", xml).strip()
    root = ET.fromstring(xml if xml.startswith("<fmxmlsnippet") else
                         '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>")
    return root.find("Step")


def _skip(case: dict) -> bool:
    """Whether the export draws `Skip auto-enter options` (sets PerformAutoEnter)."""
    return 'type="Skip auto-enter options" value="True"' in case["saxml"]


def test_perform_auto_enter_only_where_the_export_carries_it():
    assert len(_CASES) == 8
    for case in _CASES:
        got = _step(_decode(case["saxml"])).find("SerialNumbers").attrib
        want = dict(_step(case["fm"]).find("SerialNumbers").attrib)
        if _skip(case):
            assert got.get("PerformAutoEnter") == "False", case["id"]
        else:
            assert "PerformAutoEnter" not in got, case["id"]
            want.pop("PerformAutoEnter")
        # The entry options are exported only under Serial numbers, the mode that
        # uses them (and the only one whose line prints them).
        if case["id"].startswith("S"):
            assert dict(got) == want, case["id"]


def test_serial_number_options_print_no_guessed_value():
    for case in _CASES:
        (hr,) = snippet_to_hr(
            '<fmxmlsnippet type="FMObjectList">' + _decode(case["saxml"]) + "</fmxmlsnippet>")
        assert "PerformAutoEnter" not in hr, case["id"]
        assert ("Skip auto-enter options" in hr) == _skip(case), case["id"]
        if case["id"].startswith("S"):
            assert ("Serial number options: UpdateEntryOptions=True, increment=2, "
                    "InitialValue=5, UseEntryOptions=False") in hr, case["id"]


def test_with_none_reads_as_none():
    """With None exports as <List name="Current contents" value="0">, the name
    Current contents (value 1) has too; only the value tells them apart."""
    for case in _CASES:
        got = _step(_decode(case["saxml"])).find("With").get("value")
        assert got == _step(case["fm"]).find("With").get("value"), case["id"]
        if case["id"].startswith("N"):
            (hr,) = snippet_to_hr(
                '<fmxmlsnippet type="FMObjectList">' + _decode(case["saxml"]) + "</fmxmlsnippet>")
            assert "Current contents" not in hr, case["id"]


def test_export_without_list_value_is_refused():
    case = next(c for c in _CASES if c["id"] == "N1")
    saxml = case["saxml"].replace('<List name="Current contents" value="0">',
                                  '<List name="Current contents">')
    assert saxml != case["saxml"]
    try:
        _decode(saxml)
    except UnsupportedSaXML as exc:
        assert "replace/List@value" in str(exc)
    else:
        raise AssertionError("an export without the <List value> was read")


if __name__ == "__main__":
    test_perform_auto_enter_only_where_the_export_carries_it()
    test_serial_number_options_print_no_guessed_value()
    test_with_none_reads_as_none()
    test_export_without_list_value_is_refused()
    print("ok")
