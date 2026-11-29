"""Restore only the owned Pilot HTTP target after a finite maintenance window."""
import json,os,ssl,time,urllib.request
from pathlib import Path
scope=json.loads(Path('/scope/scope.json').read_text())
assert scope['service']=='e2b-api' and scope['namespace']=='e2b'
while time.time()<scope['restore_after_unix']:time.sleep(min(30,scope['restore_after_unix']-time.time()))
root=Path('/var/run/secrets/kubernetes.io/serviceaccount')
op=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(root/'ca.crt'))))
url='https://kubernetes.default.svc/api/v1/namespaces/e2b/services/e2b-api'
headers={'Authorization':'Bearer '+(root/'token').read_text().strip()}
with op.open(urllib.request.Request(url,headers=headers),timeout=15) as r:svc=json.load(r)
assert svc['metadata']['uid']==scope['service_uid']
idx=next(i for i,p in enumerate(svc['spec']['ports']) if p['name']=='http' and p['port']==80)
target=svc['spec']['ports'][idx]['targetPort']
if target==scope['original_target']:print('already restored')
else:
 assert target==scope['maintenance_target']
 patch=[{'op':'test','path':'/metadata/uid','value':scope['service_uid']},{'op':'test','path':f'/spec/ports/{idx}/targetPort','value':target},{'op':'replace','path':f'/spec/ports/{idx}/targetPort','value':scope['original_target']}]
 req=urllib.request.Request(url,method='PATCH',headers=headers|{'Content-Type':'application/json-patch+json'},data=json.dumps(patch).encode())
 with op.open(req,timeout=15) as r:assert r.status==200
 print('Pilot HTTP target restored')
