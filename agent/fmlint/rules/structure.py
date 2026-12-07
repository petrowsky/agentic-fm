"""Structure rules S001–S011, S015 and S016 for FMLint.

These are tier-1 (offline) rules that validate the structural integrity
of fmxmlsnippet XML and human-readable FileMaker scripts.
"""

from ..engine import rule, LintRule
from ..types import Diagnostic, Severity


# ---------------------------------------------------------------------------
# S001 — well-formed-xml
# ---------------------------------------------------------------------------

@rule
class WellFormedXml(LintRule):
    """Check that the XML content is well-formed and parseable."""

    rule_id = "S001"
    name = "well-formed-xml"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        if parse_result.parse_error:
            sev = self.severity(config)
            return [Diagnostic(
                rule_id=self.rule_id,
                severity=sev,
                message=f"Malformed XML: {parse_result.parse_error}",
                line=0,
            )]
        return []


# ---------------------------------------------------------------------------
# S002 — correct-root
# ---------------------------------------------------------------------------

@rule
class CorrectRoot(LintRule):
    """Check root element is <fmxmlsnippet type="FMObjectList">."""

    rule_id = "S002"
    name = "correct-root"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        if parse_result.root is None:
            return []

        sev = self.severity(config)
        diags = []
        root = parse_result.root

        if root.tag != "fmxmlsnippet":
            diags.append(Diagnostic(
                rule_id=self.rule_id,
                severity=sev,
                message=f"Root element must be <fmxmlsnippet>, found <{root.tag}>",
                line=0,
            ))

        obj_type = root.get("type")
        if obj_type != "FMObjectList":
            diags.append(Diagnostic(
                rule_id=self.rule_id,
                severity=sev,
                message=f'Root type attribute must be "FMObjectList", found "{obj_type}"',
                line=0,
            ))

        return diags


# ---------------------------------------------------------------------------
# S003 — no-script-wrapper
# ---------------------------------------------------------------------------

@rule
class NoScriptWrapper(LintRule):
    """Check that steps are not wrapped in <Script> elements."""

    rule_id = "S003"
    name = "no-script-wrapper"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        if parse_result.root is None:
            return []

        sev = self.severity(config)
        diags = []
        for script_el in parse_result.root.iter("Script"):
            # Script references inside Perform Script steps have no Step
            # children — those are fine.  Only flag <Script> elements that
            # have a name attribute AND contain <Step> children.
            if script_el.get("name") and script_el.find("Step") is not None:
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(
                        f'Steps wrapped in <Script name="{script_el.get("name")}">. '
                        "Output steps only — do not wrap in <Script> tags."
                    ),
                    line=0,
                ))
        return diags


# ---------------------------------------------------------------------------
# S004 — step-attributes
# ---------------------------------------------------------------------------

@rule
class StepAttributes(LintRule):
    """Every <Step> must have enable, id, and name attributes."""

    rule_id = "S004"
    name = "step-attributes"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml"}
    tier = 1

    _REQUIRED = ("enable", "id", "name")

    def check_xml(self, parse_result, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for idx, step in enumerate(parse_result.steps):
            missing = [a for a in self._REQUIRED if step.get(a) is None]
            if missing:
                step_desc = step.get("name") or f"(step #{idx + 1})"
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(
                        f'Step "{step_desc}" missing required attribute(s): '
                        f'{", ".join(missing)}'
                    ),
                    line=idx + 1,
                ))
        return diags


# ---------------------------------------------------------------------------
# S005 / S006 / S007 — paired-blocks, else-ordering, inner-step-context
#
# These three rules share a single stack-based algorithm.  Each diagnostic
# is tagged with the appropriate rule_id:
#   S005 — unmatched openers / closers
#   S006 — Else ordering violations
#   S007 — inner steps outside their required block
# ---------------------------------------------------------------------------

PAIRED_STEPS = {
    "If": {"closer": "End If"},
    "Loop": {"closer": "End Loop"},
    "Open Transaction": {"closer": "Commit Transaction"},
}
CLOSER_TO_OPENER = {v["closer"]: k for k, v in PAIRED_STEPS.items()}
BLOCK_INNER_STEPS = {
    "Else If": "If",
    "Else": "If",
    "Exit Loop If": "Loop",
    "Revert Transaction": "Open Transaction",
}


