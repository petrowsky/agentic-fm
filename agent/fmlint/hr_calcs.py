"""hr_calcs.py — the calculations of one HR step line, read from the step catalog.

An HR line mixes calculations with labeled options (`Table: “Clients”`,
`Read as: UTF-8`), flags (`Verify SSL Certificates`) and positional values that
are not calculations (a field target, a layout name). A rule that evaluates or
inspects calculations must take only the tokens that fill a calculation param:

- a ``Label: value`` token whose label is a calculation param's ``hrLabel``
  (or one of its ``hrLabelWhen`` labels) gives that calculation;
- a token naming any other param's label, a flag, or a label the catalog does
  not model (text before a lone ``:`` outside quotes, which no calculation
  holds) is not a calculation;
- the remaining bare tokens are positional. When every positional param of the
  step is a calculation they are all calculations; when their count equals the
  positional params' count they pair up in HR order (``hrSlot``, else catalog
  order). Otherwise which token is which cannot be told without the converters'
  full matcher, and none is returned.

The control-flow steps are hand-coded in the converters, and their HR labels are
not catalog data, so they are hand-coded here too, reading the forms the
converters read: the whole bracket of If, Else If and Exit Loop If; Exit
Script's first token, with or without its ``Text Result:`` / ``Result:`` label;
Set Variable's value (second token, ``Value:`` optional), its repetition
(third token, ``Repetition:`` optional) and a repetition drawn as a subscript on
the name (``$x[2]``). A step the catalog does not know yields nothing.
"""

from __future__ import annotations

import re

CALC_TYPES = {"calculation", "calc", "namedCalc"}

_WHOLE_BRACKET_STEPS = {"If", "Else If", "Exit Loop If"}
_EXIT_SCRIPT_LABELS = ["Text Result", "Result"]

# Text before a lone ':' with no quote in it: a label. FileMaker calculations
# have no ':' operator (only '::' in a field reference), so a calculation never
# reads this way unless the ':' is inside a string, which the quote test excludes.
_LABELED = re.compile(r'^[^"“”\'(\[]*?(?<!:):(?!:)')


def _labels(param: dict) -> list[str]:
    out = [param.get("hrLabel") or ""]
    out += [w.get("hrLabel") or "" for w in param.get("hrLabelWhen") or [] if isinstance(w, dict)]
    return sorted({lbl for lbl in out if lbl}, key=len, reverse=True)


def _label_value(token: str, labels: list[str]):
    for label in labels:
        head = token[: len(label) + 1]
        if head.casefold() == (label + ":").casefold() and token[len(label) + 1 : len(label) + 2] != ":":
            return token[len(label) + 1 :].strip()
    return None


def _unlabeled(token: str, labels: list[str]) -> str:
    """``token`` without a leading ``Label:`` from ``labels``."""
    value = _label_value(token, labels)
    return token if value is None else value


def _set_variable_calculations(tokens: list[str]) -> list[str]:
    """Set Variable's calculations: ``$name[rep] ; Value: v ; Repetition: r``,
    each label optional, the subscript and third token both optional."""
    found = []
    name = tokens[0] if tokens else ""
    if name.endswith("]") and "[" in name:
        sub = name[name.index("[") + 1 : -1].strip()
        if sub:
            found.append(sub)
    if len(tokens) > 1 and (value := _unlabeled(tokens[1], ["Value"])):
        found.append(value)
    if len(tokens) > 2 and (rep := _unlabeled(tokens[2], ["Repetition"])):
        found.append(rep)
    return found


def _drawn_empty(param: dict, value: str) -> bool:
    """FileMaker's line draws an empty calculation as the param's ``fmLineEmptyAs``
    placeholder (Perform Script's ``Specified: From list``, Perform JavaScript in
    Web Viewer's ``Object Name: <Active Object>``)."""
    placeholder = (param.get("fmLineEmptyAs") or "").strip()
    return bool(placeholder) and value.strip() == placeholder


def _is_flag(param: dict) -> bool:
    return bool(param.get("hrLabel")) and (
        bool(param.get("flagStyle")) or param.get("type") == "flagElement"
    )


def _renders_bare(param: dict) -> bool:
    """Whether the converters read this param from a bare (positional) token."""
    if param.get("hrBare"):
        return True
    if not param.get("hrLabel"):
        return True
    if param.get("hrLabeled"):
        return False
    kind = param.get("type")
    if kind in ("calc", "field", "script"):
        return True
    if kind in ("text", "name") and not param.get("parentElement"):
        return True
    return kind == "calculation" and not param.get("omitWhenEmpty")


