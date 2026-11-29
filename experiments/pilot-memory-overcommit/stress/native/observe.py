"""Host-only samples; never record process arguments, credentials or guest files."""
import json,time
from pathlib import Path
w=Path('/opt/e2b-pilot-native-pressure')
with (w/'host-samples.jsonl').open('a',buffering=1) as log:
 while True:
  mem={l.split(':')[0]:int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemTotal:','MemAvailable:','Shmem:','SwapTotal:','SwapFree:','HugePages_Total:'))}
  vm=dict(l.split() for l in Path('/proc/vmstat').read_text().splitlines())
  events={'oom':0,'oom_kill':0,'high':0,'max':0}
  for p in Path('/sys/fs/cgroup/e2b').glob('sbx-*/memory.events'):
   try:
    for line in p.read_text().splitlines():
     k,v=line.split()
     if k in events:events[k]+=int(v)
   except FileNotFoundError:pass
  log.write(json.dumps({'unix':time.time(),'meminfo_kib':mem,'host_oom_kill':int(vm.get('oom_kill',0)),'sandbox_cgroup_events':events})+'\n')
  time.sleep(10)
