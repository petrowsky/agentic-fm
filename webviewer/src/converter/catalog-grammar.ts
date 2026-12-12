/**
 * catalog-grammar.ts — the shared catalog grammar engine (TS port).
 *
 * A faithful TypeScript port of agent/scripts/catalog_grammar.py's XML→HR path:
 * one function per param type computes that param's HR fragment, and an
 * orchestrator renders the fragments in hrSlot order with discriminator /
 * visibility / label handling. Kept deliberately parallel to the Python module so
 * a facet added to one port is obviously missing from the other (see the plan's
 * "Python↔TS structural parity" risk).
 *
 * Like the reference converter (and the Python port), this reads directly from the
 * parsed fmxmlsnippet <Step> DOM element rather than through an intermediate
 * struct, so the output is byte-faithful to the proven grammar. Element traversal
 * uses ElementTree-`find` semantics — **direct children only** — never
 * `querySelector` (which would match descendants); see `findChild`/`findChildren`.
 *
 * The reference's per-param HR computation maps here to `computeParamHr` and its
 * whole-step renderer to `renderStepHr`.
 * Control-flow steps are NOT rendered here — they stay hand-coded in
 * steps/control.ts (the sanctioned exception), exactly as snippet_to_hr.py keeps
 * them hand-coded.
 */

import type { StepCatalogEntry } from './catalog-types';
// A cycle (catalog-emit imports this module); the function is only called after
// both modules have loaded.
import { layoutTokenReadsAs } from './catalog-emit';
import {
  hrSep,
  isCalcBackslash,
  isCalcCloseBracket,
  isCalcCloseParen,
  isCalcEscape,
  isCalcOpenBracket,
  isCalcOpenParen,
  isCalcQuote,
  quoteCalcLiteral,
  readsAsQuotedLiteralText,
  skipCalcLiteral,
} from './calc-literal';

// ---------------------------------------------------------------------------
// DOM helpers — ElementTree `.find` / `.findall` / `.text` semantics over a
// spec-compliant XML DOM (native DOMParser in the browser, linkedom in tests).
// Direct-child navigation only, matching Python's xml.etree.ElementTree.
// ---------------------------------------------------------------------------

/** First direct child element named `name` (ElementTree `parent.find(name)`). */
function findChild(parent: Element | null, name: string): Element | null {
  if (!parent) return null;
  for (const c of Array.from(parent.children)) {
    if (c.tagName === name) return c;
  }
  return null;
}

/** All direct child elements named `name` (ElementTree `parent.findall(name)`). */
function findChildren(parent: Element | null, name: string): Element[] {
  if (!parent) return [];
  return Array.from(parent.children).filter((c) => c.tagName === name);
}

/**
 * First direct child element named `name` whose attribute `attr` equals `value`
 * (ElementTree `parent.find("name[@attr='value']")`). Locates one of several
 * same-element typed children by its discriminator attribute — the typed-child
 * grammar (a <Field type="Messages"> vs <Field type="ToolCalls"> sibling).
 */
function findChildByAttr(
  parent: Element | null,
  name: string,
  attr: string,
  value: string,
): Element | null {
  if (!parent) return null;
  for (const c of Array.from(parent.children)) {
    if (c.tagName === name && (c.getAttribute(attr) ?? '') === value) return c;
  }
  return null;
}

/**
 * Text directly inside `el` (ElementTree `.text`). Every text-bearing element in
 * the catalog grammar (Calculation, Text, Name, UniversalPathList, field text) is
 * a leaf, so `textContent` — which decodes entities and includes CDATA content in
 * both native DOM and linkedom — is equivalent to ElementTree's leading `.text`.
 */
function elemText(el: Element | null): string {
  return el ? (el.textContent ?? '') : '';
}

/** ElementTree `_child_text`: text of the direct child named `name`. */
function childText(parent: Element | null, name: string): string {
  return elemText(findChild(parent, name));
}

/** ElementTree `_child_attr`: attribute `attr` of the direct child named `name`. */
function childAttr(parent: Element | null, name: string, attr: string): string {
  const c = findChild(parent, name);
  return c ? (c.getAttribute(attr) ?? '') : '';
}

/**
 * Find a direct child by its canonical `name`; if absent and the name carries
 * declared aliases, retry each legacy synonym in order (element-alias grammar).
 * Mirrors Python `_aliased_child`.
 */
function aliasedChild(
  parent: Element | null,
  name: string,
  aliases?: Record<string, string[]>,
): Element | null {
  if (parent === null) return null;
  const c = findChild(parent, name);
  if (c !== null) return c;
  for (const syn of aliases?.[name] ?? []) {
    const s = findChild(parent, syn);
    if (s !== null) return s;
  }
  return null;
}

/** Follow a '/'-delimited direct-child path from `step` (ElementTree find path),
 * resolving each segment alias-tolerantly (element-alias grammar). */
function descendPath(
  step: Element | null,
  path: string,
  aliases?: Record<string, string[]>,
): Element | null {
  let n: Element | null = step;
  for (const seg of path.split('/')) {
    if (!seg) continue;
    if (n === null) return null;
    n = aliasedChild(n, seg, aliases);
  }
  return n;
}

// ---------------------------------------------------------------------------
// String helpers
// ---------------------------------------------------------------------------
function ciEquals(a: string, b: string): boolean {
  return a.toLowerCase() === b.toLowerCase();
}

/** G11 'Elem/@attr' notation → [true, 'Elem', 'attr']; else [false, '', '']. */
function splitElementAttr(xmlElement: string): [boolean, string, string] {
  const pos = xmlElement.indexOf('/@');
  if (pos === -1) return [false, '', ''];
  return [true, xmlElement.slice(0, pos), xmlElement.slice(pos + 2)];
}

/**
 * Join HR tokens with `sep`, breaking the line before a separator that a
 * trailing `//` comment would otherwise swallow (calc-literal.ts hrSep).
 */
function hrJoin(items: string[], sep: string): string {
  let out = '';
  items.forEach((item, i) => {
    if (i) out += hrSep(items[i - 1], sep);
    out += item;
  });
  return out;
}

function joinWithComma(items: string[]): string {
  return hrJoin(items, ', ');
}

// Group-value quoting (attr / text kinds). A group body (`k1=v1, k2=v2` /
// `entry | entry`) is split back by splitters that step over calculation text
// literals (calc-literal.ts), so a quoted value is written as one: an embedded
// `"` is doubled, any other delimiter (`“ ” „ ‟ ＂`) and any backslash form
// (`\ ＼ ﹨`) that would otherwise escape the next character, or the closing
// quote, are backslash-escaped. A value needs quoting when it carries a character
// some splitter reading it back treats as structure: a comma; a `;`, the step's
// own parameter separator, which a path list from FileMaker's Specify XML and XSL
// Options dialog holds (`file:a.xml;$b`); any parenthesis, bracket or brace form,
// whose depth the splitters count, so an unbalanced one (`file:a(1.xml`) would
// glue the rest of the step onto the value; any of the six delimiters; or
// leading/trailing whitespace (Execute SQL's tab `FieldDelimiter`). `calc`
// children are never quoted: a well-formed calculation is already
// literal/paren-nested.
function needsGroupQuote(v: string): boolean {
  if (!v) return false;
  const ws = ' \t\n\r';
  if (ws.includes(v[0]) || ws.includes(v[v.length - 1])) return true;
  for (const c of v) {
    if (',;{}'.includes(c) || isCalcQuote(c)) return true;
    if (isCalcOpenParen(c) || isCalcCloseParen(c) || isCalcOpenBracket(c) || isCalcCloseBracket(c)) return true;
  }
  return false;
}

export function groupQuoteValue(v: string): string {
  if (!needsGroupQuote(v)) return v;
  let out = '"';
  for (let i = 0; i < v.length; i++) {
    const c = v[i];
    if (c === '"') out += '""';
    else if (isCalcQuote(c)) out += '\\' + c; // “ ” „ ‟ ＂
    else if (isCalcBackslash(c) && (i === v.length - 1 || isCalcEscape(v, i))) out += '\\' + c;
    else out += c;
  }
  return out + '"';
}

/**
 * Read back a groupQuoteValue token: one well-formed calculation literal spanning
 * the whole token is decoded (doubled delimiters and backslash escapes resolved);
 * any other `"`-wrapped token keeps the historical reading (strip the outer
 * quotes, undouble `""`); anything else is returned as is.
 */
export function groupUnquoteValue(v: string): string {
  if (v.length < 2 || v[0] !== '"' || v[v.length - 1] !== '"') return v;
  const lit = skipCalcLiteral(v, 0);
  if (lit.closed && lit.end === v.length) return lit.decoded;
  return v.slice(1, -1).replace(/""/g, '"');
}

// ---------------------------------------------------------------------------
// Grammar model — mirrors Python catalog_grammar.py's StepParam / CatalogEntry:
// typed fields for the common facets + `raw` for the untyped long tail (bitmask
// tables, attrGroup/repeat field specs, entryElement/childElement, …).
// ---------------------------------------------------------------------------

/** One branch of a `discriminatorValues` map (mirrors DiscriminatorBranch). */
interface DiscriminatorBranch {
  hrToken: string | null;
  labeled: boolean | null;
  reveal: string[];
}

interface VisibleWhenRule {
  param: string;
  values: string[];
}

interface HrLabelRule {
  param: string;
  values: string[];
  hrLabel: string | null;
}

/** Faithful counterpart of Python's StepParam (typed fields + raw dict). */
export interface GrammarParam {
  xmlElement: string;
  type: string;
  hrLabel: string | null;
  required: boolean;
  xmlAttr: string | null;
  wrapperElement: string | null;
  parentElement: string | null;
  defaultValue: string | null;
  hrEnumValues: Record<string, string>;
  hrHiddenValues: string[];
  invertedHr: boolean | null;
  enumStyle: string | null;
  flagStyle: boolean | null;
  hrSlot: number | null;
  hrHidden: boolean | null;
  hrBare: boolean | null;
  // Inverse of hrBare: render a calc/field/script value WITH its hrLabel prefix and
  // match it by that label, even though those types are bare/positional by default.
  // FileMaker labels the same value type per step (Perform Script bare; Configure
  // Region Monitor Script's `Script: "…"`). Generic; needs a non-empty hrLabel.
  hrLabeled: boolean | null;
  // A literal-text param FileMaker displays quoted (`“x”`): rendered as one escaped
  // text literal (quoteCalcLiteral) and decoded on HR→XML. Generic; set only where
  // FileMaker quotes the value.
  hrQuoted: boolean | null;
  // The delimiter an hrQuoted param is written with: null = curly `“…”` (default);
  // 'straight' = `"…"` where FileMaker shows straight quotes (Perform AppleScript).
  hrQuoteStyle: string | null;
  // Governing discriminator: the separator FileMaker draws between the labeled
  // companions a value reveals (Insert from Device `Camera: Back; Resolution: Full`).
  hrRevealSeparator: string | null;
  omitWhenEmpty: boolean | null;
  discriminator: string | null;
  discriminatorValues: Record<string, DiscriminatorBranch>;
  visibleWhen: VisibleWhenRule | null;
  hrLabelWhen: HrLabelRule[];
  /** The full source object, for the untyped facet tail (matches Python `raw`). */
  raw: Record<string, unknown>;
}

