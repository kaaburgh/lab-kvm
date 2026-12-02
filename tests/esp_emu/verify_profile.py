import subprocess,json,hashlib,tempfile,sys
from pathlib import Path
w=Path.cwd()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for tag in sys.argv[1:]:
 for r in sorted((w/'results'/tag).glob('i*')):
  state=json.loads((r/'session/state.json').read_text());v=state['receipts'][0];assert state['phase']=='complete';d={}
  with tempfile.TemporaryDirectory() as td:
   for p,key in [('I','input'),('O','output')]:
    dst=Path(td)/p;subprocess.run(['mcopy','-i',r/'sd.img','::LABKVM/'+p+'0000001.IMG',dst],check=True);assert sha(dst)==sha(r/'session'/v[key])==v[key+'_sha256'];d[key]=sha(dst)
  (r/'offline-verified.json').write_text(json.dumps(d,indent=2));print(r.name,d)
