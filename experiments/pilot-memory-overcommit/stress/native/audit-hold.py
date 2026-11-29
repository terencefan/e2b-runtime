"""Independent guest hold audit: fresh timestamps and stable worker identities."""
import json,time
from pathlib import Path
w=Path('/opt/e2b-pilot-native-pressure');ns={}
exec((w/'benchmark.py').read_text().split('live=[];owned=[];ownership_lock')[0],ns)
identities=None
with (w/'guest-hold-audit.jsonl').open('a',buffering=1) as out:
 while True:
  try:r=json.loads((w/'overcommit-acceptance.json').read_text())
  except (FileNotFoundError,json.JSONDecodeError):time.sleep(5);continue
  c=r.get('checks',{})
  if 'hold_completed' in c:break
  if r.get('status') in ('passed','failed'):break
  if 'hold_started' not in c:time.sleep(5);continue
  try:
   sandboxes=json.loads((w/'owned-sandboxes-private.json').read_text());assert len(sandboxes)==228
   rows=ns['check_states'](sandboxes);now=time.time();ages=[now-v['unix'] for v in rows]
   assert all(-5<=age<45 for age in ages),{'min_age':min(ages),'max_age':max(ages)}
   current=[(s['sandboxID'],v['pid']) for s,v in zip(sandboxes,rows)]
   if identities is None:identities=current
   assert current==identities,'worker identity changed during hold'
   out.write(json.dumps({'unix':now,'count':len(rows),'verified':True,'min_passes':min(v['passes'] for v in rows),'max_passes':max(v['passes'] for v in rows),'min_age_seconds':min(ages),'max_age_seconds':max(ages),'stable_worker_identities':True})+'\n')
  except Exception as e:
   out.write(json.dumps({'unix':time.time(),'verified':False,'error':type(e).__name__+': '+str(e)})+'\n');raise
  time.sleep(30)
