"""The themed confirm dialog has room for every message EasyMovie shows in it."""
from __future__ import annotations

import re
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_XML = _ROOT / "resources/skins/Default/1080i/script-easymovie-confirm.xml"
_PO = (_ROOT / "resources/language/resource.language.en_gb/strings.po").read_text(encoding="utf-8")
_STRINGS = {int(i): t for i, t in re.findall(r'msgctxt "#(\d+)"\nmsgid "(.*)"', _PO)}

# font13 in the 660-wide message label: a cautious count of characters per
# line and pixels per line, so a skin with wider glyphs still fits.
_CHARS_PER_LINE = 45
_LINE_HEIGHT = 34

# The messages passed to show_confirm_dialog, as the calls build them.
_MESSAGES = {
    "clone intro": [32700, "\n", 32701, "\n", 32702],
    "clone update": [32709, "\n", 32710, "\n\n", 32711],
    "choose mode": [32320],
    "no playlist match": ["No movies in your library match the selected playlist."],
    "all suggested": ["All matching movies were recently suggested. "
                      "Try again later or adjust your re-suggestion window."],
    "no results": ["No movies match your filters.\nTry relaxing your criteria."],
    "no movies": ["Your library has no movies."],
}


def _text(parts) -> str:
    return "".join(p if isinstance(p, str) else _STRINGS[p] for p in parts)


def _lines(message: str) -> int:
    return sum(max(1, len(textwrap.wrap(line, _CHARS_PER_LINE))) for line in message.split("\n"))


def _control(root: ET.Element, control_id: str) -> ET.Element:
    return next(c for c in root.iter("control") if c.get("id") == control_id)


def _px(control: ET.Element, tag: str) -> int:
    return int(control.findtext(tag) or 0)


@pytest.mark.parametrize("name", _MESSAGES)
def test_message_fits_the_dialog(name):
    label = _control(ET.parse(_XML).getroot(), "2")
    assert _lines(_text(_MESSAGES[name])) * _LINE_HEIGHT <= _px(label, "height"), name


def test_buttons_sit_below_the_message_inside_the_panel():
    root = ET.parse(_XML).getroot()
    label = _control(root, "2")
    dialog = next(g for g in root.iter("control") if g.get("type") == "group")
    buttons = next(g for g in dialog.findall("control") if g.get("type") == "grouplist")
    assert _px(buttons, "top") >= _px(label, "top") + _px(label, "height")
    assert _px(buttons, "top") + _px(buttons, "height") <= _px(dialog, "height")
    panel_heights = {_px(c, "height") for c in dialog.findall("control") if c.get("type") == "image"
                     and c.findtext("width") in ("720", "724")}
    assert panel_heights == {_px(dialog, "height"), _px(dialog, "height") + 4}
