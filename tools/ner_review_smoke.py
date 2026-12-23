"""Optional local-model smoke; only synthetic texts, aggregate labels, no model download."""
from leakbench.ner_review import _load_model, LABELS
from leakbench.discovery import recognize
import json, sys, time
events=[]
def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn'):
        events.append(event)
        raise RuntimeError('network/process audit blocked')
sys.addaudithook(audit)
samples=[
 ('person','Avery Fiction signed the report.'),
 ('person','The review was completed by Morgan Sample.'),
 ('person','Rowan Example will attend the meeting.'),
 ('person','Please contact Jordan Placeholder.'),
 ('person','The recipient is Taylor Mock.'),
 ('location','Ship the parcel to London.'),
 ('location','The test mailing address is 123 Imaginary Lane, Bristol.'),
 ('location','The test customer lives in Seattle, Washington.'),
 ('negative','Quarterly report for device ABC-123.'),
 ('negative','A batch of five neutral records.'),
 ('negative','Blue Widget is an invented product name.'),
 ('nonenglish_person','虛構測試姓名 林範例'),
]
t=time.monotonic();model=_load_model();loaded=round((time.monotonic()-t)*1000,2);startup_events=list(events)
t=time.monotonic();rows=[]
for idx,((expected,s),doc) in enumerate(zip(samples,model.pipe([s for _,s in samples],batch_size=16)),1):
    rows.append({'case':idx,'expected':expected,'ner_labels':[LABELS[e.label_] for e in doc.ents if e.label_ in LABELS],'deterministic_hit':bool(list(recognize(s)))})
print(json.dumps({'cases':rows,'model_load_ms':loaded,'inference_ms':round((time.monotonic()-t)*1000,2),'network_process_events_at_startup':startup_events,'network_process_events_during_inference':events[len(startup_events):]},indent=2))
