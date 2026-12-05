#!/usr/bin/env python3
"""test_prompt_template_and_dial_phone_hr.py — two values FileMaker keeps on paste.

Configure Prompt Template: FileMaker writes RequestType ``RAGPromptRequest`` for a
RAG Prompt template and keeps its prompt in ``<RAGPrompt>``. A step written with
``RAGPrompt`` pastes as a SQL Query template, and a prompt in ``<RAGPPrompt>`` is
dropped, so the catalog now uses FileMaker's spellings.

Dial Phone: FileMaker keeps ``<UseDialPreferences value="True"/>`` (Use dialing
preferences) but never draws it. The converter's line carries it as the bare
token ``Use dialing preferences`` when True, so it survives XML to HR to XML.

The cases in agent/fixtures/converter/configure-prompt-template-rag-fm.json and
dial-phone-dialing-preferences-fm.json were pasted into FileMaker Pro 26.1.1 and
read back; a case's ``saxml`` is the same step as FileMaker's Save a Copy as
XML exported it, which reads to FileMaker's copy (the Dial Phone cases carry
none: the export shows no <Parameter> for Use dialing preferences). Mirrors the
webviewer ``prompt-template-and-dial-phone-hr.test.ts``.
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

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import load_catalog
from saxml_read import read_saxml_step
from snippet_to_hr import snippet_to_hr

from agent.fmlint.formats.hr_parser import parse_hr

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}


def _cases(name: str) -> list:
    with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", name), encoding="utf-8") as fh:
        return json.load(fh)["cases"]


CASES = _cases("configure-prompt-template-rag-fm.json") + _cases("dial-phone-dialing-preferences-fm.json")


def _shape(xml: str) -> dict:
    """What decides the step: the template type and its prompt calcs, the
    provider, the dial option, the dialog state and the number."""
    def text(el: str) -> str:
        m = re.search(rf"<{el}>([^<]*)</{el}>", xml)
        return m.group(1) if m else ""

    calcs = re.findall(r"<(\w+)>\s*<Calculation><!\[CDATA\[(.*?)\]\]></Calculation>", xml)
    flags = re.findall(r'<(NoInteract|UseDialPreferences) (?:state|value)="(\w+)"', xml)
    bare = re.search(r"</?\w+[^>]*>\s*<Calculation><!\[CDATA\[(.*?)\]\]></Calculation>\s*</Step>", xml)
    return {"RequestType": text("RequestType"), "ModelProvider": text("ModelProvider"),
            "calcs": sorted(calcs), "flags": sorted(flags), "tail": bare.group(1) if bare else ""}


def _line(xml: str) -> str:
    (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{xml}</fmxmlsnippet>')
    return line


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_is_the_recorded_line():
    for c in CASES:
        assert _line(c["xml"]) == c["hr"], c["case"]


def test_dialing_preferences_token_only_when_true():
    for c in CASES:
        if "Dial Phone" in c["hr"]:
            assert ("Use dialing preferences" in c["hr"]) == ('UseDialPreferences value="True"' in c["xml"]), c["case"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        assert _shape(_emit(_line(c["xml"]))) == _shape(c["xml"]), c["case"]


def test_the_export_reads_as_filemakers_copy():
    exported = [c for c in CASES if "saxml" in c]
    assert exported
    for c in exported:
        step = ET.fromstring(c["saxml"])
        entry = _CATALOG[step.get("name")]
        disabled, values, resolver = read_saxml_step(entry, step)
        assert _shape(convert_step_with_catalog(entry, disabled, values, resolver)) == _shape(c["xml"]), c["case"]


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    sys.exit(1 if failed else 0)
