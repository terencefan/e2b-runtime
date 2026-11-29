"""Read-only full-load audit: guest swap, live zero balloon and real VMM PSS."""
import http.client,json,re,socket,time
from pathlib import Path
w=Path('/opt/e2b-pilot-native-pressure');ns={}
exec((w/'benchmark.py').read_text().split('live=[];owned=[];ownership_lock')[0],ns)
while True:
 try:r=json.loads((w/'overcommit-acceptance.json').read_text())
 except (FileNotFoundError,json.JSONDecodeError):time.sleep(3);continue
 if r.get('status')=='failed':raise RuntimeError('main acceptance failed before full-load audit')
 if 'hold_started' in r.get('checks',{}):break
 time.sleep(5)
owned=json.loads((w/'owned-sandboxes-private.json').read_text());assert len(owned)==228
pattern=re.compile('|'.join(re.escape(s['sandboxID']) for s in owned));sockets={}
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 try:
  if (proc/'comm').read_text().strip()!='firecracker':continue
  args=(proc/'cmdline').read_bytes().decode().split('\0');match=pattern.search(' '.join(args))
  if not match:continue
  path=args[args.index('--api-sock')+1];assert path.startswith(str(w)+'/');sockets[match[0]]=path
 except (FileNotFoundError,ProcessLookupError):pass
assert len(sockets)==228,len(sockets)
class UnixHTTP(http.client.HTTPConnection):
 def __init__(self,path):super().__init__('localhost',timeout=5);self.path=path
 def connect(self):self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(5);self.sock.connect(self.path)
def inspect(sb):
 result=ns['inspect'](sb)
 mem=ns['read_file'](sb,'/proc/meminfo').decode();swap=int(re.search(r'^SwapTotal:\s+(\d+)',mem,re.M)[1]);assert swap==0,swap
 conn=UnixHTTP(sockets[sb['sandboxID']])
 try:conn.request('GET','/balloon');response=conn.getresponse();assert response.status==200;balloon=json.loads(response.read())
 finally:conn.close()
 assert balloon['amount_mib']==0 and balloon.get('free_page_reporting') is True,balloon
 result.update({'guest_swap_total_kib':swap,'balloon_amount_mib':balloon['amount_mib'],'balloon_free_page_reporting':balloon['free_page_reporting']});return result
rows=ns['parallel'](inspect,owned);states=ns['check_states'](owned);host=ns['host_memory']()
assert host['firecracker_count']==228
assert host['firecracker_pss_kib']>=456*1024**2,host['firecracker_pss_kib']
assert int(host['meminfo']['SwapTotal'])==0 and host['kernel']['ksm_run']=='0'
r={'unix':time.time(),'status':'passed','count':228,'guest_specs':rows,'working_set_verified_count':len(states),'host':host,'physical_payload_min_gib':456}
(w/'full-load-residency-audit.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps({'status':'passed','count':228,'all_guests_swap_zero':True,'all_balloon_amount_mib_zero':True,'all_reporting_order_zero':True,'vmm_pss_gib':round(host['firecracker_pss_kib']/1024**2,3)}),flush=True)
