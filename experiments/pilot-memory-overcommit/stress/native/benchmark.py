"""Bounded, isolated Pilot acceptance. Uses no production credentials or data."""
import base64, concurrent.futures, json, os, re, shlex, struct, time, threading
import urllib.error, urllib.request, urllib.parse
from pathlib import Path

WORK = Path('/opt/e2b-pilot-native-pressure')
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
    order=int(read_file(sandbox,'/sys/module/page_reporting/parameters/page_reporting_order').decode().strip());assert order==0,order
    return {'sandbox_id':sandbox['sandboxID'],'api_mib':obj['memoryMB'],'guest_memtotal_kib':total,'guest_page_reporting_order':order}

def start_worker(sandbox):
    worker=(WORK/'worker.py').read_text()
    payload=json.dumps({'process':{'cmd':'/bin/sh','args':['-lc','exec python3 -c '+shlex.quote(worker)]},'stdin':False}).encode()
    with envd(sandbox,'/process.Process/Start',b'\0'+struct.pack('>I',len(payload))+payload,True) as r:
        head=r.read(5);assert len(head)==5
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
    return api('/sandboxes','POST',{'templateID':TEMPLATE,'timeout':10800,'allow_internet_access':False})

def delete(sandbox):
    code,_=api('/sandboxes/'+sandbox['sandboxID'],'DELETE');assert code in (204,404),code

def parallel(fn,items,workers=8):
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:return list(pool.map(fn,items))

def state(s):return json.loads(read_file(s,'/tmp/pilot-memory-state.json'))
def check_states(items,target=2048,generation='initial'):
    rows=parallel(state,items)
    for row in rows:
        assert not row.get('error'),row
        assert row.get('verified') and row.get('held_mib')==target and row.get('generation')==generation,row
        assert time.time()-row['unix']<45,row
    return rows

def wait_states(items,target=2048,generation='initial',seconds=1800):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if (WORK/'ABORT.json').exists():raise RuntimeError('host safety guard aborted test')
        try:return check_states(items,target,generation)
        except (urllib.error.HTTPError,AssertionError,json.JSONDecodeError,TimeoutError):time.sleep(10)
    raise TimeoutError('working sets failed to verify within deadline')

def control(s,target,generation):
    boundary='pilot-native-generation'
    content=json.dumps({'mib':target,'generation':generation})
    data=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="control.json"\r\nContent-Type: application/json\r\n\r\n{content}\r\n--{boundary}--\r\n').encode()
    h={'E2b-Sandbox-Id':s['sandboxID'],'E2b-Sandbox-Port':'49983','X-Access-Token':s['envdAccessToken'],'Content-Type':'multipart/form-data; boundary='+boundary}
    with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:3002/files?path=%2Ftmp%2Fpilot-memory-control.json',data=data,headers=h),timeout=30) as r:assert r.status in (200,201,204)

