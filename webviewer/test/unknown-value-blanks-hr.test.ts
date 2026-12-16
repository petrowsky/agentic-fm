/**
 * An enum value FileMaker draws as a blank menu is refused, not converted.
 *
 * The catalog marks Loop's `FlushType` and the `DataSourceType` of Read from Data
 * File and Write to Data File `unknownValueBlanks`: FileMaker does not coerce a
 * value outside `enumValues` to one of its choices, it draws the menu blank
 * (`Read from Data File [ … ; Read as: ]`), and copying that step out of the
 * Script Workspace crashes FileMaker (FileMaker Pro 26.0.3). A token that names no
 * choice is a conversion error and the step becomes a `[NOT CONVERTED: …]`
 * comment. Mirrors agent/scripts/test_unknown_value_blanks.py.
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

const read = (v: string) =>
  `Read from Data File [ File ID: $id ; Amount (bytes): 10 ; Target: $x ; Read as: ${v} ]`;
const write = (v: string) => `Write to Data File [ File ID: $id ; Data source: $x ; Write as: ${v} ]`;

// [HR line, the XML value written]: a display label, a value, either in any case, or nothing.
const ACCEPTED: Array<[string, string]> = [
  [read('UTF-8'), '2'],
  [read('bytes'), '3'],
  [read('1'), '1'],
  [read(''), '3'],
  [write('UTF-16'), '1'],
  [write('2'), '2'],
];
// [HR line, the refused value]
const REFUSED: Array<[string, string]> = [
  [read('Latin-1'), 'Latin-1'],
  [read('0'), '0'],
  [write('Bytes'), 'Bytes'],
  [write('3'), '3'],
];

describe('unknownValueBlanks enums', () => {
  it('converts a token that names a choice', () => {
    for (const [hr, value] of ACCEPTED) {
      const r = hrToXml(hr);
      expect(r.errors, hr).toEqual([]);
      expect(r.xml, hr).toContain(`<DataSourceType value="${value}"/>`);
    }
  });

  it('refuses a token that names no choice', () => {
    for (const [hr, value] of REFUSED) {
      const r = hrToXml(hr);
      expect(r.errors, hr).toHaveLength(1);
      expect(r.errors[0].message).toContain(
        `"${value}" (XML <DataSourceType value="${value}"/>) is not a choice FileMaker has`,
      );
      expect(r.errors[0].message).toContain('UTF-16 (XML 1), UTF-8 (XML 2)');
      expect(r.xml).not.toContain('<DataSourceType');
      expect(r.xml).toContain('[NOT CONVERTED: ');
    }
  });

  it('refuses an unknown Loop flush and keeps the known ones', () => {
    const bad = hrToXml('Loop [ Flush: Sometimes ]\nEnd Loop');
    expect(bad.errors).toHaveLength(1);
    expect(bad.errors[0].message).toContain('Always, Minimum (XML Min), Defer');
    expect(bad.xml).not.toContain('<FlushType');
    for (const [token, value] of [['Minimum', 'Min'], ['min', 'Min'], ['Defer', 'Defer'], ['', 'Always']]) {
      const r = hrToXml(`Loop [ Flush: ${token} ]\nEnd Loop`);
      expect(r.errors, token).toEqual([]);
      expect(r.xml, token).toContain(`<FlushType value="${value}"/>`);
    }
  });
});
