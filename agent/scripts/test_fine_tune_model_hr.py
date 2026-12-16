#!/usr/bin/env python3
"""test_fine_tune_model_hr.py — Fine-Tune Model keeps its training file path.

Fine-Tune Model draws one slot after ``Training Data:``: the training table
with the table source (``Training Data: Table ; "Invoices"``), the training
file path list with the file source (``Training Data: File ; “file:dir/a.txt”``).
FileMaker keeps the path list in <UniversalPathList type="Reference">. The
catalog reads it as a quoted path gated on DataSource, and a param a gate read
from the line hides takes no bare token, so the table and the path each land
in their own element. The cases in
agent/fixtures/converter/fine-tune-model-fm-lines.json were pasted into
FileMaker Pro 26.0.3 and read back. Mirrors the webviewer
``fine-tune-model-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import load_catalog
from snippet_to_hr import snippet_to_hr

from agent.fmlint.formats.hr_parser import parse_hr

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "fine-tune-model-fm-lines.json"), encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]


def _shape(xml: str) -> dict:
    """What the step stores for its training data. FileMaker writes an empty
    <UniversalPathList> and an empty <Table> itself on paste, so neither counts."""
    path = re.search(r"<UniversalPathList[^>]*>([^<]*)</UniversalPathList>", xml)
    table = re.search(r'<Table id="\d+" name="([^"]*)"', xml)
    return {
        "path": (path.group(1).replace("&#10;", "\n") if path else ""),
        "source": re.search(r"<DataSource>([^<]*)</DataSource>", xml).group(1),
        "table": table.group(1) if table else "",
        "option": re.search(r'<Option state="(\w+)"', xml).group(1),
    }


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{c["xml"]}</fmxmlsnippet>')
        assert _shape(_emit(line)) == _shape(c["xml"]), line


def test_the_path_is_written_as_a_reference():
    for c in CASES:
        if not _shape(c["xml"])["path"]:
            continue
        (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{c["xml"]}</fmxmlsnippet>')
        assert '<UniversalPathList type="Reference">' in _emit(line), line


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
