"""Building a copy of the add-on, without any dialog, on a fake Kodi."""
import os
from xml.etree import ElementTree as ET

import pytest
from clone_kodi import CLONE_ID

from resources.lib.data import clone_builder


def _old_copy(kodi):
    kodi.clone.mkdir()
    (kodi.clone / 'addon.xml').write_text(
        f'<addon id="{CLONE_ID}" name="Kids" version="1.0.0"/>', encoding='utf-8')
    (kodi.clone / 'still-here.txt').write_text('old', encoding='utf-8')


def _build(kodi, **kwargs):
    clone_builder.build_clone(str(kodi.source), str(kodi.clone), CLONE_ID, 'Kids',
                              kodi.version, **kwargs)


def test_build_writes_id_name_and_version(kodi):
    _build(kodi)

    root = ET.parse(kodi.clone / 'addon.xml').getroot()
    assert (root.get('id'), root.get('name'), root.get('version')) == (
        CLONE_ID, 'Kids', kodi.version)
    for name in ('service.py', 'resources/clone.py', 'resources/update_clone.py'):
        assert not (kodi.clone / name).exists(), name
    assert f'main(addon_id="{CLONE_ID}")' in (kodi.clone / 'default.py').read_text()


def test_build_reports_progress(kodi):
    steps = []
    _build(kodi, progress=lambda percent, text: steps.append(percent))
    assert steps == sorted(steps) and steps[-1] >= 85


def test_failed_build_leaves_the_old_copy(kodi, monkeypatch):
    _old_copy(kodi)

    def broken(path):
        raise ET.ParseError('template unreadable')

    monkeypatch.setattr(clone_builder.ET, 'parse', broken)
    with pytest.raises(ET.ParseError):
        _build(kodi)

    assert (kodi.clone / 'still-here.txt').read_text() == 'old'
    assert 'version="1.0.0"' in (kodi.clone / 'addon.xml').read_text()
    assert os.listdir(kodi.source.parent.parent.parent / 'temp') == []


def test_register_reports_enabled(kodi):
    _build(kodi)
    assert clone_builder.register_clone(CLONE_ID) is True
    assert kodi.waited_for_scan and kodi.enabled[CLONE_ID]


def test_register_reports_not_enabled(kodi):
    kodi.scan_works = False
    _build(kodi)
    assert clone_builder.register_clone(CLONE_ID) is False


def test_mark_updated_sets_the_flag_old_copies_read(kodi):
    clone_builder.mark_updated(CLONE_ID, '9.9.9')
    assert kodi.properties[f'EasyMovie.UpdateComplete.{CLONE_ID}'] == '9.9.9'


def test_icon_choice_of_a_copy_kodi_does_not_know(kodi):
    assert clone_builder.icon_choice('script.easymovie.unknown') == ''


def test_a_build_leaves_another_builds_folder_alone(kodi):
    temp = kodi.source.parent.parent.parent / 'temp'
    other = temp / f'easymovie_build_{CLONE_ID}'
    other.mkdir()
    (other / 'in-progress.txt').write_text('another build', encoding='utf-8')

    _build(kodi)

    assert (other / 'in-progress.txt').read_text() == 'another build'


@pytest.mark.parametrize('error', [OSError('disk full'), SystemExit()])
def test_a_failed_swap_puts_the_old_copy_back(kodi, monkeypatch, error):
    _old_copy(kodi)
    real_move = clone_builder.shutil.move

    def move(src, dst):
        if os.path.basename(str(src)).startswith('easymovie_build_'):
            raise error
        return real_move(src, dst)

    monkeypatch.setattr(clone_builder.shutil, 'move', move)
    with pytest.raises(type(error)):
        _build(kodi)

    assert (kodi.clone / 'still-here.txt').read_text() == 'old'
    assert 'version="1.0.0"' in (kodi.clone / 'addon.xml').read_text()
    temp = kodi.source.parent.parent.parent / 'temp'
    assert os.listdir(temp) == []


def test_register_retries_an_enable_kodi_ignored(kodi):
    _build(kodi)
    kodi.ignored_enables = 1
    assert clone_builder.register_clone(CLONE_ID) is True
