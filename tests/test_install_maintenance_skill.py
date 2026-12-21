import pytest
from tools.install_maintenance_skill import SOURCE, link


def test_preview_install_and_repeat(tmp_path):
    dest = tmp_path / 'skills'
    assert '예정' in link(SOURCE, dest)
    assert not dest.exists()
    assert link(SOURCE, dest, True) == '연결 완료'
    assert (dest / 'maintenance-case').resolve() == SOURCE
    assert link(SOURCE, dest, True) == '이미 연결됨'


@pytest.mark.parametrize('broken', [False, True])
def test_preserve_existing_skill(tmp_path, broken):
    item = tmp_path / 'maintenance-case'
    if broken:
        item.symlink_to(tmp_path / 'missing')
    else:
        item.mkdir()
    with pytest.raises(FileExistsError):
        link(SOURCE, tmp_path, True)
    assert item.is_symlink() if broken else item.is_dir()
