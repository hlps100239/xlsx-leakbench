"""Synthetic risk-layer probes; independent of candidate implementation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from openpyxl import Workbook
from openpyxl.styles import Font
import json,hashlib,shutil,sys
root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=False)
KNOWN='QA-private-'+'sentinel-5729'
LABEL='QA-private-'+'label-8240'
FILE='QA-private-'+'filename-8831'
SHEET='QA-private-'+'sheet-3910'
EMAIL='risk-test'+'@example.invalid'
PASSWORD='risk-password-'+'not-real'
# Synthetic, checksum-valid Taiwan format; never associate with actual identity.
def id_value():
 from string import ascii_letters
 a='A12345678'
 # A=10: 1*1+0*9, 1..8 weights 8..1
 return a+str(-(1+sum(v*w for v,w in zip(range(1,9),range(8,0,-1))))%10)
valid=id_value();invalid=valid[:-1]+str((int(valid[-1])+1)%10)
def workbook(name, cells, **kw):
 w=Workbook();s=w.active;s.title=kw.get('sheet','Sheet1')
 for position,value in cells.items():s[position]=value
 if kw.get('color'):s['A1'].font=Font(color='FF123456')
 if kw.get('hidden'):
  h=w.create_sheet(SHEET);h.sheet_state='veryHidden';h['A1']=KNOWN
 p=root/name;w.save(p);return p
def add_binary(inp,out):
 with ZipFile(inp) as zi,ZipFile(out,'w') as zo:
  for i in zi.infolist():zo.writestr(i,zi.read(i.filename))
  zo.writestr('xl/embeddings/unknown.bin',b'\x00\x81'+KNOWN.encode()+b'\x97\x00')
workbook('R01-clean.xlsx',{'A1':'ordinary control','A2':'device ABC-123'},color=True)
workbook('R02-exact.xlsx',{'A1':KNOWN},sheet=SHEET)
workbook('R03-exact-repeat.xlsx',{'A1':KNOWN,'B1':KNOWN,'C1':KNOWN},hidden=True)
workbook('R04-real-format.xlsx',{'A1':valid})
workbook('R05-invalid-format.xlsx',{'A1':invalid,'A2':'AB12345678X','A3':'ordinary SKU-0001'},color=True)
workbook('R06-strong-format.xlsx',{'A1':EMAIL})
workbook('R07-secret.xlsx',{'A1':'password: '+PASSWORD})
workbook('R08-ambiguous.xlsx',{'A1':'Name','B1':'Account','C1':'Address','A2':'QA mock name','B2':'mock login','C2':'Mock City'})
workbook('R09-context.xlsx',{'A1':'full name: Rowan Example; mailing address: 12 Imaginary Street'})
workbook('R10-ner-only.xlsx',{'A1':'Rowan Example will attend the meeting.'})
p=workbook('R11-opaque-anchor.xlsx',{'A1':'ordinary control'})
add_binary(p,root/'R11-opaque.xlsx')
p=workbook('R12-mixed-anchor.xlsx',{'A1':KNOWN,'A2':'password: '+PASSWORD})
add_binary(p,root/'R12-mixed.xlsx')
(root/'R13-malformed.xlsx').write_bytes(b'not an xlsx'+KNOWN.encode())
(root/'R14-ole.xlsx').write_bytes(bytes.fromhex('d0cf11e0a1b11ae1')+b'\0'*100)
p=workbook('R15-injection-'+FILE+'.xlsx',{'A1':KNOWN},sheet=SHEET)
(root/'values.json').write_text(json.dumps({'values':[{'id':'SYNTHETIC001','value':KNOWN}]}))
(root/'hostile-label-values.json').write_text(json.dumps({'values':[{'id':LABEL,'value':KNOWN}]}))
manifest={}
for p in sorted(root.glob('*.xlsx')):
 if '-anchor' not in p.name:manifest[p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
