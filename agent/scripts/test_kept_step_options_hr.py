#!/usr/bin/env python3
"""test_kept_step_options_hr.py — step options FileMaker keeps that the catalog did not describe.

FileMaker Pro 26.1.1 keeps, and draws:

- Install OnTimer Script's and Configure Local Notification's script parameter, a
  ``<Calculation>`` beside the ``<Script>``, drawn ``Parameter:`` only with a Script
  (and, for the notification, not under Action Clear);
- Insert Embedding's and Perform Semantic Find's ``<Parameters>``, drawn ``Parameters:``;
- Perform Find by Natural Language's template as ``<TemplateName>`` (a pasted
  ``<PromptTemplateName>`` is dropped), drawn ``Prompt Template Name:`` last.

While the catalog did not describe them, each converted XML -> HR -> XML without the
value. Insert Embedding and Perform Find by Natural Language write
``<Option state="True">`` whenever ``<Parameters>`` is present, so the converters
derive Option from the Parameters token.

The cases in agent/fixtures/converter/kept-step-options-fm.json were pasted into
FileMaker Pro 26.1.1 and read back; ``saxml`` is the same step as FileMaker's Save a
Copy as XML exported it, which nests the script parameter in ``<ScriptReference>
<repetition>`` (with Configure Region Monitor Script:
agent/fixtures/converter/saxml-script-parameter-fm.json). ``hrDrops`` /
``saxmlDrops`` name what a case's line or export does not carry. Mirrors the
webviewer ``kept-step-options-hr.test.ts``.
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

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                       "kept-step-options-fm.json"), encoding="utf-8") as _fh:
    CASES = json.load(_fh)["cases"]

with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter",
                       "saxml-script-parameter-fm.json"), encoding="utf-8") as _fh:
    SCRIPT_PARAMETER_CASES = json.load(_fh)["cases"]


def _shape(xml: str, drops: list[str] = ()) -> list:
    """Every element under the step with its sorted attributes and text;
    DisableStepCollapsed (editor state), reference ids and what ``drops`` names
    (``Elem``: a top-level element, ``Elem@attr``: one of its attributes) left out."""
    step = ET.fromstring(re.search(r"<Step\b.*</Step>", xml, re.S).group(0))
    rows = []

    def walk(el, path):
        for c in el:
            if c.tag == "DisableStepCollapsed" or (not path and c.tag in drops):
                continue
            p = f"{path}/{c.tag}"
            attrs = sorted(f"{k}={v}" for k, v in c.attrib.items()
                           if k != "id" and f"{c.tag}@{k}" not in drops)
            rows.append(p + " " + " ".join(attrs) + "|" + (c.text or "").strip())
            walk(c, p)
    walk(step, "")
    return sorted(rows)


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


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        drops = c.get("hrDrops", [])
        assert _shape(_emit(_line(c["xml"])), drops) == _shape(c["xml"], drops), c["case"]


def test_the_export_reads_as_filemakers_copy():
    exported = [c for c in CASES if "saxml" in c]
    assert len(exported) == 12
    for c in exported:
        step = ET.fromstring(c["saxml"])
        entry = _CATALOG[step.get("name")]
        disabled, values, resolver = read_saxml_step(entry, step)
        drops = c.get("saxmlDrops", [])
        got = _shape(convert_step_with_catalog(entry, disabled, values, resolver), drops)
        assert got == _shape(c["xml"], drops), c["case"]


def test_the_script_parameter_in_the_script_reference_is_read():
    """The export nests the script parameter in ``<ScriptReference><repetition>``;
    the read takes it and keeps the Script. With no Script FileMaker exports
    neither, though the step keeps the parameter (the case's saxmlDrops)."""
    assert len(SCRIPT_PARAMETER_CASES) == 4
    for c in SCRIPT_PARAMETER_CASES:
        step = ET.fromstring(c["saxml"])
        entry = _CATALOG[step.get("name")]
        disabled, values, resolver = read_saxml_step(entry, step)
        drops = c.get("saxmlDrops", [])
        xml = convert_step_with_catalog(entry, disabled, values, resolver)
        assert _shape(xml, drops) == _shape(c["xml"], drops), c["case"]
        if "Calculation" not in drops:
            assert _line(xml) == _line(c["xml"]), c["case"]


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