export interface GrammarEntry {
  name: string;
  /** FileMaker's universal step-type id (the `<Step id="N">` constant), 0 if unknown. */
  id: number;
  params: GrammarParam[];
  /** Block role (open/close/middle/inner) for control-flow indentation, or null. */
  blockRole: string | null;
  /**
   * Element-alias grammar (mirrors Python `CatalogEntry.element_aliases`): map a
   * canonical element name (the last path segment) to its declared legacy
   * synonyms, so a drifted step reads either spelling (e.g. FileMaker serializes
   * Configure AI Account's wrapper as the typo'd `<SetLLMAccout>`/`<AccoutName>`
   * while the catalog names them `SetLLMAccount`/`AccountName`). Built at load
   * from each param's `wrapperElementAliases` / `parentElementAliases`.
   */
  elementAliases: Record<string, string[]>;
}

/**
 * Control-flow indentation for a step, derived from its catalog `blockPair` role
 * (replacing the former hard-coded name sets in xml-to-hr.ts):
 *   open   → indent the following lines (openAfter)
 *   close  → outdent this line (closeBefore)
 *   middle → both (Else / Else If)
 *   inner / none → neither (Exit Loop If, Revert Transaction, every data step)
 * This mirrors the (close_before, open_after) tuples snippet_to_hr.py hand-codes,
 * and additionally covers Open/Commit Transaction blocks via the same rule.
 */
export function blockIndent(name: string): { closeBefore: boolean; openAfter: boolean } {
  const role = getGrammarEntry(name)?.blockRole ?? null;
  return {
    closeBefore: role === 'close' || role === 'middle',
    openAfter: role === 'open' || role === 'middle',
  };
}

/**
 * The param-key rule (matches the reference converter and Python `param_key`): a
 * `namedCalc` param, or a wrapped `fieldOrVariable` target (Print PDF's
 * `UsePrintOptionsFrom` / `SavePrintOptionsTo`, both `<Field>`), keys off its
 * `wrapperElement`; any other param off its `xmlElement`.
 */
export function paramKey(p: GrammarParam): string {
  const gf = groupFieldsOf(p);
  // An attrGroup display projection shares its group's xmlElement.
  if (gf.length > 0) return p.xmlElement + '#' + gf[0];
  if ((p.type === 'namedCalc' || p.type === 'fieldOrVariable') && p.wrapperElement)
    return p.wrapperElement;
  return p.xmlElement;
}

/**
 * attrGroup display projection (`groupFields`): the top-level fields (attr /
 * text) of the sibling attrGroup sharing this param's xmlElement that this enum
 * is a view of. FileMaker draws Export Records' stored character set
 * (`Unicode (UTF-8)`) and Save Records as PDF's `Save to: File` / `Blank record,
 * with boxes` as tokens of their own; several fields join with `|`.
 */
export function groupFieldsOf(p: GrammarParam): string[] {
  const gf = p.raw.groupFields;
  return Array.isArray(gf) ? (gf as string[]) : [];
}

/** The attrGroup a display projection is a view of, or null. */
export function projectionOwner(entry: GrammarEntry, proj: GrammarParam): GrammarParam | null {
  for (const p of entry.params) {
    if (p.type === 'attrGroup' && p.xmlElement === proj.xmlElement
        && (p.parentElement || '') === (proj.parentElement || '')) return p;
  }
  return null;
}

/** A projection's raw value off its owning group element (fields joined `|`). */
function readProjectedValue(node: Element | null, owner: GrammarParam, proj: GrammarParam): string {
  if (node === null) return '';
  const fields = ((owner.raw.fields as Record<string, unknown>[]) ?? []);
  const vals: string[] = [];
  for (const key of groupFieldsOf(proj)) {
    const f = fields.find((x) => x.key === key);
    if (!f) continue;
    let v = '';
    if (f.kind === 'attr') v = node.getAttribute((f.xmlAttr as string) ?? '') ?? '';
    else if (f.kind === 'text') v = childText(node, (f.childElement as string) ?? '');
    if (v) vals.push(v);
  }
  return vals.join('|');
}

/** A gate's raw value: readEnumRawValue, or a projection's fields. */
function readGateRawValue(entry: GrammarEntry, step: Element, p: GrammarParam): string {
  if (groupFieldsOf(p).length === 0) return readEnumRawValue(step, p, entry.elementAliases);
  const owner = projectionOwner(entry, p);
  if (owner === null) return '';
  const base = !p.parentElement ? step : descendPath(step, p.parentElement, entry.elementAliases);
  return readProjectedValue(findChild(base, p.xmlElement), owner, p);
}

function buildDiscriminatorBranch(d: Record<string, unknown>): DiscriminatorBranch {
  return {
    hrToken: (d.hrToken as string) ?? null,
    labeled: (d.labeled as boolean) ?? null,
    reveal: Array.isArray(d.reveal) ? (d.reveal as string[]) : [],
  };
}

function buildParam(d: Record<string, unknown>): GrammarParam {
  const dvRaw = (d.discriminatorValues as Record<string, Record<string, unknown>>) ?? {};
  const discriminatorValues: Record<string, DiscriminatorBranch> = {};
  for (const [k, v] of Object.entries(dvRaw)) {
    discriminatorValues[k] = buildDiscriminatorBranch(v);
  }
  const vw = d.visibleWhen as Record<string, unknown> | undefined;
  const hlw = (d.hrLabelWhen as Record<string, unknown>[]) ?? [];
  // `flagBoolean` is normalized to `boolean` at load, exactly as the reference
  // converter does — the engine only has a `boolean` branch, so without this ~21
  // flag params (Paste, Sort Records, Save as*, …) would render as nothing. The
  // original label survives in `raw.type`. (This was the one real P6.2 port bug.)
  const rawType = (d.type as string) ?? '';
  const type = rawType === 'flagBoolean' ? 'boolean' : rawType;
  return {
    xmlElement: (d.xmlElement as string) ?? '',
    type,
    hrLabel: (d.hrLabel as string) ?? null,
    required: Boolean(d.required),
    xmlAttr: (d.xmlAttr as string) ?? null,
    wrapperElement: (d.wrapperElement as string) ?? null,
    parentElement: (d.parentElement as string) ?? null,
    defaultValue: (d.defaultValue as string) ?? null,
    hrEnumValues: (d.hrEnumValues as Record<string, string>) ?? {},
    hrHiddenValues: (d.hrHiddenValues as string[]) ?? [],
    invertedHr: (d.invertedHr as boolean) ?? null,
    enumStyle: (d.enumStyle as string) ?? null,
    flagStyle: (d.flagStyle as boolean) ?? null,
    hrSlot: typeof d.hrSlot === 'number' ? (d.hrSlot as number) : null,
    hrHidden: (d.hrHidden as boolean) ?? null,
    hrBare: (d.hrBare as boolean) ?? null,
    hrLabeled: (d.hrLabeled as boolean) ?? null,
    hrQuoted: (d.hrQuoted as boolean) ?? null,
    hrQuoteStyle: (d.hrQuoteStyle as string) ?? null,
    hrRevealSeparator: (d.hrRevealSeparator as string) ?? null,
    omitWhenEmpty: (d.omitWhenEmpty as boolean) ?? null,
    discriminator: (d.discriminator as string) ?? null,
    discriminatorValues,
    visibleWhen: vw ? { param: vw.param as string, values: (vw.values as string[]) ?? [] } : null,
    hrLabelWhen: hlw.map((x) => ({
      param: x.param as string,
      values: (x.values as string[]) ?? [],
      hrLabel: (x.hrLabel as string) ?? null,
    })),
    raw: d,
  };
}

function buildEntry(entry: StepCatalogEntry): GrammarEntry {
  const params = (entry.params as unknown as Record<string, unknown>[]) ?? [];
  // Element-alias grammar: gather each param's wrapper/parent synonyms, keyed by
  // the canonical element's last path segment (mirrors Python `from_dict`).
  const elementAliases: Record<string, string[]> = {};
  for (const p of params) {
    for (const [aliasKey, canonical] of [
      ['wrapperElementAliases', p.wrapperElement],
      ['parentElementAliases', p.parentElement],
    ] as const) {
      const syns = p[aliasKey];
      if (!canonical || !Array.isArray(syns)) continue;
      const seg = String(canonical).split('/').pop() as string;
      const bucket = (elementAliases[seg] ??= []);
      for (const s of syns) {
        if (typeof s === 'string' && !bucket.includes(s)) bucket.push(s);
      }
    }
  }
  return {
    name: entry.name,
    id: entry.id ?? 0,
    params: params.map(buildParam),
    blockRole: entry.blockPair?.role ?? null,
    elementAliases,
  };
}

// ---------------------------------------------------------------------------
// Grammar registry — populated once from the fetched catalog (see loadCatalog in
// hr-to-xml.ts). xmlToHr reads step rules from here.
// ---------------------------------------------------------------------------
const grammarRegistry = new Map<string, GrammarEntry>();
/** stepNameKey → the registered entry's real name. */
const grammarKeys = new Map<string, string>();

/**
 * The key two spellings of one step name share: edge whitespace trimmed, ASCII
 * letters lowered. FileMaker has changed a step name's casing between releases
 * (step 147 is `Set Field By Name` on 19.6-26.0 and `Set Field by Name` on 26.1),
 * and a few catalog names carry significant trailing whitespace the HR parser trims.
 */
