#!/usr/bin/env python3
"""test_saxml_print_setup_page_format.py — the Save as XML reading of Print Setup's page format.

Each case in ``agent/fixtures/converter/saxml-print-setup-page-format-fm26.json`` is
one Print Setup step pasted into FileMaker Pro 26.0.3 with or without a
``<PageFormat>``, copied back (``fm``) and exported with Save a Copy as XML
(``saxml``). A step with no stored page format exports an empty ``<PageSetup>`` and
must read as FileMaker's copy, with no PageFormat. A stored page format exports only
its orientation, scale and paper size, never its printable area or margins, so the
reader refuses the step rather than fill them in. With Restore off the export holds
no page format although FileMaker's copy keeps it; the step reads with none.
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
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                 "saxml-print-setup-page-format-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRY = next(e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name == "Print Setup")


def _step(xml: str) -> ET.Element:
    if not xml.lstrip().startswith("<fmxmlsnippet"):
        xml = '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>"
    return ET.fromstring(xml).find("Step")


def _decode(case: dict) -> str:
    disabled, values, resolver = read_saxml_step(_ENTRY, ET.fromstring(case["saxml"]))
    return convert_step_with_catalog(_ENTRY, disabled, values, resolver)


def test_no_stored_page_format_reads_as_filemakers_copy():
    decoded = [c for c in _CASES if not c.get("refused")]
    assert {c["id"] for c in decoded} == {"PS-NONE", "PS-PF-ROFF"}
    for case in decoded:
        got, fm = _step(_decode(case)), _step(case["fm"])
        assert got.find("PageFormat") is None, case["id"]
        for tag in ("NoInteract", "Restore"):
            assert got.find(tag).attrib == fm.find(tag).attrib, (case["id"], tag)


def test_stored_page_format_is_refused():
    refused = [c for c in _CASES if c.get("refused")]
    assert len(refused) == 5
    for case in refused:
        try:
            _decode(case)
        except UnsupportedSaXML as e:
            assert "page format" in str(e), case["id"]
        else:
            raise AssertionError(f"{case['id']}: filled in a page format the export lacks")


if __name__ == "__main__":
    test_no_stored_page_format_reads_as_filemakers_copy()
    test_stored_page_format_is_refused()
    print("ok")
