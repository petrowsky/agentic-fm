/**
 * FileMaker's own Send Mail and Print lines convert back to the step FileMaker
 * stores.
 *
 * FileMaker draws these steps differently from the converter's HR, and HR -> XML
 * reads FileMaker's spellings through catalog rules, not step code:
 * - `No dialog` in place of `With dialog:` when Send Mail sends via SMTP or OAuth
 *   (an `fmLineTokenWhen` entry naming another param): the token is claimed, so
 *   it never lands in another slot, and the dialog option is left unread;
 * - `To: $to`, a recipient group drawn as its one `fmLineDraw` field, reads back
 *   into the group's `value` field;
 * - the attachment drawn bare and quoted (`“a.txt”`: `fmLineLabel` "" on an
 *   `hrQuoted` param) reads positionally, from a quoted token only;
 * - Print's `Restore: <printer>` (an `fmLineTokenWhen` entry with `textFrom`
 *   naming the flag itself) reads as Restore on.
 *
 * Cases are FileMaker's copies of the steps with the lines it drew
 * (agent/fixtures/converter/send-mail-print-fm-lines.json). Every element the
 * converter writes for a line must be one FileMaker's copy holds, and FileMaker's
 * copy may hold only what FileMaker adds on paste or what the line does not draw.
 * Mirrors agent/scripts/test_send_mail_print_fm_lines.py.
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

interface Case { id: string; fm: string; fmLine: string; lineReads?: Record<string, string>; lineLoses?: string[] }
const cases: Case[] = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'fixtures', 'converter', 'send-mail-print-fm-lines.json'), 'utf-8'),
).cases;

// What FileMaker writes on paste that no line carries: the step's collapsed
// state, Send Mail's OAuth provider (Google when none is stored) and Print's
// stored print ticket.
const ADDED_BY_FILEMAKER = ['/DisableStepCollapsed', '/OAuthProvider', '/PrintSettings'];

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
const unread = (c: Case, p: string) =>
  [...ADDED_BY_FILEMAKER, ...(c.lineLoses ?? [])].some((prefix) => p.startsWith(prefix));

describe("FileMaker's Send Mail and Print lines", () => {
  it('read back as the stored step', () => {
    expect(cases.length).toBe(13);
    for (const c of cases) {
      const reads = c.lineReads ?? {};
      const got = elements(hrToXml(c.fmLine).xml).filter((e) => !unread(c, e.path));
      const fm = elements(c.fm).filter((e) => !unread(c, e.path))
        .map((e) => (e.path in reads ? { ...e, text: reads[e.path] } : e));
      expect(got.filter((e) => !has(fm, e)), c.id).toEqual([]);
      expect(fm.filter((e) => !has(got, e)), c.id).toEqual([]);
    }
  });

  it('claims No dialog: never reported unplaced, never written as a value', () => {
    for (const c of cases) {
      if (!c.fmLine.includes('No dialog')) continue;
      const r = hrToXml(c.fmLine);
      expect(r.xml.includes('No dialog'), c.id).toBe(false);
      expect(r.warnings.filter((w) => w.message.includes('No dialog')), c.id).toEqual([]);
    }
  });

  it('reads the attachment from a quoted token only', () => {
    for (const line of [
      'Send Mail [ Send via E-mail Client ; With dialog: Off ; To: $to ; “” ]',
      'Send Mail [ Send via E-mail Client ; With dialog: Off ; To: $to ; 2 Attachments ]',
    ]) expect(hrToXml(line).xml.includes('<Attachment>'), line).toBe(false);
  });
});