export function stepNameKey(name: string): string {
  return name.trim().replace(/[A-Z]/g, (c) => c.toLowerCase());
}

/**
 * Build grammar entries from the catalog and register them (idempotent per call).
 * Throws when two names share a stepNameKey: the step a spelling reaches must not
 * depend on catalog order.
 */
export function initGrammar(catalog: StepCatalogEntry[]): void {
  for (const entry of catalog) {
    const key = stepNameKey(entry.name);
    const other = grammarKeys.get(key);
    if (other !== undefined && other !== entry.name) {
      throw new Error(
        `step names "${other}" and "${entry.name}" differ only in letter case or edge whitespace`);
    }
    grammarRegistry.set(entry.name, buildEntry(entry));
    grammarKeys.set(key, entry.name);
  }
}

/** The entry for `name`, else for the catalog name sharing its stepNameKey. */
export function getGrammarEntry(name: string): GrammarEntry | undefined {
  const exact = grammarRegistry.get(name);
  if (exact) return exact;
  const real = grammarKeys.get(stepNameKey(name));
  return real === undefined ? undefined : grammarRegistry.get(real);
}

/**
 * FileMaker's universal step-type id for `name` (the `<Step id="N">` constant),
 * resolved from the loaded catalog — 0 when the catalog isn't loaded or the name
 * is unknown. Mirrors the reference converter's own step-id lookup; shared so the
 * HR→XML emit path and control-flow hand-coders write the same real id FM does.
 */
export function resolveStepId(name: string): number {
  return getGrammarEntry(name)?.id ?? 0;
}

// ---------------------------------------------------------------------------
// Discriminator / visibility predicates (mirror the reference + Python port)
// ---------------------------------------------------------------------------
export function isGoverningDiscriminator(param: GrammarParam): boolean {
  return param.type === 'enum' && Object.keys(param.discriminatorValues).length > 0;
}

export function isDrivenDiscriminator(entry: GrammarEntry, param: GrammarParam): boolean {
  if (!param.xmlElement) return false;
  return entry.params.some((q) => q.type === 'layout' && q.discriminator === param.xmlElement);
}

/** Whether governing discriminator `discrim`'s XML `value` reveals companion `elem`. */
export function valueRevealsCompanion(
  discrim: GrammarParam,
  value: string,
  elem: string,
): boolean {
  const branch = discrim.discriminatorValues[value];
  if (branch === undefined) return false;
  return branch.reveal.includes(elem);
}

/**
 * Every label a param's HR token may carry — its base hrLabel plus any
 * `hrLabelWhen` variant labels — longest first (lexicographic tiebreak) with
 * duplicates removed. Ports the reference converter's candidate-label rule; the HR parse
 * matcher tries each so a variant-labeled value round-trips.
 */
export function candidateHrLabels(param: GrammarParam): string[] {
  const labels: string[] = [];
  if (param.hrLabel) labels.push(param.hrLabel);
  for (const v of param.hrLabelWhen) if (v.hrLabel) labels.push(v.hrLabel);
  labels.sort((a, b) => (a.length !== b.length ? b.length - a.length : a < b ? -1 : a > b ? 1 : 0));
  return labels.filter((l, i) => i === 0 || l !== labels[i - 1]);
}

export function governingDiscriminatorFor(
  entry: GrammarEntry,
  companion: GrammarParam,
): GrammarParam | null {
  if (!companion.xmlElement) return null;
  const ck = paramKey(companion);
  for (const p of entry.params) {
    if (p === companion || !isGoverningDiscriminator(p)) continue;
    for (const branch of Object.values(p.discriminatorValues)) {
      if (branch.reveal.includes(ck)) return p;
    }
  }
  return null;
}

function readEnumRawValue(
  step: Element,
  p: GrammarParam,
  aliases?: Record<string, string[]>,
): string {
  const base = !p.parentElement ? step : descendPath(step, p.parentElement, aliases);
  if (p.enumStyle === 'text') return childText(base, p.xmlElement);
  const attr = p.xmlAttr || 'value';
  return childAttr(base, p.xmlElement, attr);
}

function effectiveHrLabel(entry: GrammarEntry, step: Element, param: GrammarParam): string {
  for (const variant of param.hrLabelWhen) {
    for (const q of entry.params) {
      if (paramKey(q) !== variant.param) continue;
      const v = readGateRawValue(entry, step, q) || (q.defaultValue || '');
      if (variant.values.includes(v)) return variant.hrLabel || '';
      break;
    }
  }
  return param.hrLabel || '';
}

function paramVisible(entry: GrammarEntry, step: Element, param: GrammarParam): boolean {
  const vw = param.visibleWhen;
  if (vw === null || !vw.param) return true;
  for (const q of entry.params) {
    if (paramKey(q) !== vw.param) continue;
    const v = readGateRawValue(entry, step, q) || (q.defaultValue || '');
    if (vw.values.includes(v)) return true;
    // hrOffKeepsGated: FileMaker keeps this companion with the gate off, so the
    // HR shows it when it differs from its default.
    return q.raw.hrOffKeepsGated === true && keptWhileOff(entry, step, param);
  }
  return true;
}

/** The `hrOffKeepsGated` gate a param's `visibleWhen` names, or null. */
function offKeptGate(entry: GrammarEntry, param: GrammarParam): GrammarParam | null {
  const vw = param.visibleWhen;
  if (vw === null || !vw.param) return null;
  const q = entry.params.find((x) => paramKey(x) === vw.param);
  return q !== undefined && q.raw.hrOffKeepsGated === true ? q : null;
}

/**
 * Whether a companion of an `hrOffKeepsGated` gate holds a value other than its
 * default: a token, and for an enum not its default's label. The emitter writes
 * the default back, so only these need the HR.
 */
function keptWhileOff(entry: GrammarEntry, step: Element, param: GrammarParam): boolean {
  const val = computeParamHr(entry, step, param);
  if (!val) return false;
  if (param.type === 'enum') {
    const d = param.defaultValue || '';
    return val !== (param.hrEnumValues[d] || d);
  }
  return true;
}

/**
 * The explicit state an `hrOffKeepsGated` gate prints, or '' when HR -> XML
 * derives the stored one from its companions (on exactly when one has a token):
 * `<hrLabel>: Off` when off while a companion holds a non-default value (Import
 * Records' `Specify import order: Off`), `<hrLabel>: On` when on while no
 * companion prints a token (Sort Records with Restore on and no sort order,
 * which FileMaker runs as no sort; Restore off re-sorts by the last sort order).
 */
function gateStateToken(entry: GrammarEntry, step: Element, gate: GrammarParam): string {
  const key = paramKey(gate);
  const gated = entry.params.filter(
    (q) => q.visibleWhen !== null && q.visibleWhen.param === key && q.visibleWhen.values.length > 0,
  );
  if (gated.length === 0 || !gate.hrLabel) return '';
  const v = readGateRawValue(entry, step, gate) || (gate.defaultValue || '');
  if (gated[0].visibleWhen!.values.includes(v)) {
    if (gated.some((q) => computeParamHr(entry, step, q) !== '')) return '';
    return gate.hrLabel + ': On';
  }
  if (!gated.some((q) => keptWhileOff(entry, step, q))) return '';
  return gate.hrLabel + ': Off';
}

/** Indices in HR render order — catalog order unless some param sets hrSlot. */
export function hrParamOrder(entry: GrammarEntry): number[] {
  const order = entry.params.map((_, i) => i);
  if (!entry.params.some((p) => p.hrSlot !== null && p.hrSlot >= 0)) return order;
  // Stable sort by hrSlot (falling back to catalog index) — mirrors Python's
  // stable `sorted`; JS Array.sort is stable per spec (ES2019+).
  return order.sort((a, b) => {
    const sa = entry.params[a].hrSlot;
    const sb = entry.params[b].hrSlot;
    const ka = sa !== null && sa >= 0 ? sa : a;
    const kb = sb !== null && sb >= 0 ? sb : b;
    return ka - kb;
  });
}

/**
 * The calculation of FileMaker's calculated-repetition form for `fld`:
 * `repetition="0"` with a `<Repetition><Calculation>` as its next element
 * sibling. Empty otherwise (FileMaker ignores such a sibling unless the
 * `<Field>` says "0").
 */
function repetitionCalcOf(fld: Element): string {
  if (fld.getAttribute('repetition') !== '0') return '';
  let sib = fld.nextSibling;
  while (sib && sib.nodeType !== 1) sib = sib.nextSibling;
  if (!sib || (sib as Element).tagName !== 'Repetition') return '';
  return childText(sib as Element, 'Calculation');
}

/**
 * FileMaker's drawing of a field reference that names a table occurrence but no
 * field: it stores `<Field table="T" id="0" name=""/>` and draws
 * `T::<Field Missing>`. The emit side reads the sentinel back to the empty name.
 */
export const FIELD_MISSING_SENTINEL = '<Field Missing>';

/**
 * FileMaker's drawing of a field reference with no table and no field: it stores
 * `<Field table="" id="0" name=""/>` and draws `<Table Missing>` in the slot of a
 * single-field param (params marked `hrNoTableBlank` draw nothing). An absent
 * `<Field>` draws no field token. The emit side reads the sentinel back to the
 * empty reference.
 */
export const TABLE_MISSING_SENTINEL = '<Table Missing>';

/**
 * The HR token of a stored `<Field table id name/>`, drawn the way FileMaker
 * draws it: `Table::Field`, the bare name when there is no table, and
 * `Table::<Field Missing>` when there is a table but no field. No table and no
 * field is the unconfigured default and yields no token.
 */
function fieldRefHr(table: string, name: string): string {
  if (name) return !table ? name : table + '::' + name;
  if (table) return table + '::' + FIELD_MISSING_SENTINEL;
  return '';
}

/**
 * A single-field param's stored reference, drawn as FileMaker draws it:
 * `fieldRefHr`, plus `<Table Missing>` for no table and no field unless the
 * catalog marks the param `hrNoTableBlank`. Field lists, find requests and group
 * fields keep `fieldRefHr`: their unconfigured entries draw nothing.
 */
function fieldParamRefHr(param: GrammarParam, table: string, name: string): string {
  if (!table && !name && !param.raw.hrNoTableBlank) return TABLE_MISSING_SENTINEL;
  return fieldRefHr(table, name);
}

