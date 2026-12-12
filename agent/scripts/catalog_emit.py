#!/usr/bin/env python3
"""catalog_emit.py — the shared catalog grammar engine, values→XML direction (P6.4).

A faithful Python port of the reference converter's HR→fmxmlsnippet emit path (its
HR-param matcher, its step orchestrator and every per-type emit helper), and a
line-for-line counterpart of the shipped TS ``webviewer/src/converter/catalog-emit.ts``
(P6.3). Both are kept deliberately parallel so a facet added to one port is obviously
missing from the other (the plan's "Python↔TS structural parity" risk).

**Caveat to that parallelism — ``convert_step_with_catalog`` has TWO callers here and
one in the reference.** The reference converter's function is HR→XML only; this one is
also the emitter for the SaXML→snippet path (``saxml_read.read_saxml_step`` builds
``values[]`` from a SaXML ``<Step>`` and feeds it straight in). So a facet ported from
the reference inherits a question the reference never has to answer: *is this rule
derived from HR semantics that the SaXML input never went through?* Where it is, the
rule must only fill a slot the caller left EMPTY, never override one. The
governed-visibility derive below is written that way — an unconditional override would
discard the gate value a SaXML decoder had read from the source (Export Records seeds
its own ``Restore``).

Two public entry points:

  * ``match_param_values(entry, hr_params)`` — parse an HR bracket line's params into
    the per-catalog-param ``values[]`` token array (two-phase: pass 1 flags/labels,
    pass 2 positional). Used to *gate* the emitter against the committed
    ``hr-to-xml.json`` reference fixtures (the same 213/213 oracle the TS port uses),
    since the reference converter has no SaXML direction to grade against.
  * ``convert_step_with_catalog(entry, disabled, values, resolver)`` — emit the step's
    fmxmlsnippet XML in **catalog param order** from a ``values[]`` array (one token per
    catalog param). This is the shared emitter the P6.4 SaXML reader feeds directly
    (SaXML → values[] → this), so the same proven emit grammar serves both the
    HR→XML gate and SaXML→snippet conversion.

The ``values[]`` array *is* the OSS's made-explicit form of the reference's inline
value threading (the reference threads values inline with no struct; this names
them). Object
references resolve through an injected ``IdResolver`` — an empty resolver yields the
``id="0"`` name-only refs the fixtures use, while the SaXML path seeds the resolver from
the source's own IDs so real IDs are preserved.

Stdlib only; no venv. Reads the untyped facet tail from ``StepParam.raw`` (same design
as ``catalog_grammar.py``). Control-flow steps are NOT emitted here — they stay
hand-coded in the SaXML converter (the sanctioned exception).
"""

from __future__ import annotations

import warnings
from typing import Any, Protocol

from calc_literal import (
    CALC_CLOSE_BRACKETS,
    CALC_CLOSE_PARENS,
    CALC_OPEN_BRACKETS,
    CALC_OPEN_PARENS,
    decode_whole_calc_literal,
    hr_bracket_depth_delta,
    hr_calc_opaque_span_at,
    reads_as_quoted_literal_text,
)
from catalog_grammar import (
    FIELD_MISSING_SENTINEL,
    TABLE_MISSING_SENTINEL,
    CatalogEntry,
    StepParam,
    _group_quote_value,
    _group_unquote_value,
    candidate_hr_labels,
    closed_vocab_enum,
    reads_as_field_token,
    shape_discriminated_field,
    governing_discriminator_for,
    hr_param_order,
    is_driven_discriminator,
    is_governing_discriminator,
    field_fixed_default,
    resolve_bool_option,
    split_field_entry_suffix,
    param_key,
    positional_token_fits_param,
    projection_owner,
    renders_bare_in_hr,
    resolve_mirror_source,
    resolve_mirror_sibling,
    shape_routed_values,
    value_reveals_companion,
)

# The unit-separator used to pack a bitmaskGroup's two HR tokens (style + controls)
# into one values[] slot, mirroring the TS port's '\x1e'.
_US = "\x1e"


# ---------------------------------------------------------------------------
# Reference resolver interface (mirror of the TS IdResolver)
# ---------------------------------------------------------------------------
class IdResolver(Protocol):
    """Resolve object-reference names to (id, name) — the emit injection point.

    ``resolve_field`` takes a ``Table::Field`` (or bare) string and returns
    ``(table, field_id, field_name)``. An empty-context resolver returns id 0 with
    the name passed through (matching how the reference fixtures were generated); the
    SaXML path supplies a resolver seeded from the source's own IDs.
    """

    def resolve_layout(self, name: str) -> tuple[int, str]: ...
    def resolve_field(self, table_field: str) -> tuple[str, int, str]: ...
    def resolve_script(self, name: str) -> tuple[int, str]: ...


class EmptyResolver:
    """id=0 name-only resolver — the offline / no-context behaviour the fixtures use."""

    def resolve_layout(self, name: str) -> tuple[int, str]:
        return 0, name

    def resolve_field(self, table_field: str) -> tuple[str, int, str]:
        sep = table_field.find("::")
        if sep < 0:
            return "", 0, table_field
        return table_field[:sep].strip(), 0, table_field[sep + 2 :].strip()

    def resolve_script(self, name: str) -> tuple[int, str]:
        return 0, name


# ---------------------------------------------------------------------------
# Rosters: the target file's objects of one ``rosterKind``
# ---------------------------------------------------------------------------
# A catalog ``reference`` param with ``rosterKind`` names an object FileMaker
# swaps on paste when the file lacks it; with ``refuseUnknownName`` the swap is a
# live default the step then acts on (Truncate Table's <Current Table>: run, it
# empties the current layout's table). A resolver that knows the file's objects
# of a kind offers them through an optional ``roster(kind)`` method; a resolver
# without that method (EmptyResolver, the SaXML reader's) checks nothing, since a
# name read from a file's own export already names one of its objects.
ROSTER_KIND_WORDS = {
    "Table": "base table",
    "CustomMenuSet": "custom menu set",
    "PrivilegeSet": "privilege set",
}

# Names listed in a message before it says how many more there are.
_ROSTER_LIST_CAP = 40


class Roster:
    """The target file's objects of one kind.

    ``complete`` is True when ``names`` holds every object of the kind (a
    solution index read from the file's XML export), False when it holds only
    some (CONTEXT.json lists the tables of the current layout's fields). Only a
    complete roster can show that a name is missing. ``aliases`` maps a
    lower-cased name that is not an object of the kind but stands for one (a
    table occurrence) to that object's name; ``alias_words`` says what such a
    name is."""

    def __init__(self, names, complete: bool, aliases: dict[str, str] | None = None,
                 alias_words: str = ""):
        self.names = sorted(set(names), key=str.lower)
        self.complete = complete
        self.aliases = dict(aliases or {})
        self.alias_words = alias_words


class StepRefused(ValueError):
    """A step that would paste wrong is not emitted; the message says why and what to write."""


class ReferenceRefused(StepRefused):
    """A ``refuseUnknownName`` reference names an object the target file lacks."""


class MenuValueRefused(StepRefused):
    """An ``unknownValueBlanks`` enum's value is not one of its ``enumValues``."""


def _enum_value_label(param, value: str) -> str:
    label = param.hr_enum_values.get(value, "")
    return label or value


def menu_value_choices(param) -> str:
    """An ``unknownValueBlanks`` enum's choices: each display label with its XML value."""
    out = []
    for v in _raw_str_arr(param.raw, "enumValues"):
        label = _enum_value_label(param, v)
        out.append(f"{label} (XML {v})" if label != v else v)
    return ", ".join(out)


def check_menu_value(step: str, param, value: str) -> None:
    """Refuse an XML value FileMaker would draw as a blank menu.

    For a param the catalog marks ``unknownValueBlanks`` (Loop's ``FlushType``, the
    ``DataSourceType`` of Read from Data File and Write to Data File) FileMaker does not
    coerce a value outside ``enumValues`` to one of its choices: it draws the menu
    blank, and copying that step out of the Script Workspace crashes FileMaker
    (FileMaker Pro 26.0.3). The match is exact; an HR token has already been mapped to
    its XML value (``Minimum`` and ``min`` to ``Min``), so what is left is a token that
    names no choice. Raises MenuValueRefused."""
    if not param.raw.get("unknownValueBlanks") or param.type != "enum" or param.enum_style == "text":
        return
    allowed = _raw_str_arr(param.raw, "enumValues")
    if not allowed or value in allowed:
        return
    element, attr = param.xml_element, param.xml_attr or "value"
    raise MenuValueRefused(
        f'{step}: {param.hr_label or element} "{value}" (XML <{element} {attr}="{value}"/>) '
        "is not a choice FileMaker has. FileMaker would paste it as an empty menu, and copying "
        f"that step crashes FileMaker, so the step was not converted. Use one of: "
        f"{menu_value_choices(param)}."
    )


def _roster_message(step: str, kind: str, name: str, roster: Roster | None,
                    builtins: list[str], refused: bool) -> str:
    words = ROSTER_KIND_WORDS.get(kind, kind)
    swap = " or ".join(builtins) if builtins else "another " + words
    alias = roster.aliases.get(name.lower()) if roster else None
    hint = (f' "{name}" is a {roster.alias_words} of {words} "{alias}".'
            if alias and roster and roster.alias_words else "")
    if refused:
        shown = roster.names[:_ROSTER_LIST_CAP]
        more = len(roster.names) - len(shown)
        listed = ", ".join(f'"{n}"' for n in shown) + (f", and {more} more" if more > 0 else "")
        return (f'{step}: "{name}" is not a {words} in this file. FileMaker would paste it '
                f"as {swap}, which the step then acts on.{hint} The {words}s in this file: "
                f"{listed or '(none)'}.")
    why = "only some of them are known" if roster else "they are not known"
    return (f'{step}: "{name}" could not be checked against the {words}s in this file '
            f"({why}). If the file has no such {words}, FileMaker pastes it as {swap}, "
            f"which the step then acts on.{hint}")


def check_roster_name(resolver, step: str, param, name: str) -> str:
    """Check a ``rosterKind`` reference's name against the resolver's roster.

    Returns the name to emit (the file's spelling when the roster holds it, as
    FileMaker matches case-insensitively). A name the roster cannot vouch for
    warns; with ``refuseUnknownName`` and a complete roster that lacks it, raises
    ReferenceRefused instead. A resolver with no ``roster`` method checks nothing."""
    kind = _raw_str(param.raw, "rosterKind")
    lookup = getattr(resolver, "roster", None)
    if not kind or lookup is None:
        return name
    roster = lookup(kind)
    if roster is not None:
        for known in roster.names:
            if _ci_equals(known, name):
                return known
    builtins = [v for v in param.hr_enum_values.values() if v]
    refuse = bool(param.raw.get("refuseUnknownName"))
    if refuse and roster is not None and roster.complete:
        raise ReferenceRefused(_roster_message(step, kind, name, roster, builtins, True))
    if refuse or roster is not None:
        warnings.warn(_roster_message(step, kind, name, roster, builtins, False), stacklevel=3)
    return name


class RosterResolver(EmptyResolver):
    """EmptyResolver plus the target file's rosters, keyed by ``rosterKind``."""

    def __init__(self, rosters: dict[str, Roster] | None = None):
        self._rosters = dict(rosters or {})

    def roster(self, kind: str) -> Roster | None:
        return self._rosters.get(kind)


def base_table_roster(context: dict | None = None,
                      table_occurrences: list[list[str]] | None = None) -> Roster | None:
    """The ``Table`` roster from what the agent has about the file.

    ``table_occurrences`` are the rows of the solution's
    ``agent/context/<solution>/table_occurrences.index`` (TOName|TOID|
    BaseTableName|...), written from the whole file's XML export: complete.
    ``context`` is CONTEXT.json, whose ``tables`` cover only the table
    occurrences of the current layout's fields: partial. Both together give the
    names; either gives the table occurrence aliases. None when neither has any."""
    names: list[str] = []
    aliases: dict[str, str] = {}
    complete = False
    for row in table_occurrences or []:
        if len(row) >= 3 and row[2].strip():
            names.append(row[2].strip())
            aliases[row[0].strip().lower()] = row[2].strip()
            complete = True
    for key, info in ((context or {}).get("tables") or {}).items():
        base = str(info.get("base_table") or "").strip()
        if base:
            names.append(base)
            aliases[str(info.get("to") or key).strip().lower()] = base
    if not names:
        return None
    lower = {n.lower() for n in names}
    aliases = {k: v for k, v in aliases.items() if k not in lower}
    return Roster(names, complete, aliases, "table occurrence")


# ---------------------------------------------------------------------------
# String helpers — ported to match the reference exactly (trim strips only
# spaces/tabs, not newlines, so multi-line calcs survive).
# ---------------------------------------------------------------------------
def _trim(s: str) -> str:
    return s.strip(" \t")


def _trim_piece(s: str) -> str:
    """Trim a split piece: a line comment ends at a line break, so a piece can end
    with the break XML->HR wrote after it (``calc_literal.hr_sep``); it is not part
    of the value."""
    return s.strip(" \t\r\n")


def _ci_equals(a: str, b: str) -> bool:
    return a.lower() == b.lower()


def _starts_with_ci(s: str, prefix: str) -> bool:
    return s[: len(prefix)].lower() == prefix.lower()


def _split_element_attr(xml_element: str) -> tuple[bool, str, str]:
    """G11 'Elem/@attr' notation → (True, 'Elem', 'attr'); else (False, '', '')."""
    pos = xml_element.find("/@")
    if pos == -1:
        return False, "", ""
    return True, xml_element[:pos], xml_element[pos + 2 :]


def esc_xml(s: str) -> str:
    """Escape & < > " and write a carriage return as ``&#13;``, as FileMaker does.

    XML parsing turns a raw CR into LF, and FileMaker stores CR and LF as different
    characters, so a raw CR in a path list or text param pastes back as LF.
    """
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("\r", "&#13;")
    )


