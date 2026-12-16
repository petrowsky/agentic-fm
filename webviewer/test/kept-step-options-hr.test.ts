/**
 * Step options FileMaker keeps that the catalog did not describe.
 *
 * FileMaker Pro 26.1.1 keeps Install OnTimer Script's and Configure Local
 * Notification's script parameter (a `<Calculation>` beside the `<Script>`,
 * drawn `Parameter:` only with a Script), Insert Embedding's and Perform
 * Semantic Find's `<Parameters>`, and Perform Find by Natural Language's
 * template as `<TemplateName>` (a pasted `<PromptTemplateName>` is dropped).
 * While the catalog did not describe them, each converted XML -> HR -> XML
 * without the value. Insert Embedding and Perform Find by Natural Language
 * write `<Option state="True">` whenever `<Parameters>` is present, so the
 * converters derive Option from the Parameters token.
 *
 * The cases in agent/fixtures/converter/kept-step-options-fm.json were pasted
 * into FileMaker Pro 26.1.1 and read back; `hrDrops` names what a case's line
 * does not carry. Mirrors agent/scripts/test_kept_step_options_hr.py.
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
  hrDrops?: string[];
}
const CASES: StoredCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "kept-step-options-fm.json",
    ),
    "utf-8",
  ),
).cases;

// Every element under the step with its sorted attributes and text;
// DisableStepCollapsed (editor state), reference ids and what `drops` names
// (`Elem`: a top-level element, `Elem@attr`: one of its attributes) left out.
const shape = (xml: string, drops: string[] = []): string[] => {
  const step = /<Step\b[\s\S]*<\/Step>/.exec(xml)?.[0] ?? "";
  const doc = new DOMParser().parseFromString(step, "application/xml");
  const rows: string[] = [];
  const walk = (el: Element, at: string) => {
    for (const c of Array.from(el.children)) {
      if (c.tagName === "DisableStepCollapsed") continue;
      if (at === "" && drops.includes(c.tagName)) continue;
      const p = `${at}/${c.tagName}`;
      const attrs = Array.from(c.attributes)
        .filter((a) => a.name !== "id" && !drops.includes(`${c.tagName}@${a.name}`))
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

describe("step options FileMaker keeps", () => {
  it.each(CASES)("the line is the recorded line ($case)", (c) => {
    expect(xmlToHr(snippet(c.xml)).trim()).toBe(c.hr);
  });

  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml, c.hrDrops)).toEqual(shape(c.xml, c.hrDrops));
  });
});