/**
 * Append FileMaker's `[N]` repetition subscript to a field/variable ref.
 *
 * FileMaker serializes a repetition as `repetition="N"` on the `<Field>`
 * (`<Field table="T" id="1" repetition="2" name="F"/>`, or
 * `<Field repetition="2">$var</Field>`) and writes the attribute only for N > 1;
 * its Script Workspace line shows `T::F[2]` / `$var[2]`. Repetition 1 is the
 * default and carries no subscript. A calculated repetition is `repetition="0"`
 * plus a `<Repetition><Calculation>` sibling, shown as `T::F[calc]`; a calc
 * ending in a `//` comment holding `]` or `;` gets a line break before the
 * closing `]`.
 */
function withRepetitionSuffix(ref: string, fld: Element): string {
  if (!ref) return ref;
  const calc = repetitionCalcOf(fld);
  if (calc) return ref + '[' + calc + hrSep(calc, ']');
  const rep = parseInt(fld.getAttribute('repetition') ?? '', 10);
  return rep > 1 ? ref + '[' + rep + ']' : ref;
}

// ---------------------------------------------------------------------------
// Group / repeat / list renderers
// ---------------------------------------------------------------------------
/**
 * Whether a group element is exactly its catalog default (`hrOmitAtDefault`):
 * every non-optional attr present at its `defaultValue`, every optional attr
 * absent, a calc / text child present holding its `defaultValue` when it has
 * one and absent otherwise (a calc's `requireAttr` reading its presence), no
 * field / script child, every sub-group present and at default. The element
 * the emitter writes back for an absent token.
 */
function groupAtDefault(node: Element, fields: Record<string, unknown>[]): boolean {
  for (const f of fields) {
    const kind = (f.kind as string) ?? '';
    const def = (f.defaultValue as string) ?? '';
    if (kind === 'attr') {
      const a = node.getAttribute((f.xmlAttr as string) ?? '');
      if (f.optional) {
        if (a !== null) return false;
        continue;
      }
      if (a === null || a !== def) return false;
    } else if (kind === 'text') {
      const child = findChild(node, (f.childElement as string) ?? '');
      if (!def) {
        if (child !== null) return false;
        continue;
      }
      if (child === null || elemText(child) !== def) return false;
    } else if (kind === 'calc') {
      const childEl = (f.childElement as string) ?? '';
      const calc = childEl ? findChild(node, childEl) : findChild(node, 'Calculation');
      const has = calc !== null;
      if (has !== (def !== '')) return false;
      if (calc !== null) {
        const v = childEl ? childText(calc, 'Calculation') : elemText(calc);
        if (v !== def) return false;
      }
      const req = (f.requireAttr as string) ?? '';
      if (req && node.getAttribute(req) !== (has ? 'True' : 'False')) return false;
    } else if (kind === 'group') {
      const sub = findChild(node, (f.element as string) ?? '');
      if (sub === null || !groupAtDefault(sub, (f.fields as Record<string, unknown>[]) ?? [])) {
        return false;
      }
    } else if (kind === 'field') {
      if (findChild(node, 'Field') !== null) return false;
    } else if (kind === 'fieldOrVariable') {
      const fld = findChild(node, 'Field');
      if (fld === null || elemText(fld).trim() || (fld.getAttribute('name') ?? '')) return false;
    } else if (kind === 'script') {
      if (findChild(node, (f.element as string) ?? '') !== null) return false;
    }
  }
  return true;
}

function renderGroupElement(node: Element, fields: Record<string, unknown>[]): string {
  const parts: string[] = [];
  for (const f of fields) {
    const kind = (f.kind as string) ?? '';
    const key = (f.key as string) ?? '';
    if (kind === 'attr') {
      const a = node.getAttribute((f.xmlAttr as string) ?? '');
      if (a !== null) parts.push(key + '=' + groupQuoteValue(a));
    } else if (kind === 'text') {
      const child = findChild(node, (f.childElement as string) ?? '');
      if (child !== null) parts.push(key + '=' + groupQuoteValue(elemText(child)));
    } else if (kind === 'calc') {
      const childEl = (f.childElement as string) ?? '';
      if (!childEl) {
        const c = findChild(node, 'Calculation');
        if (c !== null) parts.push(key + '=' + elemText(c));
      } else {
        const child = findChild(node, childEl);
        if (child !== null) parts.push(key + '=' + childText(child, 'Calculation'));
      }
    } else if (kind === 'field') {
      const fld = findChild(node, 'Field');
      if (fld !== null) {
        const table = fld.getAttribute('table') ?? '';
        const name = fld.getAttribute('name') ?? '';
        const ref = fieldRefHr(table, name);
        if (ref) parts.push(key + '=' + withRepetitionSuffix(ref, fld));
      }
    } else if (kind === 'script') {
      const sc = findChild(node, (f.element as string) ?? '');
      if (sc !== null) {
        const name = sc.getAttribute('name') ?? '';
        if (name) parts.push(key + '=' + groupQuoteValue(name));
      }
    } else if (kind === 'fieldOrVariable') {
      const fld = findChild(node, 'Field');
      if (fld !== null) {
        const text = elemText(fld).trim();
        if (text) {
          parts.push(key + '=' + groupQuoteValue(withRepetitionSuffix(text, fld)));
        } else {
          const table = fld.getAttribute('table') ?? '';
          const name = fld.getAttribute('name') ?? '';
          const ref = fieldRefHr(table, name);
          if (ref) parts.push(key + '=' + groupQuoteValue(withRepetitionSuffix(ref, fld)));
        }
      }
    } else if (kind === 'group') {
      const sub = findChild(node, (f.element as string) ?? '');
      if (sub !== null) {
        parts.push(
          key + '=(' + renderGroupElement(sub, (f.fields as Record<string, unknown>[]) ?? []) + ')',
        );
      }
    }
  }
  return joinWithComma(parts);
}

function renderRepeatGroup(container: Element, param: GrammarParam): string {
  const entryEl = (param.raw.entryElement as string) ?? '';
  const fields = (param.raw.fields as Record<string, unknown>[]) ?? [];
  const entries = findChildren(container, entryEl).map((e) => renderGroupElement(e, fields));
  return hrJoin(entries, ' | ');
}

/**
 * `hrPositionalKey`: FileMaker's own form for a repeatGroup -- one BARE token per
 * non-empty entry (that entry's positional field), joined ' ; ' (Show Custom
 * Dialog `... ; $a ; Invoices::Number`). `null` when that form would lose
 * information (another entry field off its default, an empty entry before a
 * filled one, or an entry count re-emit would not reproduce), so the caller keeps
 * the labeled body form. Mirrors the reference converter.
 */
function renderRepeatGroupPositional(container: Element, param: GrammarParam): string | null {
  const key = (param.raw.hrPositionalKey as string) ?? '';
  const fields = (param.raw.fields as Record<string, unknown>[]) ?? [];
  const pos = fields.find((f) => f.key === key);
  if (!pos) return null;
  const tokens: string[] = [];
  let count = 0;
  let sawEmpty = false;
  for (const e of findChildren(container, (param.raw.entryElement as string) ?? '')) {
    count++;
    for (const f of fields) {
      if (f === pos) continue;
      const got = renderGroupElement(e, [f]);
      const dflt = f.kind === 'attr'
        ? ((f.key as string) ?? '') + '=' + groupQuoteValue((f.defaultValue as string) ?? '')
        : '';
      if (got !== dflt) return null;
    }
    const body = renderGroupElement(e, [pos]);
    const prefix = key + '=';
    const v = body.startsWith(prefix) ? groupUnquoteValue(body.slice(prefix.length)) : '';
    if (!v.trim()) { sawEmpty = true; continue; }
    if (sawEmpty) return null;
    tokens.push(v);
  }
  if (count === 0) return '';
  if (tokens.length === 0) return null;
  const rc = Number(param.raw.repeatCount ?? 0) || 0;
  const expected = rc > 0 ? Math.max(rc, tokens.length) : tokens.length;
  if (count !== expected) return null;
  return hrJoin(tokens, ' ; ');
}

/**
 * The boolean option a `fieldFixedAttrs` `defaultWhenTrue` names:
 * `<group param key>/<field key>`, an `attr` field of a sibling attrGroup. Null
 * when the path does not resolve (the attribute then keeps its plain
 * `defaultValue`). Mirrors Python `resolve_bool_option`.
 */
export function resolveBoolOption(
  entry: GrammarEntry,
  path: string,
): { owner: GrammarParam; field: Record<string, unknown> } | null {
  const segs = String(path ?? '').split('/').filter((s) => s);
  if (segs.length !== 2) return null;
  const owner = entry.params.find(
    (q) => q.type === 'attrGroup' && groupFieldsOf(q).length === 0 && paramKey(q) === segs[0],
  );
  if (!owner) return null;
  const field = ((owner.raw.fields as Record<string, unknown>[]) ?? []).find(
    (f) => f.kind === 'attr' && ciEquals(String(f.key ?? ''), segs[1]),
  );
  return field ? { owner, field } : null;
}

/**
 * The default of a `fieldFixedAttrs` attribute in one step: its
 * `defaultWhenTrueValue` while the option `defaultWhenTrue` names is True, else
 * its `defaultValue`. `optionValue` is the option as the step states it, null or
 * '' when it states none (the option's own default). Mirrors Python
 * `field_fixed_default`.
 */
export function fieldFixedDefault(
  ff: Record<string, unknown>,
  entry: GrammarEntry | null,
  optionValue: string | null,
): string {
  const plain = (ff.defaultValue as string) ?? '';
  if (!entry || !ff.defaultWhenTrue) return plain;
  const src = resolveBoolOption(entry, String(ff.defaultWhenTrue));
  if (!src) return plain;
  const v = (optionValue ?? '').trim() || String(src.field.defaultValue ?? '');
  return v.toLowerCase() === 'true' ? ((ff.defaultWhenTrueValue as string) ?? '') : plain;
}

function fieldFixedDefaultXml(
  ff: Record<string, unknown>,
  entry: GrammarEntry | null,
  step: Element | null,
): string {
  const src = entry ? resolveBoolOption(entry, String(ff.defaultWhenTrue ?? '')) : null;
  let v: string | null = null;
  if (src && step) {
    const scope = src.owner.parentElement ? findChild(step, src.owner.parentElement) : step;
    const g = findChild(scope, src.owner.xmlElement);
    if (g) v = g.getAttribute(String(src.field.xmlAttr ?? ''));
  }
  return fieldFixedDefault(ff, entry, v);
}

