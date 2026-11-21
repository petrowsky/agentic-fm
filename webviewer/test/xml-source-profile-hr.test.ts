/**
 * An XML source written with only its keys.
 *
 * FileMaker keeps an XML source's `<Profile>` only with `DataType="XML "` and the
 * XMLType that names the source it holds; left to supply either, it drops the
 * source. So Import Records' and Convert File's Profile take DataType, XMLType
 * and XSLType from the source keys the HR gives (the catalog's
 * `defaultWhenGiven`): `Profile: XMLCalc=$x` is a whole XML source. A blank
 * DataType carried over from a File source gives way; any other value is kept
 * and reported, since FileMaker would drop the source. Every shape here was
 * pasted into FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_xml_source_profile_hr.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

const CASES: [string, string[]][] = [
  [
    'Import Records [ With dialog: Off ; XMLSource ; Profile: XMLCalc=$x, XSLCalc=$s ; Add ; UTF-8 ]',
    ['DataType="XML "', 'XMLType="XMLCalculation"', 'XSLType="XSLCalculation"',
      '<DataSourceType value="XMLSource"/>'],
  ],
  [
    'Convert File [ With dialog: Off ; XMLSource ; Profile: XMLHttp=https://e.com/a.xml, XSLHttp=https://e.com/s.xsl ]',
    ['DataType="XML "', 'XMLType="XMLHttp"', 'XSLType="XSLHttp"'],
  ],
  [
    'Convert File [ With dialog: Off ; XMLSource ; Profile: XMLFile=a.xml, XSLFile=file:s.xsl ; "file:a.xml" ]',
    ['DataType="XML "', 'XMLType="XMLFile"', 'XSLType="XSLFile"',
      '<UniversalPathList>file:a.xml</UniversalPathList>'],
  ],
  [
    'Import Records [ With dialog: Off ; XMLSource ; Profile: XMLType=XMLHttp, XMLHttp=https://e.com/a.xml ]',
    ['DataType="XML "', 'XMLType="XMLHttp"'],
  ],
  [
    'Import Records [ With dialog: Off ; XMLSource ; Profile: DataType="    ", XMLHttp=https://e.com/a.xml ]',
    ['DataType="XML "', 'XMLType="XMLHttp"'],
  ],
];

describe('XML source Profile follows its keys', () => {
  it.each(CASES)('%s', (hr, want) => {
    const r = hrToXml(hr);
    for (const w of want) expect(r.xml).toContain(w);
    expect(r.warnings).toEqual([]);
  });

  it('leaves a File profile unchanged', () => {
    const r = hrToXml('Import Records [ With dialog: Off ; Profile: DataType=COMS ; "file:a.csv" ]');
    expect(r.xml).toContain('DataType="COMS"');
    expect(r.xml).not.toContain('XMLType');
    expect(r.warnings).toEqual([]);
  });

  it('keeps and reports a value that loses the source', () => {
    const tabs = hrToXml(
      'Import Records [ With dialog: Off ; XMLSource ; Profile: DataType=TABS, XMLHttp=https://e.com/a.xml ]',
    );
    expect(tabs.xml).toContain('DataType="TABS"');
    expect(tabs.warnings).toHaveLength(1);
    expect(tabs.warnings[0].message).toContain('DataType');
    expect(tabs.warnings[0].message).toContain('XMLHttp');
    const type = hrToXml(
      'Convert File [ With dialog: Off ; XMLSource ; Profile: XMLType=XMLHttp, XMLFile=a.xml ; "file:a.xml" ]',
    );
    expect(type.xml).toContain('XMLType="XMLHttp"');
    expect(type.warnings).toHaveLength(1);
    expect(type.warnings[0].message).toContain('XMLFile');
  });
});
