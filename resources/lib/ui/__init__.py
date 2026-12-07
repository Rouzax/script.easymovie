"""
UI package initialization.

Provides theme publishing for all EasyMovie windows.
"""
from __future__ import annotations

from typing import Mapping, Optional

import xbmcaddon
import xbmcgui

from resources.lib.constants import ADDON_ID, THEME_COLORS

HOME_WINDOW_ID = 10000


def publish_colors(colors: Mapping[str, str]) -> None:
    """Put a theme palette on the Home window, where the skin XML reads it.

    Colours are read as Window(Home).Property(EasyMovie.*), never from the
    window itself: Kodi expands a colour's $INFO without a window context, so
    an unqualified Window.Property() is read from whichever window is on top.
    A library write redraws the Videos window behind an EasyMovie dialog, and
    for that frame its accent, frame and heading colours would come back empty.
    """
    home = xbmcgui.Window(HOME_WINDOW_ID)
    for prop, value in colors.items():
        home.setProperty(prop, value)


def publish_theme(addon_id: Optional[str] = None) -> None:
    """Publish the theme chosen in an add-on's settings.

    The Home window is shared by the main add-on and every clone, so each
    window publishes again as it opens, with the theme of the add-on it
    belongs to (``addon_id``; None means the calling add-on).
    """
    addon = xbmcaddon.Addon(addon_id) if addon_id else xbmcaddon.Addon()
    try:
        theme = int(addon.getSetting('theme') or '0')
    except (ValueError, TypeError):
        theme = 0
    publish_colors(THEME_COLORS.get(theme, THEME_COLORS[0]))


class ThemedDialog(xbmcgui.WindowXMLDialog):
    """A dialog that publishes its add-on's theme just before it opens.

    The factories set ``_addon_id`` after construction (clones open the same
    classes), so the constructor is too early to know which theme applies.
    """

    _addon_id: str = ADDON_ID

    def doModal(self) -> None:
        publish_theme(self._addon_id)
        super().doModal()
