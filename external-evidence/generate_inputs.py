from pathlib import Path
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
vals={k:f'LB-SYNTH-{k.upper()}-ONLY' for k in ('visible','hidden_sheet','hidden_row','comment','metadata','defined_name','formula')}
Path('inputs').mkdir(exist_ok=True)
for k,value in vals.items():
 w=Workbook();s=w.active;s.title='Visible';s['A1']='Benign control';s['A2']=42
 if k=='visible':s['B2']=value
 elif k=='hidden_sheet':h=w.create_sheet('Hidden');h.sheet_state='hidden';h['A1']=value
 elif k=='hidden_row':s['B3']=value;s.row_dimensions[3].hidden=True
 elif k=='comment':s['B2']='Public';s['B2'].comment=Comment(value,'Synthetic author')
 elif k=='metadata':w.properties.title=value
 elif k=='defined_name':w.defined_names.add(DefinedName('SyntheticName',attr_text=f'"{value}"'))
 elif k=='formula':s['B2']=f'="{value}"'
 w.save(Path('inputs')/(k+'.xlsx'))
w=Workbook();w.active['A1']='Benign control';w.active['A2']=42;w.save('inputs/control.xlsx')
