"""Fetch official English spaCy model and verify pinned hash."""
import urllib.request,hashlib,pathlib,zipfile,json
root=pathlib.Path(__file__).resolve().parents[1]
lock=json.loads((root/"english-model-lock.json").read_text())
req=urllib.request.Request(lock["url"],headers={"User-Agent":"public-model-research"})
with urllib.request.urlopen(req,timeout=80) as r:b=r.read()
assert hashlib.sha256(b).hexdigest()==lock["sha256"]
p=root/"wheels"/lock["url"].split("/")[-1];p.write_bytes(b)
with zipfile.ZipFile(p) as z:
 for n in z.namelist():assert not pathlib.PurePosixPath(n).is_absolute() and ".." not in pathlib.PurePosixPath(n).parts
 z.extractall(root/"deps")
print("Official English small-model release SHA-256 verified")