def esc_xml_attr(s: str) -> str:
    """Like esc_xml but numeric-refs whitespace (FM serializes tabs as ``&#9;``)."""
    out = []
    for c in s:
        if c == "&":
            out.append("&amp;")
        elif c == "<":
            out.append("&lt;")
        elif c == ">":
            out.append("&gt;")
        elif c == '"':
            out.append("&quot;")
        elif c == "\t":
            out.append("&#9;")
        elif c == "\n":
            out.append("&#10;")
        elif c == "\r":
            out.append("&#13;")
        else:
            out.append(c)
    return "".join(out)


def cdata(s: str) -> str:
    """Wrap s in a CDATA section, splitting each "]]>" across two sections.

    "]]>" ends a CDATA section, so an unsplit one leaves malformed XML that
    FileMaker refuses to paste; FileMaker joins the sections back into one value.
    """
    return "<![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _split_top_level_commas(s: str) -> list[str]:
    """Split on top-level commas, respecting paren/bracket/brace depth + text literals.

    Used by the parametersList grammar and the attrGroup/repeatGroup body parser,
    whose quoted values are written as calculation literals (``_group_quote_value``).
    A literal or a calculation comment is stepped over whole with the calculation
    grammar (``calc_literal.hr_calc_opaque_span_at``), so a comma inside ``"a\\", b"``,
    ``“c, d”`` or ``/* e, f */`` is content.
    """
    out: list[str] = []
    if not s:
        return out
    cur = ""
    paren = bracket = brace = 0
    i = 0
    n = len(s)
    while i < n:
        lit = hr_calc_opaque_span_at(s, i, ",")
        if lit:
            cur += s[i : i + lit]
            i += lit
            continue
        c = s[i]
        # Every form FileMaker reads as a parenthesis or bracket counts
        # (``Left （ "abc" , 2 ）`` is one item).
        if c in CALC_OPEN_PARENS:
            paren += 1
        elif c in CALC_CLOSE_PARENS:
            if paren > 0:
                paren -= 1
        elif c in CALC_OPEN_BRACKETS:
            bracket += 1
        elif c in CALC_CLOSE_BRACKETS:
            if bracket > 0:
                bracket -= 1
        elif c == "{":
            brace += 1
        elif c == "}" and brace > 0:
            brace -= 1
        if c == "," and paren == 0 and bracket == 0 and brace == 0:
            item = _trim_piece(cur)
            if item:
                out.append(item)
            cur = ""
            i += 1
            continue
        cur += c
        i += 1
    tail = _trim_piece(cur)
    if tail:
        out.append(tail)
    return out


def _split_on_delim(s: str, delim: str, calc_literals: bool) -> list[str]:
    """Split ``s`` on every top-level occurrence of multi-char ``delim``.

    A delimiter inside a quoted region is kept. With ``calc_literals`` the region is a
    calculation text literal or comment (the repeatGroup entries, whose values are calculations
    or ``_group_quote_value``-quoted text); without it a straight ``"`` toggles a
    find-request phrase (the findRequests rows and criteria: find text is not a
    calculation, and ``"`` is FileMaker's match-phrase operator there).
    """
    out: list[str] = []
    if not delim:
        out.append(s)
        return out
    start = 0
    in_quote = False
    i = 0
    dn = len(delim)
    n = len(s)
    while i + dn <= n:
        if calc_literals:
            lit = hr_calc_opaque_span_at(s, i, delim.strip(" ")[:1] or delim[0])
            if lit:
                i += lit
                continue
        elif s[i] == '"':
            in_quote = not in_quote
            i += 1
            continue
        if not in_quote and s[i : i + dn] == delim:
            piece = _trim_piece(s[start:i])
            if piece:
                out.append(piece)
            i += dn
            start = i
            continue
        i += 1
    tail = _trim_piece(s[start:])
    if tail:
        out.append(tail)
    return out


def _split_list_entries(s: str) -> list[str]:
    """Split a fieldList body on top-level commas, PRESERVING empty entries.

    Text literals and comments are stepped over whole, as in ``_split_top_level_commas``.
    """
    out: list[str] = []
    if not _trim_piece(s):
        return out
    cur = ""
    paren = bracket = brace = 0
    i = 0
    n = len(s)
    while i < n:
        lit = hr_calc_opaque_span_at(s, i, ",")
        if lit:
            cur += s[i : i + lit]
            i += lit
            continue
        c = s[i]
        # Every form FileMaker reads as a parenthesis or bracket counts
        # (``Left （ "abc" , 2 ）`` is one item).
        if c in CALC_OPEN_PARENS:
            paren += 1
        elif c in CALC_CLOSE_PARENS:
            if paren > 0:
                paren -= 1
        elif c in CALC_OPEN_BRACKETS:
            bracket += 1
        elif c in CALC_CLOSE_BRACKETS:
            if bracket > 0:
                bracket -= 1
        elif c == "{":
            brace += 1
        elif c == "}" and brace > 0:
            brace -= 1
        if c == "," and paren == 0 and bracket == 0 and brace == 0:
            out.append(_trim_piece(cur))
            cur = ""
            i += 1
            continue
        cur += c
        i += 1
    out.append(_trim_piece(cur))
    return out


def _split_path(path: str) -> list[str]:
    return [seg for seg in (path or "").split("/") if seg]


def _unquote(s: str) -> str:
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    return s


def _lower_key(k: str) -> str:
    return k.lower()


def _strip_parens(s: str) -> str:
    t = _trim(s)
    if len(t) >= 2 and t.startswith("(") and t.endswith(")"):
        return _trim(t[1:-1])
    return t


def _is_variable(s: str) -> bool:
    t = s.lstrip(" \t")
    return len(t) > 0 and t[0] == "$"


def _parse_field_repetition(ref: str) -> tuple[str, int]:
    """Split a trailing ``[N]`` repetition subscript off a field/variable ref.

    ``Invoices::Notes[2]`` -> (``Invoices::Notes``, 2); ``$rep[3]`` -> (``$rep``, 3).
    Only a positive integer subscript at the very end counts, with something
    before it; anything else (no subscript, ``[]``, ``[0]``, ``[$i]``) returns the
    ref unchanged and 0. FileMaker repetitions are 1-based.
    """
    if len(ref) < 3 or ref[-1] != "]":
        return ref, 0
    open_idx = ref.rfind("[")
    if open_idx <= 0 or open_idx + 1 == len(ref) - 1:
        return ref, 0
    digits = ref[open_idx + 1 : -1]
    if not digits.isascii() or not digits.isdigit() or len(digits) > 7:
        return ref, 0
    rep = int(digits)
    if rep < 1 or rep > 1000000:
        return ref, 0
    return ref[:open_idx], rep


def _parse_field_subscript(ref: str) -> tuple[str, int, str]:
    """Split a trailing repetition subscript that may be a literal OR a calculation.

    ``T::F[2]`` -> (``T::F``, 2, ``""``); ``T::F[$i + 1]`` -> (``T::F``, 0, ``$i + 1``).
    The subscript opens at the first ``[`` and must close, bracket-balanced (text
    literals and comments are opaque), on the last character; the calc is trimmed
    (XML->HR writes a line break before the closing ``]`` after a ``//`` comment).
    A digits-only subscript is the literal form with ``_parse_field_repetition``'s
    rules. Anything else returns (ref, 0, "").
    """
    if len(ref) < 3 or ref[-1] != "]":
        return ref, 0, ""
    open_idx = ref.find("[")
    if open_idx <= 0:
        return ref, 0, ""
    depth = 0
    close = -1
    i = open_idx
    while i < len(ref):
        span = hr_calc_opaque_span_at(ref, i)
        if span:
            i += span
            continue
        # The subscript's own ``[ ]`` are ASCII; the calculation inside may use
        # ``［ ］`` too.
        delta = hr_bracket_depth_delta(ref, i, depth)
        depth += delta
        if delta < 0 and depth == 0:
            close = i
            break
        i += 1
    if close != len(ref) - 1:
        return ref, 0, ""
    inner = ref[open_idx + 1 : close].strip(" \t\r\n")
    if not inner:
        return ref, 0, ""
    if inner.isascii() and inner.isdigit():
        bare, rep = _parse_field_repetition(ref[:open_idx] + "[" + inner + "]")
        return bare, rep, ""
    return ref[:open_idx], 0, inner


def _repetition_attr(rep: int, calc: str = "") -> str:
    """FileMaker's ``repetition`` attribute: ``"0"`` for the calculated form, else
    ``"N"`` written only for N > 1."""
    if calc:
        return ' repetition="0"'
    return ' repetition="' + str(rep) + '"' if rep > 1 else ""


def _repetition_calc_sibling(calc: str, indent: str) -> str:
    """FileMaker's calculated-repetition sibling, written right after the ``<Field>``
    it subscripts: ``<Repetition><Calculation>`` (measured, FileMaker Pro 26.0.2:
    Set Field, Go to Field, Insert Text field and variable targets)."""
    if not calc:
        return ""
    return (
        "\n" + indent + "<Repetition>\n"
        + indent + "  <Calculation>" + cdata(calc) + "</Calculation>\n"
        + indent + "</Repetition>"
    )


def _resolve_field(resolver: IdResolver, ref: str) -> tuple[str, int, str]:
    """Resolve ``Table::Field``; FileMaker's ``Table::<Field Missing>`` (a table
    with no field) reads back to its stored form, id 0 and an empty name, never a
    field literally named ``<Field Missing>``, and its ``<Table Missing>`` (no
    table, no field) to the empty reference."""
    if _trim(ref) == TABLE_MISSING_SENTINEL:
        return "", 0, ""
    sep = ref.find("::")
    if sep >= 0 and _trim(ref[sep + 2 :]) == FIELD_MISSING_SENTINEL:
        return _trim(ref[:sep]), 0, ""
    return resolver.resolve_field(ref)


def _field_ref_xml(
    resolver: IdResolver,
    ref: str,
    extra_attrs: str = "",
    indent: str = "    ",
    allow_calc: bool = True,
) -> str:
    """``<Field table id [repetition] name/>`` for a ``Table::Field[N]`` ref, in
    FileMaker's attribute order, plus the ``<Repetition>`` sibling for a calculated
    ``Table::Field[calc]``. The subscript is stripped before name resolution. Group
    children (``allow_calc=False``) have no calculated form in FileMaker, whose
    input-target dialog takes digits only, so a calculated subscript is dropped."""
    bare, rep, calc = _parse_field_subscript(_trim(ref))
    if not allow_calc:
        calc = ""
    table, fid, fname = _resolve_field(resolver, bare)
    return (
        "<Field"
        + extra_attrs
        + ' table="'
        + esc_xml(table)
        + '" id="'
        + str(fid)
        + '"'
        + _repetition_attr(rep, calc)
        + ' name="'
        + esc_xml(fname)
        + '"/>'
        + _repetition_calc_sibling(calc, indent)
    )


def _variable_field_xml(
    var: str, extra_attrs: str = "", indent: str = "    ", allow_calc: bool = True
) -> str:
    """``<Field [repetition]>$var</Field>`` for a ``$var[N]`` target, plus the
    ``<Repetition>`` sibling for a calculated ``$var[calc]``."""
    bare, rep, calc = _parse_field_subscript(_trim(var))
    if not allow_calc:
        calc = ""
    return (
        "<Field" + extra_attrs + _repetition_attr(rep, calc) + ">" + esc_xml(bare) + "</Field>"
        + _repetition_calc_sibling(calc, indent)
    )


def _unquote_text_value(s: str) -> str:
    """Strip one surrounding quote pair from a free-text HR value: straight
    ``"…"``, curly ``“…”`` or curly single ``‘…’``. A no-op on bare text."""
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    if len(s) >= 2 and ((s[0] == "“" and s[-1] == "”") or (s[0] == "‘" and s[-1] == "’")):
        return s[1:-1]
    return s


def _text_param_value(param, hr_value: str) -> str:
    """The raw XML body for a ``text``/``name`` param's HR token.

    An ``hr_quoted`` param was rendered as one escaped text literal: decode it. A
    token that is not exactly one literal is FileMaker's own unescaped display
    (``“He said “hi”``) or bare text: strip one outer quote pair (a no-op on bare
    text). Any other text param is taken as written, except that a quoted lone
    variable used as a path/target unquotes to the bare ``$`` reference.
    """
    if param.hr_quoted:
        t = _trim(hr_value)
        decoded = decode_whole_calc_literal(t)
        return decoded if decoded is not None else _unquote_text_value(t)
    quoted, bare = _is_quoted_lone_variable(hr_value)
    return bare if quoted else hr_value


def _table_param_value(param, hr_value: str) -> str:
    """The name for a ``tableRef`` / ``tableOccurrence`` / ``reference`` HR token.
    An ``hr_quoted`` one (Save Records as JSONL's ``Table: “Invoices”``, Truncate
    Table's ``Table: “Line Items”``) was rendered as one escaped literal: decode
    it, else strip one quote pair (FileMaker's own unescaped display)."""
    if param.hr_quoted:
        t = _trim(hr_value)
        decoded = decode_whole_calc_literal(t)
        return decoded if decoded is not None else _unquote_text_value(t)
    return _unquote(hr_value)


def _is_quoted_lone_variable(v: str) -> tuple[bool, str]:
    """True when ``v`` (trimmed, one layer of matching quotes stripped) is a single
    variable token; returns the bare variable as the tuple's second element."""
    t = _trim(v)
    lq, rq = "“", "”"
    if len(t) >= 2 and (
        (t.startswith('"') and t.endswith('"')) or (t.startswith(lq) and t.endswith(rq))
    ):
        t = t[1:-1]
    else:
        return False, ""
    if not t or t[0] != "$":
        return False, ""
    if any(ch in " \t\"" for ch in t):
        return False, ""
    return True, t


def _parse_group_kv(body: str) -> dict[str, str]:
    """Parse one group body ("k1=v1, k2=(…)") into a lower-cased key→raw-value map."""
    kv: dict[str, str] = {}
    for item in _split_top_level_commas(body):
        eq = item.find("=")
        if eq == -1:
            kv[_lower_key(_trim(item))] = ""
            continue
        kv[_lower_key(_trim(item[:eq]))] = _trim(item[eq + 1 :])
    return kv


