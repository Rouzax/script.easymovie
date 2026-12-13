"""
Build a copy (clone) of EasyMovie from the main add-on, without any dialog.

Creating a copy, updating one from its launch prompt and the service's
automatic update all build the same way, here. A build goes to a temp
folder of its own first; the old copy is replaced only once every step
worked, and is moved back if the swap itself fails, so a failed build
leaves the old copy as it was.

Logging:
    Logger: 'data'
    Key events:
        - clone.icon_fail (WARNING): The copy's icon could not be set
        - clone.register_fail (WARNING): Kodi did not enable the copy
"""
import os
import shutil
import tempfile
from typing import Callable, List, Optional, Tuple
from xml.etree import ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from resources.lib.constants import (
    ADDON_ID,
    ADDON_NAME,
    PROP_CLONE_UPDATE_COMPLETE_PREFIX,
)
from resources.lib.data.clones import is_enabled, set_enabled
from resources.lib.utils import get_logger, invalidate_icon_cache

log = get_logger('data')

# How long to wait for Kodi to list a new add-on folder after its scan.
_FIND_TIMEOUT_S = 10
_FIND_POLL_MS = 250

# Never copied into a copy: development files and caches.
_IGNORE = shutil.ignore_patterns(
    '*.pyc', '.git*', '__pycache__', 'CVS', '.svn',
    'docs', 'tests', '.claude*', '.mcp.json',
    'CLAUDE.md', 'LOGGING.md', 'CONTRIBUTING.md', 'README.md',
    'pyrightconfig.json', '.pyflakes', '.ruff_cache',
    '.pytest_cache', 'conftest.py', 'pytest.ini',
    '_temp', '.worktrees', '.superpowers',
)

# Only the main add-on creates and updates copies and runs the service.
_MAIN_ONLY = ('resources/clone.py', 'resources/update_clone.py', 'service.py')

_DEFAULT_PY = '''"""{name} clone entry point."""
from resources.lib.ui.main import main, _handle_entry_args

try:
    if not _handle_entry_args("{clone_id}"):
        main(addon_id="{clone_id}")
except SystemExit:
    pass
except Exception:
    try:
        from resources.lib.utils import get_logger
        log = get_logger('default')
        log.exception("Unhandled error in EasyMovie clone", event="launch.crash")
    except Exception:
        import traceback
        import xbmc
        xbmc.log(
            f"[EasyMovie] Unhandled error: {{traceback.format_exc()}}",
            xbmc.LOGERROR,
        )
'''

Progress = Callable[[int, str], None]


def _replace_in_file(path: str, replacements: List[Tuple[str, str]]) -> None:
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    for old, new in replacements:
        content = content.replace(old, new)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)


def _configure(path: str, clone_id: str, clone_name: str, version: str,
               report: Progress) -> None:
    """Turn a fresh copy of the main add-on at ``path`` into the copy."""
    resources = os.path.join(path, 'resources')
    addon_xml = os.path.join(path, 'addon.xml')
    os.remove(addon_xml)
    os.remove(os.path.join(resources, 'settings.xml'))
    shutil.move(os.path.join(resources, 'addon_clone.xml'), addon_xml)
    shutil.move(os.path.join(resources, 'settings_clone.xml'),
                os.path.join(resources, 'settings.xml'))
    for name in _MAIN_ONLY:
        main_only = os.path.join(path, name)
        if os.path.exists(main_only):
            os.remove(main_only)

    report(35, "Updating addon metadata...")
    tree = ET.parse(addon_xml)
    root = tree.getroot()
    root.set('id', clone_id)
    root.set('name', clone_name)
    root.set('version', version)
    summary = tree.find('.//summary')
    if summary is not None:
        summary.text = clone_name
    tree.write(addon_xml, encoding='unicode', xml_declaration=True)

    report(45, "Updating settings...")
    _replace_in_file(os.path.join(resources, 'settings.xml'), [(ADDON_ID, clone_id)])

    report(55, "Updating language files...")
    language_dir = os.path.join(resources, 'language')
    for folder in os.listdir(language_dir):
        strings = os.path.join(language_dir, folder, 'strings.po')
        if os.path.isfile(strings):
            _replace_in_file(strings, [
                (f'# Addon Name: {ADDON_NAME}', f'# Addon Name: {clone_name}'),
                (f'# Addon id: {ADDON_ID}', f'# Addon id: {clone_id}'),
            ])

    report(65, "Updating scripts...")
    with open(os.path.join(path, 'default.py'), 'w', encoding='utf-8') as f:
        f.write(_DEFAULT_PY.format(name=ADDON_NAME, clone_id=clone_id))
    selector = os.path.join(resources, 'selector.py')
    if os.path.isfile(selector):
        _replace_in_file(selector, [(ADDON_ID, clone_id)])

    report(75, "Updating skins...")
    skin_dir = os.path.join(resources, 'skins', 'Default', '1080i')
    for name in os.listdir(skin_dir):
        if name.endswith('.xml'):
            _replace_in_file(os.path.join(skin_dir, name),
                             [(f'$ADDON[{ADDON_ID} ', f'$ADDON[{clone_id} ')])


