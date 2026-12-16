/**
 * A layout name the index lacks keeps an id attribute.
 *
 * FileMaker binds a pasted <Layout> by its exact name whenever an id attribute
 * is present (whatever the id), and drops a name-only <Layout name="X"/> to
 * <unknown>. Pasted into FileMaker Pro 26.0.3 and copied back,
 * <Layout id="0" name="Dashboard"/> came back as the file's Dashboard layout
 * (id="5") while <Layout name="Dashboard"/> came back id="0" name="";
 * FileMaker 19.6 to 22 behave the same. So every layout step writes an
 * unresolved name as id="0" + the name, and a resolved one keeps its real id.
 * Mirrors agent/scripts/test_unresolved_layout_ref_hr.py.
 */
import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import type { StepCatalogEntry } from '@/converter/catalog-types';
import type { FMContext } from '@/context/types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;

// A layout param with no LayoutDestination discriminator, which takes the same shape.
const UNDISCRIMINATED = {
  name: 'ZZ Layout Step',
  id: 9999,
  selfClosing: false,
  params: [{ xmlElement: 'Layout', type: 'layout', hrLabel: null, required: true }],
} as unknown as StepCatalogEntry;

beforeAll(() => loadCatalog([...entries, UNDISCRIMINATED]));

// One HR line per layout step, each naming the layout "Dashboard".
const LINES = [
  'Go to Layout [ "Dashboard" ]',
  'Go to Layout [ “Dashboard” (Admin) ]',
  'New Window [ Style: Document ; Using layout: "Dashboard" ]',
  'Go to Related Record [ From table: "Clients" ; Using layout: "Dashboard" ]',
  'Go to List of Records [ Using layout: "Dashboard" ]',
  'ZZ Layout Step [ "Dashboard" ]',
];

// An index that knows the Dashboard layout as id 5.
const CONTEXT: FMContext = { layouts: { Dashboard: { id: 5, base_to: 'Admin' } } };

const layoutRefs = (xml: string): string[] => xml.match(/<Layout\b[^>]*>/g) ?? [];

describe('unresolved layout reference', () => {
  it('carries id="0" and its name when the index lacks the layout', () => {
    for (const line of LINES) {
      expect(layoutRefs(hrToXml(line, null).xml), line).toEqual(['<Layout id="0" name="Dashboard"/>']);
    }
  });

  it('keeps the real id when the index has the layout', () => {
    for (const line of LINES) {
      expect(layoutRefs(hrToXml(line, CONTEXT).xml), line).toEqual(['<Layout id="5" name="Dashboard"/>']);
    }
  });

  it('writes <unknown> as the empty reference', () => {
    expect(layoutRefs(hrToXml('Go to Layout [ <unknown> ]', null).xml)).toEqual(['<Layout id="0" name=""/>']);
  });
});
