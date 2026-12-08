#!/usr/bin/env python3
"""test_saxml_configure_ai_account.py — the Save as XML reading of Configure AI Account.

Each case in ``agent/fixtures/converter/saxml-configure-ai-account-fm26.json`` is one
step pasted into FileMaker Pro 26.1.1, copied back (``xml``) and exported with Save a
Copy as XML (``saxml``). FileMaker exports the step's calculations as
``<Parameter type="LLMAPIKey">``, ``"LLMEndpoint"`` and ``"LLMAccountName"``, in that
order, not in the catalog's. Read by position, the API key landed in Account Name and
the account name in Endpoint; read by address, every case reads as FileMaker's copy.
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
from saxml_read import read_saxml_step  # noqa: E402

with open(
    os.path.join(REPO_ROOT, "agent", "fixtures", "converter", "saxml-configure-ai-account-fm26.json"),
    encoding="utf-8",
) as fh:
    _CASES = json.load(fh)["cases"]
_ENTRY = next(e for e in load_catalog(
    os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
    if e.name == "Configure AI Account")


def _shape(node: ET.Element, path: str = "") -> list[str]:
    """Every element under the step, depth-first, with its sorted attributes and
    trimmed text; order-free, the editor-only DisableStepCollapsed left out."""
    out: list[str] = []
    for c in node:
        if c.tag == "DisableStepCollapsed":
            continue
        attrs = " ".join(sorted(f"{k}={v}" for k, v in c.attrib.items()))
        out.append(f"{path}/{c.tag} {attrs}|{(c.text or '').strip()}")
        out.extend(_shape(c, f"{path}/{c.tag}"))
    return sorted(out)


def _step(xml: str) -> ET.Element:
    root = ET.fromstring(xml)
    return root if root.tag == "Step" else root.find("Step")


def test_every_calculation_reads_into_its_own_param():
    for c in _CASES:
        disabled, values, resolver = read_saxml_step(_ENTRY, ET.fromstring(c["saxml"]))
        got = _shape(_step(convert_step_with_catalog(_ENTRY, disabled, values, resolver)))
        assert got == _shape(_step(c["xml"])), c["case"]


if __name__ == "__main__":
    test_every_calculation_reads_into_its_own_param()
    print("ok")
