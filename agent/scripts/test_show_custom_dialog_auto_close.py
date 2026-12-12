#!/usr/bin/env python3
"""test_show_custom_dialog_auto_close.py — Show Custom Dialog's auto-close timer
through the Python converters: HR → XML, XML → HR and Save as XML → XML.

FileMaker Pro 26.1.1 writes the timer as ``<AutoCloseTimer HasTimer="True">``
holding ``<AutoCloseSecond><Calculation>``, after DistanceFromLeft and before
Buttons, and draws it ``Close after (seconds):5``. Its Save a Copy as XML
exports ``<Parameter type="AutoCloseTimer"><Boolean type="AutoCloseTimer"
value="True"/><Parameter type="AutoCloseSeconds">``. The step-level wrapper
rule folds the hidden boolean into its wrapper as an attribute, its state taken
from whether the seconds are there. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from catalog_emit import EmptyResolver, convert_step_with_catalog, match_param_values  # noqa: E402
from catalog_grammar import StepIndex, load_catalog  # noqa: E402
from saxml_read import read_saxml_step  # noqa: E402
from snippet_to_hr import snippet_to_hr  # noqa: E402
from test_catalog_emit import _parse_hr_line  # noqa: E402

_BY_NAME = StepIndex(load_catalog(os.path.join(REPO_ROOT, "agent", "catalogs", "step-catalog-en.json")))
_ENTRY = _BY_NAME["Show Custom Dialog"]

_HEAD = ('<fmxmlsnippet type="FMObjectList"><Step enable="True" id="87" name="Show Custom Dialog">'
         '<Title><Calculation><![CDATA["Saved"]]></Calculation></Title>'
         '<Message><Calculation><![CDATA["Closing soon"]]></Calculation></Message>')
_TAIL = ('<Buttons><Button CommitState="True"><Calculation><![CDATA["OK"]]></Calculation></Button>'
         '<Button CommitState="False"><Calculation><![CDATA["Cancel"]]></Calculation></Button>'
         '<Button CommitState="False"></Button></Buttons></Step></fmxmlsnippet>')
_TIMER = ('<AutoCloseTimer HasTimer="True"><AutoCloseSecond><Calculation><![CDATA[{}]]>'
          '</Calculation></AutoCloseSecond></AutoCloseTimer>')


def _squash(xml: str) -> str:
    return re.sub(r">\s+<", "><", xml).strip()


def _emit(hr: str) -> str:
    _disabled, _name, params = _parse_hr_line(hr)
    return convert_step_with_catalog(_ENTRY, False, match_param_values(_ENTRY, params), EmptyResolver())


def _hr(xml: str) -> str:
    return "\n".join(snippet_to_hr(xml)).strip()


def test_hr_emits_one_attribute_bearing_wrapper():
    for hr in ('Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds):5 ]',
               'Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds): 5 ]'):
        out = _squash(_emit(hr))
        assert out.count("<AutoCloseTimer") == 1, out
        assert _TIMER.format("5") in out, out
        assert out.index("<AutoCloseTimer") < out.index("<Buttons>"), out
    assert "AutoCloseTimer" not in _emit('Show Custom Dialog [ "Saved" ; "Closing soon" ]')


def test_xml_round_trips_through_hr():
    hr = _hr(_HEAD + _TIMER.format("$n + 2") + _TAIL)
    assert hr == 'Show Custom Dialog [ "Saved" ; "Closing soon" ; Close after (seconds): $n + 2 ]', hr
    assert _TIMER.format("$n + 2") in _squash(_emit(hr))
    # Timer off (FileMaker drops the seconds) or on with no seconds: nothing drawn.
    for timer in ('<AutoCloseTimer HasTimer="False"/>', '<AutoCloseTimer HasTimer="True"/>'):
        assert _hr(_HEAD + timer + _TAIL) == 'Show Custom Dialog [ "Saved" ; "Closing soon" ]'


def _saxml(timer: str) -> ET.Element:
    return ET.fromstring(
        '<Step enable="True" id="87" name="Show Custom Dialog"><ParameterValues>'
        '<Parameter type="Title"><Calculation datatype="1" position="0"><Calculation><Text>'
        '<![CDATA["Saved"]]></Text></Calculation></Calculation></Parameter>'
        '<Parameter type="Message"><Calculation datatype="1" position="0"><Calculation><Text>'
        '<![CDATA["Closing soon"]]></Text></Calculation></Calculation></Parameter>'
        + timer +
        '<Parameter type="Button1" value="OK"><Boolean type="Commit" value="True"/></Parameter>'
        '<Parameter type="Button2" value="Cancel"><Boolean type="Commit" value="False"/></Parameter>'
        '<Parameter type="Button3" value=""><Boolean type="Commit" value="False"/></Parameter>'
        '</ParameterValues></Step>')


def test_saxml_reads_the_timer():
    on = ('<Parameter type="AutoCloseTimer"><Boolean type="AutoCloseTimer" value="True"/>'
          '<Parameter type="AutoCloseSeconds"><Calculation datatype="1" position="0"><Calculation><Text>'
          '<![CDATA[5]]></Text></Calculation></Calculation></Parameter></Parameter>')
    disabled, values, resolver = read_saxml_step(_ENTRY, _saxml(on))
    out = _squash(convert_step_with_catalog(_ENTRY, disabled, values, resolver))
    assert out.count("<AutoCloseTimer") == 1 and _TIMER.format("5") in out, out
    off = on.replace('value="True"', 'value="False"')
    for timer in (off, ""):
        disabled, values, resolver = read_saxml_step(_ENTRY, _saxml(timer))
        assert "AutoCloseTimer" not in convert_step_with_catalog(_ENTRY, disabled, values, resolver)


if __name__ == "__main__":
    test_hr_emits_one_attribute_bearing_wrapper()
    test_xml_round_trips_through_hr()
    test_saxml_reads_the_timer()
    print("ok")
