/**
 * Perform Script on Server with Callback round-trips.
 *
 * The cases in agent/fixtures/converter/psos-callback-fm.json were pasted into
 * FileMaker Pro 26.0.3 and read back: the main script From list or By name, the
 * callback script From list (`<CallbackScript><ScriptName>`) or By name
 * (`<CallbackScript><Calculated>`), with and without parameters, in every
 * callback state. FileMaker's copy-out converts to HR and back to FileMaker's
 * step. Converted with no solution context, a script reference keeps its name
 * and writes id 0, which FileMaker resolves by name on paste, and the empty
 * `<CallbackScript>` FileMaker writes for a step with no callback is left out.
 * Mirrors agent/scripts/test_psos_callback_hr.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import { xmlToHr } from '@/converter/xml-to-hr';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

interface CallbackCase {
  id: string;
  fm: string;
  fmLine: string;
}
const CASES: CallbackCase[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'psos-callback-fm.json'), 'utf-8'),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

// Element / attribute structure: whitespace between elements, attribute order
// and the editor-only DisableStepCollapsed ignored; script ids 0 and no empty
// <CallbackScript>.
const comparable = (xml: string): string =>
  xml
    .replace(/(<Script(?:Name)? id=")\d+"/g, '$10"')
    .replace(/<CallbackScript><\/CallbackScript>/g, '')
    .replace(/<DisableStepCollapsed[^>]*>(<\/DisableStepCollapsed>)?/g, '')
    .replace(/<(\w+)([^>]*)><\/\1>/g, '<$1$2/>')
    .replace(/<(\w+)((?:\s+\w+="[^"]*")*)\s*(\/?>)/g, (_m, tag: string, attrs: string, end: string) => {
      const pairs = [...attrs.matchAll(/(\w+)="([^"]*)"/g)].map((a) => [a[1], a[2]]).sort((a, b) =>
        a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);
      return '<' + tag + pairs.map(([k, v]) => ` ${k}="${v}"`).join('') + end;
    })
    .replace(/<\?xml[^>]*>|<\/?fmxmlsnippet[^>]*>/g, '')
    .replace(/>\s+</g, '><')
    .trim();

const roundTrip = (xml: string): string => hrToXml(xmlToHr(snippet(xml))).xml;

describe('Perform Script on Server with Callback', () => {
  it('holds every case', () => {
    expect(CASES).toHaveLength(11);
    expect(CASES.filter((c) => c.fm.includes('<CallbackScript><Calculated>'))).toHaveLength(2);
  });

  it.each(CASES)("FileMaker's copy-back round-trips ($id)", (c) => {
    expect(comparable(roundTrip(c.fm))).toBe(comparable(c.fm));
  });

  it.each(CASES)('a By name callback prints its calculation ($id)', (c) => {
    const m = /<CallbackScript><Calculated><Calculation><!\[CDATA\[(.*?)\]\]>/.exec(c.fm);
    if (m) expect(xmlToHr(snippet(c.fm))).toContain(`Callback script: Specified=${m[1]}`);
  });
});