/**
 * The HR suffix of a fieldList entry: each `fieldFixedAttrs` attribute that
 * declares `hrEntrySuffix` and differs from its default in this step, as
 * `<suffix><value>` after the entry's value. Import Records' FieldOptions
 * defaults to 2 while the step's AutoEnter is True (`defaultWhenTrue`), so
 * `Invoices::Name=Import:0` there and `Invoices::Date=Import:2` with AutoEnter
 * False.
 */
export function fieldEntrySuffix(
  param: GrammarParam,
  fieldNode: Element,
  entry: GrammarEntry,
  step: Element,
): string {
  let out = '';
  for (const ff of (param.raw.fieldFixedAttrs as Record<string, unknown>[] | undefined) ?? []) {
    const sep = (ff.hrEntrySuffix as string) ?? '';
    if (!sep) continue;
    const v = fieldNode.getAttribute((ff.xmlAttr as string) ?? '');
    if (v !== null && v !== fieldFixedDefaultXml(ff, entry, step)) out += sep + v;
  }
  return out;
}

/**
 * Inverse of fieldEntrySuffix: the entry's value without its suffixes, and each
 * suffix attribute's value by xmlAttr. The last declared suffix is taken first,
 * from the value's end.
 */
export function splitFieldEntrySuffix(
  param: GrammarParam,
  value: string,
): { value: string; found: Record<string, string> } {
  const found: Record<string, string> = {};
  const ffs = ((param.raw.fieldFixedAttrs as Record<string, unknown>[] | undefined) ?? []).slice().reverse();
  for (const ff of ffs) {
    const sep = (ff.hrEntrySuffix as string) ?? '';
    if (!sep) continue;
    const i = value.lastIndexOf(sep);
    if (i !== -1) {
      found[(ff.xmlAttr as string) ?? ''] = value.slice(i + sep.length).trim();
      value = value.slice(0, i);
    }
  }
  return { value: value.trim(), found };
}

function renderFieldList(
  container: Element,
  param: GrammarParam,
  entry: GrammarEntry,
  step: Element,
): string {
  const entryEl = (param.raw.entryElement as string) ?? '';
  const entryAttr = (param.raw.entryAttr as string) ?? '';
  const fieldWrapper = (param.raw.fieldWrapper as string) ?? '';
  const tokens: string[] = [];

  const emit = (entryNode: Element | null, fieldNode: Element | null): void => {
    if (fieldNode === null) return;
    const table = fieldNode.getAttribute('table') ?? '';
    const name = fieldNode.getAttribute('name') ?? '';
    const fieldref = fieldRefHr(table, name);
    let token = groupQuoteValue(fieldref);
    let value = '';
    if (entryAttr) {
      const attrNode = !entryEl ? fieldNode : entryNode;
      if (attrNode !== null) value = attrNode.getAttribute(entryAttr) ?? '';
    }
    const suffix = fieldEntrySuffix(param, fieldNode, entry, step);
    if (entryAttr || suffix) token += '=' + value + suffix;
    tokens.push(token);
  };

  if (entryEl) {
    for (const e of findChildren(container, entryEl)) {
      let fld: Element | null;
      if (fieldWrapper) {
        const w = findChild(e, fieldWrapper);
        fld = w !== null ? findChild(w, 'Field') : null;
      } else {
        fld = findChild(e, 'Field');
      }
      emit(e, fld);
    }
  } else {
    for (const fld of findChildren(container, 'Field')) emit(null, fld);
  }
  return tokens.join(', ');
}

// ---------------------------------------------------------------------------
// Bitmask helpers
// ---------------------------------------------------------------------------
function bitmaskStyleByXml(
  param: GrammarParam,
  v: string,
): Record<string, unknown> | null {
  for (const s of (param.raw.bitmaskStyles as Record<string, unknown>[]) ?? []) {
    if (s.xmlValue === v) return s;
  }
  return null;
}

function bitmaskMaskForFlags(param: GrammarParam, labels: string[]): number {
  let m = 0;
  for (const lbl of labels) {
    for (const f of (param.raw.bitmaskFlags as Record<string, unknown>[]) ?? []) {
      if (ciEquals((f.hrLabel as string) ?? '', lbl)) {
        m |= (f.bit as number) ?? 0;
        break;
      }
    }
  }
  return m;
}

