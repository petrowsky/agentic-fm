/**
 * FileMaker's own line for a step holding an empty value converts back to the
 * step FileMaker stores.
 *
 * FileMaker draws an empty value with a placeholder rather than leaving its slot
 * out: Perform Script's `<unknown>` script and `Specified: From list`, `Object
 * Name: <Active Object>`, Save a Copy as XML's `Destination file: <unknown>`; an
 * empty field reference as its label alone (`Messages:`); and Perform Semantic
 * Find's condition 0 as `Cosine similarity condition:`. A by-name script is drawn
 * `Specified: By name ; <calculation>`. The catalog names these spellings
 * (`fmLineEmptyAs`, `fmLineDrawEmpty`, a `fmLineTokenWhen` entry naming the param
 * itself, `fmLineLead` with an empty `fmLineLabel`), and HR -> XML reads each back
 * as FileMaker's empty value.
 *
 * Cases are FileMaker Pro 26.0.3's copies of the steps with the lines it drew
 * (agent/fixtures/converter/fm-line-empty-values-fm.json). Every element the
 * converter writes for a line must be one FileMaker's copy holds, and FileMaker's
 * copy may hold only what FileMaker itself adds on paste. Mirrors
 * agent/scripts/test_fm_line_empty_values.py.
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

interface Case { id: string; fm: string; fmLine: string }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'fm-line-empty-values-fm.json'), 'utf-8'),
).cases;

// What FileMaker writes on paste that no line carries: the step's collapsed
// state, Perform JavaScript in Web Viewer's empty <Parameters>, and Save a Copy
// as XML's default JSON options.
const ADDED_BY_FILEMAKER = ['/DisableStepCollapsed', '/Parameters', '/SaXML'];

interface El { path: string; attrs: string; text: string }

/** Every element under the step as path, attributes but id, and text. */
function elements(xml: string): El[] {
  const src = xml.includes('<fmxmlsnippet') ? xml.replace(/<\?xml[^>]*\?>/, '') : '<fmxmlsnippet>' + xml + '</fmxmlsnippet>';
  const doc = new DOMParser().parseFromString(src, 'text/xml');
  const out: El[] = [];
  const walk = (node: Element, p: string) => {
    for (const ch of Array.from(node.children)) {
      const q = p + '/' + ch.tagName;
      const attrs = Array.from(ch.attributes).filter((a) => a.name !== 'id')
        .map((a) => `${a.name}=${a.value}`).sort().join(' ');
      const text = ch.children.length ? '' : (ch.textContent ?? '').trim();
      out.push({ path: q, attrs, text });
      walk(ch, q);
    }
  };
  walk(doc.getElementsByTagName('Step')[0], '');
  return out;
}

const same = (a: El, b: El) => a.path === b.path && a.attrs === b.attrs && a.text === b.text;
const has = (list: El[], e: El) => list.some((x) => same(x, e));

describe("FileMaker's line for an empty value", () => {
  it('reads back as the stored step', () => {
    expect(cases.length).toBe(16);
    for (const c of cases) {
      const got = elements(hrToXml(c.fmLine).xml);
      const fm = elements(c.fm);
      // An empty element with nothing in it FileMaker drops on paste.
      const misread = got.filter((e) => !has(fm, e) && (e.attrs || e.text
        || got.some((g) => g.path.startsWith(e.path + '/') && (g.attrs || g.text))));
      expect(misread, c.id).toEqual([]);
      const lost = fm.filter((e) => !has(got, e) && !ADDED_BY_FILEMAKER.some((p) => e.path.startsWith(p)));
      expect(lost.map((e) => e.path), c.id).toEqual([]);
    }
  });

  it('never takes a placeholder as a value', () => {
    for (const c of cases) {
      const out = hrToXml(c.fmLine).xml;
      for (const placeholder of ['From list', 'By name', '&lt;Active Object&gt;', '&lt;unknown&gt;'])
        expect(out.includes(placeholder), `${c.id} ${placeholder}`).toBe(false);
    }
  });
});