def _check_block_pairing(steps_iter, sev_s005, sev_s006, sev_s007):
    """Shared stack-based block validation.

    *steps_iter* yields ``(name, line)`` tuples for each step.
    *sev_s005*, *sev_s006*, *sev_s007* are the configured severities for
    each rule.

    Returns a list of Diagnostic objects tagged S005 / S006 / S007.
    """
    diags = []

    # Stack entries: {"opener": str, "line": int, "has_else": bool}
    stack = []

    for name, line in steps_iter:
        # --- Opener ---
        if name in PAIRED_STEPS:
            stack.append({"opener": name, "line": line, "has_else": False})
            continue

        # --- Closer ---
        if name in CLOSER_TO_OPENER:
            expected_opener = CLOSER_TO_OPENER[name]
            if not stack:
                diags.append(Diagnostic(
                    rule_id="S005",
                    severity=sev_s005,
                    message=f'"{name}" without matching "{expected_opener}"',
                    line=line,
                ))
                continue

            top = stack[-1]
            if top["opener"] != expected_opener:
                diags.append(Diagnostic(
                    rule_id="S005",
                    severity=sev_s005,
                    message=(
                        f'"{name}" found but innermost open block is '
                        f'"{top["opener"]}" (opened at line {top["line"]})'
                    ),
                    line=line,
                ))
                # Pop anyway to try to recover alignment
                stack.pop()
            else:
                stack.pop()
            continue

        # --- Inner steps (Else, Else If, Exit Loop If, Revert Transaction) ---
        if name in BLOCK_INNER_STEPS:
            required_opener = BLOCK_INNER_STEPS[name]

            # Find the nearest enclosing block of the required type
            enclosing = None
            for entry in reversed(stack):
                if entry["opener"] == required_opener:
                    enclosing = entry
                    break

            if enclosing is None:
                diags.append(Diagnostic(
                    rule_id="S007",
                    severity=sev_s007,
                    message=f'"{name}" outside of "{required_opener}" block',
                    line=line,
                ))
                continue

            # Else-ordering checks (S006) — only for If-block inner steps
            if name == "Else":
                if enclosing["has_else"]:
                    diags.append(Diagnostic(
                        rule_id="S006",
                        severity=sev_s006,
                        message='Duplicate "Else" in the same If block',
                        line=line,
                    ))
                else:
                    enclosing["has_else"] = True

            elif name == "Else If":
                if enclosing["has_else"]:
                    diags.append(Diagnostic(
                        rule_id="S006",
                        severity=sev_s006,
                        message='"Else If" after "Else" — Else must be the last branch',
                        line=line,
                    ))

    # --- Unclosed blocks ---
    for entry in stack:
        expected_closer = PAIRED_STEPS[entry["opener"]]["closer"]
        diags.append(Diagnostic(
            rule_id="S005",
            severity=sev_s005,
            message=(
                f'"{entry["opener"]}" opened at line {entry["line"]} '
                f'has no matching "{expected_closer}"'
            ),
            line=entry["line"],
        ))

    return diags


@rule
class PairedBlocks(LintRule):
    """Validate block pairing (S005), Else ordering (S006), and inner-step context (S007)."""

    rule_id = "S005"
    name = "paired-blocks"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml", "hr"}
    tier = 1

    def _get_severities(self, config):
        """Look up configured severity for each of the three sub-rules."""
        sev_s005 = config.get_severity("S005", Severity.ERROR)
        sev_s006 = config.get_severity("S006", Severity.ERROR)
        sev_s007 = config.get_severity("S007", Severity.ERROR)
        return sev_s005, sev_s006, sev_s007

    def check_xml(self, parse_result, catalog, context, config):
        sev_s005, sev_s006, sev_s007 = self._get_severities(config)

        def xml_steps():
            for idx, step in enumerate(parse_result.steps):
                name = step.get("name", "")
                if name:
                    yield (name, idx + 1)

        return _check_block_pairing(xml_steps(), sev_s005, sev_s006, sev_s007)

    def check_hr(self, lines, catalog, context, config):
        sev_s005, sev_s006, sev_s007 = self._get_severities(config)

        def hr_steps():
            for ln in lines:
                if ln.is_comment or not ln.step_name:
                    continue
                yield (ln.step_name, ln.line_number)

        return _check_block_pairing(hr_steps(), sev_s005, sev_s006, sev_s007)


# ---------------------------------------------------------------------------
# S008 — known-step-name
# ---------------------------------------------------------------------------

