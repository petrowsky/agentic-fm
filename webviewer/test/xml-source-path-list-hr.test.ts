/**
 * An XML or XSL source path list round-trips through HR.
 *
 * FileMaker's Specify XML and XSL Options dialog stores several paths
 * `;`-separated. Printed bare in the Profile body, such a value was cut by the
 * step's own `;` separator and a path moved into the step's path list, and an
 * unbalanced parenthesis, bracket or brace in a path glued the rest of the step
 * onto it. The group value is now quoted. Mirrors
 * agent/scripts/test_catalog_emit.py::test_xml_source_path_list_round_trips.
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

const CASES: [string, string, string, string][] = [
  ['xsl-list', 'XMLFile', 'XSLFile', '<XMLFile>first.xml</XMLFile><XSLFile>file:dir/s.xsl;$xslVar</XSLFile>'],
  ['xml-list', 'XMLFile', 'XSLFile', '<XMLFile>file:a.xml;file:dir/b.xml</XMLFile><XSLFile>file:s.xsl</XSLFile>'],
  ['both-lists', 'XMLFile', 'XSLFile',
    '<XMLFile>file:a.xml;file:dir/b.xml;$x</XMLFile><XSLFile>file:s.xsl;$xslVar</XSLFile>'],
  ['spaces', 'XMLFile', 'NoXSL', '<XMLFile>file:a.xml ; file:dir/b.xml</XMLFile>'],
  ['http', 'XMLHttp', 'XSLHttp',
    '<XMLHttp>https://e.com/a.xml;v=1</XMLHttp><XSLHttp>https://e.com/s.xsl;x=2</XSLHttp>'],
  ['paren', 'XMLFile', 'XSLFile', '<XMLFile>file:a(1.xml</XMLFile><XSLFile>file:dir/[x.xsl</XSLFile>'],
  ['brace', 'XMLFile', 'XSLFile', '<XMLFile>file:{a.xml</XMLFile><XSLFile>file:s.xsl</XSLFile>'],
];

const step = (xt: string, st: string, body: string) =>
  '<Step enable="True" id="139" name="Convert File"><NoInteract state="False"/><Option state="False"/>' +
  '<SkipIndexes state="False"/><VerifySSLCertificates state="True"/><DataSourceType value="XMLSource"/>' +
  `<Profile XSLType="${st}" XMLType="${xt}" FieldDelimiter="&#09;" IsPredefined="-1" FieldNameRow="-1"` +
  ` DataType="XML ">${body}</Profile>` +
  '<ImportOptions TargetTableName="Table" CharacterSet="Macintosh" KeepOriginalData="False"' +
  ' PreserveContainer="False" MatchFieldNames="False" AutoEnter="False" SplitRepetitions="False"' +
  ' method="Add"/></Step>';

// The <Profile>'s child elements and their text, in order.
const children = (xml: string): string[] =>
  [...(/<Profile[^>]*>([\s\S]*?)<\/Profile>/.exec(xml)?.[1] ?? '').matchAll(/<(\w+)>([^<]*)<\/\1>/g)].map(
    (m) => `${m[1]}=${m[2]}`,
  );

describe('XML source path lists', () => {
  it.each(CASES)('round-trips every path (%s)', (_id, xt, st, body) => {
    const fm = step(xt, st, body);
    const back = hrToXml(xmlToHr(`<fmxmlsnippet type="FMObjectList">${fm}</fmxmlsnippet>`)).xml;
    expect(children(back)).toEqual(children(fm));
    expect(back).not.toContain('<UniversalPathList');
  });
});
