#!/usr/bin/env python3
"""test_gtrr_new_window.py — Go to Related Record's and Go to List of Records'
new-window options (window name, size, position, style and controls).

``agent/fixtures/converter/gtrr-new-window-fm.json`` holds each step as
FileMaker Pro 26.0.3 wrote it: pasted and copied back, inserted from the step
list, and set in its "New Window" Options dialog, plus the pasted steps as Save a
Copy as XML exported them. FileMaker reads only the ``Styles`` integer, so a round
trip is judged by the window the integer makes (style and that style's controls)
and by the window calculations. FileMaker never draws these options in its line;
the converter prints the style only off FileMaker's default. Runs under pytest,
or standalone.
"""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT, os.path.join(REPO_ROOT, "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402
import saxml_read  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "gtrr-new-window-fm.json"),
    encoding="utf-8",
) as fh:
    _FIXTURE = json.load(fh)
_ENTRIES = {e.name: e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))}

_CLOSE, _MIN, _MAX, _RESIZE, _MENU, _TOOL, _DIM = 65536, 131072, 262144, 512, 1024, 2097152, 1048576
_STYLES = (("Document", 2, _CLOSE | _MIN | _MAX | _RESIZE | _MENU | _TOOL),
           ("Floating", 256, _CLOSE | _MIN | _MAX | _RESIZE | _MENU | _TOOL),
           ("Dialog", 4, _CLOSE | _MAX | _RESIZE | _MENU | _TOOL),
           ("Card", 16, _CLOSE | _DIM))
_CALCS = ("Name", "Height", "Width", "DistanceFromTop", "DistanceFromLeft")


def _step(xml: str) -> ET.Element:
    root = ET.fromstring(xml if xml.lstrip().startswith("<?xml") or "<fmxmlsnippet" in xml
                         else "<fmxmlsnippet>" + xml + "</fmxmlsnippet>")
    return root.find("Step")


def _window(xml: str) -> tuple:
    """The window FileMaker builds: style and that style's controls, both from the
    integer, and the five window calculations."""
    step = _step(xml)
    new = step.find("ShowInNewWindow").get("state", "False")
    g = step.find("NewWndStyles")
    style = "<absent>"
    if g is not None:
        v = int(g.get("Styles", "0"))
        found = [s for s in _STYLES if v & s[1]]
        style = (found[-1][0], v & found[-1][2]) if found else "?"
    calcs = tuple((w, (step.find(w + "/Calculation").text or "") if step.find(w + "/Calculation") is not None else "")
                  for w in _CALCS)
    return new, style, calcs


def _rest(xml: str) -> list:
    out = []
    for c in _step(xml):
        if c.tag in ("DisableStepCollapsed", "NewWndStyles") + _CALCS:
            continue
        # Go to List of Records' HR -> XML writes an empty <Animation value=""/>,
        # which FileMaker drops on paste (a separate, open defect).
        if c.tag == "Animation" and not c.get("value"):
            continue
        calc = c.find("Calculation")
        out.append((c.tag, tuple(sorted((k, v) for k, v in c.attrib.items() if k != "id")),
                    (calc.text or "") if calc is not None else ""))
    return sorted(out)


def _xml_to_hr(step: str) -> str:
    return snippet_to_hr('<fmxmlsnippet type="FMObjectList">' + step + "</fmxmlsnippet>")[0]


def _hr_to_xml(line: str) -> str:
    name = line[:line.index("[")].strip()
    inner = line[line.index("[") + 1:line.rindex("]")].strip()
    params = [t.strip() for t in inner.split(" ; ")] if inner else []
    entry = _ENTRIES[name]
    return convert_step_with_catalog(entry, False, match_param_values(entry, params),
                                     EmptyResolver())


def test_filemakers_copies_round_trip_the_window():
    cases = _FIXTURE["cases"]
    assert len(cases) == 32
    for c in cases:
        back = _hr_to_xml(_xml_to_hr(c["fm"]))
        assert _window(back) == _window(c["fm"]), c["id"]
        assert _rest(back) == _rest(c["fm"]), c["id"]


def test_dialog_defaults_print_only_the_style():
    expect = {"T1-typeahead-fresh": "", "D1-dialog-document": "", "G5-inserted": "",
              "G7-no-nws": "", "L2-no-nws": "", "G1-doc-dialog": "",
              "D3-dialog-card": "Style: Card", "D4-dialog-floating": "Style: Floating Document",
              "D5-dialog-dialog": "Style: Dialog", "G4-card": "Style: Card",
              "L1-card": "Style: Card", "L3-dialog": "Style: Dialog"}
    seen = 0
    for c in _FIXTURE["cases"]:
        if c["id"] not in expect:
            continue
        seen += 1
        hr = _xml_to_hr(c["fm"])
        want = expect[c["id"]]
        assert ("Style:" not in hr) if not want else (want + " " in hr), (c["id"], hr)
        assert "Controls:" not in hr, (c["id"], hr)
    assert seen == len(expect)


def test_saxml_go_to_related_record_reads_its_window():
    """The export carries the window only with New window on; it reads as the copy."""
    by_id = {s["id"]: s for s in _FIXTURE["saxml"]}
    entry = _ENTRIES["Go to Related Record"]
    for sid in ("S1-gtrr-card-win", "S2-gtrr-dialog-noname", "S3-gtrr-fresh-on"):
        s = by_id[sid]
        disabled, values, resolver = saxml_read.read_saxml_step(entry, ET.fromstring(s["saxml"]))
        got = convert_step_with_catalog(entry, disabled, values, resolver)
        assert _window(got) == _window(s["fmCopy"]), sid
        assert _rest(got) == _rest(s["fmCopy"]), sid


def test_saxml_go_to_list_of_records_declines_a_window():
    """Its window is three WindowReference parameters no catalog param reads."""
    by_id = {s["id"]: s for s in _FIXTURE["saxml"]}
    entry = _ENTRIES["Go to List of Records"]
    for sid in ("S5-gtrl-card-win", "S7-gtrl-dialog-fresh"):
        try:
            saxml_read.read_saxml_step(entry, ET.fromstring(by_id[sid]["saxml"]))
        except saxml_read.UnsupportedSaXML as e:
            assert "WindowReference" in str(e)
        else:
            raise AssertionError(f"{sid}: read a step whose window it cannot read")
    disabled, values, resolver = saxml_read.read_saxml_step(
        entry, ET.fromstring(by_id["S6-gtrl-off-plain"]["saxml"]))
    got = convert_step_with_catalog(entry, disabled, values, resolver)
    assert _window(got)[0] == "False"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
