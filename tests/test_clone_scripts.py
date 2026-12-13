"""
Creating and updating a clone, run for real on a copy of the add-on.

The fake Kodi (tests/clone_kodi.py, fixture ``kodi`` in conftest.py) only
fakes Kodi itself: which add-ons it knows, whether they are enabled, and
its picture cache.
"""
import os

import pytest
import xbmc
from clone_kodi import CLONE_ID, ICONS, REPO


def _built_in(name):
    with open(os.path.join(ICONS, name), 'rb') as f:
        return f.read()


def _default_icon():
    with open(os.path.join(REPO, 'icon_default.png'), 'rb') as f:
        return f.read()


UPDATED = '#32713\n#32714'


def test_update_restores_a_built_in_icon_without_a_saved_file(kodi):
    kodi.settings['icon_choice'] = 'built-in:icon-nightfall.png'
    kodi.update()
    assert (kodi.clone / 'icon.png').read_bytes() == _built_in('icon-nightfall.png')
    # Saved again, so the next update finds it.
    assert (kodi.clone_data / 'custom_icon.png').read_bytes() == _built_in('icon-nightfall.png')


def test_update_keeps_the_users_own_image(kodi):
    kodi.settings['icon_choice'] = 'custom'
    kodi.clone_data.mkdir(parents=True)
    (kodi.clone_data / 'custom_icon.png').write_bytes(b'mine')
    kodi.update()
    assert (kodi.clone / 'icon.png').read_bytes() == b'mine'


def test_update_does_not_take_over_the_main_addons_icon(kodi):
    (kodi.source / 'icon.png').write_bytes(b'the main add-on uses this one')
    kodi.update()
    assert (kodi.clone / 'icon.png').read_bytes() == _default_icon()
    assert not (kodi.clone_data / 'custom_icon.png').exists()


@pytest.mark.parametrize('choice', [
    'built-in:gone.png', 'built-in:../../addon.xml', 'built-in:', 'custom', ''])
def test_update_uses_the_default_for_an_icon_it_cannot_find(kodi, choice):
    kodi.settings['icon_choice'] = choice
    kodi.update()
    assert (kodi.clone / 'icon.png').read_bytes() == _default_icon()
    assert kodi.messages == [UPDATED]


def test_update_shows_the_restored_icon_at_once(kodi):
    kodi.update()
    assert kodi.removed_textures == [7]


def test_icon_trouble_does_not_stop_an_update(kodi):
    kodi.settings['icon_choice'] = 'built-in:icon-ember.png'
    kodi.clone_data.parent.mkdir(parents=True)
    kodi.clone_data.write_text('a file where the folder should be')
    kodi.update()
    assert kodi.messages == [UPDATED]
    assert kodi.enabled[CLONE_ID]
    assert kodi.properties[f'EasyMovie.UpdateComplete.{CLONE_ID}'] == kodi.version


def test_update_waits_for_the_scan(kodi):
    kodi.update()
    assert kodi.waited_for_scan


def test_created_clone_is_enabled_after_the_scan(kodi, monkeypatch):
    kodi.create(monkeypatch)
    assert kodi.waited_for_scan
    assert kodi.enabled[CLONE_ID]
    assert kodi.messages == ['#32705\n#32706']


def test_created_clone_is_enabled_when_kodi_finds_it_late(kodi, monkeypatch):
    kodi.scan_works = False
    naps = []

    def sleep(ms):
        naps.append(ms)
        if sum(naps) >= 6000:
            kodi.enabled.setdefault(CLONE_ID, False)

    monkeypatch.setattr(xbmc, 'sleep', sleep)
    kodi.create(monkeypatch)
    assert kodi.enabled[CLONE_ID]
    assert kodi.messages == ['#32705\n#32706']


def test_creating_says_so_when_kodi_does_not_enable_the_clone(kodi, monkeypatch):
    kodi.scan_works = False
    kodi.create(monkeypatch)
    assert kodi.messages == ['#32718']


def test_update_waits_for_an_update_already_running(kodi):
    kodi.properties[f'EasyMovie.CloneUpdating.{CLONE_ID}'] = 'true'
    kodi.update()
    assert kodi.messages == ['#32721']
    assert 'version="1.0.0"' in (kodi.clone / 'addon.xml').read_text()
    assert kodi.properties[f'EasyMovie.CloneUpdating.{CLONE_ID}'] == 'true'


def test_update_marks_the_copy_while_it_runs(kodi, monkeypatch):
    from resources.lib.data import clone_builder
    seen = []
    real = clone_builder.register_clone

    def register(clone_id):
        seen.append(kodi.properties.get(f'EasyMovie.CloneUpdating.{clone_id}'))
        return real(clone_id)

    monkeypatch.setattr(clone_builder, 'register_clone', register)
    kodi.update()
    assert seen == ['true']
    assert f'EasyMovie.CloneUpdating.{CLONE_ID}' not in kodi.properties


def test_update_says_so_when_kodi_does_not_enable_the_copy(kodi):
    kodi.ignored_enables = 5
    kodi.update()
    assert kodi.messages == ['#32722']
