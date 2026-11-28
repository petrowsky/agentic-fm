/**
 * Go to Layout's and Go to Related Record's Animation against FileMaker's own
 * copies.
 *
 * Cases are steps FileMaker Pro 26.1.1 wrote (agent/fixtures/converter/
 * layout-animation-fm.json): both steps pasted with every animation it offers,
 * with None, an empty value and no <Animation>, and Go to Related Record with
 * New window on, each copied back with FileMaker's drawn line. FileMaker writes
 * the animation's value and draws its label; with no animation it writes no
 * element, and Go to Layout draws `Animation: None` where Go to Related Record
 * draws nothing; with New window on Go to Related Record keeps the animation and
 * draws none. Mirrors agent/scripts/test_layout_animation.py.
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

interface Case { id: string; fm: string; fmLine: string }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'layout-animation-fm.json'), 'utf-8'),
).cases;

const read = (step: string) => xmlToHr('<fmxmlsnippet type="FMObjectList">' + step + '</fmxmlsnippet>').trim();

/** Every <Animation> of the step, with its attributes. */
function animationOf(xml: string): string {
  const doc = new DOMParser().parseFromString(
    xml.includes('<fmxmlsnippet') ? xml : '<fmxmlsnippet>' + xml + '</fmxmlsnippet>', 'text/xml');
  const step = doc.getElementsByTagName('Step')[0];
  return Array.from(step.children)
    .filter((c) => c.tagName === 'Animation')
    .map((a) => Array.from(a.attributes).map((x) => `${x.name}=${x.value}`).sort().join(' '))
    .join('|');
}

describe('Go to Layout and Go to Related Record animation', () => {
  it("round-trips the animation of FileMaker's copies", () => {
    expect(cases.length).toBe(34);
    for (const c of cases) {
      expect(animationOf(hrToXml(read(c.fm)).xml), c.id).toBe(animationOf(c.fm));
    }
  });

  it("reads FileMaker's line back as the stored step", () => {
    for (const c of cases) {
      const want = c.id.startsWith('RN-') ? '' : animationOf(c.fm);
      expect(animationOf(hrToXml(c.fmLine).xml), c.id).toBe(want);
    }
  });
});
