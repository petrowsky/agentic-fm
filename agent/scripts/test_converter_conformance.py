#!/usr/bin/env python3
"""test_converter_conformance.py — offline cross-converter conformance gate.

Every converter in this project derives its output from one source of truth: the
step catalog grammar (``agent/catalogs/step-catalog-en.json``). Because a single
catalog or converter edit reshapes all converters at once, this gate freezes the
verified output as golden fixtures and fails the moment any converter drifts from
them — the kind of change that arrives in a pull request.

It runs with **no external services and no private dependencies** — standard
library plus pytest only — so any contributor can run it.

Golden fixtures live in ``agent/fixtures/converter/``:

  - ``xml-to-hr.json``        ``{corpus file -> HR}`` — ``snippet_to_hr`` over the
                              fmxmlsnippet corpus (``agent/snippet_examples/steps``).
  - ``saxml/*.xml``           SaXML input samples, one per step type.
  - ``saxml-to-snippet.json`` ``{sample -> fmxmlsnippet}`` — ``fm_xml_to_snippet``
                              over the samples above.

Three checks:

  1. **XML -> HR** — ``snippet_to_hr`` over the corpus equals ``xml-to-hr.json``.
  2. **SaXML -> fmxmlsnippet** — ``fm_xml_to_snippet`` over ``saxml/*.xml`` equals
     ``saxml-to-snippet.json`` and every result is well-formed XML.
  3. **Cross-converter identity** — the Python XML -> HR output equals the web
     viewer's committed ``webviewer/test/fixtures/xml-to-hr.json`` over the shared
     corpus, i.e. the Python and TypeScript readers stay in lockstep. (The HR ->
     fmxmlsnippet direction is TypeScript-only and is gated by its own vitest suite.)

Regenerate the JSON goldens after a legitimate catalog change::

    python3 agent/scripts/test_converter_conformance.py --bless

Gate::

    uvx pytest agent/scripts/test_converter_conformance.py
"""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET

import fm_xml_to_snippet
from catalog_grammar import load_catalog, param_key
from snippet_to_hr import snippet_to_hr

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(os.path.dirname(_HERE))
_CORPUS = os.path.join(_REPO, "agent", "snippet_examples", "steps")
_FIXTURES = os.path.join(_REPO, "agent", "fixtures", "converter")
_XML_TO_HR = os.path.join(_FIXTURES, "xml-to-hr.json")
_SAXML_DIR = os.path.join(_FIXTURES, "saxml")
_SAXML_UNSUPPORTED_DIR = os.path.join(_FIXTURES, "saxml_unsupported")
_SAXML_PLACEMENT_DIR = os.path.join(_FIXTURES, "saxml_calc_placement")
_SAXML_TO_SNIPPET = os.path.join(_FIXTURES, "saxml-to-snippet.json")
_TS_XML_TO_HR = os.path.join(_REPO, "webviewer", "test", "fixtures", "xml-to-hr.json")

# Explanatory XML comments in the corpus can contain '--', which is not well-formed
# inside an XML comment; strip them before parsing (they are discarded by FileMaker
# on paste anyway).
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _corpus_files():
    out = []
    for dirpath, _dirs, files in os.walk(_CORPUS):
        for name in files:
            if name.endswith(".xml"):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, _CORPUS)
                out.append((rel, full))
    out.sort()
    return out


def compute_xml_to_hr():
    """{corpus relpath -> HR text} from the fmxmlsnippet -> HR converter."""
    result = {}
    for rel, full in _corpus_files():
        with open(full, encoding="utf-8") as fh:
            xml = _COMMENT.sub("", fh.read())
        result[rel.replace(os.sep, "/")] = "\n".join(snippet_to_hr(xml))
    return result


def compute_saxml_to_snippet():
    """{sample filename -> fmxmlsnippet} from the SaXML -> fmxmlsnippet converter."""
    result = {}
    for name in sorted(os.listdir(_SAXML_DIR)):
        if not name.endswith(".xml"):
            continue
        stats = {"unknown": 0, "unsupported": 0}
        result[name] = fm_xml_to_snippet.translate_script(
            os.path.join(_SAXML_DIR, name), stats
        )
        assert stats["unknown"] == 0, f"{name}: {stats['unknown']} uncatalogued step(s)"
        assert stats["unsupported"] == 0, f"{name}: {stats['unsupported']} unsupported step(s)"
    return result


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

