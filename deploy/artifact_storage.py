#!/usr/bin/env python3
"""创建主机端 OMRS 归档目录；不部署应用，也不修改题库。"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

DEFAULT_CONFIG = Path('/root/.config/omrs-artifacts/storage.json')
KINDS = ('releases', 'backups', 'operations')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check', help='read-only mount, identity and capacity check')
    new = commands.add_parser('new', help='create a private archive directory')
    new.add_argument('kind', choices=KINDS)
    new.add_argument('prefix')
    args = parser.parse_args(argv)
    try:
        cfg = json.loads(args.config.read_text(encoding='utf-8'))
        root = Path(cfg['root'])
        if not root.is_absolute() or str(root.resolve()) != str(root):
            raise ValueError('archive root must be canonical, absolute and not a symlink')
        if args.command == 'new' and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', args.prefix):
            raise ValueError('prefix must be a safe single path component')
        info = json.loads(subprocess.check_output([
            'findmnt', '--json', '-T', str(root),
            '-o', 'TARGET,SOURCE,UUID,FSTYPE,OPTIONS,MAJ:MIN',
        ], text=True))['filesystems'][0]
        if info['target'] != cfg['mount']:
            raise ValueError('expected mount is absent or covered by another filesystem')
        if info['uuid'] != cfg['uuid']:
            raise ValueError('mounted filesystem UUID differs from the expected disk')
        if 'rw' not in info['options'].split(','):
            raise ValueError('expected mount is not read-write')
        with_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            major, minor = map(int, info['maj:min'].split(':'))
            expected_device = os.makedev(major, minor)
            if os.fstat(with_fd).st_dev != expected_device:
                raise ValueError('archive root is on an unexpected device')
            capacity = os.fstatvfs(with_fd)
            available = capacity.f_bavail * capacity.f_frsize
            if available < int(cfg.get('min_free_bytes', 1024**3)):
                raise ValueError('insufficient free space for the configured reserve')
            if args.command == 'check':
                print(json.dumps(dict(root=str(root), mount=info['target'], uuid=info['uuid'],
                                      free_bytes=available, device=os.fstat(with_fd).st_dev)))
            else:
                parent_fd = os.open(args.kind, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                    dir_fd=with_fd)
                try:
                    if os.fstat(parent_fd).st_dev != os.fstat(with_fd).st_dev:
                        raise ValueError('archive category is on an unexpected device')
                    name = args.prefix + '-' + secrets.token_hex(6)
                    os.mkdir(name, mode=0o700, dir_fd=parent_fd)
                    print(root / args.kind / name)
                finally:
                    os.close(parent_fd)
        finally:
            os.close(with_fd)
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print('OMRS artifact storage refused: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
