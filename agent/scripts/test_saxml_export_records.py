#!/usr/bin/env python3
"""test_saxml_export_records.py — the Save as XML reading of Export Records.

Each case in ``agent/fixtures/converter/saxml-export-records-fm26.json`` is one
Export Records step pasted into FileMaker Pro 26.0.3, copied back (``fm``) and
exported with Save a Copy as XML (``saxml``). The reader must turn the export into
FileMaker's copy of the same step: Restore from the step's ``<Options>`` bit, the
Profile's DataType from the path list's ``fileType`` (``"DBF "`` and ``"XML "`` with
their trailing space), an XML profile's XMLType, XSLType and XSL source from its
``<DataSourceReference>``, the path, the flags, and with Restore on the export
options and fields.

Left out of the comparison is what the export does not carry: the delimiter of a
non-tab format, and with Restore off the options and fields FileMaker's copy keeps.
Also left out is what FileMaker fills in itself on paste: an FMPR profile's
``table``, an XLSX profile's FileName / WorksheetName / SelectedSheet, and an empty
child for an XML source type given none (the reader's output pasted into FileMaker
26.0.3 copies back with them as in ``fm``). An XML file source is refused: its
``<XML index="1">`` holds the step's own output path, not its ``<XMLFile>``.
Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import convert_step_with_catalog  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from saxml_read import UnsupportedSaXML, read_saxml_step  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "saxml-export-records-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRY = next(e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name == "Export Records")
_RESTORE_GATED = ("ExportOptions", "ExportEntries", "SummaryFields")
_PASTE_FILLED_PROFILE_ATTRS = ("table", "FileName", "WorksheetName", "SelectedSheet")


def _node(e: ET.Element) -> tuple:
    return (e.tag, tuple(sorted(e.attrib.items())), (e.text or "").strip(),
            tuple(_node(c) for c in e if not (c.tag in (
                "XMLFile", "XMLHttp", "XSLFile", "XSLHttp") and not (c.text or "").strip())))


def _step(xml: str) -> ET.Element:
    if not xml.lstrip().startswith("<fmxmlsnippet"):
        xml = '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>"
    return ET.fromstring(xml).find("Step")


def _canon(xml: str) -> dict:
    step = _step(xml)
    restore = step.find("Restore")
    off = restore is not None and restore.get("state") == "False"
    out = {}
    for c in step:
        if c.tag == "DisableStepCollapsed" or (off and c.tag in _RESTORE_GATED):
            continue
        if c.tag == "Profile":
            for a in _PASTE_FILLED_PROFILE_ATTRS:
                c.attrib.pop(a, None)
            if c.get("DataType") != "TABS":
                c.attrib.pop("FieldDelimiter", None)
        out[c.tag] = _node(c)
    return out


def _decode(case: dict) -> str:
    disabled, values, resolver = read_saxml_step(_ENTRY, ET.fromstring(case["saxml"]))
    return convert_step_with_catalog(_ENTRY, disabled, values, resolver)


def test_export_reads_as_filemakers_copy():
    decoded = [c for c in _CASES if not c.get("refused")]
    assert len(decoded) == 60
    for case in decoded:
        assert _canon(_decode(case)) == _canon(case["fm"]), case["id"]


def test_restore_off_reads_off():
    off = [c for c in _CASES if '<Restore state="False">' in c["fm"]]
    assert off
    for case in off:
        if case.get("refused"):
            continue
        got = _step(_decode(case)).find("Restore")
        assert got is not None and got.get("state") == "False", case["id"]


def test_xml_file_source_is_refused():
    refused = [c for c in _CASES if c.get("refused")]
    assert len(refused) == 4
    for case in refused:
        try:
            _decode(case)
        except UnsupportedSaXML as e:
            assert "XML file source" in str(e), case["id"]
        else:
            raise AssertionError(f"{case['id']}: decoded an XML file source the export lacks")


if __name__ == "__main__":
    test_export_reads_as_filemakers_copy()
    test_restore_off_reads_off()
    test_xml_file_source_is_refused()
    print("ok")
