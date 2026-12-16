/**
 * An Excel source keeps its file name, worksheet and sheet.
 *
 * An Excel `<Profile>` (DataType `XLSX` or `"XLS "`) on Import Records, Export
 * Records and Convert File also holds FileName, WorksheetName and SelectedSheet.
 * FileMaker keeps the values it is given, writes `""`, `""` and `0` for any left
 * out, and drops all three from any other source. The cases in
 * agent/fixtures/converter/excel-profile-fm.json were pasted into FileMaker Pro
 * 26.0.3 and read back. HR -> XML leaves out an empty FileName or WorksheetName,
 * which FileMaker writes back on paste, so the comparison drops those two;
 * Import Records' field mapping is not in the fixture and its table id is left
 * out. Mirrors agent/scripts/test_excel_profile_hr.py.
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

interface ExcelCase {
  id: string;
  fm: string;
  fmLine: string;
}
const CASES: ExcelCase[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'excel-profile-fm.json'), 'utf-8'),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

// Element / attribute structure: whitespace between elements, attribute order,
// numeric character references and the editor-only DisableStepCollapsed ignored;
// no empty FileName / WorksheetName and no table id.
const comparable = (xml: string): string =>
  xml
    .replace(/\s(?:FileName|WorksheetName)=""/g, '')
    .replace(/(<Table\b[^>]*?\bid=")[^"]*(")/g, '$1$2')
    .replace(/&#x([0-9a-f]+);/gi, (_m, h: string) => String.fromCharCode(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_m, d: string) => String.fromCharCode(Number(d)))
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

describe('Excel source Profile', () => {
  it('holds every case', () => {
    expect(CASES).toHaveLength(23);
    expect(CASES.filter((c) => c.fm.includes('WorksheetName='))).toHaveLength(22);
  });

  it.each(CASES)("FileMaker's copy-back round-trips ($id)", (c) => {
    expect(comparable(roundTrip(c.fm))).toBe(comparable(c.fm));
  });

  it.each(CASES)('the line prints the worksheet and sheet ($id)', (c) => {
    const line = xmlToHr(snippet(c.fm));
    const sheet = /SelectedSheet="([^"]*)"/.exec(c.fm);
    if (sheet) expect(line).toContain(`SelectedSheet=${sheet[1]}`);
    const name = /WorksheetName="([^"]+)"/.exec(c.fm);
    if (name && !name[1].includes('&')) expect(line).toContain(`WorksheetName=${name[1]}`);
    if (!c.fm.includes('FileName=')) expect(line).not.toContain('FileName=');
  });

  it('round-trips a worksheet with a semicolon and quotes', () => {
    const c = CASES.find((x) => x.id === 'X-SPECIAL')!;
    const xml = roundTrip(c.fm);
    expect(xml).toContain('WorksheetName="Q1; &quot;a&quot; &amp; b"');
    expect(xml).toContain('SelectedSheet="3"');
  });
});