// ---------------------------------------------------------------------------
// Per-param HR fragment
// ---------------------------------------------------------------------------
/** Compute one param's HR fragment ('' = no token), as the reference does. */
export function computeParamHr(entry: GrammarEntry, step: Element, param: GrammarParam): string {
  let val = '';
  let base = !param.parentElement ? step : descendPath(step, param.parentElement, entry.elementAliases);
  // A missing wrapper reads nothing. Never fall back to the step: a step-level
  // element of the same name belongs to another param (Perform Semantic Find's
  // target <Field> beside a nested LLMSemanticFind/SaveResult <Field>).
  if (base === null) base = step.ownerDocument.createElement(param.parentElement!.split('/').pop()!);
  const [isElemAttr, g11Elem, g11Attr] = splitElementAttr(param.xmlElement);
  const label = param.hrLabel || '';
  const ptype = param.type;

  if (ptype === 'boolean') {
    const battr = isElemAttr ? g11Attr : param.xmlAttr || 'state';
    const belem = isElemAttr ? g11Elem : param.xmlElement;
    const state = childAttr(base, belem, battr);
    if (state) {
      let stateTrue = state === 'True';
      if (param.invertedHr) stateTrue = !stateTrue;
      if (param.flagStyle) {
        if (stateTrue && label) val = label;
      } else if (Object.keys(param.hrEnumValues).length > 0) {
        val = param.hrEnumValues[state] ?? (stateTrue ? 'On' : 'Off');
        if (label) val = label + ': ' + val;
      } else {
        val = stateTrue ? 'On' : 'Off';
        if (label) val = label + ': ' + val;
      }
    }
  } else if (ptype === 'enum' && isDrivenDiscriminator(entry, param)) {
    // silent companion of a layout param
  } else if (ptype === 'enum') {
    if (groupFieldsOf(param).length > 0) {
      const owner = projectionOwner(entry, param);
      if (owner !== null) val = readProjectedValue(findChild(base, param.xmlElement), owner, param);
    } else if (param.enumStyle === 'text') {
      val = childText(base, param.xmlElement);
    } else {
      const eattr = isElemAttr ? g11Attr : param.xmlAttr || 'value';
      const eelem = isElemAttr ? g11Elem : param.xmlElement;
      val = childAttr(base, eelem, eattr);
    }
    // P7.2: FileMaker renders no token at all for some of an enum's values -- it
    // shows the companion the value reveals, in that companion's own slot
    // (`Go to Record/Request/Page [ With dialog: Off ; 1 ]` is the ByCalculation
    // form, and `1` is the row calculation, not the location).
    if (param.hrHiddenValues.includes(val || param.defaultValue || '\u0000')) {
      val = '';
    }
    if (!param.flagStyle && Object.keys(param.hrEnumValues).length > 0) {
      const mapped = param.hrEnumValues[val];
      if (mapped) val = mapped;
    }
    if (param.flagStyle) {
      val = val && val !== (param.defaultValue || '') && label ? label : '';
    } else if (val && label) {
      // P5.2d: the label may vary with a sibling enum's value (hrLabelWhen;
      // Insert from Device's `Flash:` / `Flashlight:`).
      val = effectiveHrLabel(entry, step, param) + ': ' + val;
    }
  } else if (ptype === 'calculation') {
    val = childText(base, 'Calculation');
    // Optional labeled calcs keep their label; legacy positional calcs stay bare
    // unless the catalog opts one in with hrLabeled (Rename File's "New name:").
    if (val && (param.omitWhenEmpty || param.hrLabeled) && label) val = label + ': ' + val;
  } else if (ptype === 'attrGroup') {
    let groupNode = findChild(base, param.xmlElement);
    // hrOmitAtDefault: a group at its catalog default prints nothing (FileMaker
    // draws `Speak [ ]` / `Create PDF [ ]`); the emitter writes it back.
    if (groupNode !== null && param.raw.hrOmitAtDefault === true
        && groupAtDefault(groupNode, (param.raw.fields as Record<string, unknown>[]) ?? [])) {
      groupNode = null;
    }
    if (groupNode !== null) {
      // A field a visible display projection prints as its own token is left
      // out of the body; one whose projection is hidden, or prints nothing (a
      // flagStyle projection at its default), stays: the emitter derives a
      // hidden gate from the projection's token, so a token that is not there
      // cannot carry the field back.
      const shown = new Set<string>();
      for (const q of entry.params) {
        const gf = groupFieldsOf(q);
        if (gf.length === 0 || q.xmlElement !== param.xmlElement
            || (q.parentElement || '') !== (param.parentElement || '')) continue;
        // With an hrOffKeepsGated gate a projection prints its field whenever it
        // is not the default, which the emitter writes back.
        if ((paramVisible(entry, step, q) || offKeptGate(entry, q) !== null)
            && computeParamHr(entry, step, q) !== '') gf.forEach((k) => shown.add(k));
      }
      const fields = ((param.raw.fields as Record<string, unknown>[]) ?? [])
        .filter((f) => !shown.has(f.key as string));
      const inner = renderGroupElement(groupNode, fields);
      if (inner) val = !label ? inner : label + ': ' + inner;
    }
  } else if (ptype === 'bitmaskGroup') {
    const g = findChild(base, param.xmlElement);
    const styles = (param.raw.bitmaskStyles as Record<string, unknown>[]) ?? [];
    if (g !== null && styles.length > 0) {
      const xmlStyle = g.getAttribute((param.raw.bitmaskStyleAttr as string) ?? '') ?? '';
      const st = bitmaskStyleByXml(param, xmlStyle) ?? styles[0];
      // FileMaker reads only the integer, so a toggle the element leaves out
      // reads as the integer's bit (a step FileMaker inserts fresh writes no
      // Toolbars, MenuBar or DimParentWindow), or as the style's default when
      // there is no numeric integer.
      const raw = (g.getAttribute((param.raw.bitmaskValueAttr as string) ?? '') ?? '').trim();
      const unstated = /^[0-9]+$/.test(raw)
        ? Number(raw)
        : bitmaskMaskForFlags(param, (st.defaultFlags as string[]) ?? []);
      let chrome = 0;
      for (const f of (param.raw.bitmaskFlags as Record<string, unknown>[]) ?? []) {
        const bit = (f.bit as number) ?? 0;
        const yn = g.getAttribute((f.xmlAttr as string) ?? '');
        if (yn !== null ? ciEquals(yn, 'Yes') : (unstated & bit) !== 0) chrome |= bit;
      }
      chrome &= bitmaskMaskForFlags(param, (st.legalFlags as string[]) ?? []);
      const defaults = bitmaskMaskForFlags(param, (st.defaultFlags as string[]) ?? []);
      const parts: string[] = [];
      // hrOmitAtDefault: a step whose line never draws the style (Go to Related
      // Record) prints nothing while it is the first style at its default chrome,
      // which HR -> XML with no token writes back.
      const atDefault = st === styles[0] && chrome === defaults;
      if (!(param.raw.hrOmitAtDefault === true && atDefault)) {
        if (label) parts.push(label + ': ' + ((st.hrToken as string) ?? ''));
        if (chrome !== defaults) {
          const lst = ((param.raw.bitmaskFlags as Record<string, unknown>[]) ?? [])
            .filter((f) => chrome & ((f.bit as number) ?? 0))
            .map((f) => (f.hrLabel as string) ?? '');
          const controlsLabel = (param.raw.hrControlsLabel as string) ?? '';
          parts.push(controlsLabel + ': ' + (lst.length > 0 ? lst.join(', ') : 'None'));
        }
      }
      val = parts.join(' ; ');
    }
  } else if (ptype === 'repeatGroup') {
    const container = findChild(base, param.xmlElement);
    const positional = container !== null && param.raw.hrPositionalKey
      ? renderRepeatGroupPositional(container, param) : null;
    if (positional !== null) {
      val = positional; // FileMaker's own bare form (lossless here)
    } else if (container !== null) {
      let inner = renderRepeatGroup(container, param);
      // FileMaker's default content prints no token; emit restores it.
      const dflt = (param.raw.hrDefault as string) ?? '';
      if (dflt && inner === dflt) inner = '';
      if (inner) val = !label ? inner : label + ': ' + inner;
    }
  } else if (ptype === 'fieldList') {
    const container = findChild(base, param.xmlElement);
    if (container !== null) {
      const inner = renderFieldList(container, param, entry, step);
      if (inner) val = !label ? inner : label + ': ' + inner;
    }
  } else if (ptype === 'namedCalc') {
    const wrapper = param.wrapperElement || param.xmlElement;
    // Element-alias grammar: match the wrapper by its canonical name, falling
    // back to any declared legacy synonym (e.g. AccoutName). Mirrors Python.
    const wnode = aliasedChild(base, wrapper, entry.elementAliases);
    val = wnode !== null ? childText(wnode, 'Calculation') : '';
    // hrOmitAtDefault: a calc holding its catalog default prints nothing; HR -> XML
    // writes the default back when no token is given (Trigger Claris Connect
    // Flow's cURL options, which FileMaker writes on insert and never draws).
    const dflt = typeof param.raw.defaultValue === 'string' ? param.raw.defaultValue : '';
    if (param.raw.hrOmitAtDefault && dflt && val === dflt) val = '';
    // hrBare params (Show Custom Dialog's Title/Message) print positionally
    // with no label, mirroring FileMaker; every other namedCalc keeps its label.
    if (val && !param.hrBare) {
      const lbl = effectiveHrLabel(entry, step, param);
      if (lbl) val = lbl + ': ' + val;
    }
  } else if (ptype === 'parametersList') {
    const wrapperName = param.xmlElement || 'Parameters';
    const wrapper = findChild(base, wrapperName);
    if (wrapper !== null) {
      const items = findChildren(wrapper, 'P')
        .map((p) => childText(p, 'Calculation'))
        .filter((t) => t);
      if (items.length > 0) {
        val = joinWithComma(items);
        if (label) val = label + ': ' + val;
      }
    }
  } else if (ptype === 'findRequests') {
    const query = findChild(base, 'Query');
    if (query !== null) {
      const rows: string[] = [];
      for (const rr of findChildren(query, 'RequestRow')) {
        const op = rr.getAttribute('operation') ?? '';
        const crits: string[] = [];
        for (const cr of findChildren(rr, 'Criteria')) {
          const fld = findChild(cr, 'Field');
          const table = fld !== null ? fld.getAttribute('table') ?? '' : '';
          const name = fld !== null ? fld.getAttribute('name') ?? '' : '';
          const text = childText(cr, 'Text');
          const fieldref = fieldRefHr(table, name);
          crits.push(!fieldref ? text : fieldref + ': ' + text);
        }
        let joined = crits.join(' & ');
        if (op === 'Exclude') joined = 'Omit ' + joined;
        rows.push(joined);
      }
      val = rows.join(' | ');
      if (val && label) val = label + ': ' + val;
    }
  } else if (ptype === 'fieldOrVariable') {
    // A typed same-element child (typeAttr/typeValue) is located by its
    // discriminator attribute rather than by position, so two typed <Field>
    // siblings under one wrapper never read each other's node. A wrapped target
    // (wrapperElement) sits in an element of its own (Print PDF's
    // <PrintSettings><UsePrintOptionsFrom><Field>) and is read only there.
    const scope = param.wrapperElement ? findChild(base, param.wrapperElement) : base;
    const typeAttr = (param.raw.typeAttr as string) ?? '';
    let fieldNode: Element | null = null;
    if (scope === null) {
      // The wrapper is absent: no target.
    } else if (typeAttr) {
      fieldNode = findChildByAttr(scope, 'Field', typeAttr, (param.raw.typeValue as string) ?? '');
    } else {
      fieldNode = findChild(scope, param.xmlElement);
      if (fieldNode === null) fieldNode = findChild(scope, 'Field');
    }
    if (fieldNode !== null) {
      const table = fieldNode.getAttribute('table') ?? '';
      const name = fieldNode.getAttribute('name') ?? '';
      const text = elemText(fieldNode);
      if (text && text[0] === '$') val = text;
      else if (name) val = fieldRefHr(table, name);
      else if (text) val = text;
      else val = fieldParamRefHr(param, table, name); // Table::<Field Missing>, <Table Missing>, or none
      val = withRepetitionSuffix(val, fieldNode);
      if (val && label) val = label + ': ' + val;
    }
  } else if (ptype === 'flagElement') {
    if (findChild(base, param.xmlElement) !== null && label) val = label;
  } else if (ptype === 'calc') {
    val = childText(base, 'Calculation');
    // hrLabeled: FileMaker labels this calc for some steps (inverse of bare).
    if (val && param.hrLabeled && label) val = label + ': ' + val;
  } else if (ptype === 'field') {
    const typeAttr = (param.raw.typeAttr as string) ?? '';
    let fieldNode: Element | null;
    if (typeAttr) {
      fieldNode = findChildByAttr(base, 'Field', typeAttr, (param.raw.typeValue as string) ?? '');
    } else {
      fieldNode = findChild(base, param.xmlElement);
      if (fieldNode === null) fieldNode = findChild(base, 'Field');
    }
    if (fieldNode !== null) {
      const table = fieldNode.getAttribute('table') ?? '';
      const name = fieldNode.getAttribute('name') ?? '';
      val = withRepetitionSuffix(fieldParamRefHr(param, table, name), fieldNode);
      // hrLabeled: label the field where FileMaker does (inverse of bare).
      if (val && param.hrLabeled && label) val = label + ': ' + val;
    }
  } else if (ptype === 'tableRef' || ptype === 'tableOccurrence') {
    const tableNode = findChild(base, 'Table');
    if (tableNode !== null) {
      const name = tableNode.getAttribute('name') ?? '';
      // Labeled (Go to Related Record's "From table") renders "Label: name";
      // label-less (Fine-Tune Model's positional training table) renders the
      // quoted TO name — the quoted positional spelling FM uses, like `layout`.
      // hrQuoted: FileMaker draws the labeled name quoted (Save Records as JSONL's
      // `Table: “Invoices”`); write it as one escaped literal.
      if (name && param.hrQuoted) {
        const q = quoteCalcLiteral(name);
        val = !label ? q : label + ': ' + q;
      } else if (name) val = !label ? '"' + name + '"' : label + ': ' + name;
    }
  } else if (ptype === 'fileReference') {
    const frNode = findChild(base, param.xmlElement);
    if (frNode !== null) {
      const path = childText(frNode, 'UniversalPathList');
      if (path) val = !label ? path : label + ': ' + path;
    }
  } else if (ptype === 'reference') {
    const refNode = findChild(base, param.xmlElement);
    if (refNode !== null) {
      let name = refNode.getAttribute('name') ?? '';
      // A fixed-id built-in reads by its id (FM's [File Default] is id="0" name="").
      const refId = refNode.getAttribute('id');
      const builtIn = refId !== null && !!param.hrEnumValues[refId];
      if (builtIn) name = param.hrEnumValues[refId!];
      if (name && param.hrQuoted && !builtIn) {
        // hrQuoted: FileMaker draws a named reference quoted (Truncate Table's
        // `Table: “Line Items”`); write it as one escaped literal. A built-in
        // stays bare, as FileMaker draws it (`<Current Table>`).
        const q = quoteCalcLiteral(name);
        val = !label ? q : label + ': ' + q;
      } else if (name) val = !label ? '"' + name + '"' : label + ': ' + name;
    }
  } else if (ptype === 'layout') {
    const layoutNode = findChild(base, 'Layout');
    if (param.discriminator) {
      const dest = childAttr(base, param.discriminator, 'value');
      if (ciEquals(dest, 'OriginalLayout')) val = 'original layout';
      // FileMaker's own spelling, angle-bracketed (measured 26.0.1).
      else if (ciEquals(dest, 'CurrentLayout')) val = '<Current Layout>';
      // FileMaker prints the calculation bare, with no keyword, and so do we,
      // except where the bare text would read back as another destination: a
      // quoted literal ("Invoices Details") or a field reference reads as the
      // named layout, a quoted "$var" as the variable. There the `by name:`
      // keyword keeps the destination.
      else if (ciEquals(dest, 'LayoutNameByCalc')) {
        const calc = childText(layoutNode, 'Calculation');
        val = layoutTokenReadsAs(calc, 'LayoutNameByCalc', calc) ? calc : 'by name: ' + calc;
      }
      // Deliberately NOT FileMaker's spelling: FM renders this exactly like
      // LayoutNameByCalc, so mirroring it would collapse the two destinations.
      else if (ciEquals(dest, 'LayoutNumberByCalc')) val = 'by number: ' + childText(layoutNode, 'Calculation');
      else {
        const name = layoutNode !== null ? layoutNode.getAttribute('name') ?? '' : '';
        val = name ? '"' + name + '"' : '<unknown>';
      }
      // The label belongs to THIS param ("Using layout: <token>"); the sibling
      // discriminator carries none, or the parse reads label plus payload as a
      // literal layout name.
      if (val && label) val = label + ': ' + val;
    } else if (layoutNode !== null || param.required) {
      const name = layoutNode !== null ? layoutNode.getAttribute('name') ?? '' : '';
      let tok = '';
      if (name) tok = '"' + name + '"';
      else if (param.required) tok = '<unknown>';
      if (tok) val = !label ? tok : label + ': ' + tok;
    }
  } else if (ptype === 'script') {
    const scriptNode = findChild(base, 'Script');
    if (scriptNode !== null) {
      const name = scriptNode.getAttribute('name') ?? '';
      if (name) val = '"' + name + '"';
    }
    // hrLabeled: FileMaker labels the script token for some steps (Configure Region
    // Monitor Script's "Script:") while others print it bare (Perform Script).
    if (val && param.hrLabeled && label) val = label + ': ' + val;
  } else if (ptype === 'text' || ptype === 'name') {
    val = childText(base, param.xmlElement);
    // hrQuoted: FileMaker displays this literal text quoted (`“x”`). Write it as one
    // escaped literal so an embedded quote, `;` or `]` cannot open a literal or end
    // the param/step on the way back.
    if (val && param.hrQuoted) {
      val = param.hrQuoteStyle === 'straight' ? quoteCalcLiteral(val, '"', '"') : quoteCalcLiteral(val);
    }
    // A grouped text param carries its label; step-level free text stays bare
    // unless the catalog opts it in with hrLabeled (Delete File's "Target file:").
    if (val && (param.parentElement || param.hrLabeled) && label) val = label + ': ' + val;
  }

  return val;
}