live=[];owned=[];ownership_lock=threading.Lock()
try:
    record('target',{'count':228,'guest_mib':4096,'working_set_mib':2048,'budget_gib':456,'hold_seconds':1800})
    record('baseline',host_memory())
    code,obj=api('/v3/templates','POST',{'name':TEMPLATE,'cpuCount':2,'memoryMB':4096});assert code in (201,202),(code,obj)
    tid,bid=obj['templateID'],obj['buildID'];record('template',{'name':TEMPLATE,'template_id':tid,'build_id':bid})
    idx=json.loads((WORK/'provisioned-oci/index.json').read_text())
    code,obj=api('/v2/templates/'+tid+'/builds/'+bid,'POST',{'fromImage':'127.0.0.1:5101/base@'+idx['manifests'][0]['digest'],'steps':[]});assert code==202,(code,obj)
    for _ in range(450):
        code,obj=api('/templates/'+tid+'/builds/'+bid+'/status?limit=0');assert code==200
        if obj['status']=='ready':break
        assert obj['status'] not in ('error','failed'),obj.get('reason')
        time.sleep(2)
    else:raise TimeoutError('build timeout')
    for _ in range(90):
        if node_metrics()['allocatedMemoryBytes']==0:break
        time.sleep(2)
    else:raise TimeoutError('builder allocation did not drain')
    attempts=[]
    def create_one(_):
        for attempt in range(20):
            begin=time.monotonic();code,obj=create()
            attempts.append({'http':code,'latency_s':round(time.monotonic()-begin,3),'attempt':attempt,'error_code':obj.get('error_code')})
            if code==201:
                with ownership_lock:
                    owned.append(obj)
                    private=WORK/'owned-sandboxes-private.json';private.write_text(json.dumps(owned));private.chmod(0o600)
                return obj
            assert code==503 and obj.get('error_code')=='sandbox_capacity_unavailable',(code,obj.get('message'))
            time.sleep(3)
        raise RuntimeError('creation refused persistently')
    for limit in range(8,229,8):
        batch=parallel(create_one,range(min(8,228-len(live))))
        live.extend(batch)
        secret=WORK/'owned-sandboxes-private.json';secret.write_text(json.dumps(live));secret.chmod(0o600)
        RESULT['sandbox_ids']=[s['sandboxID'] for s in live]
        guests=parallel(inspect,batch)
        record('empty_progress',{'count':len(live),'last_guests':guests,'host':host_memory()})
    if len(live)<228:
        batch=parallel(create_one,range(228-len(live)));live.extend(batch)
        secret.write_text(json.dumps(live));secret.chmod(0o600)
        RESULT['sandbox_ids']=[s['sandboxID'] for s in live];parallel(inspect,batch)
    assert len(live)==228
    record('creation_attempts',attempts)
    record('all_228_empty',{'host':host_memory(),'node':node_metrics()})
    code,obj=create()
    if code==201:live.append(obj);owned.append(obj);RESULT['sandbox_ids'].append(obj['sandboxID'])
    record('sandbox_229',{'http':code,'error_code':obj.get('error_code'),'message':obj.get('message')})
    assert code==503 and obj.get('error_code')=='sandbox_capacity_unavailable'
    previous=0
    for limit in [48,96,144,192,216,228]:
        parallel(start_worker,live[previous:limit]);wait_states(live[:limit])
        record('working_set_ramp_'+str(limit),{'count':limit,'host':host_memory(),'node':node_metrics()})
        previous=limit
    start=time.monotonic();record('hold_started',{'unix':time.time(),'host':host_memory()})
    while time.monotonic()-start<1800:
        rows=check_states(live)
        record('hold_progress',{'elapsed_seconds':round(time.monotonic()-start),'verified_count':len(rows),'host':host_memory()})
        time.sleep(20)
    parallel(inspect,live)
    record('hold_completed',{'elapsed_seconds':round(time.monotonic()-start),'count':228,'verified_count':len(check_states(live)),'host':host_memory()})
    before=host_memory();selected=live[:32];generation='release-'+str(int(time.time()))
    parallel(lambda s:control(s,0,generation),selected);wait_states(selected,0,generation)
    for _ in range(90):
        after=host_memory()
        if int(after['meminfo']['MemAvailable'])-int(before['meminfo']['MemAvailable'])>=48*1024**2:break
        time.sleep(2)
    else:raise RuntimeError('64GiB guest release did not return at least48GiB host available')
    record('reclaimed_32_live_guests',{'before':before,'after':after,'count':32,'released_gib':64})
    generation='regrow-'+str(int(time.time()));parallel(lambda s:control(s,2048,generation),selected);wait_states(selected,2048,generation)
    wait_states(live[32:]);record('regrown',{'count':228,'host':host_memory()})
    RESULT['status']='passed'
except BaseException as e:
    RESULT['status']='failed';RESULT['error']=type(e).__name__+': '+str(e);raise
finally:
    cleanup=[]
    for s in owned:
        try:cleanup.append({'sandbox_id':s['sandboxID'],'http':api('/sandboxes/'+s['sandboxID'],'DELETE')[0]})
        except Exception as e:cleanup.append({'sandbox_id':s['sandboxID'],'error':type(e).__name__})
    RESULT['cleanup']=cleanup;RECEIPT.write_text(json.dumps(RESULT,indent=2)+'\n');print('FINAL',RESULT['status'],flush=True)