def _set_icon(clone_path: str, clone_id: str, choice: str) -> None:
    """Give the copy its own icon: the user's choice, or the default one.

    The copied icon.png is the main add-on's, which may be a choice made
    there. A built-in icon whose saved copy is missing is saved again.
    """
    icon = os.path.join(clone_path, 'icon.png')
    saved = xbmcvfs.translatePath(
        f'special://profile/addon_data/{clone_id}/custom_icon.png')
    shutil.copy2(os.path.join(clone_path, 'icon_default.png'), icon)

    prefix, _, name = choice.partition(':')
    built_in = os.path.join(clone_path, 'resources', 'icons', name)
    if (not os.path.isfile(saved) and prefix == 'built-in'
            and name == os.path.basename(name) and os.path.isfile(built_in)):
        shutil.copy2(built_in, icon)
        os.makedirs(os.path.dirname(saved), exist_ok=True)
        shutil.copy2(built_in, saved)
    elif os.path.isfile(saved):
        shutil.copy2(saved, icon)


def _swap(build_path: str, clone_path: str, clone_id: str, temp_base: str) -> None:
    """Put the build in place of the copy; on any failure the old copy comes back.

    The old copy is moved aside rather than deleted, so a move that fails
    half-way (a full disk, Kodi closing) never leaves the copy missing.
    """
    backup = ''
    if os.path.isdir(clone_path):
        backup = tempfile.mkdtemp(prefix=f'easymovie_old_{clone_id}_', dir=temp_base)
        os.rmdir(backup)
        shutil.move(clone_path, backup)
    try:
        shutil.move(build_path, clone_path)
    except BaseException:
        if backup:
            shutil.rmtree(clone_path, ignore_errors=True)
            shutil.move(backup, clone_path)
        raise
    if backup:
        shutil.rmtree(backup, ignore_errors=True)


def _no_progress(_percent: int, _text: str) -> None:
    pass


def build_clone(src_path: str, clone_path: str, clone_id: str, clone_name: str,
                version: str, icon_choice: str = '',
                progress: Optional[Progress] = None) -> None:
    """Build the copy ``clone_id`` at ``clone_path`` from the add-on at ``src_path``.

    Raises whatever stopped the build; the old copy is then untouched.
    ``icon_choice`` is the copy's icon setting: '' gives the default icon.
    """
    report: Progress = progress or _no_progress
    temp_base = xbmcvfs.translatePath('special://temp/')
    os.makedirs(temp_base, exist_ok=True)
    # A folder of its own: two builds of the same copy (the service and an
    # update started from the copy's prompt) must not clear each other's.
    build_path = tempfile.mkdtemp(prefix=f'easymovie_build_{clone_id}_', dir=temp_base)
    try:
        report(10, "Copying addon files...")
        shutil.copytree(src_path, build_path, ignore=_IGNORE, dirs_exist_ok=True)
        report(25, "Configuring clone...")
        _configure(build_path, clone_id, clone_name, version, report)
        report(85, "Installing clone...")
        _swap(build_path, clone_path, clone_id, temp_base)
    except BaseException:
        # BaseException too: Kodi stops a running add-on with SystemExit
        shutil.rmtree(build_path, ignore_errors=True)
        raise

    # An icon is not worth failing a build for
    try:
        _set_icon(clone_path, clone_id, icon_choice)
        invalidate_icon_cache(clone_id)
    except Exception as error:
        log.warning("Copy icon not set", event="clone.icon_fail",
                    clone_id=clone_id, error=str(error))


def register_clone(clone_id: str) -> bool:
    """Make Kodi find and enable the copy; True when it ends up enabled.

    Kodi registers a new folder as disabled, also after a restart, and
    ignores enabling an add-on it has not found yet, so a fixed wait after
    the scan leaves the copy disabled on a slow box.
    """
    # The second argument waits for the scan to finish.
    xbmc.executebuiltin('UpdateLocalAddons', True)
    for _ in range(_FIND_TIMEOUT_S * 1000 // _FIND_POLL_MS):
        if is_enabled(clone_id) is not None:
            break
        xbmc.sleep(_FIND_POLL_MS)
    set_enabled(clone_id, False)
    xbmc.sleep(500)
    set_enabled(clone_id, True)
    if is_enabled(clone_id):
        return True
    # A busy Kodi sometimes drops the enable; a disabled copy disappears from
    # the user's menu, so ask once more.
    xbmc.sleep(500)
    set_enabled(clone_id, True)
    if is_enabled(clone_id):
        return True
    log.warning("Copy not enabled by Kodi", event="clone.register_fail",
                clone_id=clone_id)
    return False


def icon_choice(clone_id: str) -> str:
    """The icon chosen in the copy's settings, '' when there is none.

    Read it before the old copy is replaced: Kodi forgets the add-on then.
    """
    try:
        return xbmcaddon.Addon(clone_id).getSetting('icon_choice')
    except RuntimeError:
        return ''  # Kodi does not load a disabled or unknown add-on


def mark_updated(clone_id: str, version: str) -> None:
    """Tell the copy's launch check it is on ``version`` now.

    Kodi keeps reporting the old version for a while after an update.
    """
    xbmcgui.Window(10000).setProperty(
        PROP_CLONE_UPDATE_COMPLETE_PREFIX + clone_id, version)
