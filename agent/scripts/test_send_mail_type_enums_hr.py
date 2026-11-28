#!/usr/bin/env python3
"""test_send_mail_type_enums_hr.py — Send Mail's three type enums take only their own values.

Send Mail ends with three unlabeled enums: ``SMTPEncryptionType``
(``SMTPEncryptionNone`` | ``SMTPEncryptionTLS`` | ``SMTPEncryptionSSL``),
``SMTPAuthenticationType`` (``SMTPAuthenticationNone`` | ``SMTPAuthenticationPlain``)
and ``OAuthProvider`` (``OAuthProviderGoogle`` | ``OAuthProviderMicrosoft``). The
catalog now closes their vocabularies with ``enumValues`` and gives the first two
FileMaker's default as ``defaultValue``. Measured on FileMaker Pro 26.1.1: FileMaker stores an absent,
empty, unknown or differently cased type as that default, silently. So a bare
token claims only the enum whose value it names (a lone ``OAuthProviderMicrosoft``
is the provider, not the encryption type, which FileMaker would have turned into
Google), a token naming none of them is left unplaced, an absent encryption or
authentication type writes the default (an absent provider is written empty, which
FileMaker stores as Google), and a value is written in FileMaker's spelling. Mirrors the webviewer
``send-mail-type-enums-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values
from catalog_grammar import load_catalog

from agent.fmlint.formats.hr_parser import parse_hr

_CATALOG = {
    e.name: e
    for e in load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json"))
}

_HEAD = "Send Mail [ With dialog: Off ; To: useFoundSet=False, value=$a"


def _types(tail: str) -> tuple[str, str, str]:
    (pl,) = parse_hr(_HEAD + tail + " ]")
    entry = _CATALOG[pl.step_name]
    xml = convert_step_with_catalog(entry, pl.disabled, match_param_values(entry, pl.params), EmptyResolver())
    return tuple(
        re.search(rf'<{el} type="([^"]*)"/>', xml).group(1)
        for el in ("SMTPEncryptionType", "SMTPAuthenticationType", "OAuthProvider")
    )


def test_absent_types_write_filemakers_defaults():
    # OAuthProvider declares no default and is written empty; FileMaker stores it as Google.
    assert _types("") == ("SMTPEncryptionNone", "SMTPAuthenticationNone", "")


def test_all_three_types_keep_their_values():
    assert _types(" ; SMTPEncryptionTLS ; SMTPAuthenticationPlain ; OAuthProviderMicrosoft") == (
        "SMTPEncryptionTLS",
        "SMTPAuthenticationPlain",
        "OAuthProviderMicrosoft",
    )


def test_a_lone_token_lands_on_the_enum_it_names():
    assert _types(" ; OAuthProviderMicrosoft") == ("SMTPEncryptionNone", "SMTPAuthenticationNone", "OAuthProviderMicrosoft")
    assert _types(" ; SMTPAuthenticationPlain ; OAuthProviderMicrosoft") == (
        "SMTPEncryptionNone",
        "SMTPAuthenticationPlain",
        "OAuthProviderMicrosoft",
    )


def test_a_stray_token_is_never_written_as_a_type():
    assert _types(" ; Priority: High") == ("SMTPEncryptionNone", "SMTPAuthenticationNone", "")


def test_a_type_is_written_in_filemakers_spelling():
    assert _types(" ; smtpencryptionssl")[0] == "SMTPEncryptionSSL"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    sys.exit(1 if failed else 0)