def test_xml_to_hr_matches_golden():
    golden = _load(_XML_TO_HR)
    actual = compute_xml_to_hr()
    assert actual == golden, "fmxmlsnippet -> HR output drifted from xml-to-hr.json"


def test_saxml_to_snippet_matches_golden():
    golden = _load(_SAXML_TO_SNIPPET)
    actual = compute_saxml_to_snippet()
    assert set(actual) == set(golden), "SaXML sample set drifted from the golden"
    for name, snippet in actual.items():
        ET.fromstring(snippet)  # well-formed
        assert snippet == golden[name], f"{name}: SaXML -> fmxmlsnippet output drifted"


_MARKER = re.compile(r"CP\d+_([A-Za-z0-9]+)")

# Steps whose calcs reach the right param and are then dropped further down. Empty since
# enums were addressed by name the way calcs are (``saxml_read._SAXML_ENUM_PARAMS`` /
# ``_SAXML_ENUM_LABELS``): ``Perform RAG Action`` no longer swaps its action with its
# data source, and ``Set Web Viewer``'s branch value is now the one the emitter knows.
# Keep the assertion below exact — a step that starts dropping calcs must fail here, not
# be absorbed by a permissive list.
_PLACEMENT_KNOWN_GAPS: set[str] = set()


# A corpus comment that enumerates a param's legal values, e.g.
#   <!-- WindowState value: "ResizeToFit" | "Maximize" | … -->
#   <!-- Action enumeration: "GoToURL" loads new web address…; "Reset" … -->
#   <!-- RequestType: "SQLQuery" (HR: SQL Query) | "FindRequest" … -->
# The bare ``Elem:`` form is as common in the corpus as the ``value:``/``enumeration:``
# ones and carries exactly the same authority; leaving it out silently halved the
# oracle's reach and is how six more mis-populated params sat unnoticed. Requiring a
# quoted value on the right (below) keeps prose comments from matching.
_LEGAL_VALUES = re.compile(
    r"<!--\s*([A-Za-z0-9_]+)\s+(?:value|enumeration)\s*:\s*(.+?)-->"
    r"|<!--\s*([A-Za-z0-9_]+)\s*:\s*(\"[^\"]*\".*?)-->", re.S)
_QUOTED = re.compile(r'"([^"]*)"')


def _filemaker_legal_enum_values():
    """{step name -> {element -> {legal value}}} from FileMaker's own corpus.

    The corpus files under ``snippet_examples/steps`` are FileMaker's output, and many
    carry a comment spelling out the full legal set for an enumerated element. That is
    the only offline oracle for what FileMaker will ACCEPT — a golden regenerated from
    this project's own converters cannot serve, because it freezes whatever the reader
    happened to emit.
    """
    legal: dict[str, dict[str, set[str]]] = {}
    for _rel, full in _corpus_files():
        with open(full, encoding="utf-8") as fh:
            text = fh.read()
        try:
            root = ET.fromstring(re.search(r"<fmxmlsnippet.*?</fmxmlsnippet>", text, re.S).group(0))
        except (AttributeError, ET.ParseError):
            continue
        names = {st.get("name", "") for st in root.iter("Step")}
        for a_elem, a_body, b_elem, b_body in _LEGAL_VALUES.findall(text):
            elem, body = (a_elem or b_elem), (a_body or b_body)
            values = set(_QUOTED.findall(body))
            if not values:
                continue
            for name in names:
                legal.setdefault(name, {}).setdefault(elem, set()).update(values)
    return legal


def test_saxml_enum_values_are_filemakers():
    """Every enum value read out of SaXML must be one FileMaker itself writes.

    SaXML names an enumerated choice with the label FileMaker's script editor DISPLAYS,
    which is regularly not the value FileMaker writes into fmxmlsnippet — "Resize to
    Fit" against ``ResizeToFit``, "Replace with calculation: " against ``Calculation``,
    "OpenAI" against ``ChatGPT``. A label that reaches the emitted attribute unchanged
    produces a well-formed document FileMaker will not accept, and no golden can see it:
    regenerate the golden from a reader that emits labels and the labels become the
    expectation.

    So this asserts against FileMaker's corpus instead of against ourselves.
    ``saxml_read._SAXML_ENUM_LABELS`` is what makes it pass; every entry there is
    sourced from the same comments this reads.
    """
    legal = _filemaker_legal_enum_values()
    assert legal, "no legal-value comments found in the corpus — did it move?"

    checked = 0
    for name, snippet in compute_saxml_to_snippet().items():
        for step in ET.fromstring(snippet).iter("Step"):
            per_elem = legal.get(step.get("name", ""))
            if not per_elem:
                continue
            for el in step.iter():
                allowed = per_elem.get(el.tag)
                value = el.get("value")
                if allowed is None or value in (None, ""):
                    continue
                assert value in allowed, (
                    f"{name}: {step.get('name')} emits <{el.tag} value={value!r}> — "
                    f"FileMaker writes one of {sorted(allowed)}")
                checked += 1

    # a floor, not an exact count: it catches the oracle silently going empty
    assert checked >= 20, f"only {checked} enum values checked against FileMaker"


