/**
 * Print PDF keeps the PDF source container.
 *
 * Print PDF prints a PDF from a file path or from a source container (a field
 * or a variable holding the PDF). FileMaker stores no discriminator between
 * the two: it keeps <Text/><Field>$c</Field> (or a field reference) beside or
 * without a <UniversalPathList>, draws `From: File ; “a.txt”` while a path is
 * stored and `From: Source ; Source: $c` otherwise. The converter reads the
 * container as its labeled `Source:` slot, so a line read from FileMaker's step
 * converts back to the same path, source and dialog state. The cases in
 * agent/fixtures/converter/print-pdf-source-fm.json were pasted into
 * FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_print_pdf_source_hr.py.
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

interface PrintPdfCase {
  case: string;
  xml: string;
  fmLine: string;
  hr: string;
}
const CASES: PrintPdfCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "print-pdf-source-fm.json",
    ),
    "utf-8",
  ),
).cases;

// What the step stores: its path, its source container and its dialog state.
// FileMaker drops an empty <UniversalPathList> on paste, so it does not count;
// a field's id is the resolver's, so only its name counts.
const shape = (xml: string) => {
  const p = /<UniversalPathList[^>]*>([^<]*)<\/UniversalPathList>/.exec(xml);
  const v = /<Field>([^<]*)<\/Field>/.exec(xml);
  const f = /<Field table="([^"]*)" id="\d+" name="([^"]*)"/.exec(xml);
  return {
    path: p ? p[1] : "",
    source: v ? v[1] : f ? `${f[1]}::${f[2]}` : "",
    dialog: /<NoInteract state="(\w+)"/.exec(xml)?.[1],
  };
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Print PDF source container", () => {
  it.each(CASES)("the line carries the source ($case)", (c) => {
    expect(xmlToHr(snippet(c.xml)).trim()).toBe(c.hr);
  });

  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml)).toEqual(shape(c.xml));
  });
});
