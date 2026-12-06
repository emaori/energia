"""Coordinate archive access across HTTP threads and local CLI processes."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
from threading import local

_HELD = local()


def safe_root(root):
    root = Path(root).expanduser().absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('La directory dell’archivio non può contenere collegamenti simbolici.')
    return root


@contextmanager
def archive_access(root, *, exclusive=False):
    root = safe_root(root)
    if not root.exists():
        yield
        return
    held = getattr(_HELD, 'locks', {})
    key = str(root)
    if key in held:
        if exclusive and not held[key]:
            raise RuntimeError('Cannot upgrade an active read lock')
        yield
        return
    # Lock the directory itself: read-only access does not create lock files.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        exclusive = exclusive or (root / '.energia-restore-journal').exists()
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        # A restore may have crashed while we were waiting for a shared lock.
        if not exclusive and (root / '.energia-restore-journal').exists():
            fcntl.flock(fd, fcntl.LOCK_UN)
            fcntl.flock(fd, fcntl.LOCK_EX)
            exclusive = True
        held[key] = exclusive
        _HELD.locks = held
        from energia.backup import recover_restore
        recover_restore(root)
        yield
    finally:
        held.pop(key, None)
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
