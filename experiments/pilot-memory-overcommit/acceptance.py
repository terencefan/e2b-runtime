"""Bounded, isolated Pilot acceptance. Uses no production credentials or data."""
import base64, concurrent.futures, json, os, re, shlex, struct, time
import urllib.error, urllib.request, urllib.parse
from pathlib import Path

WORK = Path('/opt/e2b-memory-pilot')
KEY = (WORK/'team.key').read_text().strip()
RESULT = {'status':'running','checks':{},'sandbox_ids':[]}
RECEIPT = WORK/'overcommit-acceptance.json'
PREVIOUS = json.loads(RECEIPT.read_text()) if os.getenv('PILOT_REUSE_ORDINARY') == '1' and RECEIPT.exists() else {}
TEMPLATE = PREVIOUS.get('checks',{}).get('template',{}).get('name') or 'ordinary-4g-2x-' + str(int(time.time()))

def record(name, value):
    RESULT['checks'][name]=value
    RECEIPT.write_text(json.dumps(RESULT,indent=2)+'\n')
    print(name,json.dumps(value),flush=True)

def api(path,method='GET',body=None):
    req=urllib.request.Request('http://127.0.0.1:3000'+path,method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'X-API-Key':KEY,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=90) as r:
            raw=r.read();return r.status,json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code,json.loads(e.read())

def envd(sandbox,path,body=None,stream=False):
    h={'E2b-Sandbox-Id':sandbox['sandboxID'],'E2b-Sandbox-Port':'49983',
       'X-Access-Token':sandbox['envdAccessToken']}
    if stream:h.update({'Content-Type':'application/connect+json','Connect-Protocol-Version':'1','Authorization':'Basic '+base64.b64encode(b'root:').decode()})
    return urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:3002'+path,
        data=body,headers=h,method='POST' if body is not None else 'GET'),timeout=40)

def read_file(sandbox,path):
    with envd(sandbox,'/files?path='+urllib.parse.quote(path,safe='')) as r:return r.read()

def inspect(sandbox):
    code,obj=api('/sandboxes/'+sandbox['sandboxID']);assert code==200 and obj['memoryMB']==4096,(code,obj.get('memoryMB'))
    mem=read_file(sandbox,'/proc/meminfo').decode()
    total=int(re.search(r'^MemTotal:\s+(\d+)',mem,re.M)[1]);assert 3900000<total<4194304,total
    return {'sandbox_id':sandbox['sandboxID'],'api_mib':obj['memoryMB'],'guest_memtotal_kib':total}

def start_worker(sandbox):
    worker='''import mmap,os,time,json,struct
from pathlib import Path
size=2*1024**3
m=mmap.mmap(-1,size)
salt=os.getpid()
for i in range(0,size,4096): m[i:i+8]=struct.pack('Q',i^salt)
p=Path('/tmp/overcommit-workset.json')
end=time.monotonic()+900
while time.monotonic()<end:
 if Path('/tmp/overcommit-release').exists():
  m.close()
  p.write_text(json.dumps({'bytes':0,'released':True,'pid':os.getpid(),'utc':time.time()}))
  while time.monotonic()<end: time.sleep(5)
  break
 for i in range(0,size,4096):
  assert m[i:i+8]==struct.pack('Q',i^salt)
 p.write_text(json.dumps({'bytes':size,'verified':True,'pid':os.getpid(),'utc':time.time()}))
 time.sleep(5)
'''
    cmd='exec python3 -c '+shlex.quote(worker)
    payload=json.dumps({'process':{'cmd':'/bin/sh','args':['-lc',cmd]},'stdin':False}).encode()
    frame=b'\0'+struct.pack('>I',len(payload))+payload
    with envd(sandbox,'/process.Process/Start',frame,True) as r:
        head=r.read(5);assert len(head)==5,head
        msg=json.loads(r.read(struct.unpack('>I',head[1:])[0]));assert msg.get('event',{}).get('start'),msg
        return msg['event']['start']['pid']

