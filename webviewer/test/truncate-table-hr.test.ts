/**
 * Truncate Table's table name drawn the way FileMaker draws it.
 *
 * FileMaker Pro 26.0.3 draws a named table quoted, `Table: “Line Items”`, and the
 * current table bare, `Table: <Current Table>`. It never escapes the name it
 * displays, so a name holding a curly quote shows as `“QFC“Probe”`; XML→HR writes
 * that one as an escaped literal (`“QFC\“Probe”`) so it reads back unambiguously.
 * The (stored step, FileMaker's displayed line) pairs below were pasted into
 * FileMaker and read back. XML→HR must print FileMaker's line (or its escaped
 * form), and both lines must convert back to the same table. Mirrors
 * agent/scripts/test_truncate_table_hr.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog, baseTableRoster } from '@/converter/hr-to-xml';
import { xmlToHr } from '@/converter/xml-to-hr';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// [stored id, stored name, FileMaker's displayed line, our line], measured 2026-10-30.
const CASES: Array<[string, string, string, string]> = [
  ['143', 'Testing', 'Truncate Table [ With dialog: Off ; Table: “Testing” ]', ''],
  ['138', 'Line Items', 'Truncate Table [ With dialog: Off ; Table: “Line Items” ]', ''],
  ['301', 'QFC¶Pil', 'Truncate Table [ With dialog: Off ; Table: “QFC¶Pil” ]', ''],
  ['300', 'QFC“Probe', 'Truncate Table [ With dialog: Off ; Table: “QFC“Probe” ]',
    'Truncate Table [ With dialog: Off ; Table: “QFC\\“Probe” ]'],
  ['-1', '<Current Table>', 'Truncate Table [ With dialog: Off ; Table: <Current Table> ]', ''],
];

const snippet = (id: string, name: string) =>
  '<fmxmlsnippet type="FMObjectList"><Step enable="True" id="182" name="Truncate Table">' +
  `<NoInteract state="True"/><BaseTable id="${id}" comment="" name="${esc(name)}"/></Step></fmxmlsnippet>`;

const baseTable = (id: string, name: string) =>
  id === '-1'
    ? `<BaseTable id="-1" name="${esc(name)}" comment=""/>`
    : `<BaseTable name="${esc(name)}" comment=""/>`;

describe('Truncate Table table name', () => {
  it.each(CASES)('XML→HR prints FileMaker\'s line (%s %s)', (id, name, fm, ours) => {
    expect(xmlToHr(snippet(id, name))).toBe(ours || fm);
  });

  it.each(CASES)('both lines convert back to the table (%s %s)', (id, name, fm, ours) => {
    for (const line of [fm, ours || fm]) {
      expect(hrToXml(line).xml).toContain(baseTable(id, name));
    }
  });
});

// FileMaker resolves the name against the file's base tables. A table occurrence
// name (`Clients Primary`, of base table `Clients`) or a name the file lacks pastes
// as <Current Table> (copied back id="-1"), and the step run then empties the
// current layout's table (FileMaker Pro 26.1.1, measured 2026-12-05). The catalog
// marks the reference `refuseUnknownName`: a complete roster that lacks the name
// fails the step; a partial one, or none, warns.
describe('Truncate Table checks the name against the base tables', () => {
  const index = [
    ['Clients Primary', '1065091', 'Clients', '131', 'Local', ''],
    ['Clients Secondary', '1065108', 'Clients', '131', 'Local', ''],
    ['Line Items', '1065092', 'Line Items', '132', 'Local', ''],
  ];
  const complete = { Table: baseTableRoster(null, index)! };
  const partial = {
    Table: baseTableRoster({ tables: { 'Clients Primary': { id: 131, base_table: 'Clients', to: 'Clients Primary', to_id: 1, fields: {} } } }, null)!,
  };
  const line = (name: string) => `Truncate Table [ With dialog: Off ; Table: “${name}” ]`;

  it.each(['Clients Primary', 'No Such Table'])('a complete roster refuses "%s"', (name) => {
    const r = hrToXml(line(name), null, complete);
    expect(r.xml).not.toContain('<BaseTable');
    expect(r.errors).toHaveLength(1);
    expect(r.errors[0].message).toContain(`"${name}" is not a base table in this file`);
    expect(r.errors[0].message).toContain('<Current Table>');
    expect(r.errors[0].message).toContain('"Clients", "Line Items"');
  });

  it('names the base table of a table occurrence', () => {
    const r = hrToXml(line('Clients Primary'), null, complete);
    expect(r.errors[0].message).toContain('"Clients Primary" is a table occurrence of base table "Clients"');
  });

  it('takes the file\'s spelling of a base table it holds', () => {
    const r = hrToXml(line('clients'), null, complete);
    expect(r.errors).toEqual([]);
    expect(r.warnings).toEqual([]);
    expect(r.xml).toContain(baseTable('', 'Clients'));
  });

  it('never checks the <Current Table> built-in', () => {
    const r = hrToXml('Truncate Table [ With dialog: Off ; Table: <Current Table> ]', null, complete);
    expect(r.errors).toEqual([]);
    expect(r.warnings).toEqual([]);
  });

  it.each([['a partial roster', partial], ['no roster', null]] as const)('%s warns and emits', (_label, rosters) => {
    const r = hrToXml(line('Clients Primary'), null, rosters);
    expect(r.errors).toEqual([]);
    expect(r.xml).toContain(baseTable('', 'Clients Primary'));
    expect(r.warnings.map(w => w.message).join('\n')).toContain('"Clients Primary" could not be checked against the base tables');
  });
});
