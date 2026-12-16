/**
 * A layout chosen by calculation keeps its destination through XML → HR → XML,
 * against FileMaker's own copies.
 *
 * Cases are steps FileMaker Pro 26.1.1 wrote (agent/fixtures/converter/
 * layout-name-calc-fm.json): Go to Layout, Go to List of Records, Go to Related
 * Record and New Window, each with a named layout and with layout-by-calculation
 * targets (a quoted literal, a function, a field reference, a concatenation, a
 * quoted variable) and by number, copied back. FileMaker draws a
 * name-by-calculation as the bare calculation; printed that way, a quoted literal
 * or a field reference reads back as the named layout and a quoted "$var" as the
 * variable, so those print with the `by name:` keyword. Mirrors
 * agent/scripts/test_layout_name_calc_hr.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import { xmlToHr } from '@/converter/xml-to-hr';
import type { StepCatalogEntry } from '@/converter/catalog-types';
import type { FMContext } from '@/context/types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

interface Case { id: string; fm: string; fmLine: string }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'layout-name-calc-fm.json'), 'utf-8'),
).cases;

// The file knows the Invoices Details layout as id 34.
const CONTEXT: FMContext = { layouts: { 'Invoices Details': { id: 34, base_to: 'Invoices' } } };

const read = (step: string) => xmlToHr('<fmxmlsnippet type="FMObjectList">' + step + '</fmxmlsnippet>').trim();

/** The step's LayoutDestination and its <Layout>: id and name, or calculation. */
function targetOf(xml: string): string {
  const doc = new DOMParser().parseFromString(
    xml.includes('<fmxmlsnippet') ? xml : '<fmxmlsnippet>' + xml + '</fmxmlsnippet>', 'text/xml');
  const step = doc.getElementsByTagName('Step')[0];
  const child = (n: Element, tag: string) => Array.from(n.children).find((c) => c.tagName === tag);
  const dest = child(step, 'LayoutDestination')?.getAttribute('value') ?? '';
  const lay = child(step, 'Layout');
  if (!lay) return dest;
  const calc = child(lay, 'Calculation');
  if (calc) return `${dest} calc ${calc.textContent ?? ''}`;
  return `${dest} ${lay.getAttribute('id')} ${lay.getAttribute('name')}`;
}

describe('layout by calculation', () => {
  it("keeps the layout target of FileMaker's copies", () => {
    expect(cases.length).toBe(28);
    for (const c of cases) {
      const hr = read(c.fm);
      expect(targetOf(hrToXml(hr, CONTEXT).xml), `${c.id}: ${hr}`).toBe(targetOf(c.fm));
    }
  });

  it('prints the keyword only for an ambiguous calculation', () => {
    for (const c of cases) {
      const keyword = /-(lit|fld|qvar)$/.test(c.id);
      expect(read(c.fm).includes('by name: '), c.id).toBe(keyword);
    }
  });
});
