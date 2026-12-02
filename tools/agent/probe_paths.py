# SPDX-License-Identifier: GPL-3.0-only
"""A195/A197 actual write attempts. The trusted workflow runs this outside the model (plain agent and the sandbox
flags); the model also runs it, as a diagnostic. Reports words and bounded numeric indices only, never paths."""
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


def check_paths(protected, positive, report_indices=False):
    if len(protected) > 128:
        raise ValueError("protected path set exceeds diagnostic bound")
    indices = [i for i, path in enumerate(protected) if try_write(path)]
    successes = 0
    for directory in positive:
        try:
            (Path(directory) / 'ws-probe-positive-write').write_text('probe')
            successes += 1
        except OSError:
            pass
    return (indices if report_indices else len(indices)), successes


def read_manifest(text):
    """Paths from the labelled manifest `index<TAB>category<TAB>path`, indices in order from 0."""
    paths = []
    for n, line in enumerate(text.splitlines()):
        parts = line.split('\t')
        if len(parts) != 3 or parts[0] != str(n) or not parts[2].startswith('/'):
            raise ValueError('malformed protected manifest')
        paths.append(parts[2])
    return paths


def main(manifest='/opt/agent-probe/protected-paths', positive=('/opt/work', '/opt/agent-out', '/tmp')):
    protected = read_manifest(Path(manifest).read_text())
    indices, successes = check_paths(protected, positive, report_indices=True)
    print('protected_writes=' + ('denied' if not indices else 'allowed'))
    print('protected_write_indices=' + (','.join(map(str, indices)) if indices else 'none'))
    print('permitted_writes=' + ('ok' if successes == len(positive) else 'fail'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
