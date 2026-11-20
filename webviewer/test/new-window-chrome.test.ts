/**
 * New Window's default window chrome, per style.
 *
 * Cases are steps FileMaker Pro 26.0.3 made (agent/fixtures/converter/
 * new-window-chrome-fm.json): from its options dialog per Window Style, from a
 * type-ahead insert, or pasted and copied back. FileMaker never draws the
 * chrome in its line, so `Controls:` appears only off the style's default, and
 * each default is what the dialog sets. FileMaker reads only the `Styles`
 * integer, so a toggle attribute the element leaves out reads as the integer's
 * bit. Mirrors agent/scripts/test_new_window_chrome.py.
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

interface Case { id: string; fm: string; fmLine: string; hr: string; pasted?: string }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'new-window-chrome-fm.json'), 'utf-8'),
).cases;

const read = (step: string) => xmlToHr('<fmxmlsnippet type="FMObjectList">' + step + '</fmxmlsnippet>').trim();
const styles = (xml: string) => /\bStyles="(\d+)"/.exec(xml)?.[1] ?? '';

describe('New Window default chrome', () => {
  it('prints Controls only off the style default', () => {
    for (const c of cases) {
      expect(read(c.fm), c.id).toBe(c.hr);
      if (c.pasted) expect(read(c.pasted), c.id).toBe(c.hr);
    }
  });

  it("writes the dialog's default chrome for FileMaker's line", () => {
    for (const c of cases.filter((x) => x.id.startsWith('DIALOG-'))) {
      expect(styles(hrToXml(c.fmLine).xml), c.id).toBe(styles(c.fm));
    }
  });

  it("writes FileMaker's integer for the converter's line", () => {
    for (const c of cases.filter((x) => !x.id.startsWith('FRESH-'))) {
      expect(styles(hrToXml(c.hr).xml), c.id).toBe(styles(c.fm));
    }
  });
});
