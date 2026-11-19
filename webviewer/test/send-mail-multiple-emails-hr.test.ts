/**
 * Send Mail keeps "one email per record".
 *
 * Send Mail's <MultipleEmails state="True"/> sends one message for each record
 * in the found set; False sends one message from the current record. FileMaker
 * keeps the flag on paste but its script line never draws it, so a converter
 * that hides it reads a mass mailing as a single email and converts it back as
 * one. The converter's line now carries the flag as the bare token
 * `Multiple emails (one for each record in found set)` (FileMaker's own label
 * for the choice) when True, and leaves it out when False. The cases in
 * agent/fixtures/converter/send-mail-multiple-emails-fm.json were pasted into
 * FileMaker Pro 26.0.3 and read back. Mirrors
 * agent/scripts/test_send_mail_multiple_emails_hr.py.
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

interface SendMailCase {
  case: string;
  xml: string;
  fmLine: string;
  hr: string;
}
const CASES: SendMailCase[] = JSON.parse(
  readFileSync(
    path.join(
      REPO_ROOT,
      "agent",
      "fixtures",
      "converter",
      "send-mail-multiple-emails-fm.json",
    ),
    "utf-8",
  ),
).cases;

const FLAG = "Multiple emails (one for each record in found set)";

// What the step stores that decides who gets mail: one email or one per
// record, the send route, the dialog state and the To calculation.
const shape = (xml: string) => {
  const state = (el: string) =>
    new RegExp(`<${el} state="(\\w+)"`).exec(xml)?.[1];
  const to = /<To [^>]*>\s*<Calculation><!\[CDATA\[(.*?)\]\]><\/Calculation>/.exec(
    xml,
  );
  return {
    MultipleEmails: state("MultipleEmails"),
    SendViaSMTP: state("SendViaSMTP"),
    SendViaOAuthAuthentication: state("SendViaOAuthAuthentication"),
    NoInteract: state("NoInteract"),
    to: to ? to[1] : "",
  };
};

const snippet = (stepXml: string) =>
  `<fmxmlsnippet type="FMObjectList">${stepXml}</fmxmlsnippet>`;

describe("Send Mail MultipleEmails", () => {
  it.each(CASES)("the line carries the flag only when True ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(line).toBe(c.hr);
    expect(line.includes(FLAG)).toBe(
      c.xml.includes('<MultipleEmails state="True"'),
    );
  });

  it.each(CASES)("our line converts back to the stored step ($case)", (c) => {
    const line = xmlToHr(snippet(c.xml)).trim();
    expect(shape(hrToXml(line).xml)).toEqual(shape(c.xml));
  });
});
