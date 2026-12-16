#!/usr/bin/env python3
"""test_send_mail_print_fm_lines.py — FileMaker's own Send Mail and Print lines
convert back to the step FileMaker stores.

FileMaker draws these steps differently from the converter's HR, and HR -> XML
reads FileMaker's spellings through catalog rules, not step code:
- ``No dialog`` in place of ``With dialog:`` when Send Mail sends via SMTP or
  OAuth (an ``fmLineTokenWhen`` entry naming another param): the token is
  claimed, so it never lands in another slot, and the dialog option is left
  unread;
- ``To: $to``, a recipient group drawn as its one ``fmLineDraw`` field, reads
  back into the group's ``value`` field;
- the attachment drawn bare and quoted (``“a.txt”``: ``fmLineLabel`` "" on an
  ``hrQuoted`` param) reads positionally, from a quoted token only;
- Print's ``Restore: <printer>`` (an ``fmLineTokenWhen`` entry with
  ``textFrom`` naming the flag itself) reads as Restore on.

``agent/fixtures/converter/send-mail-print-fm-lines.json`` holds FileMaker's
copies of the steps with the lines it drew. Every element the converter writes
for a line must be one FileMaker's copy holds, and FileMaker's copy may hold
only what FileMaker adds on paste or what the line does not draw. Mirrors the
webviewer ``send-mail-print-fm-lines.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import json
import os
import re
import sys
import warnings
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import load_catalog  # noqa: E402

from agent.fmlint.formats.hr_parser import parse_hr  # noqa: E402

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}
with open(os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "send-mail-print-fm-lines.json"),
          encoding="utf-8") as fh:
    CASES = json.load(fh)["cases"]

# What FileMaker writes on paste that no line carries: the step's collapsed
# state, Send Mail's OAuth provider (Google when none is stored) and Print's
# stored print ticket.
_ADDED_BY_FILEMAKER = ("/DisableStepCollapsed", "/OAuthProvider", "/PrintSettings")


def _elements(xml: str) -> list:
    """Every element under the step as (path, attributes but id, text)."""
    xml = re.sub(r"<\?xml[^>]*\?>", "", xml)
    if "<fmxmlsnippet" not in xml:
        xml = "<fmxmlsnippet>" + xml + "</fmxmlsnippet>"
    out = []

    def walk(node, path):
        for ch in node:
            p = path + "/" + ch.tag
            attrs = tuple(sorted((k, v) for k, v in ch.attrib.items() if k != "id"))
            out.append((p, attrs, (ch.text or "").strip() if len(ch) == 0 else ""))
            walk(ch, p)

    walk(ET.fromstring(xml).find("Step"), "")
    return out


def _emit(line: str) -> tuple[str, list[str]]:
    (pl,) = parse_hr(line)
    entry = _CATALOG[pl.step_name]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        xml = convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())
    return xml, [str(w.message) for w in caught]


def _unread(c: dict, path: str) -> bool:
    return path.startswith(_ADDED_BY_FILEMAKER + tuple(c.get("lineLoses", [])))


def test_filemakers_line_reads_back_as_the_stored_step():
    assert len(CASES) == 13
    for c in CASES:
        reads = c.get("lineReads", {})
        got = [e for e in _elements(_emit(c["fmLine"])[0]) if not _unread(c, e[0])]
        fm = [(e[0], e[1], reads.get(e[0], e[2])) for e in _elements(c["fm"]) if not _unread(c, e[0])]
        misread = [e for e in got if e not in fm]
        assert not misread, (c["id"], misread)
        lost = [e for e in fm if e not in got]
        assert not lost, (c["id"], lost)


def test_no_dialog_is_not_another_value():
    """``No dialog`` is claimed: it is neither reported unplaced nor written as a value."""
    for c in CASES:
        if "No dialog" not in c["fmLine"]:
            continue
        xml, warned = _emit(c["fmLine"])
        assert "No dialog" not in xml, c["id"]
        assert not [w for w in warned if "No dialog" in w], (c["id"], warned)


def test_attachment_takes_only_a_quoted_token():
    """A bare word or FileMaker's empty cut ``“”`` is never read as the attachment."""
    for line in ("Send Mail [ Send via E-mail Client ; With dialog: Off ; To: $to ; “” ]",
                 "Send Mail [ Send via E-mail Client ; With dialog: Off ; To: $to ; 2 Attachments ]"):
        assert "<Attachment>" not in _emit(line)[0], line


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