def test_catalog_enum_values_are_filemakers():
    """The catalog's ``enumValues`` must be the values FileMaker WRITES.

    Same oracle as the SaXML test above, aimed one level lower — at the catalog
    itself rather than at one reader's output. ``enumValues`` is defined as the
    value FileMaker serializes into fmxmlsnippet, and ``hrEnumValues`` maps it to
    the label FileMaker displays. Ten params shipped with the DISPLAY label in
    ``enumValues`` and no ``hrEnumValues``, so HR->XML emitted the label as the
    value — ``<WindowState value="Resize to Fit"/>``, which FileMaker discards.

    Nothing this project generates could see it. The goldens come from these same
    converters and agree with whatever they emit; the corpus XML->HR->XML diff is
    structurally unable to move, because the same wrong token travels in both
    directions. Only FileMaker's own legal-value comments (and FileMaker itself)
    can say, so this asserts against them.

    A param whose corpus comment does not enumerate its values is not checked
    here — that gap is real and is tracked in the converter coverage doc, not
    papered over with a permissive default.
    """
    legal = _filemaker_legal_enum_values()
    assert legal, "no legal-value comments found in the corpus — did it move?"

    offenders, checked = [], 0
    for entry in load_catalog(fm_xml_to_snippet._find_catalog()):
        per_elem = legal.get(entry.name)
        if not per_elem:
            continue
        for param in entry.params:
            allowed = per_elem.get(param.xml_element)
            values = list(param.enum_values or [])
            if not allowed or not values:
                continue
            checked += 1
            bad = [v for v in values if v not in allowed]
            if bad:
                offenders.append(
                    f"{entry.name} / {param.xml_element}: {bad} not in "
                    f"{sorted(allowed)} (FileMaker's own legal set)")
            # A label belongs in hrEnumValues keyed BY the value, never as a key
            # that is not one of FileMaker's.
            stray = [k for k in (param.hr_enum_values or {}) if k not in allowed]
            if stray:
                offenders.append(
                    f"{entry.name} / {param.xml_element}: hrEnumValues keyed on "
                    f"{stray}, which FileMaker never writes")

    assert not offenders, "catalog enumValues disagree with FileMaker:\n  " + \
        "\n  ".join(offenders)
    assert checked >= 10, f"only {checked} catalog enums checked against FileMaker"


