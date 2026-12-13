"""
The copies (clones) of EasyMovie installed on this device, and their state.

A copy is a folder ``script.easymovie.<name>`` in Kodi's add-on folder whose
``addon.xml`` names that same id. A folder that only looks like one (no
readable ``addon.xml``, another id) is not a copy.

Logging:
    Logger: 'data'
    Key events: none; callers log what they do with the result.
"""
import os
from typing import List, NamedTuple, Optional
from xml.etree import ElementTree as ET

import xbmcvfs

from resources.lib.constants import ADDON_ID
from resources.lib.data.queries import get_addon_enabled_query, set_addon_enabled_query
from resources.lib.utils import json_query

READY = 'ready'
OTHER_VERSION = 'other_version'
DISABLED = 'disabled'
MISSING = 'missing'


class Clone(NamedTuple):
    addon_id: str
    name: str
    version: str
    path: str


def _read_clone(folder: str, path: str) -> Optional[Clone]:
    try:
        root = ET.parse(os.path.join(path, 'addon.xml')).getroot()
    except (OSError, ET.ParseError):
        return None
    if root.get('id') != folder:
        return None
    return Clone(folder, root.get('name') or folder, root.get('version') or '', path)


def installed_clones(addons_dir: Optional[str] = None) -> List[Clone]:
    """Every readable copy, in name order (case ignored)."""
    folder = addons_dir or xbmcvfs.translatePath('special://home/addons')
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(folder, name)
        if name.startswith(ADDON_ID + '.') and os.path.isdir(path):
            clone = _read_clone(name, path)
            if clone is not None:
                found.append(clone)
    return sorted(found, key=lambda clone: (clone.name.casefold(), clone.addon_id))


def is_enabled(addon_id: str) -> Optional[bool]:
    """Whether Kodi has the add-on enabled; None while it does not know it."""
    return json_query(get_addon_enabled_query(addon_id)).get('addon', {}).get('enabled')


def set_enabled(addon_id: str, enabled: bool) -> None:
    json_query(set_addon_enabled_query(addon_id, enabled), return_result=False)


def availability(clone: Clone, version: str) -> str:
    """READY, OTHER_VERSION, DISABLED or MISSING for a copy against ``version``.

    DISABLED wins over OTHER_VERSION: Kodi will not run a disabled copy, so
    updating it waits until someone enables it and opens it.
    """
    enabled = is_enabled(clone.addon_id)
    if enabled is None:
        return MISSING
    if not enabled:
        return DISABLED
    return READY if clone.version == version else OTHER_VERSION
