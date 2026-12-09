"""Step catalog loader for FMLint.

Loads step names and metadata from step-catalog-en.json lazily.
"""

import json
from pathlib import Path
from typing import Optional


class StepCatalog:
    """Lazy-loading accessor for the FileMaker step catalog."""

    def __init__(self, catalog_path: Optional[Path] = None):
        self._path = catalog_path
        self._entries = None  # dict: step_name -> entry dict
        self._names = None    # set of known step names (lowercase)
        self._by_lower = None  # dict: lowercase step name -> entry dict

    def _ensure_loaded(self):
        if self._entries is not None:
            return
        self._entries = {}
        self._names = set()
        self._by_lower = {}
        if self._path and self._path.exists():
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for entry in data:
                name = entry.get("name", "")
                if name:
                    self._entries[name] = entry
                    self._names.add(name.lower())
                    self._by_lower[name.lower()] = entry

    def get(self, step_name: str) -> Optional[dict]:
        """The entry for ``step_name``, else for the name it matches ignoring letter
        case: FileMaker 26.1 spells step 147 ``Set Field by Name``, older versions
        ``Set Field By Name``."""
        self._ensure_loaded()
        entry = self._entries.get(step_name)
        if entry is None and step_name:
            entry = self._by_lower.get(step_name.lower())
        return entry

    def known_names(self) -> set:
        self._ensure_loaded()
        return set(self._entries.keys())

    def known_names_lower(self) -> set:
        self._ensure_loaded()
        return set(self._names)

    def has_step(self, step_name: str) -> bool:
        self._ensure_loaded()
        return step_name.lower() in self._names

    def get_block_pair(self, step_name: str) -> Optional[dict]:
        entry = self.get(step_name)
        if entry:
            return entry.get("blockPair")
        return None

    def is_self_closing(self, step_name: str) -> Optional[bool]:
        entry = self.get(step_name)
        if entry:
            return entry.get("selfClosing")
        return None
