"""CONTEXT.json and index file loader for FMLint."""

import json
import os
from pathlib import Path
from typing import Optional


class LintContext:
    """Provides access to CONTEXT.json and index file data for reference validation."""

    def __init__(self, context_path: Optional[Path] = None, project_root: Optional[Path] = None):
        self._context_path = context_path
        self._project_root = project_root
        self._data = None
        self._loaded = False

        # Extracted reference maps
        self.fields = {}       # (to_name, field_name) -> str(field_id)
        self.layouts = {}      # layout_name -> str(layout_id)
        self.scripts = {}      # script_name -> str(script_id)
        self.tables = set()    # table-occurrence names
        self._base_tables = None  # base_table_roster() cache; {} = none
        self.generated_at = None
        self.layout_name = None
        self.solution_name = None

    def load(self) -> bool:
        """Load CONTEXT.json. Returns True if loaded successfully."""
        if self._loaded:
            return self._data is not None

        self._loaded = True
        path = self._context_path
        if not path and self._project_root:
            path = self._project_root / "agent" / "CONTEXT.json"

        if not path or not path.exists():
            return False

        try:
            with open(path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except (json.JSONDecodeError, OSError):
            return False

        self._extract_references()
        return True

    def _extract_references(self):
        data = self._data
        if not data:
            return

        self.generated_at = data.get("generated_at")
        self.layout_name = data.get("current_layout", {}).get("name")
        self.solution_name = data.get("solution")

        for key, info in data.get("tables", {}).items():
            to_name = info.get("to", key)
            # Register both the JSON key and the TO name (they may differ
            # depending on whether the Context() function keys by base table
            # or by TO name — we support both formats)
            self.tables.add(key)
            self.tables.add(to_name)
            for field_name, field_info in info.get("fields", {}).items():
                self.fields[(key, field_name)] = str(field_info.get("id", ""))
                if to_name != key:
                    self.fields[(to_name, field_name)] = str(field_info.get("id", ""))

        for layout_name, layout_info in data.get("layouts", {}).items():
            self.layouts[layout_name] = str(layout_info.get("id", ""))

        for script_name, script_info in data.get("scripts", {}).items():
            self.scripts[script_name] = str(script_info.get("id", ""))

    def base_table_roster(self) -> Optional[dict]:
        """The file's base tables, for a catalog ``rosterKind: Table`` reference.

        ``{"names", "complete", "aliases", "source"}`` or None when nothing lists
        any. The solution index ``agent/context/<solution>/table_occurrences.index``
        is written from the whole file's XML export, so it lists every base table
        (``complete``); CONTEXT.json lists only the tables of the current layout's
        fields. ``aliases`` maps a lower-cased table occurrence name to its base
        table. The solution is CONTEXT.json's, else the only one indexed."""
        if self._base_tables is not None:
            return self._base_tables or None
        names, aliases, complete, source = [], {}, False, "CONTEXT.json"
        index = self._table_occurrence_index()
        if index is not None:
            try:
                with open(index, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip() or line.startswith("#"):
                            continue
                        cols = [c.strip() for c in line.split("|")]
                        if len(cols) >= 3 and cols[2]:
                            names.append(cols[2])
                            aliases[cols[0].lower()] = cols[2]
                            complete = True
            except OSError:
                pass
            if complete:
                try:
                    source = str(index.relative_to(self._project_root))
                except ValueError:
                    source = str(index)
        for key, info in ((self.raw or {}).get("tables") or {}).items():
            base = str(info.get("base_table") or "").strip()
            if base:
                names.append(base)
                aliases[str(info.get("to") or key).strip().lower()] = base
        if not names:
            self._base_tables = {}
            return None
        lower = {n.lower() for n in names}
        self._base_tables = {
            "names": sorted(set(names), key=str.lower),
            "complete": complete,
            "aliases": {k: v for k, v in aliases.items() if k not in lower},
            "source": source,
        }
        return self._base_tables

    def _table_occurrence_index(self) -> Optional[Path]:
        if not self._project_root:
            return None
        base = self._project_root / "agent" / "context"
        solution = (self.raw or {}).get("solution")
        if solution:
            path = base / solution / "table_occurrences.index"
            return path if path.exists() else None
        found = sorted(base.glob("*/table_occurrences.index")) if base.exists() else []
        return found[0] if len(found) == 1 else None

    @property
    def available(self) -> bool:
        if not self._loaded:
            self.load()
        return self._data is not None

    @property
    def raw(self) -> Optional[dict]:
        if not self._loaded:
            self.load()
        return self._data
