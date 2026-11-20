#!/usr/bin/env python3
"""test_saxml_print_pdf.py — the Save as XML reading of Print PDF, Print and Print Setup.

Each case in ``agent/fixtures/converter/saxml-print-pdf-fm26.json`` is one step pasted
into FileMaker Pro 26.0.3, copied back (``fm``) and exported with Save a Copy as XML
(``saxml``). FileMaker exports Restore as its own ``<Parameter type="Restore">`` and
Print PDF's source container nested as ``<Parameter type="Source"><Parameter
type="Target">``. The reader must turn the export into FileMaker's copy of the same
step: its flags, path and source, and the same line. The machine-specific
``PrintSettings`` / ``PageFormat`` are not compared. An export carrying stored print options (a password, a
container to use or save them) holds values no catalog param carries, and is refused.
Runs under pytest, or standalone.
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
from snippet_to_hr import snippet_to_hr  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "saxml-print-pdf-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name in ("Print PDF", "Print", "Print Setup")}


def _canon(xml: str, drop_source: bool = False) -> tuple:
    """The step's elements, order-free, without the editor-only DisableStepCollapsed,
    the print and page settings (the export carries no copy of them) and an empty
    path (FileMaker drops it on paste)."""
    xml = re.sub(r"<\?xml[^>]*>", "", xml).strip()
    if not xml.startswith("<fmxmlsnippet"):
        xml = '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>"
    step = ET.fromstring(xml).find("Step")
    kept = []
    for c in step:
        if c.tag in ("DisableStepCollapsed", "PrintSettings", "PageFormat"):
            continue
        if c.tag == "UniversalPathList" and not (c.text or "").strip():
            continue
        if drop_source and c.tag in ("Text", "Field"):
            continue
        kept.append((c.tag, tuple(sorted(c.attrib.items())), (c.text or "").strip()))
    return tuple(sorted(kept))


def _decode(saxml: str) -> str:
    step = ET.fromstring(saxml)
    entry = _ENTRIES[step.get("name")]
    disabled, values, resolver = read_saxml_step(entry, step)
    return convert_step_with_catalog(entry, disabled, values, resolver)


def _line(xml: str) -> str:
    xml = re.sub(r"<\?xml[^>]*>", "", xml).strip()
    if not xml.startswith("<fmxmlsnippet"):
        xml = '<fmxmlsnippet type="FMObjectList">' + xml + "</fmxmlsnippet>"
    (line,) = snippet_to_hr(xml)
    return line


def test_export_reads_as_filemakers_copy():
    decoded = [c for c in _CASES if "refused" not in c]
    assert len(decoded) == 17
    for case in decoded:
        got = _decode(case["saxml"])
        lacks = bool(case.get("exportLacksSource"))
        assert _canon(got) == _canon(case["fm"], drop_source=lacks), case["id"]
        # Print Setup's line also draws its PageFormat group, which this reader
        # fills with the catalog default rather than reading the export's PageSetup.
        if not lacks and case["id"].startswith(("PPD-", "PR-")):
            assert _line(got) == _line(case["fm"]), case["id"]


def test_stored_print_options_are_refused():
    refused = [c for c in _CASES if "refused" in c]
    assert len(refused) == 5
    for case in refused:
        try:
            _decode(case["saxml"])
        except UnsupportedSaXML as exc:
            assert repr(case["refused"]) in str(exc), case["id"]
        else:
            raise AssertionError(f"{case['id']}: stored print options were read")


if __name__ == "__main__":
    test_export_reads_as_filemakers_copy()
    test_stored_print_options_are_refused()
    print("ok")
