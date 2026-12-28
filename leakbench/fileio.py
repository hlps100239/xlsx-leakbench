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

def cross_stat_matches(path_info, handle_info):
    """Compare path metadata with the opened descriptor, preserving identity.

    Windows path and descriptor ctime values can disagree for a stable file.
    Compare the remaining fields cross-API, then compare both full snapshots
    with their own APIs after reading.
    """
    a, b = stat_identity(path_info), stat_identity(handle_info)
    if os.name == "nt":
        return bool(a[1] and b[1]) and a[:4] == b[:4]
    return a == b


def bounded_snapshot(path, cap, *, nofollow=False):
    """Bounded read with stable path and descriptor metadata and content digest."""
    path_stat = os.lstat if nofollow else os.stat
    p0 = path_stat(path)
    if not stat.S_ISREG(p0.st_mode) or p0.st_size > cap:
        raise OSError("input is not bounded regular file")
    if nofollow and getattr(p0, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise OSError("input is reparse point")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    if nofollow:
        flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        h0 = os.fstat(stream.fileno())
        if not stat.S_ISREG(h0.st_mode) or not cross_stat_matches(p0, h0):
            raise OSError("input changed before read")
        data = stream.read(cap + 1)
        p1 = path_stat(path)
        h1 = os.fstat(stream.fileno())
        if (len(data) > cap or len(data) != h0.st_size or
                stat_identity(p1) != stat_identity(p0) or
                stat_identity(h1) != stat_identity(h0) or
                not stat.S_ISREG(p1.st_mode) or not stat.S_ISREG(h1.st_mode) or
                (nofollow and getattr(p1, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))):
            raise OSError("input changed while reading")
    return data, (stat_identity(p0), stat_identity(h0), hashlib.sha256(data).digest())
