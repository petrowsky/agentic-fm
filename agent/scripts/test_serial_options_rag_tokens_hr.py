#!/usr/bin/env python3
"""test_serial_options_rag_tokens_hr.py — options FileMaker keeps but never draws
survive a trip through HR: Replace Field Contents' serial number options and
Perform RAG Action's tokens per text chunk.

FileMaker keeps every ``<SerialNumbers>`` attribute on paste and draws none of
them, so the converter's line prints the ones that differ from their defaults under
Serial numbers (``Serial number options: …``). Perform RAG Action draws ``Tokens
per Text Chunk: <calc>`` under Add Data exactly while its hidden flag is True; the
token carries the calculation and derives the flag back. Before, both converted
back with FileMaker's defaults.

The cases in ``agent/fixtures/converter/serial-options-rag-tokens-fm.json`` were
pasted into FileMaker Pro 26.1.1 and read back: the stored step (``xml``), the line
FileMaker drew, the converter's line (``hr``) and, for Perform RAG Action, the
step's Save a Copy as XML export. ``hrDrops`` / ``saxmlDrops`` name what a line or
an export does not carry, each with its reason. Mirrors the webviewer
``serial-options-rag-tokens-hr.test.ts``. Runs under pytest, or standalone.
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

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from saxml_read import read_saxml_step  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402

from agent.fmlint.formats.hr_parser import parse_hr  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "serial-options-rag-tokens-fm.json"),
    encoding="utf-8",
) as fh:
    CASES = json.load(fh)["cases"]
_CATALOG = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name in ("Replace Field Contents", "Perform RAG Action")}


def _step(xml: str) -> ET.Element:
    root = ET.fromstring(xml)
    return root if root.tag == "Step" else root.find("Step")


def _shape(node: ET.Element, drops: list[str], path: str = "") -> list[str]:
    """Every element under the step, depth-first, with its sorted attributes and
    trimmed text; order-free, without the editor-only DisableStepCollapsed, a
    field's id and what ``drops`` names (``Elem``: a top-level element, ``Elem@attr``:
    one of its attributes)."""
    out: list[str] = []
    for c in node:
        if c.tag == "DisableStepCollapsed" or (not path and c.tag in drops):
            continue
        attrs = " ".join(sorted(
            f"{k}={v}" for k, v in c.attrib.items()
            if not (c.tag == "Field" and k == "id") and f"{c.tag}@{k}" not in drops))
        out.append(f"{path}/{c.tag} {attrs}|{(c.text or '').strip()}")
        out.extend(_shape(c, drops, f"{path}/{c.tag}"))
    return sorted(out)


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_xml_to_hr_prints_the_options():
    for c in CASES:
        got = "\n".join(snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{c["xml"]}</fmxmlsnippet>')).strip()
        assert got == c["hr"], c["case"]


def test_our_line_converts_back_to_filemakers_step():
    for c in CASES:
        drops = c.get("hrDrops", [])
        assert _shape(_step(_emit(c["hr"])), drops) == _shape(_step(c["xml"]), drops), c["case"]


def test_the_export_reads_the_tokens_per_text_chunk():
    for c in CASES:
        if "saxml" not in c:
            continue
        entry = _CATALOG[ET.fromstring(c["saxml"]).get("name")]
        disabled, values, resolver = read_saxml_step(entry, ET.fromstring(c["saxml"]))
        drops = c.get("saxmlDrops", [])
        got = _shape(_step(convert_step_with_catalog(entry, disabled, values, resolver)), drops)
        assert got == _shape(_step(c["xml"]), drops), c["case"]


if __name__ == "__main__":
    test_xml_to_hr_prints_the_options()
    test_our_line_converts_back_to_filemakers_step()
    test_the_export_reads_the_tokens_per_text_chunk()
    print("ok")
