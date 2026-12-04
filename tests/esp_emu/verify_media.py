"""Independent read-only extraction from stopped simulator SD images.
No host image/report parser imports. Bridge event counts are not independent.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def receipt_files(result, receipt, *, mcopy='mcopy', expected_efi=None):
    r=Path(result); g=receipt['generation']; step=receipt['step']; nonce=receipt['nonce']
    if not (type(g) is int and 0<g<=0xfffffff and len(nonce)==32 and all(c in '0123456789abcdef' for c in nonce)):
        raise ValueError('invalid receipt identity')
    row={'generation':g}
    env=dict(os.environ,MTOOLSRC='/dev/null',LC_ALL='C')
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        def extract(img,name,dst):
            subprocess.run([mcopy,'-i',str(img),'::/'+name,str(dst)],check=True,timeout=30,env=env)
            return dst.read_bytes()
        for prefix,key in [('I','input'),('O','output')]:
            f=d/f'{prefix}{g:07x}.IMG'
            subprocess.run([mcopy,'-i',str(r/'sd.img'),'::/LABKVM/'+f.name,str(f)],check=True,timeout=30,env=env)
            expected=receipt[key+'_sha256']
            assert sha(f)==sha(r/'session'/receipt[key])==expected, (g,key)
            row[key+'_sha256']=expected
            assert extract(f,'NONCE.TXT',d/(prefix+'-nonce'))==nonce.encode('ascii')+b'\n'
            if key=='input' and expected_efi:
                for name,path in expected_efi.items():
                    assert extract(f,name,d/('input-'+name))==Path(path).read_bytes(),name
            if key=='output':
                report=extract(f,'REPORT.TXT',d/'report')
                assert report==b'LABKVM-PROBE/1\nnonce='+nonce.encode('ascii')+b'\nstatus=ok\n'
                assert hashlib.sha256(report).hexdigest()==receipt['report_sha256']
                data=extract(f,'RESULT.TXT',d/'result')
                host=r/'session'/f'artifacts-{step:02d}'/'RESULT.TXT'
                assert data==host.read_bytes()
                artifact=next(x for x in receipt['artifacts'] if x['name']=='RESULT.TXT')
                assert hashlib.sha256(data).hexdigest()==artifact['sha256']
                row['result_sha256']=artifact['sha256']
    return row,data
