#!/usr/bin/env python3
"""test_fmlint_refused_reference.py — FMLint R010/R011 on a ``refuseUnknownName`` reference.

Truncate Table's base table is the catalog's ``refuseUnknownName`` reference.
FileMaker resolves the name against the file's base tables: a table occurrence
name (``Clients Primary``, of base table ``Clients``) or a name the file lacks
pastes as <Current Table> (copied back id="-1"), and the step run then deletes
every record of the current layout's table (FileMaker Pro 26.1.1, measured
2026-12-05). R010 fails such a name when the solution index lists every base
table; R011 warns when only CONTEXT.json's tables, or none, are known. Runs
under pytest, or standalone.
"""

import atexit
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from agent.fmlint import lint

CATALOG = os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")
INDEX = (
    "# TOName|TOID|BaseTableName|BaseTableID|Type|DataSource\n"
    "Clients Primary|1065091|Clients|131|Local|\n"
    "Clients Secondary|1065108|Clients|131|Local|\n"
    "Line Items|1065092|Line Items|132|Local|\n"
)
CONTEXT = {
    "solution": "Demo",
    "tables": {"Clients Primary": {"base_table": "Clients", "to": "Clients Primary", "fields": {}}},
}


def _xml(name: str, tid: str = "") -> str:
    id_attr = f' id="{tid}"' if tid else ""
    return (
        '<fmxmlsnippet type="FMObjectList"><Step enable="True" id="182" name="Truncate Table">'
        f'<NoInteract state="True"/><BaseTable{id_attr} name="{name}" comment=""/></Step></fmxmlsnippet>'
    )


def _hr(name: str) -> str:
    return f"Truncate Table [ With dialog: Off ; Table: “{name}” ]"


def _project(with_index: bool, context: dict | None = CONTEXT) -> str:
    root = tempfile.mkdtemp(prefix="fmlint-r010-")
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    os.makedirs(os.path.join(root, "agent", "context", "Demo"))
    if with_index:
        with open(os.path.join(root, "agent", "context", "Demo", "table_occurrences.index"), "w") as f:
            f.write(INDEX)
    if context is not None:
        with open(os.path.join(root, "agent", "CONTEXT.json"), "w") as f:
            json.dump(context, f)
    return root


def _diags(content: str, fmt: str, root: str) -> list:
    result = lint(content, fmt=fmt, project_root=root, catalog_path=CATALOG, config={"max_tier": 2})
    return [d for d in result.diagnostics if d.rule_id in ("R010", "R011")]


def test_index_refuses_a_name_the_file_lacks():
    root = _project(with_index=True)
    for fmt, make in (("xml", _xml), ("hr", _hr)):
        for name in ("Clients Primary", "No Such Table"):
            (d,) = _diags(make(name), fmt, root)
            assert d.rule_id == "R010" and d.severity.value == "error", (fmt, name, d)
            assert f'"{name}" is not a base table in this file' in d.message, d.message
            assert "<Current Table>" in d.message and '"Clients", "Line Items"' in d.message, d.message
        (d,) = _diags(make("Clients Primary"), fmt, root)
        assert '"Clients Primary" is a table occurrence of base table "Clients"' in d.message, d.message


def test_known_names_and_the_builtin_pass():
    root = _project(with_index=True)
    assert _diags(_xml("clients"), "xml", root) == []
    assert _diags(_hr("Line Items"), "hr", root) == []
    assert _diags(_xml("<Current Table>", "-1"), "xml", root) == []
    assert _diags("Truncate Table [ With dialog: Off ; Table: <Current Table> ]", "hr", root) == []


def test_context_only_warns():
    root = _project(with_index=False)
    (d,) = _diags(_xml("Clients Primary"), "xml", root)
    assert d.rule_id == "R011" and d.severity.value == "warning", d
    assert "only CONTEXT.json's tables are known" in d.message, d.message
    assert _diags(_xml("Clients"), "xml", root) == []


def test_index_without_context_is_found_when_it_is_the_only_one():
    root = _project(with_index=True, context=None)
    (d,) = _diags(_xml("No Such Table"), "xml", root)
    assert d.rule_id == "R010", d


if __name__ == "__main__":
    failed = 0
    for fname, fn in sorted(globals().items()):
        if fname.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {fname}")
            except (AssertionError, ValueError) as e:
                failed += 1
                print(f"FAIL {fname}: {e!r}")
    sys.exit(1 if failed else 0)
