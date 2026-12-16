#!/usr/bin/env python3
"""test_unresolved_layout_ref_hr.py — a layout name the index lacks keeps an id attribute.

FileMaker binds a pasted ``<Layout>`` by its exact name whenever an id attribute
is present (whatever the id), and drops a name-only ``<Layout name="X"/>`` to
``<unknown>``. Pasted into FileMaker Pro 26.0.3 and copied back,
``<Layout id="0" name="Dashboard"/>`` came back as the file's Dashboard layout
(``id="5"``) while ``<Layout name="Dashboard"/>`` came back ``id="0" name=""``;
FileMaker 19.6 to 22 behave the same. So every layout step writes an unresolved
name as ``id="0"`` + the name, and a resolved one keeps its real id.
Mirrors webviewer/test/unresolved-layout-ref-hr.test.ts. Runs under pytest, or
standalone.
"""

from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import CatalogEntry, load_catalog  # noqa: E402

_CATALOG = os.path.join(os.path.dirname(os.path.dirname(HERE)), "agent", "catalogs",
                        "step-catalog-en.json")
_ENTRIES = {e.name: e for e in load_catalog(_CATALOG)}

# One HR line per layout step, each naming the layout "Dashboard".
_CASES = [
    ("Go to Layout", ['"Dashboard"']),
    ("Go to Layout", ["“Dashboard” (Admin)"]),
    ("New Window", ["Style: Document", 'Using layout: "Dashboard"']),
    ("Go to Related Record", ['From table: "Clients"', 'Using layout: "Dashboard"']),
    ("Go to List of Records", ['Using layout: "Dashboard"']),
]


class _IndexResolver(EmptyResolver):
    """An index that knows the Dashboard layout as id 5."""

    def resolve_layout(self, name: str) -> tuple[int, str]:
        return (5, "Dashboard") if name == "Dashboard" else (0, name)


def _layout_refs(step_xml: str) -> list[str]:
    return re.findall(r"<Layout\b[^>]*>", step_xml)


def _emit(name: str, params: list[str], resolver) -> str:
    entry = _ENTRIES[name]
    return convert_step_with_catalog(entry, False, match_param_values(entry, params), resolver)


def test_unresolved_layout_carries_id_zero_and_its_name():
    for name, params in _CASES:
        assert _layout_refs(_emit(name, params, EmptyResolver())) == [
            '<Layout id="0" name="Dashboard"/>'], (name, params)


def test_resolved_layout_keeps_its_id():
    for name, params in _CASES:
        assert _layout_refs(_emit(name, params, _IndexResolver())) == [
            '<Layout id="5" name="Dashboard"/>'], (name, params)


def test_unknown_layout_stays_empty():
    assert _layout_refs(_emit("Go to Layout", ["<unknown>"], EmptyResolver())) == [
        '<Layout id="0" name=""/>']


def test_undiscriminated_layout_param_carries_id_zero():
    """A layout param with no LayoutDestination discriminator takes the same shape."""
    entry = CatalogEntry.from_dict({
        "name": "ZZ Layout Step", "id": 9999, "selfClosing": False,
        "params": [{"xmlElement": "Layout", "type": "layout", "hrLabel": None,
                    "required": True}],
    })
    for resolver, want in ((EmptyResolver(), '<Layout id="0" name="Dashboard"/>'),
                           (_IndexResolver(), '<Layout id="5" name="Dashboard"/>')):
        got = convert_step_with_catalog(entry, False, match_param_values(entry, ['"Dashboard"']),
                                        resolver)
        assert _layout_refs(got) == [want], got


if __name__ == "__main__":
    for fn_name, fn in list(globals().items()):
        if fn_name.startswith("test_") and callable(fn):
            fn()
            print("ok", fn_name)