def _default_when_given(f: dict[str, Any], kv: dict[str, str]) -> tuple[str, str]:
    """The (value, sibling key) a field's ``defaultWhenGiven`` names for the first
    sibling ``kv`` holds non-empty; ("", "") when it has none or none is given.

    ``defaultWhenGiven`` is written in the group's own ``key=value, …`` grammar and
    read in catalog order: Import Records' DataType is ``"XML "`` once an XML source
    key is given, since FileMaker drops an XML source whose DataType or XMLType it
    is left to supply."""
    spec = _raw_str(f, "defaultWhenGiven")
    if not spec:
        return "", ""
    for item in _split_top_level_commas(spec):
        eq = item.find("=")
        if eq == -1:
            continue
        key = _trim(item[:eq])
        if _trim(kv.get(_lower_key(key), "")):
            return _group_unquote_value(_trim(item[eq + 1 :])), key
    return "", ""


def default_when_given_conflicts(entry: CatalogEntry, values: list[str]) -> list[str]:
    """One warning per top-level attrGroup attribute the HR sets to a value other
    than its plain default and other than the one its ``defaultWhenGiven`` requires
    for a given sibling: the emit keeps the HR's value, and FileMaker drops the
    sibling."""
    out: list[str] = []
    for pi, p in enumerate(entry.params):
        if pi >= len(values) or p.type != "attrGroup" or p.group_fields or not _trim(values[pi]):
            continue
        kv = _parse_group_kv(values[pi])
        for f in _raw_arr(p.raw, "fields"):
            if _raw_str(f, "kind") != "attr" or not _raw_str(f, "defaultWhenGiven"):
                continue
            raw = kv.get(_lower_key(_raw_str(f, "key")), "")
            if not raw:
                continue
            required, sibling = _default_when_given(f, kv)
            given = _group_unquote_value(raw)
            if not required or given in (required, _raw_str(f, "defaultValue")):
                continue
            group = p.hr_label or p.xml_element
            key = _raw_str(f, "key")
            out.append(
                f'In {entry.name}, {group} gives {sibling}, which needs {key}="{required}", '
                f'not "{given}": FileMaker drops {sibling} otherwise. {key} was written as given.'
            )
    return out


def value_needs_warnings(entry: CatalogEntry, values: list[str]) -> list[str]:
    """One warning per enum ``valueNeeds`` rule whose value the step holds while
    the HR gives no value for the named sibling. For a sibling group FileMaker
    keeps the step and holds nothing for the value (Import Records' or Convert
    File's XMLSource with no Profile keeps no XML source); any other sibling is
    written at its default, which the warning names (Go to Portal Row By
    calculation with no ``With dialog`` asks the user for the row)."""
    out: list[str] = []

    def given(i: int) -> str:
        return _trim(values[i]) if i < len(values) else ""

    for pi, p in enumerate(entry.params):
        needs = _raw_arr(p.raw, "valueNeeds")
        if not needs:
            continue
        xml_value = _resolve_enum_xml_value(p, given(pi)) if given(pi) else (p.default_value or "")
        for need in needs:
            if not any(_ci_equals(v, xml_value) for v in _raw_str_arr(need, "values")):
                continue
            gi = next((i for i, q in enumerate(entry.params)
                       if param_key(q) == _raw_str(need, "param")), None)
            # A rule naming no sibling never warns; a test checks the shipped catalog.
            if gi is None or given(gi):
                continue
            g = entry.params[gi]
            label = g.hr_label or g.xml_element
            if g.type == "attrGroup":
                out.append(
                    f"In {entry.name}, {xml_value} needs a {label}: without one FileMaker keeps "
                    f"the step but holds no {xml_value}. Write the {label} that {xml_value} needs."
                )
                continue
            # Any other sibling still emits its catalog default, FileMaker's own
            # for a new step, which can do what the author did not mean (Go to
            # Portal Row's By calculation dialog holds an automated run).
            out.append(
                f"In {entry.name}, {xml_value} reads {label}, which the HR leaves out: it is "
                f"written as FileMaker's default for a new step, {label}: {_hr_default_token(g)}. "
                f"Write {label}: to choose it."
            )
    return out


def _hr_default_token(p: StepParam) -> str:
    """The HR token of a param's catalog default: On/Off for a labeled boolean
    (``invertedHr`` flips it), an enum value's display label, else the raw default."""
    default = p.default_value or ""
    if p.type == "boolean":
        return "On" if _ci_equals(default, "True") != bool(p.inverted_hr) else "Off"
    if p.type == "enum" and p.hr_enum_values.get(default):
        return p.hr_enum_values[default]
    return default


# ---------------------------------------------------------------------------
# Raw-facet accessors (the untyped tail on StepParam.raw)
# ---------------------------------------------------------------------------
def _raw_str(r: dict[str, Any], k: str) -> str:
    v = r.get(k)
    return v if isinstance(v, str) else ""


def _raw_bool(r: dict[str, Any], k: str) -> bool:
    return r.get(k) is True


def _raw_num(r: dict[str, Any], k: str) -> int:
    v = r.get(k)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _raw_arr(r: dict[str, Any], k: str) -> list[dict[str, Any]]:
    v = r.get(k)
    return v if isinstance(v, list) else []


def _raw_str_arr(r: dict[str, Any], k: str) -> list[str]:
    v = r.get(k)
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


# ---------------------------------------------------------------------------
# Table resolution — the resolver has no resolve_table; offline a name resolves to
# id 0 name-passthrough, matching the reference's empty-context behaviour.
# ---------------------------------------------------------------------------
def _resolve_table(name: str) -> tuple[int, str]:
    return 0, name


# ---------------------------------------------------------------------------
# Value resolvers (HR token → XML value)
# ---------------------------------------------------------------------------
def _resolve_enum_xml_value(param: StepParam, hr_value: str) -> str:
    enum_values = _raw_str_arr(param.raw, "enumValues")
    if param.flag_style:
        flagged = hr_value == "True" or (
            hr_value != "" and bool(param.hr_label) and _ci_equals(hr_value, param.hr_label)
        )
        if flagged:
            for v in enum_values:
                if v != (param.default_value or ""):
                    return v
        return param.default_value or ""
    # Reverse the hrEnumValues map (FM-friendly HR token → raw XML value). std::map
    # iterates keys ascending; sort to match on a (rare) shared-label collision.
    if param.hr_enum_values and hr_value != "":
        for k in sorted(param.hr_enum_values.keys()):
            label = param.hr_enum_values[k]
            if label and _ci_equals(label, hr_value):
                return k
    # A token matches a declared value case-insensitively, so write FileMaker's own
    # spelling: FileMaker reads the type case-sensitively and stores a differently
    # cased one as its default, silently (Send Mail ``smtpencryptiontls`` was stored
    # as SMTPEncryptionNone; FM 26.1.1).
    for v in enum_values:
        if _ci_equals(v, hr_value):
            return v
    return (param.default_value or "") if hr_value == "" else hr_value


def _fm_line_drawn_empty_read(param: StepParam, value: str) -> str:
    """A value read off FileMaker's own line for ``param``, with what FileMaker draws
    for an empty one read back as empty: the param's ``fmLineEmptyAs`` placeholder
    (Perform JavaScript in Web Viewer's ``Object Name: <Active Object>``, Save a Copy
    as XML's ``Destination file: <unknown>``, Perform Script's ``<unknown>``), and the
    label alone of an ``fmLineDrawEmpty`` field as the empty reference FileMaker
    stores (Fine-Tune Model's ``Completion Field:``). Any other value is returned as
    is. Mirrors the reference converter."""
    v = _trim(value)
    as_ = param.raw.get("fmLineEmptyAs")
    as_ = _trim(as_) if isinstance(as_, str) else ""
    # A plain text value can hold the placeholder itself (Trigger Claris Connect
    # Flow stores ``<unknown>`` as its Flow on insert), so only a calculation, a
    # script or a path FileMaker draws by file name reads it as empty.
    placeholder_is_empty = param.type in ("calculation", "namedCalc", "script") or (
        param.type in ("text", "name") and _raw_bool(param.raw, "fmLineFileName")
    )
    if as_ and placeholder_is_empty and v == as_:
        return ""
    # An enum's placeholder (Go to List of Records ``Animation: None``, where
    # FileMaker writes no element) reads as no value unless it spells one of the
    # enum's own values.
    if as_ and param.type == "enum" and _ci_equals(v, as_):
        names = _raw_str_arr(param.raw, "enumValues") + list(param.hr_enum_values.values())
        if not any(n and _ci_equals(v, n) for n in names):
            return ""
    if not v and _raw_bool(param.raw, "fmLineDrawEmpty") and param.type in ("field", "fieldOrVariable"):
        return TABLE_MISSING_SENTINEL
    return value


def _fm_line_group_body_read(param: StepParam, value: str) -> str:
    """An attrGroup body as FileMaker's own line draws it, read back into the
    converter's ``key=value`` body. FileMaker draws only the group's
    ``fmLineDraw`` fields, bare (Send Mail ``To: $to``), so a body none of whose
    items names one of the group's keys is that drawing. Only a group with exactly
    one drawn field, drawn whole (``fmLineDraw: value``), reads back: several drawn
    fields are joined by "; " and a fileName drawing is cut, so neither says what
    is stored. Any other body is returned as is (the converter's HR).
    """
    if param.type != "attrGroup" or param.group_fields:
        return value
    fields = _raw_arr(param.raw, "fields")
    drawn = None
    for f in fields:
        how = _raw_str(f, "fmLineDraw")
        if not how:
            continue
        if drawn is not None or how != "value":
            return value
        drawn = f
    v = _trim(value)
    if drawn is None or not v:
        return value
    keys = {_lower_key(_raw_str(f, "key")) for f in fields}
    for item in _split_top_level_commas(v):
        eq = item.find("=")
        if _lower_key(_trim(item if eq < 0 else item[:eq])) in keys:
            return value
    return _raw_str(drawn, "key") + "=" + v


def _flag_text_token_rule(param: StepParam, prefix: str) -> dict[str, Any] | None:
    """The ``fmLineTokenWhen`` entry of a flag whose token is its label (``prefix``,
    ``Label:``) followed by a stored string: an entry with ``textFrom`` naming the
    param itself. None when it has none."""
    for rule in _raw_arr(param.raw, "fmLineTokenWhen"):
        if (_raw_str(rule, "textFrom") and not _raw_str(rule, "field") and _raw_str_arr(rule, "values")
                and _raw_str(rule, "param") == param_key(param)
                and _ci_equals(_trim(_raw_str(rule, "token")), prefix)):
            return rule
    return None


def _fm_line_bare_quoted(p: StepParam) -> bool:
    """A labeled ``hrQuoted`` param FileMaker's own line draws bare and quoted
    (``fmLineLabel`` "", no ``fmLineLead``: Send Mail's attachment ``“a.txt”``).
    The converter's HR finds it by its label; FileMaker's line has no label, so
    the param also reads positionally, in its ``hrSlot``, and only from a token
    that reads as quoted literal text: the quotes are what say the token is this
    param's, so a bare word or a ``Label: value`` option is never taken as it."""
    return (p.raw.get("fmLineLabel") == "" and not _raw_str(p.raw, "fmLineLead")
            and _raw_bool(p.raw, "hrQuoted") and p.type in ("text", "name")
            and not renders_bare_in_hr(p))


def _param_visible_hr(entry: CatalogEntry, values: list[str], param: StepParam) -> bool:
    """HR->XML counterpart of catalog_grammar.param_visible: whether ``param`` passes
    its ``visibleWhen`` gate given the sibling param's resolved value from the parsed
    HR ``values``. An enum sibling's HR token is resolved to its FM XML value
    (so "Custom" -> "Other" is compared against the value the gate lists); any other
    sibling uses its raw HR value; empty falls back to the sibling's default. An
    unresolved gate reference is inert (visible), so a catalog typo degrades to
    always-emit. Symmetric with param_visible so both directions agree."""
    vw = param.visible_when
    if vw is None or not vw.param:
        return True
    for i, q in enumerate(entry.params):
        if param_key(q) != vw.param:
            continue
        raw = values[i] if i < len(values) else ""
        v = _resolve_enum_xml_value(q, raw) if q.type == "enum" else raw
        if v == "":
            v = q.default_value or ""
        return v in vw.values
    return True


def _resolve_bool_state(param: StepParam, hr_value: str) -> str:
    state = param.default_value if param.default_value else "False"
    # A flagStyle boolean's HR presence is its value: the bare label means True and
    # its absence means False. ``defaultValue`` documents FileMaker's fresh-step
    # default; letting it answer for an absent token makes a flag whose default is
    # "True" impossible to turn off from HR (``Copy [ Invoices::Description ]``
    # would select the field's contents). The explicit off token keeps invertedHr
    # and the hrEnumValues map on one path.
    if param.flag_style and hr_value == "":
        hr_value = "Off"
    if hr_value != "":
        lower = hr_value.lower()
        if lower in ("on", "true", "yes"):
            hr_means_true = True
        elif lower in ("off", "false", "no"):
            hr_means_true = False
        else:
            hr_means_true = state == "True"
            for xml_state in sorted(param.hr_enum_values.keys()):
                if param.hr_enum_values[xml_state].lower() == lower:
                    hr_means_true = xml_state == "True"
                    break
        if param.inverted_hr:
            hr_means_true = not hr_means_true
        state = "True" if hr_means_true else "False"
    return state


# ---------------------------------------------------------------------------
# Layout token (self-describing) → LayoutDestination value + <Layout> child XML
# ---------------------------------------------------------------------------
def _strip_resolved_layout_decoration(tok: str) -> tuple[bool, str]:
    """Strip FileMaker's display decoration from a resolved-layout token.

    FM wraps a resolved layout NAME in curly quotes and appends the table
    occurrence: ``“Dashboard” (Admin)``. It renders calculation source text with
    whatever straight quotes the calc itself contains, so a curly-quoted token is
    FM's unambiguous marker for "this is a layout reference". Returns
    ``(was_curly, stripped)``.
    """
    if not tok.startswith("“"):
        return False, tok
    close = tok.rfind("”")
    if close < 1:
        return False, tok
    return True, tok[1:close]


