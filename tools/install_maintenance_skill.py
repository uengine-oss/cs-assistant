"""Link only the maintenance skill to Codex. No cloud or service changes."""
import argparse
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / '.claude/skills/maintenance-case'


def link(source, skills, apply=False):
    dest = skills / 'maintenance-case'
    if not (source / 'SKILL.md').is_file():
        raise FileNotFoundError('maintenance-case/SKILL.md가 없습니다.')
    if dest.is_symlink() or dest.exists():
        if dest.is_symlink() and dest.resolve() == source.resolve():
            return '이미 연결됨'
        raise FileExistsError(f'기존 항목을 보존했습니다. 경로 확인 필요: {dest}')
    if not apply:
        return f'연결 예정: {dest} -> {source}'
    skills.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest.symlink_to(source.resolve(), target_is_directory=True)
    return '연결 완료'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='사용자 Codex 스킬 경로에 링크 생성')
    args = parser.parse_args()
    print(link(SOURCE, Path.home() / '.codex/skills', args.apply))
