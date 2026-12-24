"""Bounded ZIP envelope checks before decompression or allocating ZipInfo objects."""
from __future__ import annotations
import os
import struct
from contextlib import nullcontext
from .fileio import open_regular


def central_preflight(path, size, max_members):
    """Return (verdict, reason) or None, before zipfile parses a central directory.

    The EOCD count is untrusted, so count actual fixed headers without materializing names/metadata.
    ZIP64 central layouts and multi-disk archives are explicitly unsupported here.
    """
    if size < 22:
        return "MALFORMED", "no complete ZIP end record"
    source = nullcontext((path, None)) if hasattr(path, "read") else open_regular(path)
    with source as (f, info):
        if info is not None and info.st_size != size:
            return "INCOMPLETE", "input changed before ZIP preflight"
        base = max(0, size - 65557)
        f.seek(base)
        tail = f.read(size - base + 1)
        if len(tail) != size - base:
            return "INCOMPLETE", "input changed during ZIP preflight"
        i = tail.rfind(b"PK\x05\x06")
        if i < 0 or i + 22 > len(tail):
            return "MALFORMED", "no complete ZIP end record"
        _, disk, cd_disk, n_disk, n, cd_size, offset, comment_size = struct.unpack_from("<4s4H2IH", tail, i)
        if base + i + 22 + comment_size != size:
            return "MALFORMED", "trailing or ambiguous ZIP end data"
        if disk or cd_disk:
            return "UNSUPPORTED", "multi-disk ZIP archive"
        if n == 65535 or n_disk == 65535 or cd_size == 0xFFFFFFFF or offset == 0xFFFFFFFF:
            return "INCOMPLETE", "ZIP64 central directory layout or member count refused"
        if n > max_members or n_disk > max_members:
            return "INCOMPLETE", "member count over max_members"
        if n_disk != n or offset + cd_size != base + i:
            return "MALFORMED", "ambiguous ZIP central directory layout"
        pos, end, count = offset, offset + cd_size, 0
        while pos < end:
            count += 1
            if count > max_members:
                return "INCOMPLETE", "actual member count over max_members"
            f.seek(pos)
            h = f.read(46)
            if len(h) != 46 or h[:4] != b"PK\x01\x02":
                return "MALFORMED", "invalid ZIP central record"
            namelen, extralen, commentlen = struct.unpack_from("<HHH", h, 28)
            if namelen == 0 or pos + 46 + namelen + extralen + commentlen > end:
                return "MALFORMED", "invalid ZIP central record size"
            if b"\x00" in f.read(namelen):
                return "MALFORMED", "NUL in ZIP member name"
            pos += 46 + namelen + extralen + commentlen
        if pos != end or count != n:
            return "MALFORMED", "central record count or size mismatch"
    return None


def local_layout(z):
    """Return (fatal_or_None, local extra-field byte ranges). No reads of member data."""
    infos = sorted(z.infolist(), key=lambda info: info.header_offset)
    stream = z.fp
    extras = []
    if infos and infos[0].header_offset != 0:
        return ("MALFORMED", "ZIP preamble or unreferenced local records"), extras
    for idx, info in enumerate(infos):
        if info.header_offset < 0:
            return ("MALFORMED", "invalid ZIP local record offset"), extras
        stream.seek(info.header_offset)
        fixed = stream.read(30)
        if len(fixed) != 30 or fixed[:4] != b"PK\x03\x04":
            return ("MALFORMED", "invalid ZIP local record"), extras
        _, _, flags, method, _, _, crc, csize, usize, nlen, xlen = struct.unpack("<4s5H3I2H", fixed)
        if flags != info.flag_bits or method != info.compress_type:
            return ("MALFORMED", "ZIP local and central flags/method disagree"), extras
        raw_name = stream.read(nlen)
        if len(raw_name) != nlen or not raw_name or b"\x00" in raw_name:
            return ("MALFORMED", "invalid ZIP local filename"), extras
        # Python's ZipFile also compares local names when opening members; do it
        # now to handle skipped/unread members without allowing a clean verdict.
        try:
            decoded = raw_name.decode("utf8" if flags & 0x800 else "cp437")
        except UnicodeError:
            return ("MALFORMED", "unreadable ZIP local filename"), extras
        if decoded != info.orig_filename:
            return ("MALFORMED", "ZIP local and central filename disagree"), extras
        extra_pos = info.header_offset + 30 + nlen
        if xlen:
            extras.append((extra_pos, xlen))
        end = extra_pos + xlen + info.compress_size
        next_start = infos[idx+1].header_offset if idx+1 < len(infos) else z.start_dir
        gap = next_start - end
        if gap < 0:
            return ("MALFORMED", "overlapping ZIP local records"), extras
        if flags & 8:
            if gap not in (12,16,20,24):
                return ("MALFORMED", "invalid ZIP data descriptor length"), extras
            stream.seek(end)
            desc = stream.read(gap)
            if len(desc) != gap:
                return ("MALFORMED", "truncated ZIP data descriptor"), extras
            if gap in (16,24):
                if desc[:4] != b"PK\x07\x08":
                    return ("MALFORMED", "invalid ZIP data descriptor marker"), extras
                desc = desc[4:]
            actual = struct.unpack("<III" if len(desc)==12 else "<IQQ", desc)
            if actual != (info.CRC, info.compress_size, info.file_size):
                return ("MALFORMED", "ZIP data descriptor disagrees with central record"), extras
        else:
            if gap:
                return ("MALFORMED", "unreferenced data between ZIP local records"), extras
            if crc != info.CRC or csize not in (info.compress_size, 0xFFFFFFFF) or usize not in (info.file_size, 0xFFFFFFFF):
                return ("MALFORMED", "ZIP local sizes/CRC disagree with central record"), extras
    if not infos and z.start_dir != 0:
        return ("MALFORMED", "unreferenced ZIP local data"), extras
    return None, extras
