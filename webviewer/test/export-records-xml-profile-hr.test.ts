/**
 * An XML export keeps its XSL style sheet.
 *
 * Export Records with an XML `<Profile>` (DataType `"XML "`) also holds XMLType
 * and XSLType, the XSL source in `<XSLFile>` / `<XSLHttp>` / `<XSLCalc>` and the
 * `<XMLFile>` or `<XMLHttp>` of its XMLType. The cases in
 * agent/fixtures/converter/export-records-xml-profile-fm.json were pasted into
 * FileMaker Pro 26.0.3 and read back. HR -> XML writes no empty source child,
 * which FileMaker writes back on paste, so the comparison drops those. Mirrors
 * agent/scripts/test_export_records_xml_profile_hr.py.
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

interface XmlProfileCase {
  id: string;
  pasted: string;
  fm: string;
  fmLine: string;
}
const CASES: XmlProfileCase[] = JSON.parse(
  readFileSync(
    path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'export-records-xml-profile-fm.json'),
    'utf-8',
  ),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

// Element / attribute structure: whitespace between elements, attribute order,
// numeric character references and the editor-only DisableStepCollapsed ignored;
// no empty source child.
const comparable = (xml: string): string =>
  xml
    .replace(/<(XMLFile|XMLHttp|XSLFile|XSLHttp)(?:\/>|><\/\1>)/g, '')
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

describe('Export Records XML profile', () => {
  it('holds every case', () => {
    expect(CASES).toHaveLength(30);
    expect(CASES.filter((c) => c.fm.includes('XSLType="XSLCalculation"'))).toHaveLength(6);
  });

  it.each(CASES)("FileMaker's copy-back round-trips ($id)", (c) => {
    expect(comparable(roundTrip(c.fm))).toBe(comparable(c.fm));
  });

  it.each(CASES)('the line prints the XSL source ($id)', (c) => {
    const line = xmlToHr(snippet(c.fm));
    const xsl = /XSLType="([^"]*)"/.exec(c.fm);
    if (xsl) expect(line).toContain(`XSLType=${xsl[1]}`);
    const calc = /<XSLCalc><Calculation><!\[CDATA\[(.*?)\]\]>/.exec(c.fm);
    if (calc) expect(line).toContain(`XSLCalc=${calc[1]}`);
  });
});
