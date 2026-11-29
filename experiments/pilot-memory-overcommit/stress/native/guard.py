"""Freeze owned test VMMs before the host exhausts its physical safety reserve."""
import json,os,signal,socket,time,subprocess
from pathlib import Path
assert socket.gethostname()=='x86-e2b-pilot'
w=Path('/opt/e2b-pilot-native-pressure')
while True:
 f={l.split(':')[0]:int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemAvailable:','SwapFree:','SwapTotal:'))}
 if f['MemAvailable']<8*1024**2:
  stopped=[]
  for p in Path('/proc').iterdir():
   if not p.name.isdigit():continue
   try:
    if (p/'comm').read_text().strip()!='firecracker':continue
    args=(p/'cmdline').read_bytes()
    if b'/opt/e2b-pilot-native-pressure/' in args and b'--api-sock' in args:os.kill(int(p.name),signal.SIGSTOP);stopped.append(int(p.name))
   except (FileNotFoundError,ProcessLookupError,PermissionError):pass
  (w/'ABORT.json').write_text(json.dumps({'reason':'host MemAvailable below 8GiB','meminfo':f,'stopped_owned_vmm_pids':stopped,'unix':time.time()})+'\n')
  subprocess.run(['systemd-run','--unit=e2b-native-pressure-emergency','/usr/bin/python3',str(w/'restore.py')],check=False)
  raise SystemExit(2)
 time.sleep(1)
