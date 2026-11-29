"""Pressure admission and recovery within the disposable nested Pilot VM."""
import os, subprocess
from pathlib import Path
os.environ['PILOT_REUSE_ORDINARY']='1'
source=(Path(__file__).parent/'overcommit-acceptance.py').read_text()
exec(source.split("\ntry:\n    record('baseline'")[0])
assert PREVIOUS.get('status')=='passed','density test must pass first'
RECEIPT=WORK/'overcommit-pressure.json'
RESULT={'status':'running','checks':{},'sandbox_ids':[]}
filler=None

def node_metrics():
    req=urllib.request.Request('http://127.0.0.1:3000/nodes',headers={'X-Admin-Token':(WORK/'admin.key').read_text().strip()})
    with urllib.request.urlopen(req,timeout=10) as r:rows=json.load(r)
    assert len(rows)==1, len(rows)
    return rows[0]['metrics']

try:
    for _ in range(60):
        try:
            initial=node_metrics()
            if initial['allocatedMemoryBytes']==0 and initial['memoryUsedBytes']>0:break
        except AssertionError:pass
        time.sleep(1)
    else:raise TimeoutError('isolated node did not become idle and observable')
    code,first=create();assert code==201,(code,first.get('message'))
    RESULT['sandbox_ids'].append(first['sandboxID']);record('existing',inspect(first))
    fields={k:int(v) for k,v in re.findall(r'^(MemTotal|MemAvailable|MemFree|Buffers|Cached|SReclaimable):\s+(\d+)',Path('/proc/meminfo').read_text(),re.M)}
    used=fields['MemTotal']-sum(fields[k] for k in ['MemFree','Buffers','Cached','SReclaimable'])
    amount=min(int(fields['MemTotal']*.82-used),fields['MemAvailable']-1536*1024)*1024
    assert 4*1024**3 < amount < 10*1024**3, amount
    code='import sys,time; m=bytearray(int(sys.argv[1])); print("READY",flush=True); time.sleep(120)'
    filler=subprocess.Popen(['python3','-c',code,str(amount)],stdout=subprocess.PIPE,text=True)
    assert filler.stdout.readline().strip()=='READY'
    for _ in range(35):
        m=node_metrics()
        if m['memoryUsedBytes'] >= m['memoryTotalBytes']*.75:break
        time.sleep(2)
    else:raise TimeoutError('reported resident pressure did not reach guard')
    record('resident_pressure',{'allocated_filler_bytes':amount,'observed_used_bytes':m['memoryUsedBytes'],'total_bytes':m['memoryTotalBytes'],'sandbox_declared_bytes':m['allocatedMemoryBytes']})
    status,obj=create()
    if status==201:RESULT['sandbox_ids'].append(obj['sandboxID'])
    record('pressure_refusal',{'http':status,'error_code':obj.get('error_code'),'message':obj.get('message')})
    assert status==503 and obj.get('error_code')=='sandbox_capacity_unavailable',(status,obj.get('message'))
    record('existing_survived',inspect(first))
    filler.terminate();filler.wait(timeout=10);filler=None
    for _ in range(35):
        m=node_metrics()
        if m['memoryUsedBytes'] < m['memoryTotalBytes']*.75:break
        time.sleep(2)
    else:raise TimeoutError('physical pressure did not clear')
    status,second=create();assert status==201,(status,second.get('message'))
    RESULT['sandbox_ids'].append(second['sandboxID']);record('admission_recovered',inspect(second))
    RESULT['status']='passed'
except Exception as e:
    RESULT['status']='failed';RESULT['error']=str(e);raise
finally:
    if filler is not None:
        filler.terminate();filler.wait(timeout=10)
    RESULT['cleanup']=[{'sandbox_id':sid,'http':api('/sandboxes/'+sid,'DELETE')[0]} for sid in RESULT['sandbox_ids']]
    RECEIPT.write_text(json.dumps(RESULT,indent=2)+'\n');print('FINAL',RESULT['status'],flush=True)