@rule
class KnownStepName(LintRule):
    """Warn when a step name is not found in the catalog."""

    rule_id = "S008"
    name = "known-step-name"
    category = "structure"
    default_severity = Severity.WARNING
    formats = {"xml", "hr"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for idx, step in enumerate(parse_result.steps):
            name = step.get("name", "")
            if not name or name == "# (comment)":
                continue
            if not catalog.has_step(name):
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=f'Unknown step name: "{name}"',
                    line=idx + 1,
                ))
        return diags

    def check_hr(self, lines, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for ln in lines:
            if ln.is_comment or not ln.step_name:
                continue
            name = ln.step_name
            if name == "# (comment)":
                continue
            # All FM step names start with an uppercase letter.  Lines that
            # survive multiline merge but begin with lowercase are text
            # fragments (embedded JS/CSS/HTML), not real steps — skip them
            # to avoid false positives.  Matches the TypeScript linter's
            # filtering behaviour.
            if not name[0].isupper():
                continue
            if not catalog.has_step(name):
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=f'Unknown step name: "{name}"',
                    line=ln.line_number,
                ))
        return diags


# ---------------------------------------------------------------------------
# S009 — self-closing-match
# ---------------------------------------------------------------------------

@rule
class SelfClosingMatch(LintRule):
    """Warn when XML self-closing form does not match catalog expectation."""

    rule_id = "S009"
    name = "self-closing-match"
    category = "structure"
    default_severity = Severity.WARNING
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for idx, step in enumerate(parse_result.steps):
            name = step.get("name", "")
            if not name:
                continue
            expected = catalog.is_self_closing(name)
            if expected is None:
                continue  # Step not in catalog — S008 handles that

            has_children = len(step) > 0  # child elements
            has_text = step.text and step.text.strip()

            if expected and (has_children or has_text):
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(
                        f'Step "{name}" should be self-closing according to '
                        f"the catalog, but has child elements"
                    ),
                    line=idx + 1,
                ))
            elif not expected and not has_children and not has_text:
                # The catalog says it should have children but has none.
                # This is only a warning — some steps can legitimately have
                # all-optional params resulting in no children (e.g. a
                # comment step with no text).  Skip # (comment) since that
                # is explicitly allowed to be self-closing (blank line).
                if name in ("# (comment)", "Else", "End If", "End Loop",
                            "Commit Transaction", "Revert Transaction"):
                    continue
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(
                        f'Step "{name}" should have child elements according '
                        f"to the catalog, but is empty/self-closing"
                    ),
                    line=idx + 1,
                ))
        return diags


# ---------------------------------------------------------------------------
# S010 — empty-script
# ---------------------------------------------------------------------------

@rule
class EmptyScript(LintRule):
    """Info when script has no steps at all."""

    rule_id = "S010"
    name = "empty-script"
    category = "structure"
    default_severity = Severity.INFO
    formats = {"xml", "hr"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        if parse_result.ok and len(parse_result.steps) == 0:
            sev = self.severity(config)
            return [Diagnostic(
                rule_id=self.rule_id,
                severity=sev,
                message="Script contains no steps",
                line=0,
            )]
        return []

    def check_hr(self, lines, catalog, context, config):
        for ln in lines:
            if ln.step_name:
                return []
        sev = self.severity(config)
        return [Diagnostic(
            rule_id=self.rule_id,
            severity=sev,
            message="Script contains no steps",
            line=0,
        )]


# ---------------------------------------------------------------------------
# S011 — xml-comments
# ---------------------------------------------------------------------------

@rule
class XmlComments(LintRule):
    """Warn about XML comments which FileMaker silently discards."""

    rule_id = "S011"
    name = "xml-comments"
    category = "structure"
    default_severity = Severity.WARNING
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        raw = parse_result.raw_content
        if not raw:
            return []

        sev = self.severity(config)
        diags = []
        # Scan raw content for XML comments; report each occurrence
        start = 0
        first_found = False
        while True:
            pos = raw.find("<!--", start)
            if pos < 0:
                break
            # Calculate line number (1-based)
            line_num = raw.count("\n", 0, pos) + 1
            if not first_found:
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(
                        "XML comments (<!-- -->) are silently discarded by "
                        "FileMaker. Use # (comment) steps or disabled Insert "
                        "Text steps instead."
                    ),
                    line=line_num,
                ))
                first_found = True
            else:
                diags.append(Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message="Additional XML comment found",
                    line=line_num,
                ))
            # Skip past this comment to find the next
            end_pos = raw.find("-->", pos + 4)
            if end_pos < 0:
                break
            start = end_pos + 3

        return diags


