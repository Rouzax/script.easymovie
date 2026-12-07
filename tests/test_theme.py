"""Theme colours are published on the Home window and read from there."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

import pytest
import xbmcgui

from resources.lib import ui
from resources.lib.constants import THEME_COLORS

SKIN_DIR = Path(__file__).resolve().parent.parent / "resources/skins/Default/1080i"


class _Home:
    def __init__(self) -> None:
        self.props: Dict[str, str] = {}

    def setProperty(self, name: str, value: str) -> None:
        self.props[name] = value


class _Addon:
    def __init__(self, theme: str) -> None:
        self._theme = theme

    def getSetting(self, key: str) -> str:
        return self._theme if key == "theme" else ""


@pytest.fixture
def home(monkeypatch) -> _Home:
    window = _Home()
    opened: List[int] = []
    monkeypatch.setattr(ui.xbmcgui, "Window",
                        lambda window_id: opened.append(window_id) or window)
    window.opened = opened  # type: ignore[attr-defined]
    return window


def _use_addon(monkeypatch, themes: Dict[str, str]) -> List[object]:
    asked: List[object] = []

    def addon(addon_id=None):
        asked.append(addon_id)
        return _Addon(themes.get(addon_id or "", themes.get("", "0")))

    monkeypatch.setattr(ui.xbmcaddon, "Addon", addon)
    return asked


def test_publish_theme_puts_the_chosen_colours_on_the_home_window(monkeypatch, home):
    _use_addon(monkeypatch, {"": "2"})
    ui.publish_theme()
    assert home.opened == [10000]  # type: ignore[attr-defined]
    assert home.props == THEME_COLORS[2]


def test_publish_theme_reads_the_theme_of_the_given_addon(monkeypatch, home):
    asked = _use_addon(monkeypatch, {"": "0", "script.easymovie.kids": "3"})
    ui.publish_theme("script.easymovie.kids")
    assert asked == ["script.easymovie.kids"]
    assert home.props == THEME_COLORS[3]


@pytest.mark.parametrize("stored", ["", "9", "x"])
def test_publish_theme_falls_back_to_golden_hour(monkeypatch, home, stored):
    _use_addon(monkeypatch, {"": stored})
    ui.publish_theme()
    assert home.props == THEME_COLORS[0]


def test_publish_colors_sets_the_given_palette(home):
    ui.publish_colors(THEME_COLORS[1])
    assert home.props == THEME_COLORS[1]


def test_skin_colours_never_read_the_topmost_window():
    # Kodi expands a colour's $INFO without a window context, so an
    # unqualified Window.Property() is read from whichever window is on top.
    # A library write redraws the Videos window behind an EasyMovie dialog,
    # and for that frame the accent comes back empty: the frame and focused
    # button draw white and the heading disappears.
    colour = re.compile(
        r'(?:colordiffuse="[^"]*"|<(textcolor|focusedcolor|selectedcolor|disabledcolor|'
        r'shadowcolor|invalidcolor|colordiffuse|color)>[^<]*<)')
    files = sorted(SKIN_DIR.glob("script-easymovie-*.xml"))
    assert files
    themed = 0
    for path in files:
        for match in colour.finditer(path.read_text(encoding="utf-8")):
            text = match.group(0)
            assert "Window.Property(" not in text, (path.name, text)
            themed += "Window(Home).Property(EasyMovie." in text
    assert themed


def test_theme_keys_are_only_read_from_the_home_window():
    keys = "|".join(re.escape(k) for k in THEME_COLORS[0])
    unqualified = re.compile(r"Window\.Property\((?:%s)\)" % keys)
    for path in sorted(SKIN_DIR.glob("script-easymovie-*.xml")):
        hits = unqualified.findall(path.read_text(encoding="utf-8"))
        assert not hits, (path.name, hits)


def _windows():
    from resources.lib.playback.playback_monitor import ContinuationDialog
    from resources.lib.ui.browse_window import BrowseWindow
    from resources.lib.ui.context_menu import ContextMenuWindow
    from resources.lib.ui.dialogs import ConfirmDialog, ResumeDialog, SelectDialog
    from resources.lib.ui.info_dialog import InfoDialog
    return [BrowseWindow, ConfirmDialog, ContextMenuWindow, ContinuationDialog,
            InfoDialog, ResumeDialog, SelectDialog]


@pytest.mark.parametrize("cls", _windows(), ids=lambda c: c.__name__)
def test_every_window_publishes_its_theme_as_it_opens(monkeypatch, cls):
    # The factories set _addon_id after construction, so the theme goes up in
    # doModal(): before the first frame, with the theme of the add-on or
    # clone that opens the window.
    events: List[object] = []
    monkeypatch.setattr(ui, "publish_theme",
                        lambda addon_id=None: events.append(addon_id))
    monkeypatch.setattr(xbmcgui.WindowXMLDialog, "doModal",
                        lambda self: events.append("modal"))
    window = object.__new__(cls)
    window._addon_id = "script.easymovie.kids"
    window.doModal()
    assert events == ["script.easymovie.kids", "modal"]


def test_no_window_still_reads_its_own_theme_properties():
    # A colour set on the dialog itself is what the skin no longer reads.
    lib = Path(__file__).resolve().parent.parent / "resources/lib"
    for path in lib.rglob("*.py"):
        assert "apply_theme" not in path.read_text(encoding="utf-8"), path