def host_memory():
    fields=dict(re.findall(r'^(MemTotal|MemAvailable|HugePages_Total|HugePages_Rsvd|SwapTotal|SwapFree|Shmem):\s+(\d+)',Path('/proc/meminfo').read_text(),re.M))
    pss=0;rss=0;count=0
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            if (proc/'comm').read_text().strip()!='firecracker':continue
            txt=(proc/'smaps_rollup').read_text();pss+=int(re.search(r'^Pss:\s+(\d+)',txt,re.M)[1]);rss+=int(re.search(r'^Rss:\s+(\d+)',txt,re.M)[1]);count+=1
        except (FileNotFoundError,PermissionError,ProcessLookupError):pass
    return {'kernel':{n:Path(path).read_text().strip() for n,path in [('ksm_run','/sys/kernel/mm/ksm/run'),('overcommit_memory','/proc/sys/vm/overcommit_memory')] if Path(path).exists()},'meminfo':fields,'firecracker_count':count,'firecracker_pss_kib':pss,'firecracker_rss_kib':rss}

def node_metrics():
    req=urllib.request.Request('http://127.0.0.1:3000/nodes',headers={'X-Admin-Token':(WORK/'admin.key').read_text().strip()})
    with urllib.request.urlopen(req,timeout=10) as r:rows=json.load(r)
    assert len(rows)==1,len(rows)
    return rows[0]['metrics']

def create():
    return api('/sandboxes','POST',{'templateID':TEMPLATE,'timeout':1200,'allow_internet_access':False})

def delete(sandbox):
    code,_=api('/sandboxes/'+sandbox['sandboxID'],'DELETE');assert code in (204,404),code