# ---------------------------------------------------------------------------
# S015 — computed-style-integer
# ---------------------------------------------------------------------------
#
# Some steps store an option set twice: as readable attributes (a style name
# plus Yes/No toggles) and as one integer that packs the same choices into
# bits. New Window's <NewWndStyles Style="Card" Close="Yes" ... Styles="..."/>
# is the case today. FileMaker reads only the integer on paste and treats the
# style name and toggles as labels, so XML that names a style over the wrong
# integer silently builds the integer's window (Style="Card" over
# Styles="1026" pastes as a Document window, measured in FileMaker Pro 26.0.3).
#
# The check is driven entirely by the catalog's bitmaskGroup data (bit tables,
# per-style legal and default toggles), the same tables the HR -> XML emitter
# uses, so a new step or style is a catalog change, not a code change. Bits
# the catalog does not model are ignored, so FileMaker's own copy passes.
#
# The integer arithmetic below must stay equal to the emitter's
# (agent/scripts/catalog_emit.py, _compute_bitmask_integer and helpers);
# fmlint does not import agent/scripts, so test_fmlint_style_integer.py emits
# every style and toggle combination and asserts S015 accepts each one.
# An element with the integer and no style name passes as it is: FileMaker
# reads the integer, and there is no name for it to disagree with.

def _ci_equal(a, b):
    return a.strip().casefold() == b.strip().casefold()


def _bm_style_by_xml(param, value):
    for s in param.get("bitmaskStyles", []):
        if s.get("xmlValue", "") == value:
            return s
    return None


def _bm_style_by_hr(param, value):
    for s in param.get("bitmaskStyles", []):
        if _ci_equal(value, s.get("hrToken", "")):
            return s
        if any(_ci_equal(value, a) for a in s.get("aliases", [])):
            return s
    return None


def _bm_mask_for_flags(param, labels):
    mask = 0
    for label in labels:
        for f in param.get("bitmaskFlags", []):
            if _ci_equal(f.get("hrLabel", ""), label):
                mask |= int(f.get("bit", 0))
                break
    return mask


def _bm_integer(param, style, chrome):
    """The integer FileMaker writes for `style` with toggles `chrome`."""
    value = int(param.get("bitmaskBase", 0)) | int(style.get("baseBit", 0)) | chrome
    resize_bit = 0
    resize_label = param.get("bitmaskResizeFlag", "")
    if resize_label:
        resize_bit = _bm_mask_for_flags(param, [resize_label])
    if not (style.get("docResizable") and (chrome & resize_bit)):
        value |= int(param.get("bitmaskFixedBit", 0))
    return value & 0xFFFFFFFF


def _bm_style_of_integer(param, value):
    """The one style whose base bit `value` carries, or None."""
    found = [s for s in param.get("bitmaskStyles", []) if value & int(s.get("baseBit", 0))]
    return found[0] if len(found) == 1 else None


def _bm_known_bits(param):
    known = int(param.get("bitmaskBase", 0)) | int(param.get("bitmaskFixedBit", 0))
    for s in param.get("bitmaskStyles", []):
        known |= int(s.get("baseBit", 0))
    for f in param.get("bitmaskFlags", []):
        known |= int(f.get("bit", 0))
    return known


def _bm_compared_bits(param, style):
    """The bits an integer must agree on to make the style's window.

    FileMaker's own step inserted without its options dialog writes 3606018: no
    base bit, and the Dim parent window bit set on a Document. Its "New Window"
    Options dialog reads that as the Document with every control on, as it reads
    1076299266 (measured FileMaker Pro 26.0.3 on New Window and Go to Related
    Record), so neither the base bit nor a control the style cannot have is
    compared."""
    every = 0
    for f in param.get("bitmaskFlags", []):
        every |= int(f.get("bit", 0))
    illegal = every & ~_bm_mask_for_flags(param, style.get("legalFlags", []))
    return _bm_known_bits(param) & ~int(param.get("bitmaskBase", 0)) & ~illegal


