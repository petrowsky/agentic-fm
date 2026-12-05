/**
 * Enum values FileMaker keeps that the catalog did not list.
 *
 * FileMaker Pro 26.1.1 writes and keeps Set Web Viewer Action `Reload` and
 * `Reset`, Configure AI Account LLMType `Google`, Send Mail
 * `SMTPAuthenticationCramMD5` and Save Records as PDF appearance
 * `WithPlaceholderText` (drawn `Blank record, with placeholder text`). While the
 * catalog did not list them, CramMD5 converted back as SMTPAuthenticationNone
 * and WithPlaceholderText as a records-being-browsed PDF.
 *
 * The cases in agent/fixtures/converter/kept-enum-values-fm.json were
 * pasted into FileMaker Pro 26.1.1 and read back. Mirrors
 * agent/scripts/test_kept_enum_values_hr.py.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import path from "node:path";
import { hrToXml, loadCatalog } from "@/converter/hr-to-xml";
import { xmlToHr } from "@/converter/xml-to-hr";
import type { StepCatalogEntry } from "@/converter/catalog-types";

const REPO_ROOT = path.resolve(__dirname, "..", "..");
const rawCatalog = JSON.parse(
  readFileSync(
    path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"),
    "utf-8",
  ),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

interface StoredCase {
  case: string;
  xml: string;
  fmLine: string;
  hr: string;
}
const CASES: StoredCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "kept-enum-values-fm.json",
    ),
    "utf-8",
  ),
).cases;

// Every element under the step with its sorted attributes and text;
// DisableStepCollapsed (editor state) left out.
const shape = (xml: string): string[] => {
  const step = /<Step\b[\s\S]*<\/Step>/.exec(xml)?.[0] ?? "";
  const doc = new DOMParser().parseFromString(step, "application/xml");
  const rows: string[] = [];
  const walk = (el: Element, at: string) => {
    for (const c of Array.from(el.children)) {
      if (c.tagName === "DisableStepCollapsed") continue;
      const p = `${at}/${c.tagName}`;
      const attrs = Array.from(c.attributes)
        .map((a) => `${a.name}=${a.value}`)
        .sort()
        .join(" ");
      const text = Array.from(c.childNodes)
        .filter((n) => n.nodeType === 3 || n.nodeType === 4)
        .map((n) => n.textContent ?? "")
        .join("")
        .trim();
      rows.push(`${p} ${attrs}|${text}`);
      walk(c, p);
    }
  };
  walk(doc.documentElement, "");
  return rows.sort();
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("enum values FileMaker keeps", () => {
  it.each(CASES)("the line is the recorded line ($case)", (c) => {
    expect(xmlToHr(snippet(c.xml)).trim()).toBe(c.hr);
  });

  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml)).toEqual(shape(c.xml));
  });
});
