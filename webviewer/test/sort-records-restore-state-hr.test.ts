/**
 * Sort Records keeps a Restore flag that its stored sort order does not imply.
 *
 * FileMaker stores Restore on with no sort order and Restore off with a kept
 * sort order as pasted, and the two run differently (with dialog off, Restore
 * on with no sort order leaves the found set unsorted; Restore off re-sorts by
 * the last sort order and ignores a kept one). The HR names the state in those
 * two cases, `Specify sort order: On|Off` (the catalog's `hrOffKeepsGated` on
 * Restore), and HR -> XML reads that token as the state. The cases in
 * agent/fixtures/converter/sort-records-restore-state-fm.json were pasted into
 * FileMaker Pro 26.1.1 and copied back; XML -> HR -> XML of FileMaker's copy
 * keeps the whole step (field ids and tables aside: unresolved without the
 * file). Mirrors agent/scripts/test_sort_records_restore_state_hr.py.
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

interface RestoreStateCase {
  id: string;
  fm: string;
  hr: string;
}
const CASES: RestoreStateCase[] = JSON.parse(
  readFileSync(
    path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'sort-records-restore-state-fm.json'),
    'utf-8',
  ),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

// Element / attribute structure: whitespace between elements, attribute order
// and the editor-only DisableStepCollapsed ignored; no field id or table
// (unresolved without the file).
const canon = (xml: string): string =>
  xml
    .replace(/(<Field\b[^>]*?) (?:id|table)="[^"]*"/g, '$1')
    .replace(/(<Field\b[^>]*?) (?:id|table)="[^"]*"/g, '$1')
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

describe('Sort Records Restore against its stored sort order', () => {
  it('holds every case', () => {
    expect(CASES).toHaveLength(8);
  });

  it.each(CASES)("FileMaker's copy-back prints the HR ($id)", (c) => {
    expect(xmlToHr(snippet(c.fm)).trim()).toBe(c.hr);
  });

  it.each(CASES)("FileMaker's copy-back round-trips ($id)", (c) => {
    expect(canon(hrToXml(xmlToHr(snippet(c.fm))).xml)).toBe(canon(c.fm));
  });

  it('consumes the bare Restore token beside the state', () => {
    const xml = hrToXml('Sort Records [ Restore ; Specify sort order: On ; With dialog: Off ]').xml;
    expect(xml).toContain('<Restore state="True"/>');
    expect(xml).not.toContain('<SortList');
  });
});
