"""Prove small freed guest pages return to the host while live data stays intact."""
import json,re,shlex,struct,time
from pathlib import Path
w=Path('/opt/e2b-pilot-native-pressure');ns={}
exec((w/'benchmark.py').read_text().split('live=[];owned=[];ownership_lock')[0],ns)
sb=json.loads((w/'debug-sandbox-private.json').read_text())
def start(cmd,wait=False):
 payload=json.dumps({'process':{'cmd':'/bin/sh','args':['-lc',cmd]},'stdin':False}).encode()
 with ns['envd'](sb,'/process.Process/Start',b'\0'+struct.pack('>I',len(payload))+payload,True) as r:
  pid=None
  while True:
   h=r.read(5)
   if not h:break
   obj=json.loads(r.read(struct.unpack('>I',h[1:])[0]));event=obj.get('event',{})
   if 'start' in event:
    pid=event['start']['pid']
    if not wait:return pid
   if 'end' in event:
    assert event['end'].get('exitCode',0)==0,event['end'];return pid
 raise RuntimeError('process did not report expected event')
def memory():
 for proc in Path('/proc').iterdir():
  if not proc.name.isdigit():continue
  try:
   if (proc/'comm').read_text().strip()=='firecracker' and sb['sandboxID'].encode() in (proc/'cmdline').read_bytes():
    return int(re.search(r'^Pss:\s+(\d+)',(proc/'smaps_rollup').read_text(),re.M)[1])
  except (FileNotFoundError,ProcessLookupError):pass
 raise RuntimeError('owned VMM missing')
def state():return json.loads(ns['read_file'](sb,'/tmp/report-fragment-state.json'))
def wait_stage(name):
 for _ in range(120):
  try:
   row=state()
   if row.get('stage')==name:return row
  except Exception:pass
  time.sleep(1)
 raise TimeoutError(name)
worker='''import mmap,json,struct,time,os
from pathlib import Path
m=mmap.mmap(-1,256*1024**2);p=Path('/tmp/report-fragment-state.json')
for i in range(0,len(m),4096):m[i:i+8]=struct.pack('Q',i+7)
p.write_text(json.dumps({'stage':'allocated','pid':os.getpid(),'unix':time.time()}))
while not Path('/tmp/report-fragment-release').exists():time.sleep(1)
for i in range(0,len(m),8192):m.madvise(mmap.MADV_REMOVE,i,4096)
while True:
 for i in range(4096,len(m),8192):assert m[i:i+8]==struct.pack('Q',i+7)
 t=p.with_suffix('.tmp');t.write_text(json.dumps({'stage':'fragmented','kept_mib':128,'verified':True,'pid':os.getpid(),'unix':time.time()}));t.replace(p);time.sleep(3)
'''
pid=start('exec python3 -c '+shlex.quote(worker));wait_stage('allocated');before=memory()
start('touch /tmp/report-fragment-release',True);wait_stage('fragmented');time.sleep(40);default=memory()
start('echo 0 > /sys/module/page_reporting/parameters/page_reporting_order; sync; echo 3 > /proc/sys/vm/drop_caches',True)
time.sleep(45);after=memory();row=state();assert row['verified'] and row['pid']==pid and time.time()-row['unix']<15
r={'sandbox_id':sb['sandboxID'],'allocated_mib':256,'surviving_mib':128,'freed_every_other_4k_page':True,'pss_before_kib':before,'pss_after_free_default_order9_kib':default,'pss_after_order0_kib':after,'reclaimed_kib':default-after,'surviving_data':row,'report_order':ns['read_file'](sb,'/sys/module/page_reporting/parameters/page_reporting_order').decode().strip()}
(w/'fragment-reporting-probe.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
assert default-after>64*1024,'fragmented frees did not return at least64MiB actual VMM PSS'