def _looks_like_layout_calculation(tok: str) -> bool:
    """Whether a bare layout token is calculation source text, not a name.

    FileMaker never renders a layout name bare — resolved is curly-quoted,
    unresolved is ``<unknown>`` — so every bare token it emits here is a
    calculation. An agent may reasonably write a bare layout name though, and
    reading that as a calculation would emit a step that evaluates the name. So
    only tokens that cannot be a name are taken as calculations.
    """
    if not tok:
        return False
    if _is_variable(tok):
        return True
    if tok.isdigit():
        return True
    return "(" in tok or "&" in tok


def _layout_ref_element(rid: int, rname: str) -> str:
    """The ``<Layout>`` reference for a resolved or unresolved layout name.

    Always carries an id attribute: FileMaker binds a pasted ``<Layout>`` by its
    exact (case-sensitive) name whenever an id attribute is present, whatever the
    id, but drops a name-only ``<Layout name="X"/>`` to ``<unknown>``
    (``id="0" name=""``). So a name the index lacks is written ``id="0"`` and
    FileMaker binds it on paste when the target file has that layout.
    """
    return '    <Layout id="' + str(rid) + '" name="' + esc_xml(rname) + '"/>'


def _classify_layout_token(hr_value: str) -> tuple[str, str]:
    """A ``layout`` HR token → (LayoutDestination, payload), resolving nothing.

    The payload is the calculation for the two by-calc destinations, the bare
    layout name for SelectedLayout, and empty for ``<unknown>`` and the built-ins.
    The XML→HR printer asks the same question (``layout_token_reads_as``) so it
    drops the ``by name:`` keyword only when the bare calculation reads back as
    itself."""
    tok = _trim(hr_value)
    if _ci_equals(tok, "original layout") or _ci_equals(tok, "<original layout>"):
        return "OriginalLayout", ""
    if _ci_equals(tok, "current layout") or _ci_equals(tok, "<current layout>"):
        return "CurrentLayout", ""
    # FM's rendering of a SelectedLayout whose <Layout> is the empty default.
    if _ci_equals(tok, "<unknown>"):
        return "SelectedLayout", ""
    for kw, dest in (("by name:", "LayoutNameByCalc"), ("by number:", "LayoutNumberByCalc")):
        if _starts_with_ci(tok, kw):
            return dest, _trim(tok[len(kw) :])
    quoted, lone_var = _is_quoted_lone_variable(tok)
    calc = lone_var if quoted else (tok if _is_variable(tok) else "")
    if calc:
        return "LayoutNameByCalc", calc
    # Curly quotes mark a layout REFERENCE; strip them (and the trailing table
    # occurrence) before resolving. Checked before the bare-calculation test so a
    # name carrying calculation-looking punctuation is never mistaken for a calc.
    was_resolved_form, tok = _strip_resolved_layout_decoration(tok)
    if not was_resolved_form and _looks_like_layout_calculation(tok):
        return "LayoutNameByCalc", tok
    return "SelectedLayout", _unquote(tok)


def layout_token_reads_as(token: str, dest: str, payload: str) -> bool:
    """Whether a ``layout`` HR token reads back as exactly this destination and
    payload (calculation text, or layout name for SelectedLayout)."""
    return _classify_layout_token(token) == (dest, payload)


def _resolve_layout_token(hr_value: str, resolver: IdResolver) -> tuple[str, str]:
    dest, payload = _classify_layout_token(hr_value)
    if dest in ("LayoutNameByCalc", "LayoutNumberByCalc"):
        return dest, (
            "    <Layout>\n      <Calculation>"
            + cdata(payload)
            + "</Calculation>\n    </Layout>"
        )
    if dest == "SelectedLayout":
        if _ci_equals(_trim(hr_value), "<unknown>"):
            return dest, '    <Layout id="0" name=""/>'
        return dest, _layout_ref_element(*resolver.resolve_layout(payload))
    return dest, ""


# ---------------------------------------------------------------------------
# Two-phase HR-param matching (parse-HR): pass 1 flags/labels, pass 2 positional.
# ---------------------------------------------------------------------------
def _fm_line_bare_boolean_value(param: StepParam, token: str) -> str:
    """The value a bare token names for an fmLineBare boolean (``On`` / ``Off``,
    or one of its hrEnumValues labels), or "" when it names none of them."""
    t = _trim(token)
    if not t:
        return ""
    for label in param.hr_enum_values.values():
        if label and _ci_equals(t, label):
            return label
    for v in ("On", "Off"):
        if _ci_equals(t, v):
            return v
    return ""


# A FileMaker path list's own location prefixes (`file:a.csv`, `https://...`,
# `image:p.png`). The word before their colon is the path, not a label.
_FM_PATH_PREFIXES = frozenset(
    {
        "file", "filemac", "filewin", "filelinux",
        "image", "imagemac", "imagewin", "imagelinux",
        "movie", "moviemac", "moviewin", "movielinux",
        "http", "https", "ftp", "ftps", "fmnet",
    }
)


def _reads_as_labeled_token(entry: CatalogEntry, raw: str) -> bool:
    """Whether a token reaching a path slot reads `Word: value`, an option written
    in labeled style, rather than a path (`XMLSource: $xmlPath`, `XSLT: $xslPath`).
    FileMaker would keep it as a literal path. The value after the colon is spaced
    off or is a variable or quoted text, or the word is one of the step's own (an
    enum value, a group field's key). A location prefix, a drive letter, a quoted
    path, a variable and a calculation never read this way."""
    t = _trim(raw)
    colon = t.find(":")
    if colon < 2:
        return False
    word = t[:colon]
    if not (word[0].isascii() and word[0].isalpha()):
        return False
    if not all(c.isascii() and (c.isalnum() or c in " _-") for c in word):
        return False
    if word.lower() in _FM_PATH_PREFIXES:
        return False
    rest = t[colon + 1 :]
    if not rest or rest[0].isspace() or rest[0] in '$"':
        return True
    for p in entry.params:
        if word in _raw_str_arr(p.raw, "enumValues"):
            return True
        if any(_raw_str(f, "key") == word for f in _raw_arr(p.raw, "fields")):
            return True
    return False


def _labeled_token_warning(step_name: str, token: str) -> str:
    return (
        f'{step_name}: "{_trim(token)}" reads as a labeled option this step does not have, '
        "so it was left out of the path. If it is a path, quote it."
    )


def _reads_as_bare_word(raw: str) -> bool:
    """A token with no value shape: not quoted, a variable, a number, a field
    reference or a calculation."""
    t = _trim(raw)
    if not t:
        return False
    c0 = t[0]
    if c0 in '"$' or not c0.isascii() or c0.isdigit() or c0 in "-+.":
        return False
    if "::" in t:
        return False
    return not any(c in t for c in '()+*/&=<>"')