try:
    record('baseline',host_memory())
    if PREVIOUS.get('checks',{}).get('build_ready'):
        record('template',PREVIOUS['checks']['template'])
    else:
        code,obj=api('/v3/templates','POST',{'name':TEMPLATE,'cpuCount':2,'memoryMB':4096});assert code in (201,202),(code,obj)
        tid,bid=obj['templateID'],obj['buildID'];record('template',{'name':TEMPLATE,'template_id':tid,'build_id':bid})
        idx=json.loads((WORK/'provisioned-oci/index.json').read_text())
        image='127.0.0.1:5101/base@'+idx['manifests'][0]['digest']
        code,obj=api('/v2/templates/'+tid+'/builds/'+bid,'POST',{'fromImage':image,'steps':[]});assert code==202,(code,obj)
        for _ in range(360):
            code,obj=api('/templates/'+tid+'/builds/'+bid+'/status?limit=0');assert code==200,code
            if obj['status']=='ready':break
            assert obj['status'] not in ('error','failed'),obj.get('reason')
            time.sleep(2)
        else:raise TimeoutError('template build timeout')
    record('build_ready',True)
    # This local fixture combines builder and orchestrator. A ready build
    # can still be tearing its 4GiB build VM down; it must not occupy a
    # fifth declaration slot during the density test.
    for _ in range(60):
        metrics=node_metrics()
        if metrics['allocatedMemoryBytes']==0:break
        time.sleep(1)
    else:raise TimeoutError('builder allocation did not drain from node accounting')
    record('post_build_node',metrics)
    live=[]
    for i in range(4):
        code,sandbox=create();assert code==201,(code,sandbox.get('message'))
        live.append(sandbox);RESULT['sandbox_ids'].append(sandbox['sandboxID'])
        record('guest_'+str(i+1),inspect(sandbox))
        record('placement_'+str(i+1),node_metrics())
    record('four_running',host_memory())
    code,obj=create()
    if code==201:RESULT['sandbox_ids'].append(obj['sandboxID'])
    record('fifth_refusal',{'http':code,'error_code':obj.get('error_code'),'message':obj.get('message')})
    assert code==503 and obj.get('error_code')=='sandbox_capacity_unavailable',(code,obj.get('message'))
    record('workers_started',[{'sandbox_id':s['sandboxID'],'pid':start_worker(s)} for s in live])
    for _ in range(300):
        results=[]
        try:
            for s in live:
                v=json.loads(read_file(s,'/tmp/overcommit-workset.json'));assert v['bytes']==2*1024**3 and v['verified'];results.append(v)
            if len(results)==4:break
        except (urllib.error.HTTPError,AssertionError):pass
        time.sleep(2)
    else:raise TimeoutError('four 2GiB working sets did not become ready')
    record('half_worksets',{'workers':results,'host':host_memory(),'declared_gib':16,'sandbox_budget_gib':8,'ratio':2})
    time.sleep(30)
    for s in live:
        assert time.time()-json.loads(read_file(s,'/tmp/overcommit-workset.json'))['utc']<20
        inspect(s)
    record('steady_worksets',host_memory())
    # Free three guests before pause/resume, so snapshot working-set/cache
    # overhead is measured separately from the density result.
    for s in live[1:]:delete(s)
    time.sleep(5)
    first=live[0];before=json.loads(read_file(first,'/tmp/overcommit-workset.json'))
    code,obj=api('/sandboxes/'+first['sandboxID']+'/pause','POST',{'requireHealthyGuest':True});assert code==204,(code,obj.get('message'))
    # Deletion and pause deliberately keep conservative node accounting
    # until the next real discovery sample. Wait only on capacity refusal.
    for _ in range(30):
        code,resumed=api('/sandboxes/'+first['sandboxID']+'/resume','POST',{'timeout':600})
        if code==201:break
        assert code==503 and resumed.get('error_code')=='sandbox_capacity_unavailable',(code,resumed.get('message'))
        time.sleep(2)
    else:raise TimeoutError('node capacity sample did not clear after releasing three guests')
    record('resume',inspect(resumed))
    for _ in range(180):
        after=json.loads(read_file(resumed,'/tmp/overcommit-workset.json'))
        if after['utc']>before['utc']:break
        time.sleep(2)
    assert after['verified'] and after['pid']==before['pid'] and after['utc']>before['utc'],after
    record('resume_workset_preserved',{'pid':after['pid'],'bytes':after['bytes'],'verified':after['verified']})
    if os.getenv('PILOT_VERIFY_RECLAIM') == '1':
        before_release=host_memory()
        boundary='e2b-reclaim-boundary'
        payload=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="release"\r\nContent-Type: application/octet-stream\r\n\r\nrelease\r\n--{boundary}--\r\n').encode()
        headers={'E2b-Sandbox-Id':resumed['sandboxID'],'E2b-Sandbox-Port':'49983','X-Access-Token':resumed['envdAccessToken'],'Content-Type':'multipart/form-data; boundary='+boundary}
        with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:3002/files?path=%2Ftmp%2Fovercommit-release',data=payload,headers=headers),timeout=20) as r:assert r.status in (200,201,204)
        for _ in range(60):
            status=json.loads(read_file(resumed,'/tmp/overcommit-workset.json'))
            current=host_memory()
            if status.get('released') and before_release['firecracker_pss_kib']-current['firecracker_pss_kib'] > 1024*1024 and int(current['meminfo']['MemAvailable'])-int(before_release['meminfo']['MemAvailable']) > 1024*1024:break
            time.sleep(2)
        else:raise TimeoutError('guest free pages did not reclaim at least 1GiB of host PSS and actual available physical RAM')
        record('free_pages_reclaimed',{'before':before_release,'after':current,'guest':status,'still_running':inspect(resumed)})

    RESULT['status']='passed'
except Exception as e:
    RESULT['status']='failed';RESULT['error']=str(e);raise
finally:
    cleanup=[]
    for sid in RESULT['sandbox_ids']:
        try:cleanup.append({'sandbox_id':sid,'http':api('/sandboxes/'+sid,'DELETE')[0]})
        except Exception as e:cleanup.append({'sandbox_id':sid,'error':str(e)})
    RESULT['cleanup']=cleanup;RECEIPT.write_text(json.dumps(RESULT,indent=2)+'\n');print('FINAL',RESULT['status'],flush=True)
