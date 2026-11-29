"""Pilot-only pressure cache reclaim. Never changes RAM size or application mmap."""
import concurrent.futures,json,os,socket,struct,time
from pathlib import Path
assert socket.gethostname()=='x86-e2b-pilot'
w=Path('/opt/e2b-pilot-native-pressure');scope=json.loads((w/'scope.json').read_text());assert scope['target_count']==228 and scope['sandbox_budget_gib']==456
ns={};exec((w/'benchmark.py').read_text().split('live=[];owned=[];ownership_lock')[0],ns)
cooldown=300;last={};counts={'success':0,'failed':0,'skipped':0};sequence=0
log=(w/'pressure-cache-events.jsonl').open('a',buffering=1)
def host():
 fields={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith(('MemTotal:','MemAvailable:','SwapTotal:'))}
 assert fields['SwapTotal']==0
 return fields

def run_command(sb):
 command="rc=0; timeout -s KILL 5 sh -c 'sync' || rc=$?; timeout -s KILL 3 sh -c 'echo 3 > /proc/sys/vm/drop_caches' || rc=$?; exit $rc"
 data=json.dumps({'process':{'cmd':'/bin/sh','args':['-c',command]},'stdin':False}).encode()
 with ns['envd'](sb,'/process.Process/Start',b'\0'+struct.pack('>I',len(data))+data,True) as r:
  while True:
   head=r.read(5)
   if not head:break
   assert len(head)==5
   obj=json.loads(r.read(struct.unpack('>I',head[1:])[0]));event=obj.get('event',{})
   if 'end' in event:
    assert event['end'].get('exitCode',0)==0,event['end'];return
 raise RuntimeError('no successful process completion')

def reclaim(sb):
 sid=sb['sandboxID'];event={'sandbox_id':sid,'unix_started':time.time(),'host_before':host()}
 try:
  before=ns['state'](sb)
  if not before.get('verified') or before.get('held_mib')!=2048:return dict(event,status='skipped',reason='working set not ready')
  order=int(ns['read_file'](sb,'/sys/module/page_reporting/parameters/page_reporting_order').decode())
  assert order==0,order
  event['worker_before']={k:before[k] for k in ['pid','generation','held_mib','passes','unix']}
  run_command(sb);end=time.time()
  for _ in range(15):
   after=ns['state'](sb)
   if after.get('unix',0)>end:break
   time.sleep(1)
  assert after.get('verified') and after.get('held_mib')==2048 and after.get('pid')==before['pid'] and after.get('generation')==before['generation'] and after.get('unix',0)>end,after
  event.update(status='success',worker_after={k:after[k] for k in ['pid','generation','held_mib','passes','unix']})
 except Exception as e:event.update(status='failed',error=type(e).__name__+': '+str(e))
 event.update(unix_finished=time.time(),host_after=host());return event

try:
 while True:
  try:r=json.loads((w/'overcommit-acceptance.json').read_text())
  except (FileNotFoundError,json.JSONDecodeError):time.sleep(5);continue
  if r.get('status') in ['passed','failed','incomplete'] or 'hold_completed' in r.get('checks',{}):break
  observed=host();used=100*(1-observed['MemAvailable']/observed['MemTotal'])
  if used < scope.get('pressure_percent',85):time.sleep(15);continue
  try:owned=json.loads((w/'owned-sandboxes-private.json').read_text())
  except (FileNotFoundError,json.JSONDecodeError):time.sleep(5);continue
  eligible=[sb for sb in owned if time.time()-last.get(sb['sandboxID'],0)>cooldown]
  if not eligible:time.sleep(15);continue
  sequence+=1
  with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
   for event in pool.map(reclaim,eligible):
    status=event['status'];counts[status]+=1
    if status!='skipped':last[event['sandbox_id']]=time.time() if status=='success' else time.time()-cooldown+60
    log.write(json.dumps(dict(event,cycle=sequence))+'\n')
    status_file=w/'pressure-cache-status.json';temp=status_file.with_suffix('.tmp');temp.write_text(json.dumps({'status':'running','cycles':sequence,'counts':counts,'host':host(),'unix':time.time()}));temp.replace(status_file)
  time.sleep(15)
finally:
 (w/'pressure-cache-status.json').write_text(json.dumps({'status':'stopped','cycles':sequence,'counts':counts,'host':host(),'unix':time.time()})+'\n');log.close()
