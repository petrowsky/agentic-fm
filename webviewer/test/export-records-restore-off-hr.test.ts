/**
 * Export Records keeps its export options with Restore off.
 *
 * With Restore off ("Specify export order" unchecked) FileMaker keeps the
 * character set and FormatUsingCurrentLayout a step is given, and draws none of
 * them; the HR shows the options after `Specify export order: Off` (the
 * catalog's `hrOffKeepsGated`) and HR -> XML reads that token as the state. The
 * cases in agent/fixtures/converter/export-records-restore-off-fm.json were
 * pasted into FileMaker Pro 26.0.3 and copied back; XML -> HR -> XML of
 * FileMaker's copy keeps the whole step (field ids and tables aside: unresolved
 * without the file). Mirrors agent/scripts/test_export_records_restore_off_hr.py.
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

interface RestoreOffCase {
  id: string;
  fm: string;
}
const FIXTURE = JSON.parse(
  readFileSync(
    path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'export-records-restore-off-fm.json'),
    'utf-8',
  ),
);
const CASES: RestoreOffCase[] = FIXTURE.cases;
const byId = (id: string) => CASES.find((c) => c.id === id)!.fm;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

// Element / attribute structure: whitespace between elements, attribute order
// and the editor-only DisableStepCollapsed ignored.
const canon = (xml: string): string =>
  xml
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

// The step with no field id or table: unresolved without the file.
const unresolved = (xml: string): string =>
  canon(
    xml
      .replace(/(<Field\b[^>]*?) (?:id|table)="[^"]*"/g, '$1')
      .replace(/(<Field\b[^>]*?) (?:id|table)="[^"]*"/g, '$1'),
  );

describe('Export Records export options with Restore off', () => {
  it('holds every case', () => {
    expect(CASES).toHaveLength(16);
  });

  it.each(CASES)("FileMaker's copy-back round-trips ($id)", (c) => {
    expect(unresolved(hrToXml(xmlToHr(snippet(c.fm))).xml)).toBe(unresolved(c.fm));
  });

  it('prints the options after the token with Restore off', () => {
    const both = xmlToHr(snippet(byId('ROFF-BOTH')));
    expect(both).toContain('Create folders: On ; Specify export order: Off ; ');
    expect(both).toContain('; Macintosh ; Export options: FormatUsingCurrentLayout=True ;');
    // The default character set prints no token; the body still prints.
    const std = xmlToHr(snippet(byId('ROFF-STD')));
    expect(std).toContain('Specify export order: Off');
    expect(std).not.toContain('Unicode (UTF-8)');
    expect(xmlToHr(snippet(byId('RON-ODD')))).not.toContain('Specify export order');
    expect(
      xmlToHr(snippet('<Step enable="True" id="36" name="Export Records"><Restore state="False"/></Step>')),
    ).not.toContain('Specify export order');
  });

  it('reads the token as the state', () => {
    const off = hrToXml('Export Records [ Specify export order: Off ; Macintosh ]').xml;
    expect(off).toContain('<Restore state="False"');
    expect(off).toContain('CharacterSet="Macintosh"');
    expect(hrToXml('Export Records [ Specify export order: On ]').xml).toContain('<Restore state="True"');
  });
});
