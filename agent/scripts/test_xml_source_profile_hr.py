#!/usr/bin/env python3
"""test_xml_source_profile_hr.py — an XML source written with only its keys.

FileMaker keeps an XML source's ``<Profile>`` only with ``DataType="XML "`` and
the XMLType that names the source it holds; left to supply either, it drops the
source. So Import Records' and Convert File's Profile take DataType, XMLType and
XSLType from the source keys the HR gives (the catalog's ``defaultWhenGiven``):
``Profile: XMLCalc=$x`` is a whole XML source. A blank DataType carried over from
a File source gives way; any other value is kept and reported, since FileMaker
would drop the source, and the XMLSource token with no Profile is reported, since
FileMaker keeps it with no XML source. Every shape here was pasted into FileMaker
Pro 26.0.3 or 26.1.1 and read back. Mirrors the webviewer
``xml-source-profile-hr.test.ts``. Runs under pytest, or standalone.
"""

from __future__ import annotations

import os
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_attrgroup_defaults_hr import _emit  # noqa: E402


def _emit_warned(hr: str) -> tuple[str, list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        xml = _emit(hr)
    return xml, [str(w.message) for w in caught]


CASES = [
    (
        "Import Records [ With dialog: Off ; XMLSource ; Profile: XMLCalc=$x, XSLCalc=$s ; Add ; UTF-8 ]",
        ['DataType="XML "', 'XMLType="XMLCalculation"', 'XSLType="XSLCalculation"',
         '<DataSourceType value="XMLSource"/>'],
    ),
    (
        "Convert File [ With dialog: Off ; XMLSource ; Profile: XMLHttp=https://e.com/a.xml, XSLHttp=https://e.com/s.xsl ]",
        ['DataType="XML "', 'XMLType="XMLHttp"', 'XSLType="XSLHttp"'],
    ),
    (
        'Convert File [ With dialog: Off ; XMLSource ; Profile: XMLFile=a.xml, XSLFile=file:s.xsl ; "file:a.xml" ]',
        ['DataType="XML "', 'XMLType="XMLFile"', 'XSLType="XSLFile"',
         "<UniversalPathList>file:a.xml</UniversalPathList>"],
    ),
    (
        "Import Records [ With dialog: Off ; XMLSource ; Profile: XMLType=XMLHttp, XMLHttp=https://e.com/a.xml ]",
        ['DataType="XML "', 'XMLType="XMLHttp"'],
    ),
    (
        'Import Records [ With dialog: Off ; XMLSource ; Profile: DataType="    ", XMLHttp=https://e.com/a.xml ]',
        ['DataType="XML "', 'XMLType="XMLHttp"'],
    ),
]


def test_xml_source_profile_follows_its_keys():
    for hr, want in CASES:
        xml, warned = _emit_warned(hr)
        for w in want:
            assert w in xml, (hr, w, xml)
        assert not warned, (hr, warned)


def test_file_profile_is_unchanged():
    xml, warned = _emit_warned('Import Records [ With dialog: Off ; Profile: DataType=COMS ; "file:a.csv" ]')
    assert 'DataType="COMS"' in xml and "XMLType" not in xml, xml
    assert not warned, warned


def test_value_that_loses_the_source_is_kept_and_reported():
    xml, warned = _emit_warned(
        "Import Records [ With dialog: Off ; XMLSource ; Profile: DataType=TABS, XMLHttp=https://e.com/a.xml ]"
    )
    assert 'DataType="TABS"' in xml, xml
    assert len(warned) == 1 and "DataType" in warned[0] and "XMLHttp" in warned[0], warned
    xml, warned = _emit_warned(
        'Convert File [ With dialog: Off ; XMLSource ; Profile: XMLType=XMLHttp, XMLFile=a.xml ; "file:a.xml" ]'
    )
    assert 'XMLType="XMLHttp"' in xml, xml
    assert len(warned) == 1 and "XMLFile" in warned[0], warned


def test_xml_source_without_a_profile_is_reported():
    # Pasted as ``XMLSource ; $url`` with no Profile, FileMaker keeps
    # DataSourceType="XMLSource" and the path, writes no Profile and draws the
    # path as a file source's: the step holds no XML source (FileMaker Pro
    # 26.1.1, pasted and read back). The catalog's ``valueNeeds`` reports it.
    for hr in (
        "Convert File [ With dialog: Off ; XMLSource ; $url ]",
        "Convert File [ With dialog: Off ; XMLSource ]",
        "Import Records [ With dialog: Off ; XMLSource ; $url ; Add ; UTF-8 ]",
        "Import Records [ With dialog: Off ; XMLSource ; Add ; UTF-8 ]",
    ):
        xml, warned = _emit_warned(hr)
        assert '<DataSourceType value="XMLSource"/>' in xml, (hr, xml)
        assert len(warned) == 1 and "XMLSource needs a Profile" in warned[0], (hr, warned)
    for hr in (
        'Import Records [ With dialog: Off ; "file:data.csv" ; Add ; UTF-8 ]',
        'Import Records [ With dialog: Off ; File ; "file:data.csv" ; Add ; UTF-8 ]',
        'Convert File [ With dialog: Off ; "file:data.csv" ]',
    ):
        _, warned = _emit_warned(hr)
        assert not warned, (hr, warned)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except AssertionError as e:
                failed += 1
                print("FAIL", name, e)
    sys.exit(1 if failed else 0)
