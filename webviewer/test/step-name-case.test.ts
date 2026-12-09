/**
 * A step name in another letter case is the same step.
 *
 * FileMaker changes a step name's casing between releases: step 147 is `Set Field
 * By Name` on FileMaker 19.6 through 26.0 and `Set Field by Name` on 26.1 (its
 * clipboard copy and its drawn line). The catalog spells it as 26.1 does. HR→XML and
 * XML→HR find a step by its exact name, else by `stepNameKey` (edge whitespace
 * trimmed, ASCII letters lowered), and write the catalog's own name. Mirrors
 * agent/scripts/test_step_name_case.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import { xmlToHr } from '@/converter/xml-to-hr';
import { getGrammarEntry, stepNameKey } from '@/converter/catalog-grammar';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

const SPELLINGS = ['Set Field by Name', 'Set Field By Name'];
const LINE = 'Set Field by Name [ $fName ; $fValue ]';

const snippet = (name: string) =>
  `<fmxmlsnippet type="FMObjectList"><Step enable="True" id="147" name="${name}">` +
  '<TargetName><Calculation><![CDATA[$fName]]></Calculation></TargetName>' +
  '<Result><Calculation><![CDATA[$fValue]]></Calculation></Result></Step></fmxmlsnippet>';

describe('step name letter case', () => {
  it('keys trim and lower ASCII letters only', () => {
    expect(stepNameKey('  Set Field By Name ')).toBe('set field by name');
    expect(stepNameKey('Ä')).toBe('Ä');
  });

  it('finds the catalog entry in any casing', () => {
    for (const name of [...SPELLINGS, 'set field by name', ' SET FIELD BY NAME ']) {
      expect(getGrammarEntry(name)?.id).toBe(147);
      expect(getGrammarEntry(name)?.name).toBe('Set Field by Name');
    }
    expect(getGrammarEntry('Set Fields by Name')).toBeUndefined();
  });

  it('HR→XML converts either casing to step 147', () => {
    const lower = hrToXml(LINE);
    const upper = hrToXml('Set Field By Name [ $fName ; $fValue ]');
    expect(lower.warnings).toEqual([]);
    expect(upper.warnings).toEqual([]);
    expect(upper.xml).toBe(lower.xml);
    expect(lower.xml).toContain('id="147" name="Set Field by Name"');
    expect(lower.xml).not.toContain('UNKNOWN STEP');
  });

  it.each(SPELLINGS)('XML→HR renders %s as the catalog line', (name) => {
    expect(xmlToHr(snippet(name))).toBe(LINE);
  });
});