def match_param_values(entry: CatalogEntry, hr_params: list[str]) -> list[str]:
    """Parse HR bracket params into the per-catalog-param values[] token array."""
    values = [""] * len(entry.params)
    resolved = [False] * len(entry.params)
    consumed = [False] * len(hr_params)
    # Which params claimed an HR token, by label or by position -- distinct from
    # "has a non-empty value": an empty slot is still evidence for the P7.2 derive.
    got_token = [False] * len(entry.params)
    # Tokens pass 1 recognised as belonging to a param that did not consume them
    # (a flag written ``Label: <not On/Off>``, a hidden param's FileMaker-drawn
    # ``fmLineToken``). Never handed to a positional param: taken positionally, a
    # labeled flag token became Save Records as PDF's file path (``Append: On``).
    reserved = [False] * len(hr_params)

    for pi, param in enumerate(entry.params):
        if param.hr_hidden:
            resolved[pi] = True
            # hrOffKeepsGated: `<hrLabel>: On|Off` sets the gate's state outright
            # (Import Records' `Specify import order: Off`), kept as On / Off for
            # the derive below.
            if param.raw.get("hrOffKeepsGated") and param.hr_label:
                prefix = param.hr_label.lower() + ":"
                for i in range(len(hr_params)):
                    t = _trim(hr_params[i])
                    if consumed[i] or not t.lower().startswith(prefix):
                        continue
                    word = _trim(t[len(prefix):])
                    if _ci_equals(word, "On") or _ci_equals(word, "Off"):
                        values[pi] = "On" if _ci_equals(word, "On") else "Off"
                        consumed[i] = True
                    else:
                        reserved[i] = True
                    break
            line_token = _raw_str(param.raw, "fmLineToken")
            if line_token:
                for i in range(len(hr_params)):
                    if not consumed[i] and _ci_equals(_trim(hr_params[i]), line_token):
                        reserved[i] = True
            continue
        if param.type == "complex":
            resolved[pi] = True
            continue
        if is_driven_discriminator(entry, param):
            resolved[pi] = True
            continue

        if param.type == "bitmaskGroup":
            resolved[pi] = True
            style_val = ""
            controls_val = ""
            style_found = False
            ctrl_present = False
            controls_label = _raw_str(param.raw, "hrControlsLabel")
            sp = (param.hr_label or "") + ":"
            cp = controls_label + ":"
            for i in range(len(hr_params)):
                if consumed[i]:
                    continue
                t = _trim(hr_params[i])
                if not style_found and param.hr_label and _starts_with_ci(t, sp):
                    style_val = _trim(t[len(sp) :])
                    style_found = True
                    consumed[i] = True
                elif not ctrl_present and controls_label and _starts_with_ci(t, cp):
                    controls_val = _trim(t[len(cp) :])
                    ctrl_present = True
                    consumed[i] = True
            values[pi] = style_val
            if ctrl_present:
                values[pi] += _US + controls_val
            continue

        if is_governing_discriminator(param):
            resolved[pi] = True
            i = 0
            while i < len(hr_params) and values[pi] == "":
                if consumed[i]:
                    i += 1
                    continue
                t = _trim(hr_params[i])
                for value, spec in param.discriminator_values.items():
                    if spec.hr_token and _ci_equals(t, spec.hr_token):
                        consumed[i] = True
                        values[pi] = value
                        break
                i += 1
            # Claim the enum's own "hrLabel: value" token (Set Web Viewer "Action: …").
            if values[pi] == "" and param.hr_label:
                prefix = param.hr_label + ":"
                for i in range(len(hr_params)):
                    if consumed[i]:
                        continue
                    t = _trim(hr_params[i])
                    if _starts_with_ci(t, prefix):
                        consumed[i] = True
                        values[pi] = _resolve_enum_xml_value(param, _trim(t[len(prefix) :]))
                        break
            continue

        is_flag = (param.flag_style or param.type == "flagElement") and bool(param.hr_label)
        if is_flag:
            resolved[pi] = True
            claimed = False
            for i in range(len(hr_params)):
                if consumed[i]:
                    continue
                if _ci_equals(_trim(hr_params[i]), param.hr_label):
                    consumed[i] = True
                    values[pi] = "True"
                    got_token[pi] = True
                    claimed = True
                    break
            # The labeled boolean spelling of a bare flag (``Label: On`` /
            # ``Label: Off``): On sets it, Off leaves it clear; any other value
            # after the flag's label is reserved, never taken positionally.
            prefix = param.hr_label + ":"
            for i in range(len(hr_params)):
                if claimed:
                    break
                if consumed[i]:
                    continue
                t = _trim(hr_params[i])
                if not _starts_with_ci(t, prefix):
                    continue
                v = _trim(t[len(prefix) :])
                if _ci_equals(v, "On"):
                    consumed[i] = True
                    values[pi] = "True"
                    got_token[pi] = True
                    claimed = True
                elif _ci_equals(v, "Off"):
                    consumed[i] = True
                    claimed = True
                elif (rule := _flag_text_token_rule(param, prefix)) is not None:
                    # FileMaker's own line draws a stored string after the label
                    # (Print's ``Restore: HP LaserJet``): the state that draws it.
                    # The string itself is stored content no line can write.
                    consumed[i] = True
                    values[pi] = _raw_str_arr(rule, "values")[0]
                    got_token[pi] = True
                    claimed = True
                else:
                    reserved[i] = True
            continue

        # fmLineTokenWhen naming the param itself: the token FileMaker's own line
        # draws for those values reads back as the first of them (Perform Semantic
        # Find's ``Cosine similarity condition:`` is type 0).
        for rule in _raw_arr(param.raw, "fmLineTokenWhen"):
            token = _raw_str(rule, "token")
            when_values = _raw_str_arr(rule, "values")
            if (resolved[pi] or not token or not when_values or _raw_str(rule, "field")
                    or _raw_str(rule, "param") != param_key(param)):
                continue
            for i in range(len(hr_params)):
                if consumed[i] or not _ci_equals(_trim(hr_params[i]), token):
                    continue
                consumed[i] = True
                values[pi] = when_values[0]
                got_token[pi] = resolved[pi] = True
                break
        if resolved[pi]:
            continue
        # fmLineTokenWhen naming another param: in that state FileMaker's own line
        # draws the token in place of this param's value (Send Mail's ``No dialog``
        # for SMTP and OAuth), so the token says nothing about the value. Claimed,
        # so no positional param takes it as its own value, and the param is left
        # unread. A token behind the param's own label (``Password: ••••••••``) is
        # left to the labeled reading below.
        for rule in _raw_arr(param.raw, "fmLineTokenWhen"):
            tok = _trim(_raw_str(rule, "token"))
            if not tok or _raw_str(rule, "textFrom") or _raw_str(rule, "param") == param_key(param):
                continue
            if any(_starts_with_ci(tok, label + ":") for label in candidate_hr_labels(param)):
                continue
            for i in range(len(hr_params)):
                if consumed[i] or not _ci_equals(_trim(hr_params[i]), tok):
                    continue
                consumed[i] = True
                resolved[pi] = True
                break
            if resolved[pi]:
                break
        if resolved[pi]:
            continue
        # fmLineLead + fmLineLabel "": FileMaker's own line draws this param's value
        # bare behind the lead token (Perform Script on Server's ``Specified: By
        # name ; "a" & "b"``). The lead claims the token after it.
        lead = _raw_str(param.raw, "fmLineLead")
        if lead and param.raw.get("fmLineLabel") == "":
            for i in range(len(hr_params) - 1):
                if consumed[i] or consumed[i + 1] or not _ci_equals(_trim(hr_params[i]), lead):
                    continue
                consumed[i] = consumed[i + 1] = True
                values[pi] = _trim(hr_params[i + 1])
                got_token[pi] = resolved[pi] = True
                break
            if resolved[pi]:
                continue

        if param.hr_label:
            for label in candidate_hr_labels(param):
                prefix = label + ":"
                for i in range(len(hr_params)):
                    if consumed[i]:
                        continue
                    t = _trim(hr_params[i])
                    if _starts_with_ci(t, prefix):
                        consumed[i] = True
                        values[pi] = _fm_line_group_body_read(
                            param, _fm_line_drawn_empty_read(param, _trim(t[len(prefix) :]))
                        )
                        got_token[pi] = True
                        resolved[pi] = True
                        break
                if resolved[pi]:
                    break
            # fmLineBare boolean: FileMaker draws the value with no label
            # (``Set Layout Object Animation [ Off ]``, ``Set Error Logging [ On ;
            # … ]``). Claim the first bare token naming one of its values when no
            # labeled token gave it one.
            if not resolved[pi] and param.type == "boolean" and _raw_bool(param.raw, "fmLineBare"):
                for i in range(len(hr_params)):
                    if consumed[i]:
                        continue
                    v = _fm_line_bare_boolean_value(param, hr_params[i])
                    if not v:
                        continue
                    consumed[i] = True
                    values[pi] = v
                    got_token[pi] = True
                    resolved[pi] = True
                    break

    # Shape-routed governing discriminator (shape_routed_values): FileMaker's line
    # shows only the revealed companion, so its shape is the only evidence of the
    # value. Perform AppleScript prints Text mode as the quoted literal
    # (``[ "a "b";c] d" ]``, unescaped) and Calculation mode as the calculation
    # (``[ "say " & $x ]``). A bare token naming one of the two values at the
    # companion's position selects it explicitly (rendered when the companion's
    # shape alone would read as the other value). Otherwise the token there selects
    # the value revealing the ``hrQuoted`` companion when it reads as quoted literal
    # text, else the other value. No token leaves the enum at its default.
    for pi, param in enumerate(entry.params):
        if values[pi] != "":
            continue
        routed = shape_routed_values(entry, param)
        if routed is None:
            continue
        quoted_value, other_value = routed
        # The companion renders at the discriminator's HR slot, so it takes the bare
        # token after those of the positional params rendered before it.
        before = 0
        for qi in hr_param_order(entry):
            if qi == pi:
                break
            q = entry.params[qi]
            if resolved[qi] or not renders_bare_in_hr(q) or governing_discriminator_for(entry, q):
                continue
            before += 1
        for i in range(len(hr_params)):
            if consumed[i] or reserved[i]:
                continue
            if before > 0:
                before -= 1
                continue
            t = _trim(hr_params[i])
            if _ci_equals(t, quoted_value) or _ci_equals(t, other_value):
                consumed[i] = True
                values[pi] = quoted_value if _ci_equals(t, quoted_value) else other_value
            elif t:
                values[pi] = quoted_value if reads_as_quoted_literal_text(t) else other_value
            break

    # Pass 2 — positional for the remaining bare-rendering params, in HR order.
    def positional_target(pi: int) -> bool:
        if resolved[pi]:
            return False
        if not renders_bare_in_hr(entry.params[pi]) and not _fm_line_bare_quoted(entry.params[pi]):
            return False
        gov = governing_discriminator_for(entry, entry.params[pi])
        if gov is not None:
            gi = entry.params.index(gov)
            gval = (gov.default_value or "") if values[gi] == "" else values[gi]
            if not value_reveals_companion(gov, gval, param_key(entry.params[pi])):
                return False
        # A param its ``visibleWhen`` gate hides is drawn by FileMaker as nothing,
        # so it takes no bare token: Fine-Tune Model draws its training table and
        # its training file path in the same slot after ``Training Data:``, and
        # the DataSource value picks which. Only a gate read from this HR line
        # decides here; one with no token of its own (a hidden boolean derived
        # from its companions after this pass) does not.
        vw = entry.params[pi].visible_when
        if vw is not None and vw.param:
            for gi, q in enumerate(entry.params):
                if param_key(q) != vw.param:
                    continue
                if got_token[gi] and not _param_visible_hr(entry, values, entry.params[pi]):
                    return False
                break
        return True

    order = hr_param_order(entry)
    # Missing optional slot, told apart by vocabulary: with FEWER bare tokens than
    # positional slots, a token naming a value of a LATER closed-vocabulary enum is
    # that enum's token, so a free param ahead of it is the one left out (Save a
    # Copy as with no path: ``[ copy of current file ; Create folders: On ]``).
    # Only a deficit enables the skip. Mirrors the reference converter.
    missing_slots = sum(1 for pi in order if positional_target(pi)) - sum(
        1 for i in range(len(hr_params)) if not consumed[i] and not reserved[i] and _trim(hr_params[i])
    )

    def names_later_closed_enum(oi: int, token: str) -> bool:
        return any(
            closed_vocab_enum(entry.params[qi])
            and positional_target(qi)
            and positional_token_fits_param(entry.params[qi], token)
            for qi in order[oi + 1 :]
        )

    pos = 0
    for oi, pi in enumerate(order):
        if not positional_target(pi):
            continue
        while pos < len(hr_params) and (consumed[pos] or reserved[pos]):
            pos += 1
        # A path slot takes no labeled option: FileMaker would keep `XMLSource:
        # $xmlPath` as a literal path, silently. Those tokens stay unplaced. A
        # value-shaped token after them is still the path; a bare word (`Add`,
        # `UTF-8`) is not, so the slot stays empty.
        if entry.params[pi].xml_element == "UniversalPathList":
            skipped_labeled = False
            while pos < len(hr_params) and (
                consumed[pos] or reserved[pos] or _reads_as_labeled_token(entry, hr_params[pos])
            ):
                if not consumed[pos] and not reserved[pos]:
                    reserved[pos] = True
                    skipped_labeled = True
                    warnings.warn(_labeled_token_warning(entry.name, hr_params[pos]), stacklevel=2)
                pos += 1
            if skipped_labeled and pos < len(hr_params) and _reads_as_bare_word(hr_params[pos]):
                resolved[pi] = True
                continue
        if pos < len(hr_params):
            token = _trim(hr_params[pos])
            # A closed-vocabulary enum only claims a token that names one of its
            # own values; anything else belongs to a later bare param.
            if not positional_token_fits_param(entry.params[pi], token):
                continue
            # What FileMaker draws for a path its cut leaves nothing of (``“”`` for
            # ``file:dir/``) does not say the path, so it is reported.
            if _fm_line_bare_quoted(entry.params[pi]) and (
                not reads_as_quoted_literal_text(token)
                or token == _trim(_raw_str(entry.params[pi].raw, "fmLineCutEmptyAs"))
            ):
                continue
            if (
                missing_slots > 0
                and not closed_vocab_enum(entry.params[pi])
                and names_later_closed_enum(oi, token)
            ):
                missing_slots -= 1
                continue
            # An optional field left out (FileMaker draws no slot for it): a token
            # without a field's shape belongs to the next param. Only a deficit
            # enables the skip; an empty token is the converter's own empty slot.
            if (
                missing_slots > 0
                and shape_discriminated_field(entry.params[pi])
                and token
                and not reads_as_field_token(token)
            ):
                missing_slots -= 1
                continue
            consumed[pos] = True
            values[pi] = _fm_line_drawn_empty_read(entry.params[pi], token)
            got_token[pi] = True
            resolved[pi] = True
            pos += 1

    # hrPositionalKey repeatGroup: FileMaker prints each non-empty entry's
    # positional field bare after the step's own bare params (Show Custom Dialog
    # `[ "T" ; "M" ; $a ; Invoices::Number ]`), so the bare tokens left after
    # pass 2 are those entries, in order -- capped at repeatCount, and only a
    # token that can BE a target (a `$variable` or a `Table::Field` reference);
    # anything else stays unconsumed and is reported dropped. Mirrors the
    # reference converter.
    for pi, param in enumerate(entry.params):
        key = _raw_str(param.raw, "hrPositionalKey")
        if param.type != "repeatGroup" or not key or resolved[pi]:
            continue
        pos_field = next((f for f in _raw_arr(param.raw, "fields") if _raw_str(f, "key") == key), None)
        if pos_field is None:
            continue
        kind = _raw_str(pos_field, "kind")
        cap = int(param.raw.get("repeatCount", 0) or 0)

        def fits(tok: str, kind: str = kind) -> bool:
            if kind not in ("fieldOrVariable", "field"):
                return True
            if not tok or tok[0] == '"':
                return False
            if kind == "fieldOrVariable" and tok[0] == "$":
                return True
            return "::" in tok

        parts: list[str] = []
        for i in range(len(hr_params)):
            if consumed[i] or reserved[i]:
                continue
            tok = _trim(hr_params[i])
            if not tok:
                continue
            if cap > 0 and len(parts) >= cap:
                break
            if not fits(tok):
                break
            consumed[i] = True
            parts.append(key + "=" + _group_quote_value(tok))
        if parts:
            values[pi] = " | ".join(parts)
            got_token[pi] = True
            resolved[pi] = True

    # fmLineBare: FileMaker draws these labeled params bare, after the step's
    # other tokens, and leaves an empty one out (Get Folder Path ``[ Allow Folder
    # Creation ; $result ; "t" ; Get ( DocumentsPath ) ]``). Once the bare params
    # have their tokens, the bare tokens left are these params', in catalog
    # order; an explicit empty token keeps its param's slot (``$result ; ; …``).
    # Fewer tokens than params is FileMaker leaving one out, which the line
    # cannot place: the tokens fill the first params. Mirrors the reference
    # converter (which also warns about that guess).
    # A boolean fmLineBare param is drawn in its own slot and claimed in pass 1.
    targets = [
        pi
        for pi, p in enumerate(entry.params)
        if _raw_bool(p.raw, "fmLineBare") and p.type != "boolean" and not resolved[pi]
    ]
    nxt = 0
    for i in range(len(hr_params)):
        if nxt >= len(targets):
            break
        if consumed[i] or reserved[i]:
            continue
        pi = targets[nxt]
        nxt += 1
        consumed[i] = True
        values[pi] = _trim(hr_params[i])
        got_token[pi] = True
        resolved[pi] = True

    # fmLineSubscriptOf: FileMaker draws this param as a repetition subscript on
    # a sibling's token (``$result[2]``, ``$result[$i]``). With no labeled token of
    # its own, split a trailing ``[…]`` off the sibling's value into it.
    for pi, param in enumerate(entry.params):
        of = _raw_str(param.raw, "fmLineSubscriptOf")
        if not of or got_token[pi] or _trim(values[pi]):
            continue
        for qi, q in enumerate(entry.params):
            if qi == pi or param_key(q) != of:
                continue
            bare, rep, calc = _parse_field_subscript(_trim(values[qi]))
            if rep > 0 or calc:
                values[qi] = _trim(bare)
                values[pi] = calc or str(rep)
                got_token[pi] = True
                resolved[pi] = True
            break

    # P7.2 governed-visibility ENUM: a ``visibleWhen`` gate names a sibling enum
    # and the values of it under which this param is shown. FileMaker renders a
    # gate value that reveals a companion as the COMPANION ALONE, with no token of
    # its own, so the gate cannot be read back from the HR -- it falls through to
    # its catalog default instead, and FileMaker obeys the default and discards
    # the companion. Derive it from the gated params that claimed a token ("a
    # token was present", not "the value was non-empty": an empty slot is still
    # evidence). Refused when two gate values would explain the same companions
    # equally well. Mirrors the reference converter.
    for gi, gate in enumerate(entry.params):
        if gate.type != "enum" or values[gi] != "":
            continue
        # A display projection's value comes from its token or the group body,
        # never from its companions (FileMaker's default PDF step has no
        # <PDFSaveType>).
        if gate.group_fields:
            continue
        gate_key = param_key(gate)
        chosen = ""
        ambiguous = False
        for qi, gated in enumerate(entry.params):
            if ambiguous:
                break
            vw = gated.visible_when
            if vw is None or vw.param != gate_key or not vw.values:
                continue
            if not got_token[qi]:
                continue
            for v in vw.values:
                if chosen == "":
                    chosen = v
                elif chosen != v:
                    ambiguous = True
                    break
        if not ambiguous and chosen:
            values[gi] = chosen

    # hrEmptySlotWith: an empty token at a param's slot is FileMaker drawing the
    # sibling it stands for (Save Records as Excel ``With dialog: Off ; ; Records
    # being browsed`` is a step with a <Profile> and no path). An attrGroup with
    # no token of its own takes a body of its attribute defaults.
    for pi, param in enumerate(entry.params):
        if not param.hr_empty_slot_with or not got_token[pi] or _trim(values[pi]):
            continue
        for qi, q in enumerate(entry.params):
            if param_key(q) != param.hr_empty_slot_with:
                continue
            if q.type == "attrGroup" and not _trim(values[qi]):
                values[qi] = ", ".join(
                    _raw_str(f, "key") + "=" + _group_quote_value(_raw_str(f, "defaultValue"))
                    for f in _raw_arr(q.raw, "fields")
                    if _raw_str(f, "kind") == "attr" and not _raw_bool(f, "optional")
                    and _raw_str(f, "defaultValue")
                )
            break

    # fmLineToken: FileMaker draws a derived hidden boolean as a bare token when
    # it is on (Sort Records ``[ Restore ; With dialog: Off ]``). Its state is
    # derived on emit from whether a sibling it gates has a value (P7.1), so the
    # token adds nothing: consume it when that derived state is on (an explicit
    # hrOffKeepsGated ``<hrLabel>: On`` included); otherwise it stays unconsumed.
    # Mirrors the reference converter.
    for pi, param in enumerate(entry.params):
        line_token = _raw_str(param.raw, "fmLineToken")
        if not line_token or not param.hr_hidden or param.type != "boolean":
            continue
        key = param_key(param)
        derived_on = values[pi] == "On" or any(
            q.visible_when is not None and q.visible_when.param == key and q.visible_when.values
            and q.visible_when.values[0] == "True" and _trim(values[qi])
            for qi, q in enumerate(entry.params)
        )
        if derived_on:
            for i in range(len(hr_params)):
                if not consumed[i] and reserved[i] and _ci_equals(_trim(hr_params[i]), line_token):
                    consumed[i] = True

    return values


