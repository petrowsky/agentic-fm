/**
 * Send Mail's three type enums take only their own values.
 *
 * Send Mail ends with three unlabeled enums: SMTPEncryptionType
 * (SMTPEncryptionNone | SMTPEncryptionTLS | SMTPEncryptionSSL),
 * SMTPAuthenticationType (SMTPAuthenticationNone | SMTPAuthenticationPlain) and
 * OAuthProvider (OAuthProviderGoogle | OAuthProviderMicrosoft). The catalog now
 * closes their vocabularies with `enumValues` and gives the first two FileMaker's
 * default as `defaultValue`.
 * Measured on FileMaker Pro 26.1.1: FileMaker stores an absent, empty, unknown or
 * differently cased type as that default, silently. So a bare token claims only
 * the enum whose value it names, a token naming none of them is left unplaced, an
 * absent encryption or authentication type writes the default (an absent provider
 * is written empty, which FileMaker stores as Google), and a value is written in
 * FileMaker's spelling.
 * Mirrors agent/scripts/test_send_mail_type_enums_hr.py.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { hrToXml, loadCatalog } from '@/converter/hr-to-xml';
import type { StepCatalogEntry } from '@/converter/catalog-types';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const rawCatalog = JSON.parse(
  readFileSync(path.join(REPO_ROOT, 'agent', 'catalogs', 'step-catalog-en.json'), 'utf-8'),
);
const entries: StepCatalogEntry[] = rawCatalog.steps ?? rawCatalog;
loadCatalog(entries);

const HEAD = 'Send Mail [ With dialog: Off ; To: useFoundSet=False, value=$a';

function types(tail: string): string[] {
  const xml = hrToXml(`${HEAD}${tail} ]`, null).xml;
  return ['SMTPEncryptionType', 'SMTPAuthenticationType', 'OAuthProvider'].map(
    (el) => new RegExp(`<${el} type="([^"]*)"/>`).exec(xml)?.[1] ?? '<missing>',
  );
}

describe('Send Mail type enums', () => {
  it('writes FileMaker\'s defaults for absent types', () => {
    // OAuthProvider declares no default and is written empty; FileMaker stores it as Google.
    expect(types('')).toEqual(['SMTPEncryptionNone', 'SMTPAuthenticationNone', '']);
  });

  it('keeps all three values', () => {
    expect(types(' ; SMTPEncryptionTLS ; SMTPAuthenticationPlain ; OAuthProviderMicrosoft')).toEqual([
      'SMTPEncryptionTLS',
      'SMTPAuthenticationPlain',
      'OAuthProviderMicrosoft',
    ]);
  });

  it('lands a lone token on the enum it names', () => {
    expect(types(' ; OAuthProviderMicrosoft')).toEqual([
      'SMTPEncryptionNone',
      'SMTPAuthenticationNone',
      'OAuthProviderMicrosoft',
    ]);
    expect(types(' ; SMTPAuthenticationPlain ; OAuthProviderMicrosoft')).toEqual([
      'SMTPEncryptionNone',
      'SMTPAuthenticationPlain',
      'OAuthProviderMicrosoft',
    ]);
  });

  it('never writes a stray token as a type', () => {
    expect(types(' ; Priority: High')).toEqual(['SMTPEncryptionNone', 'SMTPAuthenticationNone', '']);
  });

  it('writes a type in FileMaker\'s spelling', () => {
    expect(types(' ; smtpencryptionssl')[0]).toBe('SMTPEncryptionSSL');
  });
});
