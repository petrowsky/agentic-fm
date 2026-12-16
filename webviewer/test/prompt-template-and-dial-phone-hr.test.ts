/**
 * Two values FileMaker keeps on paste.
 *
 * Configure Prompt Template: FileMaker writes RequestType `RAGPromptRequest` for
 * a RAG Prompt template and keeps its prompt in <RAGPrompt>. A step written
 * with `RAGPrompt` pastes as a SQL Query template, and a prompt in <RAGPPrompt>
 * is dropped, so the catalog now uses FileMaker's spellings.
 *
 * Dial Phone: FileMaker keeps <UseDialPreferences value="True"/> (Use dialing
 * preferences) but never draws it. The converter's line carries it as the bare
 * token `Use dialing preferences` when True, so it survives XML to HR to XML.
 *
 * The cases in agent/fixtures/converter/configure-prompt-template-rag-fm.json
 * and dial-phone-dialing-preferences-fm.json were pasted into FileMaker Pro
 * 26.1.1 and read back. Mirrors
 * agent/scripts/test_prompt_template_and_dial_phone_hr.py.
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
const load = (name: string): StoredCase[] =>
  JSON.parse(
    readFileSync(
      path.join(REPO_ROOT, "agent", "fixtures", "converter", name),
      "utf-8",
    ),
  ).cases;
const CASES: StoredCase[] = [
  ...load("configure-prompt-template-rag-fm.json"),
  ...load("dial-phone-dialing-preferences-fm.json"),
];

// What decides the step: the template type and its prompt calcs, the
// provider, the dial option, the dialog state and the number.
const shape = (xml: string) => {
  const text = (el: string) =>
    new RegExp(`<${el}>([^<]*)</${el}>`).exec(xml)?.[1] ?? "";
  const calcs = [
    ...xml.matchAll(
      /<(\w+)>\s*<Calculation><!\[CDATA\[(.*?)\]\]><\/Calculation>/g,
    ),
  ]
    .map((m) => `${m[1]}=${m[2]}`)
    .sort();
  const flags = [
    ...xml.matchAll(/<(NoInteract|UseDialPreferences) (?:state|value)="(\w+)"/g),
  ]
    .map((m) => `${m[1]}=${m[2]}`)
    .sort();
  const tail =
    /<Calculation><!\[CDATA\[(.*?)\]\]><\/Calculation>\s*<\/Step>/.exec(
      xml,
    )?.[1] ?? "";
  return {
    RequestType: text("RequestType"),
    ModelProvider: text("ModelProvider"),
    calcs,
    flags,
    tail,
  };
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Configure Prompt Template RAG and Dial Phone dialing preferences", () => {
  it.each(CASES)("the line is the recorded line ($case)", (c) => {
    expect(xmlToHr(snippet(c.xml)).trim()).toBe(c.hr);
  });

  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml)).toEqual(shape(c.xml));
  });
});
