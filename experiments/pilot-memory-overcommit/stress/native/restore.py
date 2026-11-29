"""Restore only the owned native Pilot stress test; no cluster credentials."""
import json,os,signal,socket,subprocess,time
from pathlib import Path
assert socket.gethostname()=='x86-e2b-pilot'
w=Path('/opt/e2b-pilot-native-pressure');unit='e2b-pilot-native-pressure';scope=json.loads((w/'scope.json').read_text())
assert scope['target_count']==228 and scope['sandbox_budget_gib']==456 and scope['original_hugepages']==233472
# Firecracker children may have moved to the runtime's own cgroups.
for d in Path('/proc').iterdir():
 if not d.name.isdigit():continue
 try:
  if (d/'comm').read_text().strip()!='firecracker':continue
  args=(d/'cmdline').read_bytes()
  if b'/opt/e2b-pilot-native-pressure/' in args and b'--api-sock' in args:os.kill(int(d.name),signal.SIGKILL)
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
try:subprocess.run(['systemctl','stop',unit],timeout=150,check=False)
except subprocess.TimeoutExpired:
 subprocess.run(['systemctl','kill','--kill-whom=all','--signal=KILL',unit],check=False)
 subprocess.run(['systemctl','stop',unit],timeout=30,check=False)
if subprocess.run(['systemctl','is-active','--quiet','nomad-client']).returncode != 0:
 subprocess.run(['/usr/bin/python3',str(w/'cleanup-network.py')],check=True)
else:
 # Before the experiment stopped Nomad, leave its idle slot pool intact.
 assert int(Path('/proc/sys/vm/nr_hugepages').read_text())==scope['original_hugepages']
subprocess.run(['nft','delete','table','inet','e2b_native_pressure'],check=False,capture_output=True)
current=int(Path('/proc/sys/vm/nr_hugepages').read_text())
assert 0<=current<=233472,current
if current<233472:
 required=(233472-current)*2048+24*1024**2
 for _ in range(60):
  available=int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))
  if available>=required:break
  time.sleep(5)
 else:raise RuntimeError('not enough free RAM to restore original hugepage pool safely')
 subprocess.run(['sysctl','-w','vm.nr_hugepages=233472'],check=True)
assert int(Path('/proc/sys/vm/nr_hugepages').read_text())==233472
# A pre-test draining override is in memory. Restart its old, idle task
# if the experiment never got as far as stopping the Nomad client.
pid=scope['original_main_pid']
try:
 if Path(f'/proc/{pid}/exe').resolve()==Path(scope['original_main_binary']):os.kill(pid,signal.SIGTERM)
except (FileNotFoundError,ProcessLookupError):pass
subprocess.run(['systemctl','start','nomad-client'],check=True)
(w/'restore-receipt.json').write_text(json.dumps({'host':'x86-e2b-pilot','original_hugepages':233472,'nomad_client_started':True,'native_test_stopped':True})+'\n')
print('native test stopped; original hugepages restored and Nomad client started')
