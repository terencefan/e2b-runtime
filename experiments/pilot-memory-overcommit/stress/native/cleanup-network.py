"""Remove only native-test ps-* links, their recorded namespaces and NAT rules."""
import ipaddress,json,re,socket,subprocess
from pathlib import Path
assert socket.gethostname()=='x86-e2b-pilot'
w=Path('/opt/e2b-pilot-native-pressure');owned=w/'owned-network-slots.json'
current={int(p.name[3:]) for p in Path('/sys/class/net').glob('ps-*') if p.name[3:].isdigit()}
recorded=set(json.loads(owned.read_text())['indices']) if owned.exists() else set()
# Namespace anchors can outlive their veth after interrupted teardown.
# This is the dedicated, fully quiesced Pilot E2B host, not a shared gateway.
assert subprocess.run(['systemctl','is-active','--quiet','nomad-client']).returncode != 0
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 try:assert (proc/'comm').read_text().strip()!='firecracker','live VMM forbids namespace cleanup'
 except (FileNotFoundError,ProcessLookupError):pass
anchors={int(p.name[3:]) for p in Path('/run/netns').glob('ns-*') if p.name[3:].isdigit()}
indices=current|recorded|anchors;assert all(0<=i<65536 for i in indices)
owned.write_text(json.dumps({'indices':sorted(indices),'prefix':'ps-'})+'\n')
saved=subprocess.check_output(['iptables-save'],text=True);table=None;deletes={}
for line in saved.splitlines():
 if line.startswith('*'):table=line[1:]
 if not line.startswith('-A '):continue
 match=re.search(r'(?:-i|-o) ps-(\d+)(?:\s|$)',line)
 take=bool(match and int(match[1]) in indices)
 if table=='nat' and line.startswith('-A POSTROUTING '):
  src=re.search(r' -s ([0-9./]+)',line)
  if src:take |= ipaddress.ip_network(src[1]).subnet_of(ipaddress.ip_network('10.11.0.0/16'))
 if take:deletes.setdefault(table,[]).append('-D '+line[3:])
if deletes:
 payload=''.join('*'+t+'\n'+'\n'.join(lines)+'\nCOMMIT\n' for t,lines in deletes.items())
 subprocess.run(['iptables-restore','--noflush','--wait','30'],input=payload,text=True,check=True,timeout=60)
for i in sorted(indices):
 link=Path('/sys/class/net')/f'ps-{i}'
 if link.exists():subprocess.run(['ip','link','delete',f'ps-{i}'],check=True,timeout=10)
 ns=Path('/run/netns')/f'ns-{i}'
 if ns.exists():subprocess.run(['ip','netns','delete',f'ns-{i}'],check=True,timeout=10)
r={'owned_slots':len(indices),'deleted_rules':sum(map(len,deletes.values())),'remaining_owned_links':sum((Path('/sys/class/net')/f'ps-{i}').exists() for i in indices),'remaining_owned_namespaces':sum((Path('/run/netns')/f'ns-{i}').exists() for i in indices)}
assert r['remaining_owned_links']==r['remaining_owned_namespaces']==0
(w/'network-cleanup-receipt.json').write_text(json.dumps(r)+'\n');print(json.dumps(r))
