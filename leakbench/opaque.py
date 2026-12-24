"""Optional, report-safe offline inspector for opaque/structural OOXML surfaces.

Never extracts to disk, resolves relationships, executes macros or runs models.
Positive detections are evidence. Absence is only a scoped observation.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import collections
import io
import itertools
import json
import os
import pathlib
import re
import struct
import subprocess
import stat
import sys
import time
import zipfile
import zlib
from urllib.parse import unquote

from .verify import Value, check_values, load_values, safe_parse, UnsafeXML

LIMITS = dict(file_bytes=64 << 20, member_bytes=16 << 20,
              total_bytes=64 << 20, members=4000, archives=32, depth=3,
              ratio=200, ratio_floor=1 << 20, xml_elements=250000,
              units=500000, text_work=256 << 20, seconds=30,
              events=2000, images=8, image_bytes=4 << 20,
              image_pixels=16000000, ocr_seconds=8,
              forensic_part_bytes=2 << 20, forensic_total_bytes=16 << 20,
              forensic_run_chars=65536, encoded_chars=1 << 20)
OLE = bytes.fromhex("d0cf11e0a1b11ae1")
ZIP = (b"PK\x03\x04", b"PK\x05\x06")
XML_EXT = {"xml", "rels", "vml", "svg"}
ZIP_EXT = {"zip", "xlsx", "xlsm", "docx", "docm", "pptx", "pptm",
           "xltx", "xltm", "dotx", "dotm", "potx", "potm", "ppsx", "ppsm"}
TEXT_EXT = {"txt", "csv", "tsv", "json", "html", "htm", "md", "log"}
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "tif", "tiff", "bmp",
             "webp", "wmf", "emf", "svg", "ico"}
KNOWN_BIN = ("xl/vbaproject", "xl/activex/", "xl/model/", "xl/embeddings/",
             "word/embeddings/", "ppt/embeddings/")
# names returned by the inspector are fixed codes, never document-provided strings
GROUPS = (
    ("MACRO", lambda n: "vbaproject" in n or "vbadata" in n or "/macrosheets/" in n),
    ("ACTIVEX", lambda n: "/activex/" in n),
    ("EMBEDDED_OBJECT", lambda n: "/embeddings/" in n or "/oleobject" in n),
    ("DATA_MODEL", lambda n: n.startswith("xl/model/") or "/datamodel/" in n),
    ("POWER_QUERY", lambda n: "datamashup" in n or "/querytables/" in n or "/queries/" in n),
    ("CONNECTION", lambda n: n.endswith("/connections.xml")),
    ("EXTERNAL_LINK", lambda n: "/externallinks/" in n),
    ("CUSTOM_XML", lambda n: n.startswith("customxml/")),
    ("THREAD_COMMENT", lambda n: "/threadedcomments/" in n),
    ("PERSONS", lambda n: "/persons/" in n or "/person.xml" in n),
    ("MEDIA", lambda n: "/media/" in n),
    ("CHART_CACHE", lambda n: "/charts/" in n and n.endswith(".xml")),
    ("PIVOT_CACHE", lambda n: "/pivotcache/" in n and n.endswith(".xml")),
    ("SIGNATURE", lambda n: n.startswith("_xmlsignatures/")),
    ("PRINTER_SETTINGS", lambda n: "/printersettings/" in n),
)

def _local(s):
    return s.rsplit("}", 1)[-1].lower()

def _image_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith((b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*", b"BM", b"RIFF")):
        return "OTHER"
    return None

def _size_image(data, kind):
    """Read bounded header only; reject animated PNG, unsupported or bad JPEG."""
    if kind == "PNG":
        if len(data) < 33 or data[12:16] != b"IHDR":
            return None
        if b"acTL" in data:
            return None  # conservative animated/ambiguous sample
        return struct.unpack(">II", data[16:24])
    if kind != "JPEG":
        return None
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 255:
            return None
        while pos < len(data) and data[pos] == 255:
            pos += 1
        if pos >= len(data):
            return None
        code = data[pos]; pos += 1
        if code in (0xD9, 0xDA, 0):
            return None
        if code in (0x01, *range(0xD0, 0xD8)):
            continue
        if pos + 2 > len(data):
            return None
        length = int.from_bytes(data[pos:pos+2], "big")
        if length < 2 or pos + length > len(data):
            return None
        if code in (0xC0,0xC1,0xC2,0xC3,0xC5,0xC6,0xC7,0xC9,0xCA,0xCB,0xCD,0xCE,0xCF):
            if length < 7:
                return None
            h,w = struct.unpack(">HH", data[pos+3:pos+7])
            return w,h
        pos += length
    return None

def _seccomp_fd():
    """Create an inherited anonymous BPF fd; deny creation/use of network sockets.

    Linux-only, bwrap will apply filter before exec. No external files or credentials.
    """
    import ctypes, ctypes.util, errno
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes=[ctypes.c_uint32]; lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]; lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_export_bpf.argtypes=[ctypes.c_void_p,ctypes.c_int]; lib.seccomp_export_bpf.restype=ctypes.c_int
    lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000) # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError()
    fd=None
    try:
        names=("socket","socketpair","connect","bind","listen","accept","accept4",
               "sendto","sendmsg","sendmmsg","recvfrom","recvmsg","recvmmsg","socketcall",
               "io_uring_setup","io_uring_enter","io_uring_register")
        for name in names:
            nr=lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if nr >= 0 and lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0):
                raise RuntimeError()
        fd=os.memfd_create("ocr-filter",flags=getattr(os,"MFD_CLOEXEC",1))
        if lib.seccomp_export_bpf(ctx,fd):
            raise RuntimeError()
        os.lseek(fd,0,0)
        return fd
    except Exception:
        if fd is not None: os.close(fd)
        raise
    finally:
        lib.seccomp_release(ctx)

def _sandbox_argv(fd):
    return ["/usr/bin/bwrap","--die-with-parent","--new-session","--unshare-pid",
            "--unshare-ipc","--unshare-uts","--cap-drop","ALL",
            "--ro-bind","/usr","/usr","--symlink","/usr/lib","/lib",
            "--symlink","/usr/lib64","/lib64","--proc","/proc","--dev","/dev",
            "--tmpfs","/tmp","--clearenv","--setenv","PATH","/usr/bin:/bin",
            "--setenv","HOME","/tmp","--setenv","LC_ALL","C",
            "--setenv","OMP_THREAD_LIMIT","1","--seccomp",str(fd),"--",
            "/usr/bin/prlimit","--as=805306368","--cpu=6","--fsize=1048576",
            "--nofile=64","--core=0","--"]

def _ocr(data, kind, lim):
    """Optional installed Tesseract inside bwrap + socket-denial filter.

    Input via stdin; stdout into bounded anonymous memory fd. No fallback
    outside sandbox. Real OCR and parser security remain best-effort.
    """
    if not sys.platform.startswith("linux") or not hasattr(os,"memfd_create"):
        return None,"OCR_SANDBOX_UNAVAILABLE"
    paths=["/usr/bin/tesseract","/usr/bin/bwrap","/usr/bin/prlimit"]
    if not all(os.path.isfile(p) and os.access(p,os.X_OK) for p in paths):
        return None,"OCR_SANDBOX_UNAVAILABLE"
    if len(data)>lim["image_bytes"]:
        return None,"OCR_INPUT_SIZE_LIMIT"
    dims=_size_image(data,kind)
    if not dims or min(dims)<1 or dims[0]*dims[1]>lim["image_pixels"]:
        return None,"OCR_UNSUPPORTED_OR_PIXEL_LIMIT"
    fd=out=None
    try:
        fd=_seccomp_fd()
        out=os.memfd_create("ocr-result",flags=getattr(os,"MFD_CLOEXEC",1))
        argv=_sandbox_argv(fd)+["/usr/bin/tesseract","stdin","stdout","-l","eng","--psm","6"]
        run=subprocess.run(argv,input=data,stdout=out,stderr=subprocess.DEVNULL,
                           pass_fds=(fd,),env={"PATH":"/usr/bin:/bin"},
                           timeout=lim["ocr_seconds"],check=False)
        if run.returncode != 0:
            return None,"OCR_PROCESS_FAILED"
        os.lseek(out,0,0)
        text=os.read(out,1048577)
        if len(text)>=1048576:
            return None,"OCR_OUTPUT_LIMIT"
        return text.decode("utf-8","replace"),None
    except (OSError,RuntimeError,subprocess.TimeoutExpired,ValueError,ImportError):
        return None,"OCR_SANDBOX_UNAVAILABLE_OR_TIMEOUT"
    finally:
        if fd is not None: os.close(fd)
        if out is not None: os.close(out)

class _Stop(Exception):
    pass

class Inspector:
    def __init__(self, values=(), detector=None, ocr=False, limits=None, detector_scope="all"):
        vals=list(itertools.islice(values,1001))
        self.vals=[Value(i,v) for i,v in check_values(vals)] if vals else []
        self.detector=detector  # trusted local callback: truthy = candidate match
        if detector_scope not in {"all","nested-and-opaque"}: raise ValueError("invalid detector scope")
        self.detector_scope=detector_scope
        self.ocr=bool(ocr)
        self.lim={**LIMITS,**(limits or {})}
        if set(self.lim)!=set(LIMITS) or any((type(v) not in (int,float) if k.endswith("seconds") else type(v) is not int) or v<=0 or v>LIMITS[k] for k,v in self.lim.items()):
            raise ValueError("limits must be positive and no greater than safe maxima")
        self.begin=time.monotonic()
        self.counts=collections.Counter()
        self.events=[]
        self.seen=set()
        self.match_parts=set()
        self.gap_count=self.risk_count=0

    def event(self, typ, code, loc):
        key=(typ,code,loc)
        if key in self.seen:return
        if len(self.events)>=self.lim["events"]:
            raise _Stop("EVENT_LIMIT")
        self.seen.add(key)
        self.events.append({"type":typ,"code":code,"location":loc})
        if typ=="gap":self.gap_count+=1
        elif typ=="risk":self.risk_count+=1
        elif typ=="match":self.match_parts.add(loc)

    def check(self):
        if time.monotonic()-self.begin>self.lim["seconds"]:
            raise _Stop("TIME_LIMIT")

    def unit(self, text, loc, surface, allow_decode=False):
        if not text:return
        self.check()
        self.counts["text_units"]+=1
        self.counts["text_work"]+=(len(self.vals)+bool(self.detector)+1)*max(1,len(text))
        if self.counts["text_units"]>self.lim["units"] or self.counts["text_work"]>self.lim["text_work"]:
            raise _Stop("TEXT_WORK_LIMIT")
        if self.vals and any(v.match(text) for v in self.vals):
            self.event("match","KNOWN_VALUE_"+surface,loc)
        eligible = (self.detector_scope == "all" or loc.count(".") >= 2 or
                    surface in {"IMAGE_METADATA", "OCR_TEXT", "ZIP_COMMENT", "PART_NAME", "TEXT",
                                "BINARY_STRINGS", "DECODED_PAYLOAD_STRINGS", "XML_QNAME", "XML_NAMESPACE"})
        if self.detector is not None and eligible:
            try:
                match=bool(self.detector(text))
            except Exception:
                self.event("gap","DETECTOR_CALLBACK_FAILED",loc)
                match=False
            if match:self.event("match","AUTO_CANDIDATE_"+surface,loc)
        if allow_decode and "%" in text:
            dec=unquote(text,errors="replace")
            if dec != text:self.unit(dec,loc,surface,False)

    def raw(self,data,loc,surface):
        self.check()
        self.counts["text_work"]+=(len(self.vals)+1)*len(data)
        if self.counts["text_work"]>self.lim["text_work"]:
            raise _Stop("TEXT_WORK_LIMIT")
        if self.vals and any(any(f in data for f in v.byte_forms) for v in self.vals):
            self.event("match","KNOWN_VALUE_"+surface,loc)

    def forensic_strings(self,data,loc,surface="BINARY_STRINGS"):
        """Recover bounded contiguous UTF-8 and ASCII-range UTF-16LE/BE text.

        This is heuristic positive evidence, NOT a binary-format parser. All
        callers retain the original opaque/unparseable gap regardless of result.
        """
        if not (self.vals or self.detector):
            return
        self.check()
        if len(data)>self.lim["forensic_part_bytes"]:
            self.event("gap","FORENSIC_PART_SIZE_LIMIT",loc); return
        if self.counts["forensic_bytes"]+len(data)>self.lim["forensic_total_bytes"]:
            self.event("gap","FORENSIC_TOTAL_SIZE_LIMIT",loc); return
        self.counts["forensic_bytes"]+=len(data)
        self.counts["forensic_members"]+=1
        def scan(value):
            self.check()
            if len(value)>self.lim["forensic_run_chars"]:
                self.event("gap","FORENSIC_RUN_SIZE_LIMIT",loc);return
            self.counts["forensic_strings"]+=1
            self.unit(value,loc,surface,True)
        # Replacement characters and controls delimit runs. UTF-8 supports
        # ordinary non-ASCII text without treating invalid byte sequences as text.
        for m in re.finditer(r"[^\x00-\x08\x0a-\x1f\x7f-\x9f\ufffd]{4,}",data.decode("utf-8","replace")):
            scan(m.group())
        # Search both alignments; a binary header may be odd-length.
        for pattern,codec in ((rb"(?:[\x20-\x7e\x09]\x00){4,}","utf-16-le"),
                              (rb"(?:\x00[\x20-\x7e\x09]){4,}","utf-16-be")):
            for m in re.finditer(pattern,data):
                scan(m.group().decode(codec))

    def encoded_payload(self,text,loc):
        """Inspect explicitly labelled standard Base64, without interpreting content."""
        self.check()
        if len(text)>self.lim["encoded_chars"]:
            self.event("gap","ENCODED_PAYLOAD_SIZE_LIMIT",loc);return
        compact=re.sub(r"[ \t\r\n]","",text)
        if not compact:
            return
        try:
            raw=base64.b64decode(compact,validate=True)
            if base64.b64encode(raw).decode("ascii")!=compact:
                raise ValueError()
        except (ValueError,binascii.Error):
            self.event("gap","ENCODED_PAYLOAD_INVALID_OR_UNSUPPORTED",loc);return
        if self.counts["decompressed_bytes"]+len(raw)>self.lim["total_bytes"]:
            raise _Stop("GLOBAL_DECOMPRESSED_LIMIT")
        self.counts["decompressed_bytes"]+=len(raw)
        self.counts["decoded_payloads"]+=1
        self.raw(raw,loc,"DECODED_PAYLOAD_RAW")
        self.forensic_strings(raw,loc,"DECODED_PAYLOAD_STRINGS")

    def xml(self,data,loc,as_nested,n):
        extras=[]
        xml_names=set()
        try:
            root=safe_parse(data,int(self.lim["xml_elements"])-self.counts["xml_elements"],extras,xml_names)
        except (UnsafeXML,ValueError,RecursionError,LookupError):
            self.raw(data,loc,"XML_RAW")
            self.forensic_strings(data,loc)
            self.event("gap","XML_REJECTED_OR_LIMIT",loc)
            return
        if n.endswith(".svg"):
            self.event("gap","SVG_ACTIVE_OR_EMBEDDED_CONTENT_UNCHECKED",loc)
        for kind, text in sorted(xml_names):
            self.unit(text, loc, "XML_QNAME" if kind == "qname" else "XML_NAMESPACE", True)
        for what,text in extras:
            self.counts["xml_elements"]+=1
            if self.counts["xml_elements"]>self.lim["xml_elements"]:raise _Stop("XML_ELEMENT_LIMIT")
            self.unit(text,loc,"XML_"+what.upper())
        for x in root.iter():
            self.check()
            self.counts["xml_elements"]+=1
            if self.counts["xml_elements"]>self.lim["xml_elements"]:
                raise _Stop("XML_ELEMENT_LIMIT")
            kind=_local(x.tag)
            self.unit(x.text or "",loc,"XML_TEXT",True)
            self.unit(x.tail or "",loc,"XML_TEXT",True)
            for k,v in x.attrib.items():
                self.unit(v,loc,"XML_ATTRIBUTE",True)
                if kind=="relationship" and _local(k)=="targetmode" and v.lower()=="external":
                    self.event("risk","EXTERNAL_RELATIONSHIP",loc)
            if kind in {"datamashup","binarydata","bindata"}:
                self.event("risk","ENCODED_XML_PAYLOAD",loc)
                self.event("gap","ENCODED_XML_PAYLOAD_SEMANTICS_UNCHECKED",loc)
                self.encoded_payload(x.text or "",loc)
            if kind=="relationship":
                attrs={_local(k):v for k,v in x.attrib.items()}
                typ=attrs.get("type","").lower()
                if "oleobject" in typ or "activex" in typ:
                    self.event("risk","OLE_OR_ACTIVEX_RELATIONSHIP",loc)
                if "vbaproject" in typ:
                    self.event("risk","MACRO_RELATIONSHIP",loc)
                if attrs.get("targetmode","").casefold()=="external":
                    self.event("gap","EXTERNAL_TARGET_CONTENT_NOT_FETCHED",loc)
            # concatenate only logical paragraph/shared/inline text runs, not arbitrary
            # unrelated cells; avoid O(n^2) joins by checking accepted shallow containers.
            if kind in {"p","si","is"}:
                # restrict traversal to descendants, no nested paragraph traversal for Word drawing anchors
                pieces=[]; chars=0
                for sub in x.iter():
                    self.counts["xml_join_nodes"]+=1
                    if self.counts["xml_join_nodes"]>2*self.lim["xml_elements"]:
                        raise _Stop("XML_JOIN_WORK_LIMIT")
                    if _local(sub.tag)=="t" and sub.text:
                        chars+=len(sub.text)
                        if chars>65536:
                            self.event("gap","RICH_TEXT_JOIN_LIMIT",loc);break
                        pieces.append(sub.text)
                else:
                    if len(pieces)>1:self.unit("".join(pieces),loc,"JOINED_TEXT",True)

    def png_metadata(self,data,loc):
        """Bound decoding of standard PNG textual metadata chunks."""
        pos=8; chunks=0
        def decompress(payload):
            cap=min(65536,self.lim["total_bytes"]-self.counts["decompressed_bytes"])
            if cap<=0:raise ValueError()
            d=zlib.decompressobj(); uncompressed=d.decompress(payload,cap+1)
            self.counts["decompressed_bytes"]+=len(uncompressed)
            if len(uncompressed)>cap or d.unconsumed_tail or d.unused_data or not d.eof:
                raise ValueError()
            return uncompressed
        while pos+12<=len(data):
            self.check(); chunks+=1
            if chunks>4096:
                self.event("gap","PNG_CHUNK_LIMIT",loc);return
            length,=struct.unpack_from(">I",data,pos); end=pos+12+length
            if end>len(data):
                self.event("gap","PNG_CHUNK_TRUNCATED",loc);return
            typ=data[pos+4:pos+8]; payload=data[pos+8:end-4]
            if typ in (b"tEXt",b"zTXt",b"iTXt"):
                crc,=struct.unpack_from(">I",data,end-4)
                if zlib.crc32(typ+payload)&0xffffffff!=crc:
                    self.event("gap","PNG_TEXT_CRC_BAD",loc);pos=end;continue
                try:
                    key,body=payload.split(b"\0",1)
                    self.unit(key.decode("latin1"),loc,"IMAGE_METADATA")
                    if typ==b"tEXt":
                        txt=body.decode("latin1")
                    elif typ==b"zTXt":
                        if not body or body[0]!=0:raise ValueError()
                        txt=decompress(body[1:]).decode("latin1")
                    else:
                        if len(body)<2 or body[0] not in (0,1) or body[1]!=0:raise ValueError()
                        flag=body[0]; lang,translation,text=body[2:].split(b"\0",2)
                        self.unit(lang.decode("ascii"),loc,"IMAGE_METADATA")
                        self.unit(translation.decode("utf8"),loc,"IMAGE_METADATA")
                        txt=(decompress(text) if flag else text).decode("utf8")
                    self.unit(txt,loc,"IMAGE_METADATA",True)
                except (ValueError,UnicodeError,zlib.error):
                    self.event("gap","PNG_TEXT_METADATA_UNREADABLE_OR_LIMIT",loc)
            elif typ==b"eXIf":
                self.event("gap","PNG_EXIF_NOT_DECODED",loc)
            if typ==b"IEND":return
            pos=end
        self.event("gap","PNG_STRUCTURE_INCOMPLETE",loc)

    def _eocd(self, src):
        """Bound central-directory entries and size before ZipFile allocates objects."""
        src.seek(0,2); size=src.tell(); src.seek(max(0,size-65557))
        tail=src.read(65557)
        pos=tail.rfind(b"PK\x05\x06")
        if pos<0 or len(tail)-pos<22:return None
        disk,cd_disk,local_n,n,cd_bytes,cd_offset,comment=struct.unpack_from("<4H2IH",tail,pos+4)
        if pos+22+comment!=len(tail) or disk or cd_disk or local_n!=n:
            return None
        if n==65535 or cd_bytes==0xffffffff or cd_offset==0xffffffff:
            return None # Zip64 and multidisk intentionally unsupported here
        eocd_abs=size-len(tail)+pos
        if cd_offset+cd_bytes!=eocd_abs:
            return None # reject padded/archive-prefix/ambiguous cases
        return n,cd_bytes

    def archive(self, src, loc, depth):
        self.check()
        if depth>self.lim["depth"]:
            self.event("gap","NESTED_DEPTH_LIMIT",loc);return
        self.counts["archives"]+=1
        if self.counts["archives"]>self.lim["archives"]:
            raise _Stop("ARCHIVE_COUNT_LIMIT")
        meta=self._eocd(src)
        if meta is None:
            self.event("gap","ZIP_DIRECTORY_UNSUPPORTED_OR_MALFORMED",loc);return
        n,sz=meta
        if n+self.counts["members"]>self.lim["members"] or sz>8<<20:
            raise _Stop("ZIP_DIRECTORY_LIMIT")
        try:
            with zipfile.ZipFile(src) as z:
                infos=z.infolist()
                if len(infos)!=n:
                    self.event("gap","ZIP_DIRECTORY_MISMATCH",loc);return
                names=[i.orig_filename for i in infos]
                keys=[n.encode("utf-8","surrogatepass").lower() for n in names]
                if len(keys)!=len(set(keys)) or any(
                    n.startswith("/") or "\\" in n or ":" in n or "\x00" in n or ".." in n.split("/") for n in names):
                    self.event("gap","ZIP_AMBIGUOUS_OR_UNSAFE_NAME",loc);return
                if depth and any(n.lower()=="xl/workbook.xml" for n in names):
                    self.event("gap","NESTED_SPREADSHEET_SEMANTIC_RULES_NOT_APPLIED",loc)
                if depth==0 and ("[Content_Types].xml" not in names or "xl/workbook.xml" not in names):
                    self.event("gap","ROOT_STANDARD_XLSX_LAYOUT_UNVERIFIED",loc)
                if z.comment:
                    self.raw(z.comment,loc,"ZIP_COMMENT")
                    self.unit(z.comment.decode("utf-8","replace"),loc,"ZIP_COMMENT",True)
                if depth:
                    self.event("risk","NESTED_ARCHIVE",loc)
                self.counts["members"]+=len(infos)
                for i,info in enumerate(infos,1):
                    self.check()
                    part=f"{loc}.{i}"
                    self.unit(info.orig_filename,part,"PART_NAME",True)
                    if info.comment:
                        self.raw(info.comment,part,"ZIP_COMMENT")
                        self.unit(info.comment.decode("utf-8","replace"),part,"ZIP_COMMENT",True)
                    if info.extra:
                        self.raw(info.extra,part,"ZIP_EXTRA")
                        self.event("gap","ZIP_EXTRA_FIELD_NOT_SEMANTICALLY_DECODED",part)
                    if info.is_dir():continue
                    nlow=info.filename.lower()
                    ext=nlow.rsplit(".",1)[-1]
                    for code,match in GROUPS:
                        if match(nlow):self.event("risk",code,part)
                    if info.flag_bits&1:
                        self.event("gap","ENCRYPTED_MEMBER",part);continue
                    if info.file_size>self.lim["member_bytes"] or (info.file_size>self.lim["ratio_floor"] and info.file_size>self.lim["ratio"]*max(1,info.compress_size)):
                        self.event("gap","MEMBER_SIZE_OR_RATIO_LIMIT",part);continue
                    cap=min(self.lim["member_bytes"],self.lim["total_bytes"]-self.counts["decompressed_bytes"])
                    if cap<info.file_size:
                        raise _Stop("GLOBAL_DECOMPRESSED_LIMIT")
                    data=bytearray()
                    try:
                        with z.open(info) as f:
                            while True:
                                self.check()
                                chunk=f.read(min(65536,cap-len(data)+1))
                                if not chunk:break
                                data.extend(chunk)
                                if len(data)>cap:raise _Stop("GLOBAL_DECOMPRESSED_LIMIT")
                    except (OSError,RuntimeError,zipfile.BadZipFile,NotImplementedError,zlib.error,EOFError):
                        self.counts["decompressed_bytes"]+=len(data)
                        self.event("gap","MEMBER_UNREADABLE",part);continue
                    self.counts["decompressed_bytes"]+=len(data)
                    data=bytes(data)
                    if data.startswith(ZIP):
                        self.archive(io.BytesIO(data),part,depth+1)
                        if ext=="xlsx" or ext=="xlsm":
                            self.event("gap","NESTED_SPREADSHEET_SEMANTIC_RULES_NOT_APPLIED",part)
                    elif ext in ZIP_EXT:
                        self.raw(data,part,"OPAQUE_RAW")
                        self.forensic_strings(data,part)
                        self.event("gap","NESTED_CONTAINER_NOT_READABLE_ZIP",part)
                    elif data.startswith(OLE):
                        self.raw(data,part,"OLE_RAW")
                        self.forensic_strings(data,part)
                        self.event("risk","OLE_COMPOUND_FILE",part)
                        self.event("gap","OLE_STREAMS_NOT_DECODED",part)
                    elif ext in XML_EXT:
                        self.xml(data,part,depth>0,nlow)
                    elif ext in TEXT_EXT:
                        # text extension is advisory, not proof of format; strict decode
                        try:
                            txt=data.decode("utf-16" if data.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig")
                        except UnicodeError:
                            self.raw(data,part,"OPAQUE_RAW")
                            self.forensic_strings(data,part)
                            self.event("gap","TEXT_DECODING_UNSUPPORTED",part)
                        else:
                            if "\x00" in txt:self.event("gap","TEXT_CONTAINER_AMBIGUOUS",part)
                            self.unit(txt,part,"TEXT",True)
                    elif ext in IMAGE_EXT or _image_kind(data):
                        self.raw(data,part,"IMAGE_RAW")
                        self.forensic_strings(data,part)
                        if _image_kind(data)=="PNG":self.png_metadata(data,part)
                        self.event("gap","IMAGE_METADATA_OR_OCR_CANNOT_PROVE_ABSENCE",part)
                        if self.ocr:
                            self.counts["image_attempts"]+=1
                            if self.counts["image_attempts"]>self.lim["images"]:
                                self.event("gap","OCR_IMAGE_COUNT_LIMIT",part);continue
                            kind=_image_kind(data)
                            if kind not in {"PNG","JPEG"}:
                                self.event("gap","OCR_FORMAT_UNSUPPORTED",part);continue
                            txt,why=_ocr(data,kind,self.lim)
                            if why:self.event("gap",why,part)
                            else:
                                self.counts["ocr_completed"]+=1
                                self.unit(txt,part,"OCR_TEXT",True)
                                if not txt.strip():self.event("gap","OCR_NO_TEXT_RETURNED",part)
                        else:self.event("gap","OCR_NOT_REQUESTED",part)
                    else:
                        self.raw(data,part,"OPAQUE_RAW")
                        self.forensic_strings(data,part)
                        self.event("gap","BINARY_FORMAT_NOT_SEMANTICALLY_DECODED",part)
        except (zipfile.BadZipFile,NotImplementedError,RuntimeError,OSError,UnicodeError,ValueError):
            self.event("gap","ZIP_UNREADABLE",loc)

    def run(self,path):
        stopped=None
        try:
            if not (self.vals or self.detector):
                self.event("gap","NO_MATCHER_CONFIGURED","0")
            # guard against unknown paths in exception messages; use open file and fstat
            fd=os.open(path,os.O_RDONLY|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_BINARY",0))
            with os.fdopen(fd,"rb") as f:
                before=os.fstat(f.fileno()); size=before.st_size
                if not stat.S_ISREG(before.st_mode):
                    self.event("gap","NONREGULAR_FILE","0")
                elif size>self.lim["file_bytes"]:
                    self.event("gap","FILE_SIZE_LIMIT","0")
                else:
                    head=f.read(8)
                    if head.startswith(OLE):
                        self.event("gap","OLE_ROOT_UNSUPPORTED","0")
                    elif not head.startswith(ZIP):
                        self.event("gap","NOT_ZIP_PACKAGE","0")
                    else:
                        self.archive(f,"0",0)
                after=os.fstat(f.fileno())
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                    self.event("gap","INPUT_CHANGED_DURING_SCAN","0")
        except _Stop as e: stopped=str(e)
        except (OSError,ValueError,UnicodeError,RecursionError):
            stopped="INPUT_UNREADABLE"
        coverage_incomplete=bool(stopped or self.gap_count)
        status=("MATCHES_FOUND" if self.match_parts else "INCOMPLETE" if coverage_incomplete
                else "RISKS_PRESENT" if self.risk_count else "NO_MATCHES_IN_SCOPE")
        return {"schema_version":1,"status":status,"release_blocked":bool(self.match_parts or coverage_incomplete or self.risk_count),
                "scope_incomplete":coverage_incomplete,"stop_reason":stopped,
                "match_locations":len(self.match_parts),"gap_count":self.gap_count,
                "risk_count":self.risk_count,"statistics":dict(sorted(self.counts.items())),
                "events":self.events,
                "scope":"structural inventory + generic known-value/callback text, raw-byte and bounded forensic string checks; no semantic proof of absence",
                "ocr_language":"eng" if self.ocr else None}

def inspect_opaque(path, values=(), detector=None, *, ocr=False, limits=None, detector_scope="all"):
    """Return redacted inspection report. Callback receives local strings only.

    Caller must keep real values private and provide a trusted *local* detector.
    No filenames/relationship targets, raw content or user-supplied IDs in report.
    """
    return Inspector(values,detector,ocr,limits,detector_scope).run(path)

def local_auto_detector(text):
    """Generic opaque text recognizer; do not interpret arbitrary numeric IDs."""
    from .discovery import recognize
    # Generic text lacks workbook schema context. Standalone eight-digit
    # business IDs can also be structural IDs/colors; require a text label.
    for kind, _value in recognize(text):
        if kind == "tw_business_id_candidate" and not re.search(r"(?:統[一編]|\b(?:business\s+id|tax\s+id|ubn)\b)", text, re.I):
            continue
        return True
    return False

class _PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2,'invalid argument(s); use --help\n')

def main():
    p=_PrivateParser(description="Bounded offline OOXML opaque-surface inventory (redacted report)")
    p.add_argument("file");p.add_argument("--values")
    p.add_argument("--ocr",action="store_true")
    p.add_argument("--auto",action="store_true", help="local generic text candidates; not schema-aware PII proof")
    a=p.parse_args()
    try:
        report=inspect_opaque(a.file,load_values(a.values) if a.values else (),detector=local_auto_detector if a.auto else None,ocr=a.ocr)
    except Exception:
        print(json.dumps({"status":"INCOMPLETE","release_blocked":True,"reason":"INVALID_INPUT_OR_CONFIG"}))
        return 2
    print(json.dumps(report,sort_keys=True))
    return 1 if report["status"]=="MATCHES_FOUND" else 2 if report["release_blocked"] else 0

if __name__=="__main__":
    raise SystemExit(main())
