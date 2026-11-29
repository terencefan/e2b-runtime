"""Finite, ownership-checked restoration of the Pilot experiment host."""
import json,socket,subprocess,time
from pathlib import Path
assert socket.gethostname()=='x86-e2b-pilot'
w=Path('/var/lib/e2b-pilot-pressure');s=json.loads((w/'scope.json').read_text())
assert s['original_hugepages']==233472 and s['retained_hugepages']==32768
unit='e2b-pilot-pressure-20261129'
pid=int(subprocess.check_output(['systemctl','show',unit,'-p','MainPID','--value'],text=True).strip() or 0)
if pid>1:
 assert b'/.e2b-memory-pilot-20261127/vm.qcow2' in Path(f'/proc/{pid}/cmdline').read_bytes()
 subprocess.run(['systemctl','stop',unit],check=True,timeout=100)
current=int(Path('/proc/sys/vm/nr_hugepages').read_text())
assert current in (s['retained_hugepages'],s['original_hugepages']),current
if current!=s['original_hugepages']:
 required=(s['original_hugepages']-current)*2048+32*1024**2
 for _ in range(60):
  fields={l.split(':')[0]:int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')}
  if fields['MemAvailable']>=required:break
  time.sleep(5)
 else:raise RuntimeError('insufficient free physical RAM for safe hugepage restoration')
 subprocess.run(['sysctl','-w','vm.nr_hugepages='+str(s['original_hugepages'])],check=True)
assert int(Path('/proc/sys/vm/nr_hugepages').read_text())==s['original_hugepages']
(w/'host-restore-receipt.json').write_text(json.dumps({'restored':True,'hugepages':s['original_hugepages'],'test_vm_stopped':True})+'\n')
print('Pilot test VM stopped and original hugepage pool restored')
