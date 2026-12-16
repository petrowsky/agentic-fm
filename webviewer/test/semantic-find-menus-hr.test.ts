/**
 * Perform Semantic Find never writes a menu FileMaker draws empty.
 *
 * FileMaker draws `Query by:`, `Record set:` and `Cosine similarity condition:`
 * with no choice for any value outside the param's enumValues, the empty one
 * included. A step FileMaker inserts new holds Query and Records 1 and no
 * <Condition>, and draws no condition. The catalog gives Query and Records that
 * default and marks Condition `omitWhenEmpty`, so a line that leaves them out
 * writes FileMaker's new step instead of an empty menu. The cases in
 * agent/fixtures/converter/semantic-find-menus-fm-lines.json were converted
 * from `hr`, pasted into FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_semantic_find_menus_hr.py.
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

interface MenuCase {
  case: string;
  hr: string;
  xml: string;
  fmLine: string;
}
const CASES: MenuCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "semantic-find-menus-fm-lines.json",
    ),
    "utf-8",
  ),
).cases;

const MENUS = ["Query", "Records", "Condition"] as const;

// The type of each menu element the step holds (null when it holds none).
const menus = (xml: string) =>
  Object.fromEntries(
    MENUS.map((el) => [
      el,
      new RegExp(`<${el} type="([^"]*)"`).exec(xml)?.[1] ?? null,
    ]),
  );

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

const entry = entries.find((e) => e.name === "Perform Semantic Find")!;
const allowed = Object.fromEntries(
  entry.params
    .filter((p) => (MENUS as readonly string[]).includes(p.xmlElement))
    .map((p) => [p.xmlElement, p.enumValues ?? []]),
);

describe("Perform Semantic Find menus", () => {
  it.each(CASES)("the line converts to the stored menus ($case)", (c) => {
    expect(menus(hrToXml(c.hr).xml)).toEqual(menus(c.xml));
  });

  it.each(CASES)("our line converts back to the stored menus ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(menus(hrToXml(line).xml)).toEqual(menus(c.xml));
  });

  it.each(CASES)("no menu is written without a choice ($case)", (c) => {
    for (const [el, v] of Object.entries(menus(hrToXml(c.hr).xml))) {
      if (v !== null) expect(allowed[el]).toContain(v);
    }
  });
});