@rule
class ComputedStyleInteger(LintRule):
    """Check a computed option integer agrees with the style it is written for."""

    rule_id = "S015"
    name = "computed-style-integer"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for idx, step in enumerate(parse_result.steps):
            step_name = step.get("name", "")
            entry = catalog.get(step_name) if step_name else None
            if not entry:
                continue
            for param in entry.get("params", []):
                if param.get("type") != "bitmaskGroup" or not param.get("bitmaskStyles"):
                    continue
                diags.extend(self._check_group(step, idx + 1, step_name, param, sev))
        return diags

    def _check_group(self, step, line, step_name, param, sev):
        parent = param.get("parentElement", "")
        base = step.find(parent) if parent else step
        group = base.find(param.get("xmlElement", "")) if base is not None else None
        if group is None:
            return []
        style_attr = param.get("bitmaskStyleAttr", "")
        value_attr = param.get("bitmaskValueAttr", "")
        given_style = group.get(style_attr)
        raw_value = group.get(value_attr)
        # The integer alone is complete: FileMaker reads it, and nothing disagrees.
        if given_style is None and raw_value is not None:
            return []

        style = param["bitmaskStyles"][0]
        if given_style is not None:
            style = _bm_style_by_xml(param, given_style) or _bm_style_by_hr(param, given_style)
            if style is None:
                allowed = ", ".join(s.get("xmlValue", "") for s in param["bitmaskStyles"])
                return [Diagnostic(
                    rule_id=self.rule_id,
                    severity=sev,
                    message=(f'{step_name}: {style_attr}="{given_style}" is not a value '
                             f"FileMaker has. Use one of: {allowed}."),
                    line=line,
                )]

        text = (raw_value or "").strip()
        value = int(text) if text.isascii() and text.isdigit() else None

        # FileMaker reads only the integer, so a toggle the element leaves out
        # reads as the integer's bit (a step FileMaker inserts fresh writes no
        # Toolbars, MenuBar or DimParentWindow), or as the style's default when
        # there is no integer; toggles the style cannot have are dropped, as
        # FileMaker drops them.
        unstated = value if value is not None else \
            _bm_mask_for_flags(param, style.get("defaultFlags", []))
        stated = 0
        for f in param.get("bitmaskFlags", []):
            bit = int(f.get("bit", 0))
            attr = group.get(f.get("xmlAttr", ""))
            on = _ci_equal(attr, "Yes") if attr is not None else bool(unstated & bit)
            if on:
                stated |= bit
        legal = _bm_mask_for_flags(param, style.get("legalFlags", []))
        chrome = stated & legal
        expect = _bm_integer(param, style, chrome)
        compared = _bm_compared_bits(param, style)
        if value is not None and value <= 0xFFFFFFFF and \
                (value & compared) == (expect & compared):
            return []

        style_name = style.get("xmlValue", "")
        if value is None:
            was = "missing" if raw_value is None else f'"{text}"'
        else:
            was = str(value)
        written = _bm_style_of_integer(param, value) if value is not None and value <= 0xFFFFFFFF else None
        if written is style:
            message = (f"{step_name}: {value_attr}={was} is a {style_name}, but its options "
                       f"differ from the Yes/No attributes, and FileMaker uses the "
                       f"integer's. Write {value_attr}=\"{expect}\" for the options as written.")
        else:
            message = (f"{step_name}: FileMaker reads {value_attr}, not {style_attr}. "
                       f"{value_attr} is {was}, which is not a {style_name}, so FileMaker "
                       f'would build a different window. Write {value_attr}="{expect}".')
        dropped = [f.get("hrLabel", "") for f in param.get("bitmaskFlags", [])
                   if (stated & int(f.get("bit", 0))) and not (legal & int(f.get("bit", 0)))]
        if dropped:
            message += f" {', '.join(dropped)} cannot be used with {style_name} and are left out."
        return [Diagnostic(
            rule_id=self.rule_id,
            severity=sev,
            message=message,
            line=line,
            fix_hint=f'{value_attr}="{expect}"',
        )]


