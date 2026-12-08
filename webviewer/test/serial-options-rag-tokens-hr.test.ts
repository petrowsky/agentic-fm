/**
 * Options FileMaker keeps but never draws survive a trip through HR: Replace
 * Field Contents' serial number options and Perform RAG Action's tokens per
 * text chunk.
 *
 * FileMaker keeps every <SerialNumbers> attribute on paste and draws none of
 * them, so the converter's line prints the ones that differ from their defaults
 * under Serial numbers (`Serial number options: …`). Perform RAG Action draws
 * `Tokens per Text Chunk: <calc>` under Add Data exactly while its hidden flag
 * is True; the token carries the calculation and derives the flag back.
 *
 * The cases in agent/fixtures/converter/serial-options-rag-tokens-fm.json were
 * pasted into FileMaker Pro 26.1.1 and read back. `hrDrops` names what the
 * converter's line does not carry, with its reason. Mirrors
 * agent/scripts/test_serial_options_rag_tokens_hr.py.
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
  hr: string;
  hrDrops?: string[];
}
const CASES: FmCase[] = JSON.parse(
  readFileSync(
    path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'serial-options-rag-tokens-fm.json'),
    'utf-8',
  ),
).cases;

const snippet = (stepXml: string) => `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

const stepOf = (xml: string): Element => {
  const doc = new DOMParser().parseFromString(xml.replace(/^<\?xml[^>]*\?>/, ''), 'text/xml');
  const root = doc.documentElement;
  return root.tagName === 'Step' ? root : (Array.from(root.children).find((c) => c.tagName === 'Step') as Element);
};

// Every element under the step, depth-first, with its sorted attributes and
// trimmed text; order-free, without the editor-only DisableStepCollapsed, a
// field's id and what `drops` names (`Elem`: a top-level element, `Elem@attr`:
// one of its attributes).
function shape(node: Element, drops: string[], at = ''): string[] {
  const out: string[] = [];
  for (const c of Array.from(node.children)) {
    if (c.tagName === 'DisableStepCollapsed' || (!at && drops.includes(c.tagName))) continue;
    const attrs = Array.from(c.attributes)
      .filter((a) => !(c.tagName === 'Field' && a.name === 'id') && !drops.includes(`${c.tagName}@${a.name}`))
      .map((a) => `${a.name}=${a.value}`)
      .sort()
      .join(' ');
    const text = Array.from(c.childNodes)
      .filter((n) => n.nodeType === 3 || n.nodeType === 4)
      .map((n) => n.textContent ?? '')
      .join('')
      .trim();
    out.push(`${at}/${c.tagName} ${attrs}|${text}`);
    out.push(...shape(c, drops, `${at}/${c.tagName}`));
  }
  return out.sort();
}

describe('Serial number options and tokens per text chunk through HR', () => {
  it('XML -> HR prints the options', () => {
    for (const c of CASES) expect(xmlToHr(snippet(c.xml)).trim(), c.case).toBe(c.hr);
  });

  it('our line converts back to FileMaker\'s step', () => {
    for (const c of CASES) {
      const drops = c.hrDrops ?? [];
      expect(shape(stepOf(hrToXml(c.hr).xml), drops), c.case).toEqual(shape(stepOf(c.xml), drops));
    }
  });
});
