#!/usr/bin/env python3
"""test_saxml_data_file_encoding.py — the Save as XML reading of Read as / Write as.

Each case in ``agent/fixtures/converter/saxml-data-file-encoding-fm26.json`` is one
Read from Data File or Write to Data File step pasted into FileMaker Pro 26.0.3, copied
back (``fm``) and exported with Save a Copy as XML (``saxml``). FileMaker exports the
encoding as a bare ``<Encoding type name>`` under ``<ParameterValues>``, outside every
``<Parameter>``. The reader must turn the export into FileMaker's copy of the same
step, whatever the encoding, rather than the catalog default. An export without the
``<Encoding>`` is refused rather than read as the default. Runs under pytest, or
standalone.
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
from saxml_read import UnsupportedSaXML, read_saxml_step  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                 "saxml-data-file-encoding-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name in ("Read from Data File", "Write to Data File")}


def _canon(xml: str) -> tuple:
    """The step's elements, order-free (FileMaker re-orders them on paste), with the
    editor-only DisableStepCollapsed and empty text ignored."""
    xml = re.sub(r"<\?xml[^>]*>", "", xml).strip()
    if not xml.startswith("<fmxmlsnippet"):
        xml = '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>"

    def tree(e: ET.Element) -> tuple:
        kids = sorted(tree(c) for c in e if c.tag != "DisableStepCollapsed")
        return (e.tag, tuple(sorted(e.attrib.items())), (e.text or "").strip(), tuple(kids))

    return tree(ET.fromstring(xml).find("Step"))


def _decode(saxml: str) -> str:
    step = ET.fromstring(saxml)
    entry = _ENTRIES[step.get("name")]
    disabled, values, resolver = read_saxml_step(entry, step)
    return convert_step_with_catalog(entry, disabled, values, resolver)


def test_export_reads_as_filemakers_copy():
    assert len(_CASES) == 9
    for case in _CASES:
        assert _canon(_decode(case["saxml"])) == _canon(case["fm"]), case["id"]


def test_export_without_encoding_is_refused():
    case = next(c for c in _CASES if c["id"] == "W1T")
    saxml = re.sub(r"<Encoding [^>]*>(</Encoding>)?", "", case["saxml"])
    assert saxml != case["saxml"]
    try:
        _decode(saxml)
    except UnsupportedSaXML as exc:
        assert "Encoding@type" in str(exc)
    else:
        raise AssertionError("an export without <Encoding> was read")


if __name__ == "__main__":
    test_export_reads_as_filemakers_copy()
    test_export_without_encoding_is_refused()
    print("ok")
