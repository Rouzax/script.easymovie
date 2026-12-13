"""Tests for the special entry points handled by ui/main.py."""
import sys
from unittest.mock import MagicMock

import pytest

from resources.lib.ui import main


@pytest.fixture
def icon_browse(monkeypatch):
    """Run the set_icon entry point with 'Browse...' chosen in the picker."""
    vfs = MagicMock()
    vfs.translatePath.return_value = "/data/"
    vfs.copy.return_value = True
    gui = MagicMock()
    addon = MagicMock()
    addon.getAddonInfo.return_value = "/addon"
    log = MagicMock()

    monkeypatch.setattr(sys, "argv", ["default.py", "set_icon"])
    monkeypatch.setattr(main, "xbmcvfs", vfs)
    monkeypatch.setitem(sys.modules, "xbmcgui", gui)
    monkeypatch.setattr(main, "get_addon", lambda _addon_id: addon)
    monkeypatch.setattr(main, "get_logger", lambda _name: log)
    monkeypatch.setattr(main, "invalidate_icon_cache", MagicMock())
    monkeypatch.setattr(main, "_reopen_settings", MagicMock())
    # The last entry of the icon list is "Browse..."
    monkeypatch.setattr(main, "show_select_dialog", lambda **_kw: [4])

    def run(browsed_path):
        gui.Dialog.return_value.browse.return_value = browsed_path
        assert main._handle_entry_args("script.easymovie") is True
        return vfs, addon, log

    return run


def test_browsed_icon_with_invalid_utf8_name_is_not_copied(icon_browse):
    bad = b"/pics/Pok\xe9mon.png".decode("utf-8", "surrogateescape")
    vfs, addon, log = icon_browse(bad)
    vfs.copy.assert_not_called()
    addon.setSetting.assert_not_called()
    assert log.warning.call_args.kwargs["event"] == "icon.path_invalid"


def test_browsed_icon_with_valid_non_ascii_name_is_copied(icon_browse):
    vfs, addon, _log = icon_browse("/pics/Pokémon.png")
    vfs.copy.assert_any_call("/pics/Pokémon.png", "/addon/icon.png")
    addon.setSetting.assert_called_once_with("icon_choice", "custom")


CLONE = "script.easymovie.kids"


@pytest.fixture
def home(monkeypatch):
    """Home-window properties, as a plain dict."""
    import xbmcgui
    props = {}

    class Window:
        def __init__(self, *_args):
            pass

        def getProperty(self, key):
            return props.get(key, "")

        def setProperty(self, key, value):
            props[key] = value

        def clearProperty(self, key):
            props.pop(key, None)

    monkeypatch.setattr(xbmcgui, "Window", Window)
    return props


def test_copy_is_marked_open_while_it_runs(home, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "_run", lambda addon_id: seen.append(dict(home)))

    main.main(addon_id=CLONE)

    assert seen == [{f"EasyMovie.CloneRunning.{CLONE}": "true"}]
    assert home == {}


def test_open_marker_cleared_when_main_fails(home, monkeypatch):
    def boom(addon_id):
        raise RuntimeError("broken")

    monkeypatch.setattr(main, "_run", boom)

    with pytest.raises(RuntimeError):
        main.main(addon_id=CLONE)
    assert home == {}


def test_main_addon_is_not_marked(home, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "_run", lambda addon_id: seen.append(dict(home)))

    main.main()

    assert seen == [{}]


def test_copy_being_updated_shows_notice_not_prompt(home, monkeypatch):
    import xbmcaddon
    home[f"EasyMovie.CloneUpdating.{CLONE}"] = "true"
    addon = MagicMock()
    addon.getAddonInfo.side_effect = lambda key: {"version": "1.0.0"}.get(key, "")
    monkeypatch.setattr(xbmcaddon, "Addon", lambda *_a: addon)
    notices = []
    monkeypatch.setattr(main, "notify", notices.append)
    prompt = MagicMock()
    monkeypatch.setattr(main, "show_confirm_dialog", prompt)
    monkeypatch.setattr(main, "lang", lambda string_id: f"#{string_id}")

    assert main._check_clone_version(CLONE, "/addons/kids") is False
    assert notices == ["#32721"]
    prompt.assert_not_called()