# ---------------------------------------------------------------------------
# Emit helpers
# ---------------------------------------------------------------------------
def _emit_boolean(param: StepParam, hr_value: str) -> str:
    state = _resolve_bool_state(param, hr_value)
    attr = param.xml_attr or "state"
    return "    <" + param.xml_element + " " + attr + '="' + state + '"/>'


def _emit_enum(param: StepParam, hr_value: str) -> str:
    value = _resolve_enum_xml_value(param, hr_value)
    if param.enum_style == "text":
        return "    <" + param.xml_element + ">" + esc_xml(value) + "</" + param.xml_element + ">"
    attr = param.xml_attr or "value"
    return "    <" + param.xml_element + " " + attr + '="' + esc_xml(value) + '"/>'


def _emit_named_calc(param: StepParam, hr_value: str) -> str:
    wrapper = param.wrapper_element or param.xml_element
    wa = _raw_str(param.raw, "wrapperAttr")
    open_attr = " " + wa if wa else ""
    return (
        "    <"
        + wrapper
        + open_attr
        + ">\n      <Calculation>"
        + cdata(hr_value)
        + "</Calculation>\n    </"
        + wrapper
        + ">"
    )


def _emit_parameters_list(param: StepParam, hr_value: str) -> str:
    if not _trim(hr_value):
        return ""
    items = _split_top_level_commas(hr_value)
    if not items:
        return ""
    wrapper = param.xml_element or "Parameters"
    out = "    <" + wrapper + ' Count="' + str(len(items)) + '">\n'
    for item in items:
        out += "      <P>\n"
        out += "        <Calculation>" + cdata(item) + "</Calculation>\n"
        out += "      </P>\n"
    out += "    </" + wrapper + ">"
    return out


def _emit_find_requests(hr_value: str, resolver: IdResolver) -> str:
    v = _trim(hr_value)
    if not v:
        return ""
    rows = _split_on_delim(v, " | ", calc_literals=False)
    if not rows:
        return ""
    out = "    <Query>\n"
    for row in rows:
        r = _trim(row)
        op = "Include"
        if _starts_with_ci(r, "Omit "):
            op = "Exclude"
            r = _trim(r[5:])
        elif _starts_with_ci(r, "Include "):
            r = _trim(r[8:])
        out += '      <RequestRow operation="' + op + '">\n'
        crits = _split_on_delim(r, " & ", calc_literals=False)
        if not crits:
            crits = [""]
        for crit in crits:
            c = _trim(crit)
            field = ""
            text = ""
            colon = c.find(": ")
            if colon != -1:
                field = _trim(c[:colon])
                text = _trim(c[colon + 2 :])
            else:
                text = c
            out += "        <Criteria>\n"
            if not field:
                out += '          <Field table="" id="0" name=""/>\n'
            else:
                table, fid, fname = _resolve_field(resolver, field)
                out += (
                    '          <Field table="'
                    + esc_xml(table)
                    + '" id="'
                    + str(fid)
                    + '" name="'
                    + esc_xml(fname)
                    + '"/>\n'
                )
            out += "          <Text>" + esc_xml(text) + "</Text>\n"
            out += "        </Criteria>\n"
        out += "      </RequestRow>\n"
    out += "    </Query>"
    return out


def _emit_field_or_variable(
    param: StepParam, hr_value: str, resolver: IdResolver, preceded_by_text_element: bool
) -> str:
    # A wrapped target (wrapperElement) is written inside its own element,
    # ``<Wrapper><Field>$v</Field></Wrapper>`` (Print PDF's <UsePrintOptionsFrom>
    # and <SavePrintOptionsTo> in its <PrintSettings>). It takes no <Text/>
    # marker: FileMaker reads a wrapped variable without one and writes its own
    # marker at step level (FM 26.0.3, pasted and copied back).
    if param.wrapper_element:
        target = _emit_field_or_variable_target(param, hr_value, resolver, True)
        if not target:
            return ""
        w = param.wrapper_element
        return "    <" + w + ">\n" + target + "\n    </" + w + ">"
    return _emit_field_or_variable_target(param, hr_value, resolver, preceded_by_text_element)


def _emit_field_or_variable_target(
    param: StepParam, hr_value: str, resolver: IdResolver, preceded_by_text_element: bool
) -> str:
    if not hr_value:
        if _raw_bool(param.raw, "emitEmptyDefault"):
            return '    <Field table="" id="0" name=""/>'
        return ""
    # A typed same-element child (typeAttr/typeValue) carries its fixed
    # discriminator attribute on the <Field …> open tag — FM's variable-only
    # <Field type="Messages">/<Field type="ToolCalls"> children of one wrapper.
    # Generic, driven entirely by the catalog. Mirrors the C++ converter.
    type_attr = param.raw.get("typeAttr") or ""
    type_attr_str = (
        ' ' + type_attr + '="' + esc_xml(param.raw.get("typeValue") or "") + '"'
        if type_attr
        else ""
    )
    if _is_variable(hr_value):
        out = ""
        if not preceded_by_text_element:
            out += "    <Text/>\n"
        out += "    " + _variable_field_xml(hr_value, type_attr_str)
        return out
    out = ""
    if _raw_bool(param.raw, "textMarker") and not preceded_by_text_element:
        out += "    <Text/>\n"
    out += "    " + _field_ref_xml(resolver, hr_value, type_attr_str)
    return out


# ── attrGroup / repeatGroup ──────────────────────────────────────────────────
def _emit_group_element(
    element: str,
    fields: list[dict[str, Any]],
    kv: dict[str, str],
    indent: str,
    resolver: IdResolver,
    materialize: bool = False,
) -> str:
    # ``materialize``: an hrOmitAtDefault group with no HR token writes its
    # default element (a calc / text field with a defaultValue holds it, every
    # sub-group is written), the element _group_at_default accepts.
    attrs = ""
    children = ""
    ci = indent + "  "
    for f in fields:
        kind = _raw_str(f, "kind")
        key = _raw_str(f, "key")
        it = kv.get(_lower_key(key))
        present = it is not None and it != ""
        default = _raw_str(f, "defaultValue")
        if materialize and not present and kind in ("calc", "text") and default:
            child_element = _raw_str(f, "childElement")
            if kind == "text":
                children += ci + "<" + child_element + ">" + esc_xml(default) + "</" + child_element + ">\n"
                continue
            require_attr = _raw_str(f, "requireAttr")
            if require_attr:
                attrs += " " + require_attr + '="True"'
            if not child_element:
                children += ci + "<Calculation>" + cdata(default) + "</Calculation>\n"
            else:
                children += ci + "<" + child_element + ">\n"
                children += ci + "  <Calculation>" + cdata(default) + "</Calculation>\n"
                children += ci + "</" + child_element + ">\n"
            continue
        if materialize and not present and kind == "group":
            children += (
                _emit_group_element(_raw_str(f, "element"), _raw_arr(f, "fields"), {}, ci, resolver, True)
                + "\n"
            )
            continue
        if kind == "attr":
            # A defaultWhenGiven value stands in for an absent or plain-default
            # attribute once its sibling is given.
            given = _group_unquote_value(it) if present else ""
            required, _ = _default_when_given(f, kv)
            takes_required = bool(required) and (not present or given == default)
            if _raw_bool(f, "optional") and not present and not takes_required:
                continue
            v = required if takes_required else given if present else default
            attrs += " " + _raw_str(f, "xmlAttr") + '="' + esc_xml_attr(v) + '"'
        elif kind == "text":
            if present:
                el = _raw_str(f, "childElement")
                children += ci + "<" + el + ">" + esc_xml(_group_unquote_value(it)) + "</" + el + ">\n"
        elif kind == "calc":
            require_attr = _raw_str(f, "requireAttr")
            if require_attr:
                attrs += " " + require_attr + '="' + ("True" if present else "False") + '"'
            if present:
                child_element = _raw_str(f, "childElement")
                if not child_element:
                    children += ci + "<Calculation>" + cdata(it) + "</Calculation>\n"
                else:
                    children += ci + "<" + child_element + ">\n"
                    children += ci + "  <Calculation>" + cdata(it) + "</Calculation>\n"
                    children += ci + "</" + child_element + ">\n"
        elif kind == "field":
            if present:
                children += ci + _field_ref_xml(resolver, it, indent=ci, allow_calc=False) + "\n"
        elif kind == "script":
            if present:
                sid, sname = resolver.resolve_script(_group_unquote_value(it))
                children += (
                    ci
                    + "<"
                    + _raw_str(f, "element")
                    + ' id="'
                    + str(sid)
                    + '" name="'
                    + esc_xml(sname)
                    + '"/>\n'
                )
        elif kind == "fieldOrVariable":
            v = _group_unquote_value(it) if present else ""
            if v and _is_variable(v):
                children += ci + _variable_field_xml(v, indent=ci, allow_calc=False) + "\n"
            elif v:
                children += ci + _field_ref_xml(resolver, v, indent=ci, allow_calc=False) + "\n"
            else:
                children += ci + '<Field table="" id="0" name=""/>\n'
        elif kind == "group":
            if present:
                children += (
                    _emit_group_element(
                        _raw_str(f, "element"),
                        _raw_arr(f, "fields"),
                        _parse_group_kv(_strip_parens(it)),
                        ci,
                        resolver,
                    )
                    + "\n"
                )
    open_tag = indent + "<" + element + attrs
    if not children:
        return open_tag + "/>"
    return open_tag + ">\n" + children + indent + "</" + element + ">"


def _emit_repeat_group(param: StepParam, hr_value: str, resolver: IdResolver) -> str:
    # hrDefault: no token means FileMaker's default content (its HR line omits
    # it); repeatCount: FileMaker always serializes that many entries, padded.
    if not _trim(hr_value):
        hr_value = _raw_str(param.raw, "hrDefault")
    if not _trim(hr_value):
        return ""
    entries = _split_on_delim(hr_value, " | ", calc_literals=True)
    cap = int(param.raw.get("repeatCount", 0) or 0)
    while cap > 0 and len(entries) < cap:
        entries.append("")
    out = "    <" + param.xml_element + ">\n"
    for e in entries:
        out += (
            _emit_group_element(
                _raw_str(param.raw, "entryElement"),
                _raw_arr(param.raw, "fields"),
                _parse_group_kv(_trim(e)),
                "      ",
                resolver,
            )
            + "\n"
        )
    out += "    </" + param.xml_element + ">"
    return out


def _emit_attr_group(
    param: StepParam, hr_value: str, resolver: IdResolver, projected: dict[str, str] | None = None
) -> str:
    # ``projected``: fields a display projection (groupFields) read from its own
    # token, keyed lower-case; they override the body's and make the group present.
    # hrOmitAtDefault: no token is the group at its catalog default, which the
    # XML->HR side left out; write that default element back.
    if not _trim(hr_value) and _raw_bool(param.raw, "hrOmitAtDefault") and not projected:
        return _emit_group_element(
            param.xml_element, _raw_arr(param.raw, "fields"), {}, "    ", resolver, True
        )
    if not _trim(hr_value) and not param.hr_hidden and not projected:
        return ""
    kv = _parse_group_kv(hr_value)
    kv.update(projected or {})
    return _emit_group_element(param.xml_element, _raw_arr(param.raw, "fields"), kv, "    ", resolver)


# ── bitmaskGroup ─────────────────────────────────────────────────────────────
def _bitmask_style_by_hr(param: StepParam, tok: str) -> dict[str, Any] | None:
    for s in _raw_arr(param.raw, "bitmaskStyles"):
        if _ci_equals(tok, _raw_str(s, "hrToken")):
            return s
        for a in _raw_str_arr(s, "aliases"):
            if _ci_equals(tok, a):
                return s
    return None


def _bitmask_mask_for_flags(param: StepParam, labels: list[str]) -> int:
    m = 0
    for lbl in labels:
        for f in _raw_arr(param.raw, "bitmaskFlags"):
            if _ci_equals(_raw_str(f, "hrLabel"), lbl):
                m |= _raw_num(f, "bit")
                break
    return m


def _bitmask_bit_for_flag(param: StepParam, label: str) -> int:
    if not label:
        return 0
    for f in _raw_arr(param.raw, "bitmaskFlags"):
        if _ci_equals(_raw_str(f, "hrLabel"), label):
            return _raw_num(f, "bit")
    return 0


def _compute_bitmask_integer(param: StepParam, style: dict[str, Any], chrome: int) -> int:
    v = _raw_num(param.raw, "bitmaskBase") | _raw_num(style, "baseBit") | chrome
    resize_bit = _bitmask_bit_for_flag(param, _raw_str(param.raw, "bitmaskResizeFlag"))
    user_resizable = _raw_bool(style, "docResizable") and (chrome & resize_bit) != 0
    if not user_resizable:
        v |= _raw_num(param.raw, "bitmaskFixedBit")
    return v & 0xFFFFFFFF


def _parse_controls_mask(param: StepParam, lst: str) -> int:
    v = _trim(lst)
    if not v or _ci_equals(v, "None"):
        return 0
    m = 0
    for tok in _split_top_level_commas(v):
        t = _trim(tok)
        for f in _raw_arr(param.raw, "bitmaskFlags"):
            if _ci_equals(t, _raw_str(f, "hrLabel")):
                m |= _raw_num(f, "bit")
                break
    return m