// ---------------------------------------------------------------------------
// Empty positional slots (HR render). The HR→XML parser hands bare tokens to
// bare-rendering params by POSITION, so a bare param whose value is empty must
// still hold its slot whenever a later positional token is rendered — otherwise
// that token slides into the empty param's slot (Set Next Serial Value with no
// field rendered `[ 100 ]` and read back as `<Field name="100"/>` with an empty
// calculation). A trailing empty slot is still dropped. Mirrors the reference.
// ---------------------------------------------------------------------------

/** Whether a param renders bare (positional) in HR — the pass-2 eligibility test. */
export function rendersBareInHr(param: GrammarParam): boolean {
  if (param.hrBare) return true; // per-param opt-in: FileMaker prints it bare
  if (!param.hrLabel) return true;
  // Inverse of hrBare: a calc/field/script, step-level text or legacy calculation
  // FileMaker renders WITH its label is matched by that label, never positionally.
  if (param.hrLabeled) return false;
  if (param.type === 'calc' || param.type === 'field' || param.type === 'script') return true;
  if (param.type === 'layout') return !param.hrLabel;
  if ((param.type === 'text' || param.type === 'name') && !param.parentElement) return true;
  if (param.type === 'calculation' && !param.omitWhenEmpty) return true;
  return false;
}

/**
 * Whether the HR parser reads `param` by position: pass-2 eligibility minus every
 * param pass 1 resolves without a positional token.
 */
function readsPositionally(entry: GrammarEntry, param: GrammarParam): boolean {
  if (param.hrHidden || param.type === 'complex' || param.type === 'bitmaskGroup') return false;
  if (param.flagStyle || param.type === 'flagElement') return false;
  if (isDrivenDiscriminator(entry, param) || isGoverningDiscriminator(param)) return false;
  return rendersBareInHr(param);
}

/**
 * Whether an EMPTY value of `param` renders as an empty slot when a later
 * positional token follows. A closed-vocabulary enum is excluded: the parser only
 * hands it a token naming one of its values, so an empty token would not fit.
 */
function emptyHoldsSlot(entry: GrammarEntry, param: GrammarParam): boolean {
  if (!readsPositionally(entry, param)) return false;
  return !closedVocabEnum(param);
}

/**
 * An optional field (a `field` param with `omitWhenEmpty`): FileMaker keeps the
 * step with no <Field> and draws no field token for it (`Set Field [ 1 ]`), so
 * the token in its slot may be the next param's.
 */
export function shapeDiscriminatedField(param: GrammarParam): boolean {
  return param.type === 'field' && param.omitWhenEmpty === true;
}

/**
 * Whether `token` has the shape of a field reference: FileMaker always draws a
 * field qualified (`Table::Field`, `Table::Field[2]`, `Table::<Field Missing>`)
 * or as the `<Table Missing>` sentinel. A quoted string, a `$variable`, a number
 * or an expression is a calculation or a path.
 */
export function readsAsFieldToken(token: string): boolean {
  const t = token.trim();
  if (t.length >= 2 && t.startsWith('<') && t.endsWith('>')) return true;
  if (!t || t.startsWith('$')) return false;
  for (const bad of ['"', '\u201c', '&', '(', '\u00b6']) if (t.includes(bad)) return false;
  return t.includes('::');
}

/**
 * An enum that declares its vocabulary (`enumValues`): the only kind the positional
 * pass checks a token against, so a token naming one of its values identifies it.
 * Port of ClosedVocabEnum.
 */
export function closedVocabEnum(param: GrammarParam): boolean {
  const enumValues = (param.raw.enumValues as string[] | undefined) ?? [];
  return param.type === 'enum' && enumValues.length > 0;
}

/** A rendered token, tagged with whether the parser reads it by position. */
interface HrToken {
  text: string;
  positional: boolean;
  holdsSlot: boolean;
  /** A closed-vocabulary enum's value (closedVocabEnum). */
  closedVocab?: boolean;
  /** An optional field: the parser tells its token by shape (shapeDiscriminatedField). */
  fieldShape?: boolean;
}

function paramToken(entry: GrammarEntry, param: GrammarParam, val: string): HrToken {
  let positional = readsPositionally(entry, param);
  if (param.type === 'repeatGroup' && param.raw.hrPositionalKey && val) {
    const label = param.hrLabel || '';
    positional = !label || !val.toLowerCase().startsWith((label + ':').toLowerCase());
  }
  return {
    text: val,
    positional,
    holdsSlot: emptyHoldsSlot(entry, param),
    closedVocab: closedVocabEnum(param),
    fieldShape: shapeDiscriminatedField(param),
  };
}

/** A governing discriminator's HR tokens. Port of RenderDiscriminatorGroupTokens. */
/**
 * A SHAPE-ROUTED governing discriminator: exactly two of its values render no token
 * of their own and each reveal ONE bare companion, one of them `hrQuoted`.
 * FileMaker's line then shows only the companion (Perform AppleScript: Text mode
 * prints the quoted literal, Calculation mode the calculation), so the reader tells
 * the values apart by the token's shape (`readsAsQuotedLiteralText`). Returns
 * `{ quoted, other }`, or null. Port of ShapeRoutedValues.
 */
export function shapeRoutedValues(
  entry: GrammarEntry,
  discrim: GrammarParam,
): { quoted: string; other: string } | null {
  if (!isGoverningDiscriminator(discrim)) return null;
  let quoted = '';
  let other = '';
  let routed = 0;
  for (const [value, spec] of Object.entries(discrim.discriminatorValues)) {
    if (spec.hrToken || spec.labeled || spec.reveal.length !== 1) continue;
    const c = entry.params.find((q) => paramKey(q) === spec.reveal[0]);
    if (!c || !rendersBareInHr(c)) continue;
    routed++;
    if (c.hrQuoted) quoted = value;
    else other = value;
  }
  if (routed !== 2 || !quoted || !other) return null;
  return { quoted, other };
}

function renderDiscriminatorGroupTokens(
  entry: GrammarEntry,
  step: Element,
  param: GrammarParam,
): HrToken[] {
  const value = readEnumRawValue(step, param, entry.elementAliases) || (param.defaultValue || '');
  const branch = param.discriminatorValues[value];
  if (branch === undefined) {
    const mapped = param.hrEnumValues[value] || value;
    const label = param.hrLabel || '';
    // Unlabeled, pass 1 cannot claim it, so the parser reads it by position.
    return !label
      ? [{ text: mapped, positional: true, holdsSlot: false }]
      : [{ text: label + ': ' + mapped, positional: false, holdsSlot: false }];
  }
  if (branch.hrToken) return [{ text: branch.hrToken, positional: false, holdsSlot: false }];
  const parts: HrToken[] = [];
  if (branch.labeled && param.hrLabel) {
    const mapped = param.hrEnumValues[value] || value;
    parts.push({ text: param.hrLabel + ': ' + mapped, positional: false, holdsSlot: false });
  }
  // A revealed companion is positional like any bare param, so it keeps its empty
  // slot (the caller drops it unless a later positional follows).
  // hrRevealSeparator: consecutive labeled (non-positional) companion tokens merge
  // into one, joined the way FileMaker draws them; the parser splits on `;`
  // regardless, so the merge is render-only.
  const firstCompanion = parts.length;
  const sep = param.hrRevealSeparator || '';
  const pushCompanion = (tok: HrToken): void => {
    // An empty token that holds no slot renders nothing; dropping it keeps the
    // companions on either side adjacent for the merge.
    if (!tok.text && !tok.holdsSlot) return;
    const last = parts[parts.length - 1];
    if (sep && tok.text && !tok.positional && parts.length > firstCompanion && last.text && !last.positional) {
      last.text = last.text + hrSep(last.text, sep) + tok.text;
      return;
    }
    parts.push(tok);
  };
  for (const elem of branch.reveal) {
    for (const c of entry.params) {
      if (paramKey(c) !== elem) continue;
      // An internal flag renders no token, revealed or not; its value is derived
      // on HR→XML.
      if (c.hrHidden) break;
      const tok = paramToken(entry, c, computeParamHr(entry, step, c));
      // Shape-routed: when the companion's token would read back as the other value
      // (a calculation that is one text literal reads as quoted text), name the
      // value explicitly before it. FileMaker's own line prints no such token.
      if (
        tok.text &&
        shapeRoutedValues(entry, param) !== null &&
        readsAsQuotedLiteralText(tok.text.trim()) !== !!c.hrQuoted
      ) {
        parts.push({ text: value, positional: false, holdsSlot: false });
      }
      pushCompanion(tok);
      break;
    }
  }
  return parts;
}

