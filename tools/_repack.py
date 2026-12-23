"""Shared helpers for the optional openpyxl tools (stdlib only).

openpyxl stamps the save time into ZIP member headers and into docProps/core.xml
<dcterms:modified>. repack() rewrites exactly those two things to fixed values so a
rebuild is byte-identical on the same zlib build; every other byte of every part is
what openpyxl wrote.
"""
import hashlib
import io
import re
import zipfile

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
FIXED_MODIFIED = b"2026-01-01T00:00:00Z"
_MODIFIED = re.compile(rb"(<dcterms:modified\b[^>]*>)[^<]*(</dcterms:modified>)")


def repack(data):
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            body = src.read(info)
            if info.filename == "docProps/core.xml":
                body = _MODIFIED.sub(rb"\g<1>" + FIXED_MODIFIED + rb"\g<2>", body)
            zi = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME)
            zi.compress_type = info.compress_type
            zi.external_attr = 0o600 << 16
            zi.create_system = 3
            dst.writestr(zi, body)
    return out.getvalue()


def content_sha256(data):
    """Digest of member names and uncompressed bytes: independent of zlib version and ZIP metadata."""
    h = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in sorted(z.namelist()):
            h.update(name.encode() + b"\0" + hashlib.sha256(z.read(name)).digest())
    return h.hexdigest()