def _emit_bitmask_group(param: StepParam, packed: str) -> str:
    styles = _raw_arr(param.raw, "bitmaskStyles")
    if not styles:
        return ""
    style_tok = packed
    controls_tok = ""
    ctrl_present = False
    sep = packed.find(_US)
    if sep != -1:
        style_tok = packed[:sep]
        controls_tok = packed[sep + 1 :]
        ctrl_present = True
    style_tok = _trim(style_tok)
    st = styles[0] if style_tok == "" else (_bitmask_style_by_hr(param, style_tok) or styles[0])
    legal = _bitmask_mask_for_flags(param, _raw_str_arr(st, "legalFlags"))
    if ctrl_present:
        chrome = _parse_controls_mask(param, controls_tok)
    else:
        chrome = _bitmask_mask_for_flags(param, _raw_str_arr(st, "defaultFlags"))
    chrome &= legal
    integer = _compute_bitmask_integer(param, st, chrome)
    style_attr = _raw_str(param.raw, "bitmaskStyleAttr")
    value_attr = _raw_str(param.raw, "bitmaskValueAttr")
    out = "    <" + param.xml_element
    for attr in _raw_str_arr(param.raw, "bitmaskAttrOrder"):
        if attr == style_attr:
            out += " " + attr + '="' + esc_xml_attr(_raw_str(st, "xmlValue")) + '"'
        elif attr == value_attr:
            out += " " + attr + '="' + str(integer) + '"'
        else:
            on = False
            for f in _raw_arr(param.raw, "bitmaskFlags"):
                if _raw_str(f, "xmlAttr") == attr:
                    on = (chrome & _raw_num(f, "bit")) != 0
                    break
            out += " " + attr + '="' + ("Yes" if on else "No") + '"'
    out += "/>"
    return out


# ── fieldList ────────────────────────────────────────────────────────────────
def _field_fixed_default_hr(ff: dict, entry: CatalogEntry | None, values: list[str] | None) -> str:
    """:func:`field_fixed_default` with the option read from its group's HR body."""
    v = None
    src = resolve_bool_option(entry, _raw_str(ff, "defaultWhenTrue")) if entry is not None else None
    if src is not None and values is not None:
        owner, fld = src
        oi = next(i for i, q in enumerate(entry.params) if q is owner)
        if oi < len(values):
            v = _parse_group_kv(values[oi]).get(_lower_key(str(fld.get("key", ""))))
    return field_fixed_default(ff, entry, v)


def _emit_field_list(param: StepParam, hr_value: str, resolver: IdResolver,
                     entry: CatalogEntry, values: list[str]) -> str:
    cattrs = ""
    for f in _raw_arr(param.raw, "fields"):
        cattrs += " " + _raw_str(f, "xmlAttr") + '="' + esc_xml_attr(_raw_str(f, "defaultValue")) + '"'
    entry_element = _raw_str(param.raw, "entryElement")
    field_wrapper = _raw_str(param.raw, "fieldWrapper")
    entry_attr = _raw_str(param.raw, "entryAttr")
    entry_attr_default = _raw_str(param.raw, "entryAttrDefault")
    field_fixed_attrs = _raw_arr(param.raw, "fieldFixedAttrs")
    children = ""
    for raw in _split_list_entries(hr_value):
        entry_str = _trim(raw)
        fieldref = entry_str
        attrval = entry_attr_default
        eq = entry_str.find("=")
        suffixed: dict[str, str] = {}
        if eq != -1:
            fieldref = _trim(entry_str[:eq])
            attrval, suffixed = split_field_entry_suffix(param, _trim(entry_str[eq + 1 :]))
            if suffixed and not attrval:
                attrval = entry_attr_default
        table, fid, fname = _resolve_field(resolver, _group_unquote_value(fieldref))
        fattrs = ""
        for ff in field_fixed_attrs:
            xattr = _raw_str(ff, "xmlAttr")
            fval = suffixed.get(xattr) or _field_fixed_default_hr(ff, entry, values)
            fattrs += " " + xattr + '="' + esc_xml_attr(fval) + '"'
        if entry_attr and not entry_element:
            fattrs += " " + entry_attr + '="' + esc_xml_attr(attrval) + '"'
        node = (
            "<Field"
            + fattrs
            + ' table="'
            + esc_xml(table)
            + '" id="'
            + str(fid)
            + '" name="'
            + esc_xml(fname)
            + '"/>'
        )
        if field_wrapper:
            node = "<" + field_wrapper + ">" + node + "</" + field_wrapper + ">"
        if entry_element:
            eattr = " " + entry_attr + '="' + esc_xml_attr(attrval) + '"' if entry_attr else ""
            node = "<" + entry_element + eattr + ">" + node + "</" + entry_element + ">"
        children += "      " + node + "\n"
    out = "    <" + param.xml_element + cattrs
    if not children:
        return out + "/>"
    return out + ">\n" + children + "    </" + param.xml_element + ">"


