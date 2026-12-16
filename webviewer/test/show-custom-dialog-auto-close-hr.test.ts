/**
 * Show Custom Dialog's auto-close timer through HR.
 *
 * FileMaker Pro 26.1.1 writes `<AutoCloseTimer HasTimer="True">` holding
 * `<AutoCloseSecond><Calculation>`, after DistanceFromLeft and before Buttons,
 * and draws it `Close after (seconds):5`. The step-level wrapper rule folds the
 * hidden boolean into its wrapper as an attribute, its state taken from whether
 * the seconds token is there, so one `<AutoCloseTimer>` carries both. Mirrors
 * agent/scripts/test_show_custom_dialog_auto_close.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import { xmlToHr } from '@/converter/xml-to-hr';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

const HEAD =
  '<fmxmlsnippet type="FMObjectList"><Step enable="True" id="87" name="Show Custom Dialog">' +
  '<Title><Calculation><![CDATA["Saved"]]></Calculation></Title>' +
  '<Message><Calculation><![CDATA["Closing soon"]]></Calculation></Message>';
const TAIL =
  '<Buttons><Button CommitState="True"><Calculation><![CDATA["OK"]]></Calculation></Button>' +
  '<Button CommitState="False"><Calculation><![CDATA["Cancel"]]></Calculation></Button>' +
  '<Button CommitState="False"></Button></Buttons></Step></fmxmlsnippet>';
const timer = (calc: string) =>
  `<AutoCloseTimer HasTimer="True"><AutoCloseSecond><Calculation><![CDATA[${calc}]]>` +
  '</Calculation></AutoCloseSecond></AutoCloseTimer>';
const squash = (xml: string) => xml.replace(/>\s+</g, '><').trim();
const count = (hay: string, needle: string) => hay.split(needle).length - 1;

describe('Show Custom Dialog auto-close timer', () => {
  it.each([
    'Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds):5 ]',
    'Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds): 5 ]',
  ])('HR→XML writes one attribute-bearing wrapper (%s)', (hr) => {
    const out = squash(hrToXml(hr).xml);
    expect(count(out, '<AutoCloseTimer')).toBe(1);
    expect(out).toContain(timer('5'));
    expect(out.indexOf('<AutoCloseTimer')).toBeLessThan(out.indexOf('<Buttons>'));
  });

  it('no seconds token writes no timer', () => {
    expect(hrToXml('Show Custom Dialog [ "Saved" ; "Closing soon" ]').xml).not.toContain('AutoCloseTimer');
  });

  it('XML→HR→XML keeps the timer', () => {
    const hr = xmlToHr(HEAD + timer('$n + 2') + TAIL).trim();
    expect(hr).toBe('Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds): $n + 2 ]');
    expect(squash(hrToXml(hr).xml)).toContain(timer('$n + 2'));
  });

  it.each(['<AutoCloseTimer HasTimer="False"/>', '<AutoCloseTimer HasTimer="True"/>'])(
    'a timer with no seconds draws nothing (%s)',
    (t) => {
      expect(xmlToHr(HEAD + t + TAIL).trim()).toBe('Show Custom Dialog [ "Saved" ; "Closing soon" ]');
    },
  );
});