# ---------------------------------------------------------------------------
# S016 — unknown-menu-value
# ---------------------------------------------------------------------------
#
# Every enum FileMaker reads from XML coerces a value it does not know to one of
# its choices, except the params the catalog marks `unknownValueBlanks` (Loop's
# FlushType, the DataSourceType of Read from Data File and Write to Data File).
# There FileMaker draws the menu blank (`Read from Data File [ ... ; Read as: ]`),
# and copying that step out of the Script Workspace crashes FileMaker (FileMaker
# Pro 26.0.3). The XML match is exact: `min` for `Min`, an empty value and the
# display label `UTF-8` for `2` all draw blank. A param also marked
# `absentValueBlanks` draws blank when its element is missing. In HR the token
# goes through the converters' mapping first (a display label or a differently
# cased value is written as FileMaker's value; an empty one as the default), so
# only a token that names no choice is an error. Mirrors the converters' refusal
# (agent/scripts/catalog_emit.py `check_menu_value`).

def _menu_value_params(catalog, step_name):
    entry = catalog.get(step_name) if step_name else None
    for p in (entry or {}).get("params", []):
        if (p.get("unknownValueBlanks") and p.get("type") == "enum"
                and p.get("enumStyle") != "text" and p.get("enumValues")):
            yield p


def _menu_value_label(param, value):
    return (param.get("hrEnumValues") or {}).get(value) or value


def _menu_value_choices(param, with_xml):
    out = []
    for v in param["enumValues"]:
        label = _menu_value_label(param, v)
        out.append(f"{label} (XML {v})" if with_xml and label != v else label)
    return ", ".join(out)


@rule
class UnknownMenuValue(LintRule):
    """An enum FileMaker draws blank for an unknown value must hold one of its choices."""

    rule_id = "S016"
    name = "unknown-menu-value"
    category = "structure"
    default_severity = Severity.ERROR
    formats = {"xml", "hr"}
    tier = 1

    def check_xml(self, parse_result, catalog, context, config):
        if not parse_result.ok:
            return []
        sev = self.severity(config)
        diags = []
        for idx, step in enumerate(parse_result.steps):
            step_name = step.get("name", "")
            for param in _menu_value_params(catalog, step_name):
                msg = self._xml_message(step, step_name, param)
                if msg:
                    diags.append(Diagnostic(rule_id=self.rule_id, severity=sev,
                                            message=msg, line=idx + 1))
        return diags

    @staticmethod
    def _xml_message(step, step_name, param):
        element = param.get("xmlElement", "")
        attr = param.get("xmlAttr") or "value"
        label = param.get("hrLabel") or element
        parent = param.get("parentElement", "")
        base = step.find(parent) if parent else step
        el = base.find(element) if base is not None else None
        if el is None:
            if not param.get("absentValueBlanks"):
                return None  # FileMaker supplies its default
            default = param.get("defaultValue", "")
            example = default if default in param["enumValues"] else param["enumValues"][0]
            return (f"{step_name}: the XML has no <{element}> element. FileMaker would paste "
                    f"{label} as an empty menu, and copying that step crashes FileMaker. Add "
                    f'<{element} {attr}="{example}"/> or another of: '
                    f"{_menu_value_choices(param, True)}.")
        # A missing attribute is an empty value, which FileMaker draws blank too.
        given = el.get(attr, "")
        if given in param["enumValues"]:
            return None
        return (f'{step_name}: {label} "{given}" (XML <{element} {attr}="{given}"/>) is not a '
                "choice FileMaker has. FileMaker would paste it as an empty menu, and copying "
                f"that step crashes FileMaker. Use one of: {_menu_value_choices(param, True)}.")

    def check_hr(self, lines, catalog, context, config):
        sev = self.severity(config)
        diags = []
        for ln in lines:
            if ln.is_comment or not ln.step_name:
                continue
            for param in _menu_value_params(catalog, ln.step_name):
                label = (param.get("hrLabel") or "").strip()
                if not label:
                    continue
                for token in ln.params or []:
                    head, sep, value = token.partition(":")
                    if not sep or head.strip().casefold() != label.casefold():
                        continue
                    value = value.strip()
                    names = list(param["enumValues"]) + \
                        [v for v in (param.get("hrEnumValues") or {}).values() if v]
                    if not value or any(_ci_equal(value, n) for n in names):
                        continue
                    diags.append(Diagnostic(
                        rule_id=self.rule_id,
                        severity=sev,
                        message=(f'{ln.step_name}: {label} "{value}" is not a choice FileMaker '
                                 "has. FileMaker would paste it as an empty menu, and copying "
                                 "that step crashes FileMaker. Use one of: "
                                 f"{_menu_value_choices(param, False)}."),
                        line=ln.line_number,
                    ))
        return diags
