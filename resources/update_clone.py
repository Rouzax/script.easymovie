"""
EasyMovie Clone Update.

Updates an existing clone to match the current main EasyMovie version,
when the user confirms the update prompt in an outdated clone.

Run by path from the clone's launch check:
    RunScript(<main path>/resources/update_clone.py,<src_path>,<clone_path>,
              <clone_id>,<clone_name>)
Outdated clones run their own, older launch check, which calls this script
exactly that way, so these arguments must not change.

Arguments (via sys.argv):
    1. src_path: Path to main EasyMovie installation
    2. clone_path: Path to clone addon folder
    3. clone_id: Sanitized addon ID (e.g., script.easymovie.kids_movies)
    4. clone_name: Human-readable name (e.g., "Kids Movies")

The build itself is resources.lib.data.clone_builder, shared with creating
a clone and with the service's automatic update.

Logging:
    Logger: 'clone'
    Key events:
        - clone.update (INFO): Clone updated
        - clone.update_fail (ERROR): Clone update failed; the old clone stays
"""
import os
import sys

# RunScript by path puts this folder (resources/) first on sys.path, where
# the 'resources' package itself cannot be found; the add-on root can.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import xbmc  # noqa: E402
import xbmcaddon  # noqa: E402
import xbmcgui  # noqa: E402

from resources.lib.constants import (  # noqa: E402
    ADDON_ID,
    ADDON_NAME,
    PROP_CLONE_UPDATING_PREFIX,
)
from resources.lib.data.clone_builder import (  # noqa: E402
    build_clone,
    icon_choice,
    mark_updated,
    register_clone,
)
from resources.lib.utils import get_logger, lang  # noqa: E402

log = get_logger('clone')


def run_update(
    src_path: str,
    clone_path: str,
    clone_id: str,
    clone_name: str,
) -> None:
    """Update the clone, showing progress and the outcome.

    Args:
        src_path: Path to main EasyMovie installation.
        clone_path: Path to clone addon folder.
        clone_id: Sanitized addon ID (e.g., script.easymovie.kids_movies).
        clone_name: Human-readable name (e.g., "Kids Movies").
    """
    dialog = xbmcgui.Dialog()
    window = xbmcgui.Window(10000)
    updating = PROP_CLONE_UPDATING_PREFIX + clone_id
    # The service may be updating this copy already. Copies on older versions
    # do not check this before starting the script, so the script checks.
    if window.getProperty(updating):
        log.info("Clone is being updated", event="clone.update_busy",
                 clone_id=clone_id)
        dialog.ok(ADDON_NAME, lang(32721))
        return
    window.setProperty(updating, 'true')
    try:
        _update(src_path, clone_path, clone_id, clone_name, dialog)
    finally:
        window.clearProperty(updating)


def _update(src_path: str, clone_path: str, clone_id: str, clone_name: str,
            dialog: xbmcgui.Dialog) -> None:
    version = xbmcaddon.Addon(ADDON_ID).getAddonInfo('version')
    progress = xbmcgui.DialogProgress()
    progress.create(ADDON_NAME, "Updating clone...")
    try:
        build_clone(src_path, clone_path, clone_id, clone_name, version,
                    icon_choice(clone_id), progress.update)
        progress.update(90, "Registering with Kodi...")
        enabled = register_clone(clone_id)
        mark_updated(clone_id, version)
        progress.update(100, "Complete!")
    except Exception:
        log.exception("Clone update failed", event="clone.update_fail",
                      clone_id=clone_id)
        progress.close()
        dialog.ok(ADDON_NAME, lang(32715) + '\n' + lang(32708))
        return
    xbmc.sleep(500)
    progress.close()
    log.info("Clone updated", event="clone.update", clone_id=clone_id,
             version=version, enabled=enabled)
    if not enabled:
        dialog.ok(ADDON_NAME, lang(32722))
        return
    dialog.ok(ADDON_NAME, lang(32713) + '\n' + lang(32714))


if __name__ == "__main__":
    run_update(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