# ---------------------------------------------------------------------------
# The orchestrator: values[] → emit-XML in catalog param order.
# ---------------------------------------------------------------------------
def convert_step_with_catalog(
    entry: CatalogEntry, disabled: bool, values: list[str], resolver: IdResolver
) -> str:
    """Emit one step's fmxmlsnippet XML from its per-param ``values[]`` token array."""
    params = entry.params
    values = list(values) + [""] * max(0, len(params) - len(values))
    for message in default_when_given_conflicts(entry, values) + value_needs_warnings(entry, values):
        warnings.warn(message, stacklevel=2)

    # mirrorOf: FileMaker writes this param as a copy of a field inside a sibling
    # attrGroup, so it takes that field's value (Create PDF [ Document: Title="t",
    # … ] writes the step-level <Calculation> "t" too, as FileMaker does). With the
    # field empty it keeps its own value: HR gives a hidden copy none, so nothing
    # is written, and a reader of another serialization that holds only the copy
    # keeps it (FileMaker fills the field from it on paste).
    for pi, p in enumerate(params):
        if not p.raw.get("mirrorOf"):
            continue
        # A one-segment mirrorOf copies a sibling text param (Trigger Claris
        # Connect Flow's <Text> repeats its <Flow>).
        sib = resolve_mirror_sibling(entry, p)
        if sib is not None:
            v = _trim(values[next(i for i, q in enumerate(params) if q is sib)])
            if v:
                values[pi] = v
            continue
        src = resolve_mirror_source(entry, p)
        if src is None:
            continue
        owner, chain = src
        body = values[next(i for i, q in enumerate(params) if q is owner)]
        for i, f in enumerate(chain):
            kv = _parse_group_kv(body if i == 0 else _strip_parens(body))
            body = kv.get(_lower_key(str(f.get("key", ""))), "")
            if not body:
                break
        if _trim(body):
            values[pi] = _trim(body)
    step_id = entry.id if entry.id is not None else 0
    xml = (
        '  <Step enable="'
        + ("False" if disabled else "True")
        + '" id="'
        + str(step_id)
        + '" name="'
        + esc_xml(entry.name)
        + '">\n'
    )

    skip_param = [False] * len(params)

    # G10 attribute-bearing wrapper: a wrapper element may carry an enum or boolean
    # value as an attribute (FM serializes <Action value="Queue"> holding children,
    # and Show Custom Dialog's <AutoCloseTimer HasTimer="True"> its
    # <AutoCloseSecond>). Resolved below, after the P7.1 derived booleans.
    wrapper_attr: dict[str, str] = {}
    # G10 non-default standalone survival: a wrapper whose enum resolves to a
    # NON-default value but whose lazy-open group never fires (no child emits)
    # would otherwise drop the pre-resolved attribute entirely, leaving the step
    # with no discriminator (FM re-fills the default on paste, losing the authored
    # value). Remember these in param order and emit them as self-closing
    # <Wrapper attr="v"/> after the loop if the wrapper never opened. Default-valued
    # wrappers are intentionally NOT queued: a bare default emits nothing and FM
    # re-fills the same default on paste, matching FM's own render.
    g10_standalone: list[tuple[str, str]] = []
    is_wrapper: set[str] = set()
    for p in params:
        segs = _split_path(p.parent_element or "")
        if segs:
            is_wrapper.add(segs[0])

    # G11 attribute-on-element: an enum/boolean param whose xmlElement uses "Elem/@attr"
    # contributes the attribute to the body element emitted by a sibling text/name param.
    element_attr: dict[str, str] = {}
    for pi, p in enumerate(params):
        is_ea, elem, attr = _split_element_attr(p.xml_element)
        if not is_ea:
            continue
        if p.type == "enum":
            v = _resolve_enum_xml_value(p, values[pi])
        elif p.type == "boolean":
            v = _resolve_bool_state(p, values[pi])
        else:
            continue
        if v == "":
            skip_param[pi] = True
            continue
        element_attr[elem] = element_attr.get(elem, "") + " " + attr + '="' + esc_xml(v) + '"'
        skip_param[pi] = True

    # attrGroup display projection (groupFields): a projection owns no element;
    # its token's value (resolved back through hrEnumValues) is split over the
    # fields it projects and handed to the owning group's emit.
    projected_fields: dict[int, dict[str, str]] = {}
    for pi, p in enumerate(params):
        if not p.group_fields:
            continue
        skip_param[pi] = True
        if not _trim(values[pi]):
            continue
        owner = projection_owner(entry, p)
        if owner is None:
            continue
        oi = next(i for i, q in enumerate(params) if q is owner)
        parts = _resolve_enum_xml_value(p, _trim(values[pi])).split("|")
        for key, part in zip(p.group_fields, parts):
            if part:
                projected_fields.setdefault(oi, {})[_lower_key(key)] = part

    # Discriminator-driven layout: pre-resolve destination + <Layout> piece.
    discrim_value: dict[str, str] = {}
    layout_piece: dict[int, str] = {}
    for pi, p in enumerate(params):
        if p.type != "layout" or not p.discriminator:
            continue
        dest, piece = _resolve_layout_token(values[pi], resolver)
        discrim_value[p.discriminator] = dest
        layout_piece[pi] = piece

    # Governing-discriminator pre-pass: resolve each governing enum's XML value.
    gov_discrim_value: dict[str, str] = {}
    for pi, p in enumerate(params):
        if not is_governing_discriminator(p):
            continue
        gov_discrim_value[p.xml_element] = (p.default_value or "") if values[pi] == "" else values[pi]

    # Governed-visibility boolean: an ``hrHidden`` boolean that some sibling's
    # ``visibleWhen`` gates on carries NO HR token of its own — FileMaker's HR shows
    # none either — so it cannot be read back from HR the way a flag-style boolean
    # can. Its state is instead DERIVED on emit from whether any gated sibling
    # contributed a token, which is exactly how FileMaker's own HR encodes it:
    # Import Records shows Table/method/charset only under Restore=True, and
    # FileMaker discards the stored import order when the flag is off.
    #
    # Without this the flag falls through to its catalog ``defaultValue`` (True for
    # both Restore params), so HR that says "no stored import order" would serialize
    # as "restore the stored order".
    #
    # The ``values[gi] == ""`` guard is what keeps the SaXML reader whole: on the HR
    # path a hidden param is excluded from matching so its slot is always empty, but
    # a SaXML decoder may have read the gate's real value from the source (Export
    # Records sets its own Restore), and that reading wins.
    implied_bool: dict[int, str] = {}
    for gi, gate in enumerate(params):
        # hrOffKeepsGated: an explicit On / Off from the HR names the state
        # outright: the gated companions are written as given either way.
        explicit = values[gi] if gate.raw.get("hrOffKeepsGated") and values[gi] in ("On", "Off") else ""
        if not gate.hr_hidden or gate.type != "boolean" or (values[gi] != "" and not explicit):
            continue
        gate_key = param_key(gate)
        on_value = ""  # the gate value that REVEALS a companion
        gates = False
        any_content = False
        for pi, p in enumerate(params):
            vw = p.visible_when
            if vw is None or vw.param != gate_key or not vw.values:
                continue
            gates = True
            if on_value == "":
                on_value = vw.values[0]
            if _trim(values[pi]) != "":
                any_content = True
        if not gates:
            continue  # hrHidden but nothing gates on it: default emit
        off_value = "False" if on_value == "True" else "True"
        if explicit:
            implied_bool[gi] = on_value if explicit == "On" else off_value
            continue
        implied_bool[gi] = on_value if any_content else off_value

    # G10 step-level: pre-resolve the attribute of every step-level enum or boolean
    # whose xmlElement names a wrapper; the wrapper open emits it inline and the
    # standalone param is skipped. A hidden boolean takes its derived state.
    for pi, p in enumerate(params):
        if p.type not in ("enum", "boolean") or p.parent_element or p.xml_element not in is_wrapper:
            continue
        if p.type == "boolean":
            v = implied_bool.get(pi) or _resolve_bool_state(p, values[pi])
        else:
            v = (p.default_value or "") if values[pi] == "" else values[pi]
        if v == "":
            continue
        attr = p.xml_attr or ("state" if p.type == "boolean" else "value")
        attr_str = " " + attr + '="' + esc_xml(v) + '"'
        wrapper_attr[p.xml_element] = attr_str
        if v != (p.default_value or ""):
            g10_standalone.append((p.xml_element, attr_str))
        skip_param[pi] = True

    # G10 nested attribute-bearing wrapper: the step-level rule one level down. An
    # enum or boolean INSIDE a group whose xmlElement names a wrapper other params
    # nest inside (parentElement "<its parent>/<it>") carries its value as that
    # wrapper's attribute: Insert from Device writes <ScanFrom type="Field"><Field
    # .../></ScanFrom> and <MaxDuration state="True"><Calculation>...</Calculation>
    # </MaxDuration>. FileMaker serializes such a wrapper in every state, child or
    # not (<ScanFrom type="Camera"/>, <MaxDuration state="False"/>), so it opens at
    # its own slot and closes self-closed when no child follows. A governed one is
    # gated like any companion; a hidden boolean takes its derived state.
    wrapper_attr_by_path: dict[str, str] = {}
    nested_wrapper_open: dict[int, str] = {}
    wrapper_paths: set[str] = set()
    for p in params:
        prefix = ""
        for seg in _split_path(p.parent_element or ""):
            prefix = seg if not prefix else prefix + "/" + seg
            wrapper_paths.add(prefix)
    for pi, p in enumerate(params):
        if not p.parent_element or p.type not in ("enum", "boolean"):
            continue
        if _split_element_attr(p.xml_element)[0]:
            continue
        path = p.parent_element + "/" + p.xml_element
        if path not in wrapper_paths:
            continue
        skip_param[pi] = True
        gov = governing_discriminator_for(entry, p)
        if gov is not None:
            dval = gov_discrim_value.get(gov.xml_element, gov.default_value or "")
            if not value_reveals_companion(gov, dval, param_key(p)):
                continue
        if p.type == "boolean":
            v = implied_bool.get(pi) or _resolve_bool_state(p, values[pi])
        else:
            v = _resolve_enum_xml_value(p, values[pi])
        attr = p.xml_attr or ("state" if p.type == "boolean" else "value")
        if v:
            wrapper_attr_by_path[path] = " " + attr + '="' + esc_xml(v) + '"'
        nested_wrapper_open[pi] = path

    prev_was_text_element = False
    open_groups: list[str] = []
    # Wrappers actually opened by an emitting child during the loop, so the
    # post-loop G10 standalone pass only injects for wrappers that never opened.
    wrapper_opened: set[str] = set()
    # len(xml) right after each open wrapper's start tag: a wrapper closed with
    # nothing written inside it closes self-closed (<ScanFrom type="Camera"/>).
    open_tag_end: list[int] = []

    def reconcile_wrappers(want: list[str]) -> None:
        """Keep the shared prefix of the open-wrapper stack, close what we left,
        open what is new (with any G10 attribute resolved for it)."""
        nonlocal xml
        common = 0
        while common < len(open_groups) and common < len(want) and open_groups[common] == want[common]:
            common += 1
        for k in range(len(open_groups), common, -1):
            if len(xml) == open_tag_end[k - 1]:
                xml = xml[:-2] + "/>\n"
            else:
                xml += "    </" + open_groups[k - 1] + ">\n"
        del open_groups[common:]
        del open_tag_end[common:]
        path = ""
        for k, seg in enumerate(want):
            path = seg if not path else path + "/" + seg
            if k < common:
                continue
            wa = wrapper_attr_by_path.get(path, wrapper_attr.get(seg, ""))
            xml += "    <" + seg + wa + ">\n"
            open_groups.append(seg)
            open_tag_end.append(len(xml))
            wrapper_opened.add(seg)

    for pi, param in enumerate(params):
        hr_value = values[pi]
        if pi in nested_wrapper_open:
            reconcile_wrappers(_split_path(nested_wrapper_open[pi]))
            prev_was_text_element = False
            continue
        if skip_param[pi]:
            continue

        is_text_element = (
            param.type in ("text", "name") and param.xml_element == "Text"
        )

        piece = ""
        gov = governing_discriminator_for(entry, param)
        gov_handled = False
        if gov is not None:
            dval = gov_discrim_value.get(gov.xml_element, gov.default_value or "")
            revealed = value_reveals_companion(gov, dval, param_key(param))
            if param.type == "boolean" and not revealed and param.omit_when_empty:
                gov_handled = True
            elif param.type == "boolean":
                attr = param.xml_attr or "state"
                if not revealed:
                    st = param.default_value if param.default_value else "False"
                else:
                    st = _resolve_bool_state(param, "Off" if hr_value == "" else hr_value)
                piece = "    <" + param.xml_element + " " + attr + '="' + st + '"/>'
                gov_handled = True
            elif not revealed:
                gov_handled = True

        if gov_handled:
            pass  # piece already decided (a value or intentionally empty)
        elif (
            param.type == "boolean"
            and param.visible_when is not None
            and param.visible_when.param
            and param.omit_when_empty
        ):
            # P7.3 governed-visibility boolean: a boolean whose PRESENCE (not just
            # value) is governed by a sibling enum's value declares a ``visibleWhen``
            # gate — the generic "governed by another param's enum value" primitive,
            # symmetric with the XML->HR param_visible skip and the discriminator-
            # revealed omit. When the gate value is not met FileMaker omits the
            # element ENTIRELY (confirmed live: Configure AI Account drops
            # <VerifySSLCertificates> for every LLMType except "Other"); when met it
            # emits with the normal flag-style presence semantics. Opt-in via
            # omitWhenEmpty. Benefits any step of this shape, not just #212.
            if _param_visible_hr(entry, values, param):
                piece = _emit_boolean(param, hr_value)
            # else: gate not met -> omit entirely (piece stays "")
        elif param.type == "boolean":
            if pi in implied_bool:
                attr = param.xml_attr or "state"
                piece = "    <" + param.xml_element + " " + attr + '="' + implied_bool[pi] + '"/>'
            else:
                piece = _emit_boolean(param, hr_value)
        elif param.type == "enum":
            if param.xml_element in discrim_value:
                attr = param.xml_attr or "value"
                piece = "    <" + param.xml_element + " " + attr + '="' + esc_xml(discrim_value[param.xml_element]) + '"/>'
            elif is_governing_discriminator(param):
                v = gov_discrim_value.get(param.xml_element, param.default_value or "")
                if param.enum_style == "text":
                    piece = "    <" + param.xml_element + ">" + esc_xml(v) + "</" + param.xml_element + ">"
                else:
                    attr = param.xml_attr or "value"
                    piece = "    <" + param.xml_element + " " + attr + '="' + esc_xml(v) + '"/>'
            elif param.omit_when_empty and not _trim(hr_value):
                pass  # present-driven enum omitted when unset
            else:
                check_menu_value(entry.name, param, _resolve_enum_xml_value(param, hr_value))
                piece = _emit_enum(param, hr_value)
        elif param.type in ("calculation", "calc"):
            if not param.omit_when_empty or _trim(hr_value):
                piece = "    <Calculation>" + cdata(hr_value) + "</Calculation>"
        elif param.type == "attrGroup":
            piece = _emit_attr_group(param, hr_value, resolver, projected_fields.get(pi))
        elif param.type == "bitmaskGroup":
            piece = _emit_bitmask_group(param, hr_value)
        elif param.type == "repeatGroup":
            piece = _emit_repeat_group(param, hr_value, resolver)
        elif param.type == "fieldList":
            if _trim(hr_value):
                piece = _emit_field_list(param, hr_value, resolver, entry, values)
        elif param.type == "namedCalc":
            if hr_value != "" or param.required:
                piece = _emit_named_calc(param, hr_value)
            elif param.raw.get("hrOmitAtDefault") and _raw_str(param.raw, "defaultValue"):
                # hrOmitAtDefault: no token is the catalog default, written back.
                piece = _emit_named_calc(param, _raw_str(param.raw, "defaultValue"))
        elif param.type == "parametersList":
            piece = _emit_parameters_list(param, hr_value)
        elif param.type == "findRequests":
            piece = _emit_find_requests(hr_value, resolver)
        elif param.type == "fieldOrVariable":
            piece = _emit_field_or_variable(param, hr_value, resolver, prev_was_text_element)
        elif param.type == "flagElement":
            if hr_value != "":
                piece = "    <" + param.xml_element + "/>"
        elif param.type == "field":
            if not param.omit_when_empty or _trim(hr_value):
                piece = "    " + _field_ref_xml(resolver, hr_value)
        elif param.type == "tableRef":
            if not _trim(hr_value):
                # A present-driven, gated table (Fine-Tune Model's training
                # <Table>, revealed only in the DataTable branch) opts into
                # omit_when_empty and emits nothing when unset.
                if not param.omit_when_empty:
                    piece = '    <Table id="" name=""/>'
            else:
                tid, tname = _resolve_table(_table_param_value(param, hr_value))
                piece = '    <Table id="' + str(tid) + '" name="' + esc_xml(tname) + '"/>'
        elif param.type == "tableOccurrence":
            # An unset present-driven TO (omit_when_empty) emits no <Table> —
            # matching FM's TrainingFile form; otherwise the TO always serializes.
            if _trim(hr_value) or not param.omit_when_empty:
                tid, tname = _resolve_table(_table_param_value(param, hr_value))
                piece = '    <Table id="' + str(tid) + '" name="' + esc_xml(tname) + '"/>'
        elif param.type == "fileReference":
            if _trim(hr_value):
                quoted, bare = _is_quoted_lone_variable(hr_value)
                emit_value = bare if quoted else hr_value
                piece = (
                    "    <"
                    + param.xml_element
                    + ' id="0" name="">\n      <UniversalPathList>'
                    + esc_xml(emit_value)
                    + "</UniversalPathList>\n    </"
                    + param.xml_element
                    + ">"
                )
        elif param.type == "reference":
            # Fixed-id built-ins (enumValues = id FM writes, hrEnumValues = name FM
            # displays) emit with their id: FM resolves some references by id alone
            # on paste (Install Menu Set's <CustomMenuSet>). Mirrors the reference.
            # An hr_quoted name came as one escaped literal (or FileMaker's own
            # quoted display); a built-in label (``<Current Table>``) comes bare.
            name = _table_param_value(param, hr_value)
            fixed_id = ""
            for k in sorted(param.hr_enum_values):
                label = param.hr_enum_values[k]
                if label and _ci_equals(label, name):
                    fixed_id, name = k, label
                    break
            if name and not fixed_id:
                name = check_roster_name(resolver, entry.name, param, name)
            if name != "" or param.required:
                wa = _raw_str(param.raw, "wrapperAttr")
                extra = " " + wa if wa else ""
                id_attr = ' id="' + esc_xml(fixed_id) + '"' if fixed_id else ""
                piece = "    <" + param.xml_element + id_attr + ' name="' + esc_xml(name) + '"' + extra + "/>"
        elif param.type == "layout":
            if param.discriminator:
                if pi in layout_piece:
                    piece = layout_piece[pi]
            else:
                # FileMaker's own line reads “Name” (TO): the curly quotes mark a
                # layout reference and the suffix is decoration, as for a
                # discriminated layout token.
                _, layout_token = _strip_resolved_layout_decoration(_trim(hr_value))
                layout_name = _unquote(layout_token)
                if layout_name == "" or _ci_equals(layout_name, "<unknown>"):
                    piece = '    <Layout id="0" name=""/>'
                else:
                    piece = _layout_ref_element(*resolver.resolve_layout(layout_name))
        elif param.type == "script":
            if not param.omit_when_empty or _trim(hr_value):
                # Cross-file reference (Perform Script id 1): FM renders a call into
                # another file as the positional token `"NAME" from file: "FILE"`.
                # When the catalog opts this script param into the from-file grammar
                # (``fromFileElement`` set), split that infix clause into a
                # <FileReference name="FILE"> sibling emitted BEFORE the <Script>,
                # carrying a <UniversalPathList>file:FILE</> child, and emit the
                # <Script> NAME-ONLY. FM binds the reference by the external-data-
                # source NAME when one of that name exists in the destination — the
                # path is then ignored (even a wrong path binds, no dialog), so an
                # in-solution cross-file call never regresses. When the destination
                # does NOT yet reference FILE, the child preserves the file name
                # (`from file: "FILE"`) and lets FM raise its normal locate prompt
                # (fail-loud) instead of a name-only reference's silent `from file:
                # ""` drop. The path uses the display NAME — the only value available
                # offline; name-binding makes the real filename moot for resolvable
                # references. The <Script> stays name-only: its binding id lives in
                # the OTHER file (absent from the current-file context), so resolving
                # it would bind the WRONG same-file script of the same name; FM shows
                # it <unknown> until rebound while the file + name survive intact.
                from_file_element = _raw_str(param.raw, "fromFileElement")
                file_name = ""
                script_token = hr_value
                if from_file_element:
                    marker = " from file: "
                    fp = hr_value.find(marker)
                    if fp != -1:
                        script_token = _trim(hr_value[:fp])
                        file_name = _unquote(_trim(hr_value[fp + len(marker):]))
                script_name = _unquote(script_token)
                if file_name:
                    script_xml = '    <Script name="' + esc_xml(script_name) + '"/>'
                    piece = (
                        "    <" + from_file_element + ' name="' + esc_xml(file_name) + '">\n'
                        + "      <UniversalPathList>file:" + esc_xml(file_name)
                        + "</UniversalPathList>\n    </" + from_file_element + ">\n"
                        + script_xml
                    )
                else:
                    sid, sname = resolver.resolve_script(script_name)
                    piece = '    <Script id="' + str(sid) + '" name="' + esc_xml(sname) + '"/>'
        elif param.type in ("text", "name") and (not param.omit_when_empty or _trim(hr_value)):
            emit_value = _text_param_value(param, hr_value)
            attrs = element_attr.get(param.xml_element, "")
            piece = "    <" + param.xml_element + attrs + ">" + esc_xml(emit_value) + "</" + param.xml_element + ">"
        # complex + unhandled types yield no piece.

        if piece == "":
            continue

        # Reconcile the open-wrapper stack with this param's parentElement path.
        reconcile_wrappers(_split_path(param.parent_element or ""))

        xml += piece + "\n"
        prev_was_text_element = is_text_element

    reconcile_wrappers([])

    # G10 non-default standalone survival: any G10 wrapper whose enum carried a
    # non-default value but whose lazy-open group never fired (no child emitted)
    # would otherwise drop its pre-resolved attribute. Emit the self-closing
    # <Wrapper attr="v"/> so the authored value survives the round-trip; the
    # default-valued case is never queued, so a bare default still emits nothing.
    for wrapper, attr_str in g10_standalone:
        if wrapper not in wrapper_opened:
            xml += "    <" + wrapper + attr_str + "/>\n"

    xml += "  </Step>"
    return xml