/**
 * The source of a `mirrorOf` param: its owning attrGroup and the field chain.
 * `mirrorOf` is `"<group param key>/<field key>[/<field key>…]"`: a sibling
 * attrGroup, then group fields ending at a `calc` field. FileMaker writes the
 * param as a copy of that field (Create PDF's step-level `<Calculation>` is its
 * Document Title). Null when the path does not resolve. Mirrors Python
 * `resolve_mirror_source`.
 */
export function resolveMirrorSource(
  entry: GrammarEntry,
  param: GrammarParam,
): { owner: GrammarParam; chain: Record<string, unknown>[] } | null {
  const segs = String(param.raw.mirrorOf ?? '').split('/').filter((s) => s);
  if (segs.length < 2) return null;
  const owner = entry.params.find(
    (q) => q.type === 'attrGroup' && groupFieldsOf(q).length === 0 && paramKey(q) === segs[0],
  );
  if (!owner) return null;
  let fields = (owner.raw.fields as Record<string, unknown>[]) ?? [];
  const chain: Record<string, unknown>[] = [];
  for (let i = 1; i < segs.length; i++) {
    const hit = fields.find((f) => ciEquals(String(f.key ?? ''), segs[i]));
    const last = i === segs.length - 1;
    if (!hit || hit.kind !== (last ? 'calc' : 'group')) return null;
    chain.push(hit);
    fields = (hit.fields as Record<string, unknown>[]) ?? [];
  }
  return { owner, chain };
}

/**
 * The source of a one-segment `mirrorOf`: a sibling step-level `text` / `name`
 * param whose value FileMaker writes this param as a copy of (Trigger Claris
 * Connect Flow's `<Text>` repeats its `<Flow>`). Null otherwise. Mirrors Python
 * `resolve_mirror_sibling`.
 */
export function resolveMirrorSibling(entry: GrammarEntry, param: GrammarParam): GrammarParam | null {
  const segs = String(param.raw.mirrorOf ?? '').split('/').filter((s) => s);
  if (segs.length !== 1) return null;
  return (
    entry.params.find(
      (q) =>
        q !== param &&
        !q.hrHidden &&
        (q.type === 'text' || q.type === 'name') &&
        (q.parentElement ?? '') === (param.parentElement ?? '') &&
        paramKey(q) === segs[0],
    ) ?? null
  );
}

/** The element holding a mirrorOf source field's `<Calculation>`; with `create`
 * the missing path is appended. */
function mirrorSourceNode(
  entry: GrammarEntry,
  step: Element,
  owner: GrammarParam,
  chain: Record<string, unknown>[],
  create: boolean,
): Element | null {
  const childOf = (n: Element, name: string): Element | null => {
    let c = findChild(n, name);
    if (c === null && create) {
      c = n.ownerDocument.createElement(name);
      n.appendChild(c);
    }
    return c;
  };
  let n: Element | null = step;
  for (const seg of (owner.parentElement ?? '').split('/').filter((s) => s)) {
    if (n === null) return null;
    n = aliasedChild(n, seg, entry.elementAliases) ?? childOf(n, seg);
  }
  if (n === null) return null;
  n = childOf(n, owner.xmlElement);
  for (const f of chain) {
    if (n === null) return null;
    if (f.kind === 'group') n = childOf(n, String(f.element ?? ''));
    else if (f.childElement) n = childOf(n, String(f.childElement));
  }
  return n;
}

/**
 * A hidden `mirrorOf` copy prints nothing, so a step holding the copy but not
 * its source field would lose the value. FileMaker fills the field from the copy
 * on paste (Create PDF pasted with only the step-level `<Calculation>` comes back
 * with that Document Title; the field wins when both are set, FM 26.0.3).
 * Returns a copy of `step` with the field written from the copy, or null.
 */
function applyMirrorFallback(entry: GrammarEntry, step: Element): Element | null {
  let out: Element | null = null;
  for (const p of entry.params) {
    if (!p.raw.mirrorOf) continue;
    const sib = resolveMirrorSibling(entry, p);
    if (sib !== null) {
      // A sibling text source: FileMaker draws the copy's value as the source when
      // the step holds no source element (its copy-out of a Trigger Claris Connect
      // Flow pasted without option flags carries only <Text>, drawn `Flow: <text>`,
      // FM 26.0.3).
      const s0: Element = out ?? step;
      const b0 = p.parentElement ? descendPath(s0, p.parentElement, entry.elementAliases) : s0;
      const v0 = elemText(findChild(b0, p.xmlElement));
      if (!v0.trim() || b0 === null || findChild(b0, sib.xmlElement) !== null) continue;
      if (out === null) out = step.cloneNode(true) as Element;
      const b1 = p.parentElement ? descendPath(out, p.parentElement, entry.elementAliases) : out;
      if (b1 === null) continue;
      const el = out.ownerDocument.createElement(sib.xmlElement);
      el.appendChild(out.ownerDocument.createTextNode(v0));
      b1.appendChild(el);
      continue;
    }
    const src = resolveMirrorSource(entry, p);
    if (src === null) continue;
    const s: Element = out ?? step;
    const base = p.parentElement ? descendPath(s, p.parentElement, entry.elementAliases) : s;
    const v = elemText(findChild(base, p.xmlElement));
    if (!v.trim()) continue;
    const have = mirrorSourceNode(entry, s, src.owner, src.chain, false);
    if (have !== null && findChild(have, 'Calculation') !== null) continue;
    if (out === null) out = step.cloneNode(true) as Element;
    const target = mirrorSourceNode(entry, out, src.owner, src.chain, true);
    if (target === null) continue;
    const calc = out.ownerDocument.createElement('Calculation');
    calc.appendChild(out.ownerDocument.createTextNode(v));
    target.appendChild(calc);
  }
  return out;
}

/**
 * Render a full step to its HR bracket line, as the reference does.
 * Returns `entry.name` alone when no param contributes a token, else
 * `Name [ tok ; tok ; … ]`. An empty positional slot followed by a later
 * positional token renders as an empty token (`[  ; 100 ]`). Does not handle
 * control-flow steps.
 */
export function renderStepHr(entry: GrammarEntry, step: Element): string {
  // A step holding only a mirrorOf copy renders as FileMaker stores it after
  // paste: with the source field filled from the copy.
  const mirrored = applyMirrorFallback(entry, step);
  if (mirrored !== null) return renderStepHr(entry, mirrored);
  const parts: string[] = [];
  const fmEmpty = new Set<number>(); // indexes of hrEmptySlotWith empty slots
  // Pending empty slots, each true for an optional field's slot.
  let pendingEmpty: boolean[] = [];
  const flushPending = (): void => {
    for (let i = 0; i < pendingEmpty.length; i++) parts.push('');
    pendingEmpty = [];
  };
  const add = (tok: HrToken): void => {
    if (!tok.text) {
      if (tok.holdsSlot) pendingEmpty.push(tok.fieldShape === true);
      return;
    }
    if (tok.positional) {
      // A closed-vocabulary enum's value names its own slot: the parser skips the
      // free params left out ahead of it (the missing-slot rule in
      // matchParamValues), so those empty slots are not written, as on
      // FileMaker's line (Save a Copy as `[ copy of current file ; … ]`).
      if (tok.closedVocab) pendingEmpty = [];
      // An absent optional field draws no slot, as on FileMaker's line
      // (`Set Field [ 1 ]`): the parser leaves the field out for a token without
      // a field's shape. A token that reads as a field keeps the slot.
      if (!readsAsFieldToken(tok.text)) pendingEmpty = pendingEmpty.filter((shape) => !shape);
      flushPending();
    }
    parts.push(tok.text);
  };
  for (const pi of hrParamOrder(entry)) {
    const param = entry.params[pi];
    if (param.hrHidden) {
      if (param.raw.hrOffKeepsGated === true && param.type === 'boolean') {
        const state = gateStateToken(entry, step, param);
        if (state) add(paramToken(entry, param, state));
      }
      continue;
    }
    if (governingDiscriminatorFor(entry, param)) continue;
    if (!paramVisible(entry, step, param)) continue;
    if (isGoverningDiscriminator(param)) {
      for (const tok of renderDiscriminatorGroupTokens(entry, step, param)) add(tok);
    } else {
      const tok = paramToken(entry, param, computeParamHr(entry, step, param));
      if (!tok.text && parts.length > 0 && emptySlotSiblingPresent(entry, step, param)) {
        // FileMaker draws this param's empty slot, even last, when the sibling it
        // stands for is present (Export Records with no path but a <Profile>:
        // `Create folders: On ; ]`).
        flushPending();
        fmEmpty.add(parts.length);
        parts.push('');
        continue;
      }
      add(tok);
    }
  }
  // FileMaker draws the option brackets of every step that has options, even
  // when none of them shows (`Perform Find [ ]`, `Go to Field [ ]`); only a step
  // with no options at all draws bare (`Beep`). HR->XML reads both forms the same.
  if (parts.length === 0) return entry.params.length ? entry.name + ' [ ]' : entry.name;
  // An hrEmptySlotWith slot draws as FileMaker draws it: a bare `;`.
  let out = entry.name + ' [ ';
  parts.forEach((item, i) => {
    if (i) out += fmEmpty.has(i) ? ' ;' : hrSep(parts[i - 1], ' ; ');
    out += item;
  });
  if (fmEmpty.has(parts.length - 1)) return out + ' ]';
  return out + hrSep(parts[parts.length - 1], ' ]');
}

/** hrEmptySlotWith: whether the sibling an empty param's slot stands for is present. */
function emptySlotSiblingPresent(entry: GrammarEntry, step: Element, param: GrammarParam): boolean {
  const key = (param.raw.hrEmptySlotWith as string) ?? '';
  if (!key) return false;
  for (const q of entry.params) {
    if (paramKey(q) !== key) continue;
    const base = !q.parentElement ? step : descendPath(step, q.parentElement, entry.elementAliases);
    return base !== null && aliasedChild(base, q.xmlElement, entry.elementAliases) !== null;
  }
  return false;
}
