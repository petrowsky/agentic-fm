/**
 * Single-field steps keep FileMaker's no-field state.
 *
 * FileMaker keeps a single-field step with no <Field> (the active field, or
 * none) and draws no field token for it: `Set Field [ 1 ]`, `Copy [ Select ]`,
 * `Replace Field Contents [ With dialog: Off ; "value" ]`. The empty reference
 * <Field table="" id="0" name=""/> is a different step, drawn `<Table Missing>`.
 * The labeled field params behave the same way (Configure Machine Learning
 * Model `From`, Perform Semantic Find `Target field`, Insert Embedding / Insert
 * Image Captions in Found Set `Source Field` and `Target Field`).
 * The catalog marks those field params omitWhenEmpty: no field token writes no
 * <Field>, and a line short of tokens leaves a token without a field's shape to
 * the next param. The cases in agent/fixtures/converter/absent-field-fm-lines.json
 * were pasted into FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_absent_field_hr.py.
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

interface AbsentFieldCase {
  step: string;
  state: string;
  xml: string;
  fmLine: string;
  lineAmbiguous?: boolean;
}
const CASES: AbsentFieldCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "absent-field-fm-lines.json",
    ),
    "utf-8",
  ),
).cases;

// The step's field references at any depth in document order, or null for a
// step stored with no <Field> (Insert Embedding in Found Set keeps its Source
// Field inside <LLMBulkEmbedding>).
const field = (xml: string): string | null => {
  const refs = [...xml.matchAll(/<Field table="([^"]*)" id="\d+" name="([^"]*)"/g)]
    .map((m) => `${m[1]}::${m[2]}`);
  return refs.length ? refs.join(", ") : null;
};

// The step's non-empty calculations (FileMaker drops an empty one on paste).
const calcs = (xml: string): string[] =>
  [...xml.matchAll(/<Calculation><!\[CDATA\[([\s\S]*?)\]\]><\/Calculation>/g)]
    .map((m) => m[1])
    .filter((c) => c);

// Our line cannot tell an empty <SaveResult> (Perform Semantic Find) from none:
// both read without a Save result, which writes no <SaveResult>, the way
// FileMaker's own new step holds it. So the empty one is not expected back.
const withoutEmptySaveResult = (xml: string): string =>
  xml.replace(/<SaveResult><Field table="" id="0" name=""(?:\/>|><\/Field>)<\/SaveResult>/, "");

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Single-field steps with no field", () => {
  it.each(CASES.filter((c) => !c.lineAmbiguous))(
    "FileMaker's line converts back to the stored step ($fmLine)",
    (c) => {
      const xml = hrToXml(c.fmLine).xml;
      expect(field(xml)).toBe(field(c.xml));
      expect(calcs(xml)).toEqual(calcs(c.xml));
    },
  );

  it.each(CASES)(
    "our line converts back to the stored step ($step, $state)",
    (c) => {
      const line = xmlToHr(snippet(c.xml)).trim();
      // An absent field draws no empty slot, except before a calculation that
      // reads as a field, which the slot keeps out of the field.
      if (field(c.xml) === null && !c.lineAmbiguous)
        expect(line).not.toContain("[  ;");
      const xml = hrToXml(line).xml;
      expect(field(xml)).toBe(field(withoutEmptySaveResult(c.xml)));
      expect(calcs(xml)).toEqual(calcs(c.xml));
    },
  );
});
