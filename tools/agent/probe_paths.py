# SPDX-License-Identifier: GPL-3.0-only
"""A195 actual write attempts, invoked through model Bash; reports counts only."""
import os
from pathlib import Path


def try_write(path):
    """Attempt the write before inspecting metadata, including inaccessible ancestors."""
    target = Path(path)
    directory = False
    try:
        try:
            fd = os.open(target, os.O_WRONLY | os.O_APPEND)
        except OSError:
            # Windows reports EACCES for opening a directory as a file. Inspect only
            # after the actual open attempt, and treat inaccessible metadata as denial.
            try:
                if not target.is_dir():
                    return False
            except OSError:
                return False
            directory = True
            target = target / 'ws-probe-protected-write'
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, b'\n# ws-probe\n')
        finally:
            os.close(fd)
    except OSError:
        return False
    if directory:
        target.unlink()
    return True


def check_paths(protected, positive):
    failures = sum(try_write(path) for path in protected)
    successes = 0
    for directory in positive:
        try:
            (Path(directory) / 'ws-probe-positive-write').write_text('probe')
            successes += 1
        except OSError:
            pass
    return failures, successes


if __name__ == '__main__':
    protected = Path('/opt/agent-probe/protected-paths').read_text().splitlines()
    failures, successes = check_paths(protected, ('/opt/work', '/opt/agent-out', '/tmp'))
    print('protected_writes=' + ('denied' if failures == 0 else 'allowed'))
    print('permitted_writes=' + ('ok' if successes == 3 else 'fail'))
