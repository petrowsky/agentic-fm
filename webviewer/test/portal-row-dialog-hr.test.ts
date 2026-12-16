/**
 * A By calculation portal row with no dialog stated.
 *
 * A Go to Portal Row inserted from the Script Workspace step list copies back
 * `<NoInteract state="False"/>` (dialog On), unlike Go to Record/Request/Page's
 * True, and FileMaker's own line always draws `With dialog:` for By
 * calculation (FileMaker Pro 26.1.1, inserted, pasted and read back). HR that
 * leaves it out therefore converts to the dialog, which waits for someone to
 * answer it, so the RowPageLocation `valueNeeds` rule reports it while still
 * writing FileMaker's default. Mirrors
 * agent/scripts/test_portal_row_dialog_hr.py.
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

describe('Go to Portal Row By calculation dialog', () => {
  it.each([
    'Go to Portal Row [ $n ]',
    'Go to Portal Row [ By calculation ; $n ]',
    'Go to Portal Row [ Select: On ; $n ]',
  ])('reports a dialog left out: %s', (hr) => {
    const r = hrToXml(hr);
    expect(r.xml).toContain('<NoInteract state="False"/>');
    expect(r.xml).toContain('<RowPageLocation value="ByCalculation"/>');
    expect(r.warnings).toHaveLength(1);
    expect(r.warnings[0].message).toContain('With dialog: On');
  });

  it.each([
    'Go to Portal Row [ With dialog: Off ; $n ]',
    'Go to Portal Row [ Select: On ; With dialog: On ; $n ]',
    'Go to Portal Row [ By calculation ; $n ; With dialog: Off ]',
    'Go to Portal Row [ First ]',
    'Go to Portal Row [ Select: On ; Next ; Exit after last: Off ]',
    'Go to Record/Request/Page [ $n ]',
  ])('leaves a stated dialog and a preset silent: %s', (hr) => {
    expect(hrToXml(hr).warnings).toEqual([]);
  });
});