def test_saxml_calc_placement():
    """Every calculation must reach the param it was ENTERED into, by value.

    The other SaXML tests compare output to a golden, which cannot see this class of
    defect: reading calcs positionally emits a well-formed, confident document no
    matter which param each one lands on, so a golden generated from a misplaced read
    is stable and green forever.

    ``saxml_calc_placement/`` holds FileMaker's own export of a script in which every
    calculation holds a literal naming the param it belongs to, so the check is direct:
    find each literal in the emitted fmxmlsnippet and assert it sits under that param's
    element. A step the reader refuses outright is allowed — refusing is the documented
    answer to a shape it cannot place — but placing a value on the wrong param is not.

    ``_PLACEMENT_KNOWN_GAPS`` names the steps whose calcs are placed correctly and then
    lost further down. It is empty, and asserted exact rather than skipped, so a step
    that starts dropping calcs fails here. It was last non-empty while the reader still
    matched ENUMS positionally: FileMaker exports Perform RAG Action's data source ahead
    of its action, the two swapped, and the emitter dropped every param the wrong branch
    would have revealed.
    """
    catalog = {e.name: e for e in load_catalog(fm_xml_to_snippet._find_catalog())}
    calc_types = {"calculation", "calc", "namedCalc"}
    names = sorted(n for n in os.listdir(_SAXML_PLACEMENT_DIR) if n.endswith(".xml"))
    assert names, "no calc-placement fixtures found"

    checked = 0
    gaps_seen: set[str] = set()
    for name in names:
        root = ET.parse(os.path.join(_SAXML_PLACEMENT_DIR, name)).getroot()
        for step in root.findall("ObjectList/Step"):
            entry = catalog.get(step.get("name"))
            if entry is None:
                continue
            present = set(_MARKER.findall(ET.tostring(step, encoding="unicode")))
            if not present:
                continue
            stats = {"unknown": 0, "unsupported": 0}
            emitted = fm_xml_to_snippet.tx_engine(step, stats)
            if stats["unsupported"]:
                continue                      # refused as a whole — covered elsewhere
            tree = ET.fromstring("<w>" + emitted + "</w>")
            parents = {c: p for p in tree.iter() for c in p}

            # element path of every marker in the emitted snippet
            where: dict[str, set[str]] = {}
            for el in tree.iter():
                for text in (el.text, el.tail):
                    hit = _MARKER.search(text or "")
                    if hit is None:
                        continue
                    chain, cur = set(), el
                    while cur is not None:
                        chain.add(cur.tag)
                        cur = parents.get(cur)
                    where.setdefault(hit.group(1), set()).update(chain)

            for param in entry.params:
                if param.type not in calc_types:
                    continue
                key = re.sub(r"[^A-Za-z0-9]", "", param_key(param))
                if key not in present:
                    continue                  # FileMaker did not export this one
                want = param.wrapper_element or param.xml_element
                got = where.get(key)
                if got is None:
                    assert entry.name in _PLACEMENT_KNOWN_GAPS, (
                        f"{entry.name}: {param_key(param)} was exported by FileMaker as "
                        f"{key!r} but reached no param — the value was dropped")
                    gaps_seen.add(entry.name)
                    continue
                assert want in got, (
                    f"{entry.name}: {key!r} belongs to {param_key(param)} "
                    f"(<{want}>) but was placed under {sorted(got)}")
                checked += 1

    # a floor, not an exact count: it catches a fixture that lost its steps
    assert checked >= 90, f"only {checked} calc placements checked — fixture shrank?"
    assert gaps_seen == _PLACEMENT_KNOWN_GAPS, (
        "the known-gap list no longer matches reality: "
        f"still dropping {sorted(gaps_seen)}, listed {sorted(_PLACEMENT_KNOWN_GAPS)}")


def test_saxml_unsupported_fixtures_fail_loud():
    """A SaXML shape the reader cannot place must be COUNTED, never guessed at.

    ``agent/fixtures/converter/saxml_unsupported/`` holds real FileMaker exports
    carrying a value the reader cannot attach to any catalog param, or lacking one
    a catalog param needs. Three shapes:

    *A boolean with no param to land on.* ``Revert Transaction``'s Condition / Error
    Code are presence flags for its optional calcs.

    *A calculation no address accounts for.* ``Generate Response from Model`` exports
    its Web Viewer call's parameter list as calcs under ``LLMWebScript``, and the
    catalog models only that call's object name and function name — the arguments
    themselves have no param, so there is nowhere to put them.

    *A value the export does not carry.* ``Print Setup`` with a stored page format
    exports its orientation, scale and paper size but not its printable area or
    margins, which the catalog's PageFormat needs.

    Before the reader refused, each of these silently produced a plausible
    ``<Elem state="…"/>`` or ``<Calculation>`` carrying a value that means something
    else entirely. They are kept OUT of ``saxml/`` — that corpus asserts zero
    unsupported — and pinned here instead, the same way the reader's other
    missing-decoder steps are left uncommitted rather than frozen wrong.
    """
    names = sorted(n for n in os.listdir(_SAXML_UNSUPPORTED_DIR) if n.endswith(".xml"))
    assert names, "no unsupported SaXML fixtures found"
    for name in names:
        stats = {"unknown": 0, "unsupported": 0}
        out = fm_xml_to_snippet.translate_script(
            os.path.join(_SAXML_UNSUPPORTED_DIR, name), stats)
        assert stats["unsupported"] == 1, f"{name}: expected 1 unsupported, got {stats}"
        assert stats["unknown"] == 0, f"{name}: unexpected uncatalogued step"
        # Fail loud means a marked placeholder, not silently-wrong XML. The
        # refusal reason takes one of three genuine forms: an unclaimed boolean
        # with no param to land on, a calc no address accounts for, or a param
        # the catalog now models (e.g. Generate Response from Model's
        # WebScriptParameters) whose SaXML shape the reader has no decoder for —
        # all three refuse to place a value rather than guess one.
        assert "TODO: unsupported SaXML shape" in out, name
        assert ("unclaimed SaXML booleans" in out
                or "no catalog param addresses" in out
                or "no decoder for" in out), \
            f"{name}: not a refusal to place a value"
        ET.fromstring(out)  # still well-formed


