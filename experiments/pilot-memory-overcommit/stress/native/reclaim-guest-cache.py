"""Optional, explicit cache-reclaim probe; leaves the 2GiB mmap working set intact."""
import concurrent.futures,json,re,struct,sys,time
from pathlib import Path
w=Path('/opt/e2b-pilot-native-pressure');ns={}
exec((w/'benchmark.py').read_text().split('live=[];owned=[];ownership_lock')[0],ns)
owned=json.loads((w/'owned-sandboxes-private.json').read_text());all_guests='--all' in sys.argv
selected=owned if all_guests else owned[:1]
def memory(sb):
 s=ns['read_file'](sb,'/proc/meminfo').decode()
 return {k:int(v) for k,v in re.findall(r'^(MemTotal|MemFree|Cached|Buffers|Shmem|SReclaimable):\s+(\d+)',s,re.M)}
def reclaim(sb):
 before=memory(sb)
 try:worker_before=ns['state'](sb)
 except Exception:worker_before=None
 payload=json.dumps({'process':{'cmd':'/bin/sh','args':['-c','sync && echo 3 > /proc/sys/vm/drop_caches']},'stdin':False}).encode()
 ended=False
 with ns['envd'](sb,'/process.Process/Start',b'\0'+struct.pack('>I',len(payload))+payload,True) as r:
  while True:
   header=r.read(5)
   if not header:break
   assert len(header)==5
   message=json.loads(r.read(struct.unpack('>I',header[1:])[0]))
   event=message.get('event',{})
   if 'end' in event:
    assert event['end'].get('exitCode',0)==0,event['end'];ended=True
 assert ended,'no successful envd process completion'
 time.sleep(8)
 after=memory(sb)
 try:worker_after=ns['state'](sb)
 except Exception:worker_after=None
 if worker_before and worker_before.get('verified'):
  assert worker_after['verified'] and worker_after['held_mib']==2048
  assert worker_after['pid']==worker_before['pid'] and worker_after['passes']>worker_before['passes']
 return {'sandbox_id':sb['sandboxID'],'before_kib':before,'after_kib':after,'worker_before':worker_before,'worker_after':worker_after}
r={'mode':'all' if all_guests else 'single-probe','unix_started':time.time(),'rows':ns['parallel'](reclaim,selected,workers=32 if all_guests else 1),'unix_finished':time.time()}
p=w/('guest-cache-reclaim-all.json' if all_guests else 'guest-cache-reclaim-probe.json');p.write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps({'mode':r['mode'],'count':len(r['rows']),'guest_free_kib_increase':sum(v['after_kib']['MemFree']-v['before_kib']['MemFree'] for v in r['rows']),'verified_worksets_preserved':sum(bool(v['worker_after'] and v['worker_after'].get('verified') and v['worker_after'].get('held_mib')==2048) for v in r['rows'])}))
