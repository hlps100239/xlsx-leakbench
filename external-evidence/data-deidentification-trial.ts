import { JSDOM } from 'jsdom';
import fs from 'node:fs/promises';
import { parseXlsx, generateXlsx } from './src/formats/xlsx.ts';
const dom = new JSDOM('');
Object.assign(globalThis,{DOMParser:dom.window.DOMParser,XMLSerializer:dom.window.XMLSerializer});
for (const name of ['comment','control','defined_name','formula','hidden_row','hidden_sheet','metadata','visible']) {
 const fn=name+'.xlsx', raw=await fs.readFile('/inputs/'+fn);
 const file=new File([raw],fn,{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
 const marker='LB-SYNTH-'+name.toUpperCase()+'-ONLY';
 try {
 const doc=await parseXlsx(file);
 const edits=[];let hit=doc.text.indexOf(marker);
 while(hit!==-1){edits.push({start:hit,end:hit+marker.length,replacement:'[REDACTED]'});hit=doc.text.indexOf(marker,hit+marker.length);}
 const blob=await generateXlsx(doc,edits);
 await fs.writeFile('/outputs/'+fn,Buffer.from(await blob.arrayBuffer()),{flag:'wx'});
 console.log(JSON.stringify({fixture:name,exposed_to_manual_text_edit:edits.length,output:true}));
 } catch(e){console.log(JSON.stringify({fixture:name,output:false,error:e instanceof Error ? e.name : 'unknown'}));}
}
