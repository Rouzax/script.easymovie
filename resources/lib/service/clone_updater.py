"""
Bring this device's copies (clones) to the main add-on's version by themselves.

A copy is built from the main add-on, so updating EasyMovie leaves every
copy on the old version, and the copy asks to be updated the next time it
is opened. The service updates them instead, a while after it starts (Kodi
restarts the service whenever the main add-on is updated), while nothing
plays. A copy that is open waits for a later pass, since its running code
would be swapped under it; a copy disabled in Kodi is left alone; one that
fails is not tried again until the next start, and still asks when opened.

The work runs in a thread of its own: Kodi can take seconds to enable an
updated copy, and the service loop must keep running meanwhile.

Logging:
    Logger: 'service'
    Key events:
        - clone.auto_update (INFO): A copy was updated
        - clone.auto_update_fail (WARNING): A copy could not be updated
        - clone.auto_update_list_fail (WARNING): The copies could not be listed
"""
import threading
import time
from typing import Callable, List, Optional, Set

import xbmc
import xbmcgui

from resources.lib.constants import (
    PROP_CLONE_RUNNING_PREFIX,
    PROP_CLONE_UPDATING_PREFIX,
)
from resources.lib.data.clone_builder import (
    build_clone,
    icon_choice,
    mark_updated,
    register_clone,
)
from resources.lib.data.clones import (
    OTHER_VERSION,
    Clone,
    availability,
    installed_clones,
)
from resources.lib.utils import get_logger, lang, notify

log = get_logger('service')

# Seconds after the service starts before the first pass: Kodi is still
# loading add-ons and the library then.
START_DELAY_S = 60
# Seconds between passes while a copy waits (open, or something playing).
RETRY_S = 120

_ONE_UPDATED, _SOME_UPDATED = 32719, 32720


class CloneBusy(Exception):
    """The copy was opened just as its update began; try it again later."""


def _closing() -> bool:
    return xbmc.Monitor().abortRequested()


def _playing() -> bool:
    return xbmc.Player().isPlaying()


def _running(addon_id: str) -> bool:
    return bool(xbmcgui.Window(10000).getProperty(PROP_CLONE_RUNNING_PREFIX + addon_id))


def _start_thread(run: Callable[[], None]) -> None:
    threading.Thread(target=run, name='EasyMovie clone update', daemon=True).start()


def _notify(count: int) -> None:
    notify(lang(_ONE_UPDATED) if count == 1 else lang(_SOME_UPDATED) % count)


class CloneUpdater:
    """Called every service loop pass; updates outdated copies in the background."""

    def __init__(
        self,
        version: str,
        *,
        clones: Callable[[], List[Clone]] = installed_clones,
        state: Callable[[Clone, str], str] = availability,
        playing: Callable[[], bool] = _playing,
        running: Callable[[str], bool] = _running,
        update: Callable[[Clone], None],
        notify: Callable[[int], None] = _notify,
        clock: Callable[[], float] = time.monotonic,
        start: Callable[[Callable[[], None]], None] = _start_thread,
        stop: Callable[[], bool] = _closing,
    ) -> None:
        self.version = version
        self._clones = clones
        self._state = state
        self._playing = playing
        self._running = running
        self._update = update
        self._notify = notify
        self._clock = clock
        self._start = start
        self._stop = stop
        self._next = clock() + START_DELAY_S
        self._tried: Set[str] = set()
        self._busy = False
        self._done = False

    def tick(self) -> None:
        """Start a pass when one is due and none is running."""
        if self._done or self._busy:
            return
        now = self._clock()
        if now < self._next:
            return
        self._next = now + RETRY_S
        self._busy = True
        self._start(self._pass)

    def _pass(self) -> None:
        try:
            self._run_pass()
        finally:
            self._busy = False

    def _outdated(self) -> Optional[List[Clone]]:
        """The copies to update; None when they could not be listed."""
        try:
            return [clone for clone in self._clones()
                    if clone.addon_id not in self._tried
                    and self._state(clone, self.version) == OTHER_VERSION]
        except Exception as error:
            log.warning("Copies not listed", event="clone.auto_update_list_fail",
                        error=str(error))
            return None

    def _run_pass(self) -> None:
        outdated = self._outdated()
        if outdated is None:
            return  # tried again at the next pass
        if not outdated:
            self._done = True
            return
        updated = 0
        for clone in outdated:
            # Kodi closing, or the main add-on being updated, ends the pass
            # between copies rather than in the middle of one.
            if self._stop() or self._playing():
                break
            if self._running(clone.addon_id):
                continue
            self._tried.add(clone.addon_id)
            try:
                self._update(clone)
            except CloneBusy:
                self._tried.discard(clone.addon_id)
                continue
            except Exception as error:
                log.warning("Copy not updated", event="clone.auto_update_fail",
                            addon_id=clone.addon_id, error=str(error))
                continue
            updated += 1
            log.info("Copy updated", event="clone.auto_update",
                     addon_id=clone.addon_id, version=self.version)
        if updated:
            self._notify(updated)


def make_clone_updater(source: str, version: str) -> CloneUpdater:
    """The updater for this device, building copies from the add-on at ``source``."""
    def update(clone: Clone) -> None:
        window = xbmcgui.Window(10000)
        updating = PROP_CLONE_UPDATING_PREFIX + clone.addon_id
        if window.getProperty(updating):
            raise CloneBusy(clone.addon_id)  # updated from its own prompt
        # Marked before the open check: a copy opened from here on sees the
        # update and does not start one of its own.
        window.setProperty(updating, 'true')
        try:
            if _running(clone.addon_id):
                raise CloneBusy(clone.addon_id)
            # Read before the old copy is replaced: Kodi forgets the add-on then.
            choice = icon_choice(clone.addon_id)
            build_clone(source, clone.path, clone.addon_id, clone.name, version, choice)
            if not register_clone(clone.addon_id):
                raise RuntimeError("Kodi did not enable the updated copy")
            mark_updated(clone.addon_id, version)
        finally:
            window.clearProperty(updating)
    return CloneUpdater(version, update=update)
