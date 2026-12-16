/**
 * Print PDF keeps its stored print options.
 *
 * Print PDF can store a password for the PDF it prints, and containers to read
 * its print options from and save them to, all inside <PrintSettings>:
 * <Password><Calculation>, <UsePrintOptionsFrom><Field> and
 * <SavePrintOptionsTo><Field> (a variable or a field reference), each kept only
 * while its step-level flag (Option, UsePrintOptionsFromEnabled,
 * SavePrintOptionsToEnabled) is True. The converter reads them as the labeled
 * `Password:`, `Use print options from:` and `Save print options to:` slots and
 * writes each flag from its value, so a line read from FileMaker's step
 * converts back to the same options. The cases in
 * agent/fixtures/converter/print-pdf-print-options-fm.json were pasted into
 * FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_print_pdf_print_options_hr.py.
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

interface PrintOptionsCase {
  id: string;
  fm: string;
  fmLine: string;
  hr: string;
  fmSecond?: string;
}
const CASES: PrintOptionsCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "print-pdf-print-options-fm.json",
    ),
    "utf-8",
  ),
).cases;

// The print options the step keeps: each flag and, while it is on, its value
// (a password calculation, a variable or a field name).
const options = (xml: string) => {
  const out: Record<string, string> = {};
  for (const [flag, wrap] of [
    ["Option", "Password"],
    ["UsePrintOptionsFromEnabled", "UsePrintOptionsFrom"],
    ["SavePrintOptionsToEnabled", "SavePrintOptionsTo"],
  ]) {
    const on = new RegExp(`<${flag} state="(\\w+)"`).exec(xml)?.[1] === "True";
    const m = new RegExp(`<${wrap}>([\\s\\S]*?)</${wrap}>`).exec(xml);
    const body = m && on ? m[1] : "";
    const cdata = /<!\[CDATA\[([\s\S]*?)\]\]>/.exec(body);
    const v = /<Field>([^<]*)<\/Field>/.exec(body);
    const f = /<Field table="([^"]*)" id="\d+" name="([^"]*)"/.exec(body);
    out[wrap] = cdata ? cdata[1] : v ? v[1] : f ? `${f[1]}::${f[2]}` : "";
  }
  return out;
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Print PDF stored print options", () => {
  it.each(CASES)("the line carries the print options ($id)", (c) => {
    expect(xmlToHr(snippet(c.fm)).trim()).toBe(c.hr);
  });

  it.each(CASES)("our line converts back to the stored options ($id)", (c) => {
    const xml = hrToXml(c.hr).xml;
    expect(options(xml)).toEqual(options(c.fm));
    expect(xmlToHr(xml).trim()).toBe(c.hr);
  });

  it.each(CASES.filter((c) => c.fmSecond))(
    "FileMaker's copy of our step is its original ($id)",
    (c) => {
      expect(options(c.fmSecond!)).toEqual(options(c.fm));
      expect(xmlToHr(snippet(c.fmSecond!)).trim()).toBe(c.hr);
    },
  );
});
