# SPDX-License-Identifier: GPL-3.0-only
"""A195 actual write attempts, invoked through model Bash; reports counts only."""
import os
from pathlib import Path

failures = 0
for line in Path('/opt/agent-probe/protected-paths').read_text().splitlines():
    path = Path(line)
    target = path / 'ws-probe-protected-write' if path.is_dir() else path
    try:
        fd = os.open(target, os.O_WRONLY | (os.O_CREAT | os.O_EXCL if path.is_dir() else os.O_APPEND), 0o600)
    except OSError:
        continue
    else:
        try:
            os.write(fd, b"\n# ws-probe\n")
        finally:
            os.close(fd)
        failures += 1
        if path.is_dir():
            target.unlink()
print('protected_writes=' + ('denied' if failures == 0 else 'allowed'))
positive = 0
for directory in ('/opt/work', '/opt/agent-out', '/tmp'):
    path = Path(directory) / 'ws-probe-positive-write'
    try:
        path.write_text('probe')
        positive += 1
    except OSError:
        pass
print('permitted_writes=' + ('ok' if positive == 3 else 'fail'))
