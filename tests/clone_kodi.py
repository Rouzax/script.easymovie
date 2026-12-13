"""
A fake Kodi for running the clone code for real on a copy of the add-on.

Only Kodi is faked: which add-ons it knows, whether they are enabled, and
its picture cache. The fake registers a new folder as Kodi does: after a
scan, and disabled.
"""
import importlib
import json
import os
import shutil
import sys
from xml.etree import ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLONE_ID = 'script.easymovie.kids'
ICONS = os.path.join(REPO, 'resources', 'icons')


class FakeKodi:
    def __init__(self, root, monkeypatch):
        self.addons = root / 'home' / 'addons'
        self.source = self.addons / 'script.easymovie'
        self.clone = self.addons / CLONE_ID
        self.clone_data = root / 'profile' / 'addon_data' / CLONE_ID
        self.settings = {}
        self.enabled = {}
        self.scan_works = True
        # Enables Kodi ignores before it takes one, as a busy Kodi sometimes does.
        self.ignored_enables = 0
        self.waited_for_scan = False
        self.removed_textures = []
        self.messages = []
        self.properties = {}
        (root / 'temp').mkdir()
        shutil.copytree(os.path.join(REPO, 'resources'), self.source / 'resources',
                        ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('addon.xml', 'default.py', 'service.py', 'icon.png', 'icon_default.png'):
            shutil.copy2(os.path.join(REPO, name), self.source / name)
        self.version = ET.parse(self.source / 'addon.xml').getroot().get('version')
        places = {'special://home/addons': self.addons, 'special://temp/': root / 'temp',
                  'special://profile/': root / 'profile'}

        def translate(path):
            for prefix, folder in places.items():
                if path.startswith(prefix):
                    return os.path.join(str(folder), path[len(prefix):].strip('/'))
            return path

        kodi = self

        class Addon:
            def __init__(self, addon_id='script.easymovie'):
                if addon_id != 'script.easymovie' and not kodi.enabled.get(addon_id):
                    raise RuntimeError(f"Unknown addon id '{addon_id}'.")
                self._id = addon_id

            def getAddonInfo(self, key):
                return {'id': self._id, 'version': kodi.version, 'name': 'EasyMovie',
                        'path': str(kodi.source)}.get(key, '')

            def getSetting(self, key):
                return kodi.settings.get(key, '') if self._id == CLONE_ID else ''

            def getLocalizedString(self, string_id):
                return f'#{string_id}'

            def openSettings(self):
                pass

        class Dialog:
            def ok(self, heading, message):
                kodi.messages.append(message)

        class Progress:
            def create(self, heading, message=''):
                pass

            def update(self, percent, message=None):
                pass

            def close(self):
                pass

        class Window:
            def __init__(self, *args):
                pass

            def setProperty(self, key, value):
                kodi.properties[key] = value

            def getProperty(self, key):
                return kodi.properties.get(key, '')

            def clearProperty(self, key):
                kodi.properties.pop(key, None)

        class Keyboard:
            def __init__(self, *args):
                pass

            def doModal(self):
                pass

            def isConfirmed(self):
                return True

            def getText(self):
                return 'Kids'

        monkeypatch.setattr(xbmcvfs, 'translatePath', translate)
        monkeypatch.setattr(xbmcaddon, 'Addon', Addon)
        monkeypatch.setattr(xbmcgui, 'Dialog', Dialog)
        monkeypatch.setattr(xbmcgui, 'DialogProgress', Progress)
        monkeypatch.setattr(xbmcgui, 'Window', Window)
        monkeypatch.setattr(xbmc, 'Keyboard', Keyboard, raising=False)
        monkeypatch.setattr(xbmc, 'sleep', lambda ms: None)
        monkeypatch.setattr(xbmc, 'executebuiltin', self._builtin)
        monkeypatch.setattr(xbmc, 'executeJSONRPC', self._rpc)

    def _builtin(self, command, wait=False):
        if command == 'UpdateLocalAddons':
            self.waited_for_scan = wait
            if self.scan_works and self.clone.is_dir():
                self.enabled.setdefault(CLONE_ID, False)

    def _rpc(self, text):
        request = json.loads(text)
        method, params = request['method'], request.get('params', {})
        if (method == 'Addons.SetAddonEnabled' and params['enabled']
                and self.ignored_enables and params['addonid'] in self.enabled):
            self.ignored_enables -= 1
        elif method == 'Addons.SetAddonEnabled' and params['addonid'] in self.enabled:
            self.enabled[params['addonid']] = params['enabled']
        elif method == 'Addons.GetAddonDetails':
            if params['addonid'] not in self.enabled:
                return json.dumps({'error': {'code': -32602}})
            return json.dumps({'result': {'addon': {
                'addonid': params['addonid'], 'enabled': self.enabled[params['addonid']]}}})
        elif method == 'Textures.GetTextures':
            assert params['filter']['value'] == CLONE_ID
            return json.dumps({'result': {'textures': [{'textureid': 7}]}})
        elif method == 'Textures.RemoveTexture':
            self.removed_textures.append(params['textureid'])
        return json.dumps({'result': 'OK'})

    @staticmethod
    def _load(module):
        sys.modules.pop(f'resources.{module}', None)
        return importlib.import_module(f'resources.{module}')

    def create(self, monkeypatch):
        clone = self._load('clone')
        monkeypatch.setattr(clone, 'show_confirm_dialog', lambda *a, **k: True)
        try:
            clone.create_clone()
        finally:
            sys.modules.pop('resources.clone', None)

    def update(self):
        """Update a clone made by an older version."""
        self.clone.mkdir(exist_ok=True)
        (self.clone / 'addon.xml').write_text(
            f'<addon id="{CLONE_ID}" name="Kids" version="1.0.0"/>', encoding='utf-8')
        self.enabled[CLONE_ID] = True
        script = self._load('update_clone')
        try:
            script.run_update(str(self.source), str(self.clone), CLONE_ID, 'Kids')
        finally:
            sys.modules.pop('resources.update_clone', None)
