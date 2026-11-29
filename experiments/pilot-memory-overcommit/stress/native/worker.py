"""A real 2GiB per-guest working set with release/regrowth generations."""
import hashlib,json,mmap,os,struct,time
from pathlib import Path
state=Path('/tmp/pilot-memory-state.json');control=Path('/tmp/pilot-memory-control.json')
region=None;held=0;generation=None;passes=0
try:
 while True:
  try:desired=json.loads(control.read_text())
  except (FileNotFoundError,json.JSONDecodeError):desired={'mib':2048,'generation':'initial'}
  target=desired['mib'];gen=desired['generation'];assert target in (0,2048)
  if generation!=gen:
   if region is not None:region.close();region=None
   held=0;generation=gen;passes=0
   salt=int.from_bytes(hashlib.sha256((gen+str(os.getpid())).encode()).digest()[:8],'little')
   if target:
    region=mmap.mmap(-1,target*1024**2)
    for offset in range(0,target*1024**2,4096):
     region[offset:offset+8]=struct.pack('Q',offset^salt)
     if offset%(64*1024**2)==0:state.write_text(json.dumps({'held_mib':offset//1024**2,'target_mib':target,'generation':generation,'verified':False,'unix':time.time(),'pid':os.getpid()}))
    held=target
  if region is not None:
   for offset in range(0,held*1024**2,4096):assert region[offset:offset+8]==struct.pack('Q',offset^salt)
  passes+=1
  temp=state.with_suffix('.tmp');temp.write_text(json.dumps({'held_mib':held,'target_mib':target,'generation':generation,'verified':True,'passes':passes,'unix':time.time(),'pid':os.getpid()}));temp.replace(state)
  time.sleep(5)
except BaseException as e:
 state.write_text(json.dumps({'error':str(e),'unix':time.time(),'pid':os.getpid()}));raise
