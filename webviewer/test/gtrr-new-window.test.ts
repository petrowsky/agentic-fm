/**
 * Go to Related Record's and Go to List of Records' new-window options (window
 * name, size, position, style and controls) against FileMaker's own copies.
 *
 * Cases are steps FileMaker Pro 26.0.3 wrote (agent/fixtures/converter/
 * gtrr-new-window-fm.json): pasted and copied back, inserted from the step list,
 * and set in its "New Window" Options dialog. FileMaker reads only the `Styles`
 * integer, so a round trip is judged by the window the integer makes and by the
 * window calculations; FileMaker never draws these options in its line, and the
 * converter prints the style only off FileMaker's default. Mirrors
 * agent/scripts/test_gtrr_new_window.py.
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

interface Case { id: string; fm: string; fmLine?: string }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'gtrr-new-window-fm.json'), 'utf-8'),
).cases;

const read = (step: string) => xmlToHr('<fmxmlsnippet type="FMObjectList">' + step + '</fmxmlsnippet>').trim();
const CALCS = ['Name', 'Height', 'Width', 'DistanceFromTop', 'DistanceFromLeft'];
const STYLES: [string, number, number][] = [
  ['Document', 2, 65536 | 131072 | 262144 | 512 | 1024 | 2097152],
  ['Floating', 256, 65536 | 131072 | 262144 | 512 | 1024 | 2097152],
  ['Dialog', 4, 65536 | 262144 | 512 | 1024 | 2097152],
  ['Card', 16, 65536 | 1048576],
];

function stepOf(xml: string): Element {
  const doc = new DOMParser().parseFromString(
    xml.includes('<fmxmlsnippet') ? xml : '<fmxmlsnippet>' + xml + '</fmxmlsnippet>', 'text/xml');
  return doc.getElementsByTagName('Step')[0];
}

function child(el: Element, tag: string): Element | null {
  for (const c of Array.from(el.children)) if (c.tagName === tag) return c;
  return null;
}

/** The window FileMaker builds: style and controls from the integer, and the calculations. */
function windowOf(xml: string): string {
  const step = stepOf(xml);
  let out = 'new=' + (child(step, 'ShowInNewWindow')?.getAttribute('state') ?? '');
  const g = child(step, 'NewWndStyles');
  if (g) {
    const v = Number(g.getAttribute('Styles') ?? '0');
    const found = STYLES.filter((s) => (v & s[1]) !== 0).pop();
    out += found ? ` style=${found[0]} chrome=${(v & found[2]) >>> 0}` : ' style=?';
  } else out += ' style=<absent>';
  for (const w of CALCS) {
    const c = child(step, w);
    out += ` ${w}=${c ? child(c, 'Calculation')?.textContent ?? '' : ''}`;
  }
  return out;
}

describe('Go to Related Record / Go to List of Records new window', () => {
  it("round-trips the window of FileMaker's copies", () => {
    expect(cases.length).toBe(32);
    for (const c of cases) {
      expect(windowOf(hrToXml(read(c.fm)).xml), c.id).toBe(windowOf(c.fm));
    }
  });

  it("prints no window style for FileMaker's defaults", () => {
    for (const id of ['T1-typeahead-fresh', 'D1-dialog-document', 'G5-inserted', 'G7-no-nws', 'L2-no-nws']) {
      const hr = read(cases.find((c) => c.id === id)!.fm);
      expect(hr, id).not.toContain('Style:');
      expect(hr, id).not.toContain('Controls:');
    }
    for (const [id, want] of [['D3-dialog-card', 'Style: Card'], ['D4-dialog-floating', 'Style: Floating Document'],
      ['D5-dialog-dialog', 'Style: Dialog'], ['L1-card', 'Style: Card']]) {
      const hr = read(cases.find((c) => c.id === id)!.fm);
      expect(hr, id).toContain(want + ' ');
      expect(hr, id).not.toContain('Controls:');
    }
  });
});