def _hr_order(indexed: list) -> list:
    """``(index, param)`` pairs in HR order: by ``hrSlot``, else catalog order."""
    def key(item):
        i, p = item
        s = p.get("hrSlot")
        return s if isinstance(s, int) and s >= 0 else i

    return sorted(indexed, key=key)


def hr_calculations(step_name: str, tokens: list, catalog: dict) -> list[str]:
    """The calculation texts of one HR step line, in token order.

    ``tokens`` are the line's top-level ``;``-separated params; ``catalog`` maps a
    step name to its catalog entry."""
    tokens = [(t or "").strip() for t in tokens]
    if step_name in _WHOLE_BRACKET_STEPS:
        return [t for t in tokens if t]
    if step_name == "Exit Script":
        result = _unlabeled(tokens[0], _EXIT_SCRIPT_LABELS) if tokens else ""
        return [result] if result else []
    if step_name == "Set Variable":
        return _set_variable_calculations(tokens)

    entry = catalog.get(step_name) if step_name else None
    params = [p for p in (entry or {}).get("params", [])
              if not p.get("hrHidden") and p.get("type") != "complex"]
    if not any(p.get("type") in CALC_TYPES for p in params):
        return []

    found: list[tuple[int, str]] = []
    claimed: set[int] = set()
    free: list[tuple[int, str]] = []
    lead_for = -1  # a param whose fmLineLead was the previous token
    for ti, token in enumerate(tokens):
        if lead_for >= 0:
            pi, lead_for = lead_for, -1
            if params[pi].get("type") in CALC_TYPES and token:
                found.append((ti, token))
            continue
        lead = next((pi for pi, p in enumerate(params) if pi not in claimed
                     and p.get("fmLineLabel") == "" and p.get("fmLineLead")
                     and token.casefold() == p["fmLineLead"].strip().casefold()), -1)
        if lead >= 0:
            # FileMaker's line draws the value bare after the lead token
            # (`Specified: By name ; "a" & "b"`).
            claimed.add(lead)
            lead_for = lead
            continue
        owner = None
        for pi, p in enumerate(params):
            value = _label_value(token, _labels(p))
            if value is not None:
                owner = (pi, value)
                break
        if owner is not None:
            pi, value = owner
            if pi in claimed:
                continue  # a second token with this label belongs to something else
            claimed.add(pi)
            if params[pi].get("type") in CALC_TYPES and value and not _drawn_empty(params[pi], value):
                found.append((ti, value))
            continue
        if any(_is_flag(p) and token.casefold() == p["hrLabel"].casefold() for p in params):
            continue
        if token and _LABELED.match(token):
            continue  # a label the catalog does not model: not a calculation
        free.append((ti, token))

    positional = [p for pi, p in _hr_order(list(enumerate(params)))
                  if pi not in claimed and not _is_flag(p) and _renders_bare(p)]
    subscripted = {p.get("fmLineSubscriptOf") for pi, p in enumerate(params)
                   if pi not in claimed and p.get("fmLineSubscriptOf")
                   and p.get("type") in CALC_TYPES}
    if positional and all(p.get("type") in CALC_TYPES for p in positional):
        pairs, bare_is_calc = zip(free, positional), lambda p: True
    elif len(free) == len(positional):
        pairs, bare_is_calc = zip(free, positional), lambda p: p.get("type") in CALC_TYPES
    else:
        pairs = ()
    for (ti, t), p in pairs:
        if not t or _drawn_empty(p, t):
            continue
        bare, sub = _subscript_split(t, p, subscripted)
        if bare and bare_is_calc(p):
            found.append((ti, bare))
        if sub:
            found.append((ti, sub))
    return [t for _, t in sorted(found, key=lambda f: f[0])]


def _subscript_split(token: str, param: dict, subscripted: set) -> tuple[str, str]:
    """``(bare, subscript)`` of ``token``. FileMaker draws a calculated repetition
    as a subscript on the token of the sibling whose ``fmLineSubscriptOf`` names
    this param's key (``"$x"[$i]``, ``$result[$i]``), so the token holds the
    param's own value and the repetition calculation; any other token is
    ``(token, "")``. A ``\\"`` inside a quoted subscript is not modelled: such a
    token is left whole."""
    key = param.get("wrapperElement") or param.get("xmlElement")
    if key not in subscripted or not token.endswith("]"):
        return token, ""
    depth, quoted = 0, False
    for i in reversed(range(len(token))):
        ch = token[i]
        if ch == '"':
            quoted = not quoted
        elif quoted:
            continue
        elif ch == "]":
            depth += 1
        elif ch == "[":
            depth -= 1
            if depth == 0:
                bare, sub = token[:i].strip(), token[i + 1:-1].strip()
                return (bare, sub) if bare else (token, "")
    return token, ""
