#!/usr/bin/env python3
"""test_fmlint_style_integer.py — FMLint S015 (computed-style-integer).

New Window (and Go to Related Record / Go to List of Records, for their new-window
option) stores its window style twice: as a ``Style`` name plus Yes/No
toggles, and as the ``Styles`` integer that packs the same choices into bits.
FileMaker reads only the integer on paste, so ``Style="Card"`` over the wrong
integer silently pastes as a Document window (measured in FileMaker Pro
26.0.3). S015 checks the integer against the style and toggles using the
catalog's ``bitmaskGroup`` tables. The passing forms below are what
FileMaker 26.0.3 wrote back. Runs under pytest, or standalone:
``python3 agent/scripts/test_fmlint_style_integer.py``.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from agent.fmlint import lint
from agent.fmlint.types import Severity

# What FileMaker Pro 26.0.3 writes back: Document and Card with chrome off
# their defaults, and each style from its options dialog at the dialog's
# defaults.
FM_WRITTEN = [
    '<NewWndStyles DimParentWindow="No" Toolbars="No" MenuBar="No" Style="Document" Close="Yes" '
    'Minimize="Yes" Maximize="Yes" Resize="Yes" Styles="1074201090"/>',
    '<NewWndStyles DimParentWindow="No" Toolbars="Yes" MenuBar="Yes" Style="Floating" Close="Yes" '
    'Minimize="Yes" Maximize="Yes" Resize="Yes" Styles="3223783168"/>',
    '<NewWndStyles DimParentWindow="No" Toolbars="Yes" MenuBar="Yes" Style="Dialog" Close="Yes" '
    'Minimize="No" Maximize="Yes" Resize="Yes" Styles="3223651844"/>',
    '<NewWndStyles DimParentWindow="No" Toolbars="No" MenuBar="No" Style="Card" Close="Yes" '
    'Minimize="No" Maximize="No" Resize="No" Styles="3221291024"/>',
    '<NewWndStyles DimParentWindow="No" Toolbars="Yes" MenuBar="Yes" Style="Document" Close="Yes" '
    'Minimize="Yes" Maximize="Yes" Resize="Yes" Styles="1076299266"/>',
    '<NewWndStyles DimParentWindow="Yes" Toolbars="No" MenuBar="No" Style="Card" Close="Yes" '
    'Minimize="No" Maximize="No" Resize="No" Styles="3222339600"/>',
]

# A step inserted without its options dialog: no base bit, Dim parent window set on
# a Document. The dialog reads it as the Document with every control on.
FM_INSERTED = ('<NewWndStyles Style="Document" Close="Yes" Minimize="Yes" Maximize="Yes" '
               'Resize="Yes" Styles="3606018"/>')


def _snippet(group: str) -> str:
    return ('<fmxmlsnippet type="FMObjectList"><Step enable="True" id="122" name="New Window">'
            '<LayoutDestination value="CurrentLayout"/>' + group + '</Step></fmxmlsnippet>')


def _s015(group: str) -> list:
    result = lint(_snippet(group), fmt="xml", project_root=REPO_ROOT)
    return [d for d in result.diagnostics if d.rule_id == "S015"]


def test_filemaker_written_styles_pass():
    for group in FM_WRITTEN:
        assert _s015(group) == [], group


def test_filemakers_inserted_step_passes_on_every_window_step():
    assert _s015(FM_INSERTED) == []
    for sid, name in (("74", "Go to Related Record"), ("228", "Go to List of Records")):
        xml = (f'<fmxmlsnippet type="FMObjectList"><Step enable="True" id="{sid}" name="{name}">'
               f'<ShowInNewWindow state="True"/>{FM_INSERTED}</Step></fmxmlsnippet>')
        diags = [d for d in lint(xml, fmt="xml", project_root=REPO_ROOT).diagnostics
                 if d.rule_id == "S015"]
        assert diags == [], name
        wrong = xml.replace('Styles="3606018"', 'Styles="3222339600"')
        diags = [d for d in lint(wrong, fmt="xml", project_root=REPO_ROOT).diagnostics
                 if d.rule_id == "S015"]
        assert len(diags) == 1, name


def test_card_over_wrong_integer_is_an_error():
    diags = _s015('<NewWndStyles DimParentWindow="No" Toolbars="No" MenuBar="No" Style="Card" '
                  'Close="Yes" Minimize="No" Maximize="No" Resize="No" Styles="1026"/>')
    assert len(diags) == 1
    assert diags[0].severity == Severity.ERROR
    assert "Styles is 1026, which is not a Card" in diags[0].message
    assert diags[0].fix_hint == 'Styles="3221291024"'


def test_missing_integer_is_an_error():
    # With no integer, the toggles left out read as Card's default: Close and
    # Dim parent window, as FileMaker's New Window options dialog sets them.
    diags = _s015('<NewWndStyles Style="Card" Close="Yes"/>')
    assert len(diags) == 1
    assert "Styles is missing" in diags[0].message
    assert diags[0].fix_hint == 'Styles="3222339600"'


def test_style_name_is_case_insensitive_and_toggles_default():
    assert _s015('<NewWndStyles Style="card" Styles="3221291024"/>') == []
    assert _s015('<NewWndStyles Style="Dialog" Styles="3223651844"/>') == []


def test_unknown_style_names_the_allowed_values():
    diags = _s015('<NewWndStyles Style="FloatingDocument" Styles="3223783168"/>')
    assert len(diags) == 1
    assert 'Style="FloatingDocument" is not a value FileMaker has' in diags[0].message
    assert "Document, Floating, Dialog, Card" in diags[0].message


def test_integer_alone_passes():
    assert _s015('<NewWndStyles Styles="1026"/>') == []


def test_toggles_the_style_cannot_have_are_named():
    # A Card has no Minimize; the expected integer leaves it out.
    diags = _s015('<NewWndStyles Style="Card" Close="Yes" Minimize="Yes" Styles="1"/>')
    assert len(diags) == 1
    assert "Minimize cannot be used with Card" in diags[0].message
    assert diags[0].fix_hint == 'Styles="3221291024"'


def test_toggles_follow_the_integer():
    # Card with Dim parent window on: the integer carries that bit too.
    on = ('<NewWndStyles DimParentWindow="Yes" Toolbars="No" MenuBar="No" Style="Card" Close="Yes" '
          'Minimize="No" Maximize="No" Resize="No" Styles="3222339600"/>')
    assert _s015(on) == []
    diags = _s015(on.replace('DimParentWindow="Yes"', 'DimParentWindow="No"'))
    assert len(diags) == 1
    # Still a Card: the message says the options differ, not the window.
    assert "Styles=3222339600 is a Card, but its options differ" in diags[0].message
    assert diags[0].fix_hint == 'Styles="3221291024"'


def test_malformed_integers_are_errors_not_crashes():
    card = FM_WRITTEN[3]
    for bad in ("abc", "-1", "\u00b2", "", str(3221291024 + 2 ** 32)):
        diags = _s015(card.replace('Styles="3221291024"', f'Styles="{bad}"'))
        assert len(diags) == 1, bad
        assert diags[0].fix_hint == 'Styles="3221291024"', bad
    assert _s015(card.replace('Styles="3221291024"', 'Styles=" 3221291024 "')) == []


def test_every_emitted_combination_passes():
    """S015 accepts every style x toggle combination the HR -> XML emitter writes."""
    sys.path.insert(0, HERE)
    import catalog_emit
    import catalog_grammar
    catalog = os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")
    entry = next(e for e in catalog_grammar.load_catalog(catalog) if e.name == "New Window")
    param = next(p for p in entry.params if p.type == "bitmaskGroup")
    labels = [f["hrLabel"] for f in param.raw["bitmaskFlags"]]
    checked = 0
    for style in param.raw["bitmaskStyles"]:
        for mask in range(1 << len(labels)):
            controls = ", ".join(l for i, l in enumerate(labels) if mask >> i & 1) or "None"
            group = catalog_emit._emit_bitmask_group(param, style["hrToken"] + "\x1e" + controls)
            assert _s015(group) == [], group
            checked += 1
    assert checked == 4 * 128


def test_bits_the_catalog_does_not_model_are_ignored():
    assert _s015(FM_WRITTEN[3].replace("3221291024", str(3221291024 | 8))) == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