def test_python_xml_to_hr_matches_web_viewer():
    """The Python and TypeScript XML -> HR readers produce identical HR."""
    ts = _load(_TS_XML_TO_HR)
    actual = compute_xml_to_hr()
    assert set(actual) == set(ts), "corpus differs between the Python and TS fixtures"
    diffs = [rel for rel, hr in actual.items() if ts[rel]["hr"] != hr]
    assert not diffs, f"Python and TS XML -> HR diverge on: {diffs}"


# --------------------------------------------------------------------------- #
# Bless (regenerate goldens after a legitimate catalog change)
# --------------------------------------------------------------------------- #

def test_saxml_find_restore_reads_options_bit():
    """The find steps' Restore comes from the SaXML ``<Options>`` bit, never a default.

    FileMaker writes no ``<Parameter>`` for it: a ``Perform Find [ ]`` and a
    ``Perform Find [ Restore ]`` whose stored request set is empty export the same
    childless step and differ only in ``<Options>`` (0 vs 33554432). Restore read as
    On for every Perform Find without a request set turned a plain find into one that
    restores (FileMaker draws the pasted step ``Perform Find [ Restore ]``).
    """
    def restore(name, step_id, options, body=""):
        step = ET.fromstring(
            f'<Step index="0" id="{step_id}" name="{name}" enable="True">'
            f'<UUID>00000000-0000-0000-0000-000000000000</UUID><OwnerID/>'
            f'<Options>{options}</Options>{body}</Step>')
        xml = fm_xml_to_snippet.tx_engine(step, {"unknown": 0, "unsupported": 0})
        state = ET.fromstring(xml.split("-->")[-1]).find("Restore")
        return None if state is None else state.get("state")

    assert restore("Perform Find", 28, 0) == "False"
    assert restore("Perform Find", 28, 33554432) == "True"
    pause = ('<ParameterValues membercount="1"><Parameter type="Boolean">'
             '<Boolean type="Pause" id="16777216" value="True"/></Parameter></ParameterValues>')
    assert restore("Enter Find Mode", 22, 16777216, pause) == "False"
    assert restore("Constrain Found Set", 126, 0) == "False"


def test_saxml_skip_auto_enter_reads_nested_boolean():
    """Replace Field Contents' ``Skip auto-enter options`` comes from the SaXML boolean.

    FileMaker exports the option as ``<Boolean type="Skip auto-enter options">`` inside
    the replace ``<List>``, True exactly when the step stores ``<Restore state="True"/>``
    and ``PerformAutoEnter="False"`` (the state it draws the token for). The fixture is
    FileMaker Pro 26.0.3's own export of every Restore / PerformAutoEnter combination
    in each With mode. Ignoring the boolean converted every step with Restore False, so
    a pasted step performed the auto-enter options the original skips.
    """
    path = os.path.join(_FIXTURES, "saxml_flag_booleans",
                        "replace-field-contents-skip-auto-enter-fm26.xml")
    root = ET.parse(path).getroot()
    case = None
    seen = 0
    for step in root.findall("ObjectList/Step"):
        if step.get("name") == "# (comment)":
            case = step.find(".//Comment").get("value").removeprefix("case ")
            continue
        with_mode = {"calc": "Calculation", "ser": "SerialNumbers",
                     "cur": "CurrentContents"}[case.split("-")[0]]
        skip = "-R1-P0" in case
        stats = {"unknown": 0, "unsupported": 0}
        emitted = fm_xml_to_snippet.tx_engine(step, stats)
        assert stats == {"unknown": 0, "unsupported": 0}, case
        out = ET.fromstring(emitted.split("-->")[-1])
        assert out.find("With").get("value") == with_mode, case
        # Restore True with PerformAutoEnter True exports the boolean False and
        # draws the same line as Restore False; it reads back as that.
        assert out.find("Restore").get("state") == ("True" if skip else "False"), case
        if skip:
            assert out.find("SerialNumbers").get("PerformAutoEnter") == "False", case
        hr = "\n".join(snippet_to_hr('<fmxmlsnippet type="FMObjectList">'
                                      + ET.tostring(out, encoding="unicode") + "</fmxmlsnippet>"))
        assert ("Skip auto-enter options" in hr) == skip, (case, hr)
        seen += 1
    assert seen == 12

    # Without the boolean the shape is not the measured one: refused, never read as off.
    step = root.find("ObjectList/Step[@name='Replace Field Contents']")
    lst = step.find(".//Parameter[@type='replace']/List")
    lst.remove(lst.find("Boolean"))
    stats = {"unknown": 0, "unsupported": 0}
    fm_xml_to_snippet.tx_engine(step, stats)
    assert stats["unsupported"] == 1


