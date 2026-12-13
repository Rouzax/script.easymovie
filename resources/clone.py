"""
EasyMovie Clone Creation.

Creates independent "clones" of EasyMovie with separate settings.
Useful for pre-configured instances like "Kids Movies", "Action Night", etc.

Clone Lifecycle:
    1. Creation:
       - User triggers via "Create clone addon..." in EasyMovie settings
       - Confirmation dialog explains what cloning does
       - Keyboard dialog prompts for a name
       - Progress dialog shows each step

    2. File Structure (resources.lib.data.clone_builder):
       - Copies entire addon to temp folder first (atomic)
       - Removes main-only files (clone.py, update_clone.py, service.py)
       - Replaces addon.xml and settings.xml with clone versions
       - Updates addon ID in Python scripts, skin XMLs, language files

    3. Registration:
       - UpdateLocalAddons, waiting until Kodi lists the clone
       - Disable/enable cycle, then a check that Kodi enabled it
       - Clone appears in Program Add-ons with the user's name

    4. Usage:
       - Each clone has independent settings (in userdata)
       - The service updates outdated clones after the parent updates;
         update_clone.py updates one from its launch prompt

Logging:
    Logger: 'clone'
    Key events:
        - clone.create (INFO): Clone created successfully
        - clone.fail (ERROR): Clone creation failed
        - clone.name_fallback (WARNING): Name sanitized to fallback
        - clone.register_fail (WARNING): Kodi did not enable the new clone
    See LOGGING.md for full guidelines.
"""
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from resources.lib.constants import ADDON_ID, ADDON_NAME
from resources.lib.data.clone_builder import build_clone, register_clone
from resources.lib.ui.dialogs import show_confirm_dialog
from resources.lib.utils import get_logger, lang

log = get_logger('clone')


def _sanitize_filename(dirty_string: str) -> str:
    """Sanitize a string for use as an addon ID component."""
    import string as string_module
    dirty_string = dirty_string.strip()
    valid_chars = f"-_.(){string_module.ascii_letters}{string_module.digits} "
    sanitized = ''.join(c for c in dirty_string if c in valid_chars)
    sanitized = sanitized.replace(' ', '_').lower()
    return sanitized


def create_clone() -> None:
    """Create a clone of the EasyMovie addon."""
    dialog = xbmcgui.Dialog()

    # Pre-creation confirmation
    confirmed = show_confirm_dialog(
        ADDON_NAME,
        lang(32700) + '\n' + lang(32701) + '\n' + lang(32702),
        yes_label=lang(32716),  # "Continue"
        no_label=lang(32301),   # "Cancel"
    )
    if not confirmed:
        return

    # Get clone name from user
    keyboard = xbmc.Keyboard(lang(32703))  # "EasyMovie - "
    keyboard.doModal()

    if not keyboard.isConfirmed():
        return

    clone_name = keyboard.getText().strip()
    if not clone_name:
        clone_name = 'Clone'

    sanitized = _sanitize_filename(clone_name)

    # Fallback if sanitization yields empty/non-alphanumeric
    if not sanitized or not any(c.isalnum() for c in sanitized):
        sanitized = 'clone'
        log.warning("Clone name sanitized to fallback",
                    event="clone.name_fallback", original=clone_name)

    clone_id = f"script.easymovie.{sanitized}"

    # Get parent addon info
    addon = xbmcaddon.Addon(ADDON_ID)
    addon_path = addon.getAddonInfo('path')
    parent_version = addon.getAddonInfo('version')
    addons_dir = xbmcvfs.translatePath('special://home/addons')
    clone_path = os.path.join(addons_dir, clone_id)

    # Prevent overwriting parent addon
    if clone_id == ADDON_ID:
        log.error("Invalid clone name would overwrite parent",
                  event="clone.fail", clone_id=clone_id)
        dialog.ok(ADDON_NAME, lang(32704))
        addon.openSettings()
        return

    # Check if clone already exists
    if os.path.isdir(clone_path):
        log.warning("Clone name already in use",
                    event="clone.fail", clone_id=clone_id)
        dialog.ok(ADDON_NAME, lang(32704))
        addon.openSettings()
        return

    progress = xbmcgui.DialogProgress()
    progress.create(ADDON_NAME, "Creating clone...")
    try:
        build_clone(addon_path, clone_path, clone_id, clone_name, parent_version,
                    progress=progress.update)
    except Exception:
        log.exception("Clone creation failed", event="clone.fail",
                      clone_id=clone_id)
        progress.close()
        dialog.ok(ADDON_NAME, lang(32707) + '\n' + lang(32708))
        return

    try:
        progress.update(90, "Registering with Kodi...")
        enabled = register_clone(clone_id)
        progress.update(100, "Complete!")
    except Exception:
        log.exception("Clone registration failed", event="clone.register_fail",
                      clone_id=clone_id)
        enabled = False
    finally:
        progress.close()

    log.info("Clone created successfully", event="clone.create",
             clone_id=clone_id, name=clone_name, version=parent_version)

    if not enabled:
        dialog.ok(ADDON_NAME, lang(32718))
        return

    dialog.ok(ADDON_NAME, lang(32705) + '\n' + lang(32706))


if __name__ == '__main__':
    log.info("Clone creation started", event="clone.start")
    create_clone()
    log.info("Clone creation completed", event="clone.complete")
