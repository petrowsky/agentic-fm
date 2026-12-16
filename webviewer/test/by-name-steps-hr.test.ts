/**
 * Replace Field Contents by Name and Set Variable by Name, new in FileMaker Pro
 * 26.1, through HR.
 *
 * The cases in agent/fixtures/converter/by-name-steps-fm.json were pasted into
 * FileMaker Pro 26.1.1 and read back: the stored step (`xml`), the line FileMaker
 * drew (`fmLine`) and the converter's line (`hr`). Set Variable by Name's
 * repetition is labeled on the converter's line and drawn by FileMaker as a
 * subscript on the name (`"$x"[2]`); both read back. `hrDrops` / `fmLineDrops`
 * name what a line does not carry, with the reason. Mirrors
 * agent/scripts/test_by_name_steps_hr.py.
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

interface FmCase {
  case: string;
  xml: string;
  fmLine: string;
  hr: string;
  hrDrops?: string[];
  fmLineDrops?: string[];
}
const CASES: FmCase[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'by-name-steps-fm.json'), 'utf-8'),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

const stepOf = (xml: string): Element => {
  const doc = new DOMParser().parseFromString(xml.replace(/^<\?xml[^>]*\?>/, ''), 'text/xml');
  const root = doc.documentElement;
  return root.tagName === 'Step' ? root : (Array.from(root.children).find((c) => c.tagName === 'Step') as Element);
};

// Every element under the step, depth-first, with its sorted attributes and
// trimmed text, plus the step's id; order-free, without the editor-only
// DisableStepCollapsed and what `drops` names (`Elem`: a top-level element,
// `Elem@attr`: one of its attributes).
function shape(step: Element, drops: string[]): string[] {
  const out = [`@id=${step.getAttribute('id')}`];
  const walk = (node: Element, at: string) => {
    for (const c of Array.from(node.children)) {
      if (c.tagName === 'DisableStepCollapsed' || (!at && drops.includes(c.tagName))) continue;
      const attrs = Array.from(c.attributes)
        .filter((a) => !drops.includes(`${c.tagName}@${a.name}`))
        .map((a) => `${a.name}=${a.value}`)
        .sort()
        .join(' ');
      const text = Array.from(c.childNodes)
        .filter((n) => n.nodeType === 3 || n.nodeType === 4)
        .map((n) => n.textContent ?? '')
        .join('')
        .trim();
      out.push(`${at}/${c.tagName} ${attrs}|${text}`);
      walk(c, `${at}/${c.tagName}`);
    }
  };
  walk(step, '');
  return out.sort();
}

describe('Replace Field Contents by Name and Set Variable by Name through HR', () => {
  it('XML -> HR is the recorded line', () => {
    expect(CASES.length).toBe(17);
    for (const c of CASES) expect(xmlToHr(snippet(c.xml)).trim(), c.case).toBe(c.hr);
  });

  it("our line converts back to FileMaker's step", () => {
    for (const c of CASES) {
      const drops = c.hrDrops ?? [];
      expect(shape(stepOf(hrToXml(c.hr).xml), drops), c.case).toEqual(shape(stepOf(c.xml), drops));
    }
  });

  it("FileMaker's line converts back to its step", () => {
    for (const c of CASES) {
      const drops = c.fmLineDrops ?? [];
      expect(shape(stepOf(hrToXml(c.fmLine).xml), drops), c.case).toEqual(shape(stepOf(c.xml), drops));
    }
  });
});
