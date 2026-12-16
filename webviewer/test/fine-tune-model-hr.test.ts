/**
 * Fine-Tune Model keeps its training file path.
 *
 * Fine-Tune Model draws one slot after `Training Data:`: the training table
 * with the table source (`Training Data: Table ; "Invoices"`), the training
 * file path list with the file source (`Training Data: File ; “file:dir/a.txt”`).
 * FileMaker keeps the path list in <UniversalPathList type="Reference">. The
 * catalog reads it as a quoted path gated on DataSource, and a param a gate
 * read from the line hides takes no bare token, so the table and the path each
 * land in their own element. The cases in
 * agent/fixtures/converter/fine-tune-model-fm-lines.json were pasted into
 * FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_fine_tune_model_hr.py.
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

interface FineTuneCase {
  case: string;
  xml: string;
  fmLine: string;
}
const CASES: FineTuneCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "fine-tune-model-fm-lines.json",
    ),
    "utf-8",
  ),
).cases;

// What the step stores for its training data. FileMaker writes an empty
// <UniversalPathList> and an empty <Table> itself on paste, so neither counts.
const shape = (xml: string) => {
  const p = /<UniversalPathList[^>]*>([^<]*)<\/UniversalPathList>/.exec(xml);
  const t = /<Table id="\d+" name="([^"]*)"/.exec(xml);
  return {
    path: p ? p[1].replace(/&#10;/g, "\n") : "",
    source: /<DataSource>([^<]*)<\/DataSource>/.exec(xml)?.[1],
    table: t ? t[1] : "",
    option: /<Option state="(\w+)"/.exec(xml)?.[1],
  };
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Fine-Tune Model training data", () => {
  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml)).toEqual(shape(c.xml));
  });

  it.each(CASES.filter((c) => shape(c.xml).path))(
    "the path is written as a reference ($case)",
    (c) => {
      const line = xmlToHr(snippet(c.xml)).trim();
      expect(hrToXml(line).xml).toContain('<UniversalPathList type="Reference">');
    },
  );
});
