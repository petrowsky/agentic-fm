#!/usr/bin/env python3
"""test_send_mail_multiple_emails_hr.py — Send Mail keeps "one email per record".

Send Mail's <MultipleEmails state="True"/> sends one message for each record in
the found set; False sends one message from the current record. FileMaker keeps
the flag on paste but its script line never draws it, so a converter that hides
it reads a mass mailing as a single email and converts it back as one. The
converter's line now carries the flag as the bare token
``Multiple emails (one for each record in found set)`` (FileMaker's own label
for the choice) when True, and leaves it out when False. The cases in
agent/fixtures/converter/send-mail-multiple-emails-fm.json were pasted into
FileMaker Pro 26.0.3 and read back. Mirrors the webviewer
``send-mail-multiple-emails-hr.test.ts``. Runs under pytest, or standalone.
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
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "send-mail-multiple-emails-fm.json"),
          encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]

FLAG = "Multiple emails (one for each record in found set)"


def _shape(xml: str) -> dict:
    """What the step stores that decides who gets mail: one email or one per
    record, the send route, the dialog state and the To calculation."""
    def state(el: str) -> str:
        return re.search(rf'<{el} state="(\w+)"', xml).group(1)
    to = re.search(r"<To [^>]*>\s*<Calculation><!\[CDATA\[(.*?)\]\]></Calculation>", xml)
    return {el: state(el) for el in ("MultipleEmails", "SendViaSMTP", "SendViaOAuthAuthentication",
                                     "NoInteract")} | {"to": to.group(1) if to else ""}


def _line(xml: str) -> str:
    (line,) = snippet_to_hr(f'<fmxmlsnippet type="FMObjectList">{xml}</fmxmlsnippet>')
    return line


def _emit(hr: str) -> str:
    (pl,) = parse_hr(hr)
    entry = _CATALOG[pl.step_name]
    return convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())


def test_the_line_carries_the_flag_only_when_true():
    for c in CASES:
        line = _line(c["xml"])
        assert line == c["hr"], c["case"]
        assert (FLAG in line) == ('<MultipleEmails state="True"' in c["xml"]), c["case"]


def test_our_line_converts_back_to_the_stored_step():
    for c in CASES:
        assert _shape(_emit(_line(c["xml"]))) == _shape(c["xml"]), c["case"]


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
