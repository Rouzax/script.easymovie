"""Which copies are installed, and what Kodi says about each."""
import pytest

from resources.lib.data import clones
from resources.lib.data.clones import (
    DISABLED,
    MISSING,
    OTHER_VERSION,
    READY,
    Clone,
    availability,
    installed_clones,
)

VERSION = '1.4.2'


def _addon(folder, name, addon_id=None, version=VERSION, text=None):
    folder.mkdir(parents=True)
    if text is None:
        text = (f'<addon id="{addon_id or folder.name}" name="{name}" '
                f'version="{version}"/>')
    (folder / 'addon.xml').write_text(text, encoding='utf-8')


def test_lists_only_readable_copies(tmp_path):
    _addon(tmp_path / 'script.easymovie', 'EasyMovie')
    _addon(tmp_path / 'script.easymovie.kids', 'Kids')
    (tmp_path / 'script.easymovie.broken').mkdir()
    _addon(tmp_path / 'script.easymovie.bad', 'Bad', text='<addon id=')
    _addon(tmp_path / 'script.easymovie.other', 'Other', addon_id='script.easymovie.else')
    _addon(tmp_path / 'script.easytv.kids', 'TV Kids')
    (tmp_path / 'script.easymovie.file').write_text('not a folder', encoding='utf-8')

    assert installed_clones(str(tmp_path)) == [
        Clone('script.easymovie.kids', 'Kids', VERSION,
              str(tmp_path / 'script.easymovie.kids')),
    ]


def test_copies_sorted_by_name_case_ignored(tmp_path):
    for folder, name in (('zoo', 'zoo'), ('art', 'Art'), ('kids', 'kids')):
        _addon(tmp_path / f'script.easymovie.{folder}', name)

    assert [c.name for c in installed_clones(str(tmp_path))] == ['Art', 'kids', 'zoo']


def test_no_addons_folder_lists_nothing(tmp_path):
    assert installed_clones(str(tmp_path / 'missing')) == []


@pytest.mark.parametrize('enabled, version, state', [
    (True, VERSION, READY),
    (True, '1.0.0', OTHER_VERSION),
    (False, '1.0.0', DISABLED),
    (None, '1.0.0', MISSING),
])
def test_availability(monkeypatch, enabled, version, state):
    monkeypatch.setattr(clones, 'is_enabled', lambda addon_id: enabled)
    clone = Clone('script.easymovie.kids', 'Kids', version, '/addons/kids')

    assert availability(clone, VERSION) == state


def test_is_enabled_reads_kodi(monkeypatch):
    asked = []

    def query(request, return_result=True):
        asked.append(request)
        return {'addon': {'addonid': 'script.easymovie.kids', 'enabled': False}}

    monkeypatch.setattr(clones, 'json_query', query)

    assert clones.is_enabled('script.easymovie.kids') is False
    assert asked[0]['method'] == 'Addons.GetAddonDetails'


def test_is_enabled_unknown_addon(monkeypatch):
    monkeypatch.setattr(clones, 'json_query', lambda request, return_result=True: {})

    assert clones.is_enabled('script.easymovie.kids') is None