def test_saxml_serial_entry_options_read_into_serial_numbers():
    """Replace Field Contents' serial-number entry options come from the SaXML.

    In Serial numbers mode FileMaker exports ``<List name="Entry option values" value>``
    (UseEntryOptions) and ``<Boolean type="Update Entry Options" value>``
    (UpdateEntryOptions) inside the replace ``<List>``; with UseEntryOptions False
    that list also holds ``<Initial value>`` and ``<increment value>``. Ignoring them
    converted every step with the catalog defaults, so a pasted step numbered
    records differently from the original while drawing the same line.
    """
    path = os.path.join(_FIXTURES, "saxml_flag_booleans",
                        "replace-field-contents-skip-auto-enter-fm26.xml")
    root = ET.parse(path).getroot()
    defaults = {"UseEntryOptions": "False", "UpdateEntryOptions": "False",
                "InitialValue": "", "increment": "0"}
    want = {
        "ser-R1-P0-use": {**defaults, "UseEntryOptions": "True"},
        "ser-R0-P1-use": {**defaults, "UseEntryOptions": "True"},
        "ser-R1-P1-use": {**defaults, "UseEntryOptions": "True"},
        "ser-R0-P0-use": {**defaults, "UseEntryOptions": "True"},
        "ser-R1-P0-upd": {**defaults, "UpdateEntryOptions": "True"},
    }

    def serial(step):
        stats = {"unknown": 0, "unsupported": 0}
        emitted = fm_xml_to_snippet.tx_engine(step, stats)
        assert stats == {"unknown": 0, "unsupported": 0}
        sn = ET.fromstring(emitted.split("-->")[-1]).find("SerialNumbers")
        return {k: sn.get(k) for k in defaults}

    case = None
    seen = 0
    upd_step = None
    for step in root.findall("ObjectList/Step"):
        if step.get("name") == "# (comment)":
            case = step.find(".//Comment").get("value").removeprefix("case ")
            continue
        assert serial(step) == want.get(case, defaults), case
        if case == "ser-R1-P0-upd":
            upd_step = step
        seen += 1
    assert seen == 12

    # A custom serial start and increment (UseEntryOptions False), in the measured
    # shape with the values filled in; a comma or quote in the start value survives.
    lst = upd_step.find(".//Parameter[@type='replace']/List")
    entry = lst.find("List[@name='Entry option values']")
    for initial, inc, upd in (("1000", "5", "False"), ("INV0001", "10", "True"),
                              ("A,1", "2", "False"), ('say "x"', "1", "False")):
        entry.find("Initial").set("value", initial)
        entry.find("increment").set("value", inc)
        lst.find("Boolean[@type='Update Entry Options']").set("value", upd)
        assert serial(upd_step) == {"UseEntryOptions": "False", "UpdateEntryOptions": upd,
                                    "InitialValue": initial, "increment": inc}


def _bless():
    for path, data in (
        (_XML_TO_HR, compute_xml_to_hr()),
        (_SAXML_TO_SNIPPET, compute_saxml_to_snippet()),
    ):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        print(f"blessed {os.path.relpath(path, _REPO)}")


if __name__ == "__main__":
    import sys

    if "--bless" in sys.argv:
        _bless()
    else:
        print("run via: uvx pytest agent/scripts/test_converter_conformance.py")
        print("or regenerate goldens with: --bless")
