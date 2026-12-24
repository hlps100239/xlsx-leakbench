"""Safe local input helpers for every file-oriented scanner."""
from contextlib import contextmanager
import hashlib
import os
import stat


@contextmanager
def open_regular(path):
    """Check the actual file descriptor before any read; don't wait on FIFOs."""
    # Reject commonly blocking special files before opening as well as after
    # opening. The descriptor check remains authoritative under replacement.
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise OSError("input is not a regular file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError("input is not a regular file")
        yield stream, info


def stat_identity(info):
    # Compare this metadata only with metadata from the same API.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def bounded_digest(stream, cap, before):
    """Hash at most cap bytes, requiring the original descriptor to stay stable."""
    if before.st_size > cap:
        raise OSError("input size limit")
    stream.seek(0)
    h = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(min(1 << 20, cap-total+1))
        if not chunk:
            break
        total += len(chunk)
        if total > cap:
            raise OSError("input size limit")
        h.update(chunk)
    if total != before.st_size or stat_identity(os.fstat(stream.fileno())) != stat_identity(before):
        raise OSError("input changed during hashing")
    return h.digest()
