import sys, json, subprocess, re, ipaddress, collections, os
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
(ROOT/'data').mkdir(exist_ok=True)
os.chdir(ROOT/'data')
from publicsuffix2 import get_sld,get_tld
import dupes
def host(url):
 try:
  h=urlsplit(url if '://' in url else '//'+url).hostname
  if not h:return ''
  h=h.rstrip('.').encode('idna').decode().lower()
  if re.fullmatch('[a-z0-9_.:-]+',h):return h
 except Exception:pass
 return ''
def site(h):
 try:ipaddress.ip_address(h);return h
 except ValueError:pass
 return get_sld(h,strict=True) or h
if 'fetch' in sys.argv:
 data=json.loads(subprocess.run(['op','item','list','--format=json'],stdout=subprocess.PIPE,check=True).stdout)
 print(len(data),collections.Counter(i['category'] for i in data),set().union(*(i.keys() for i in data)),flush=True)
 rows=[]
 for i in data:
  hosts=list(dict.fromkeys(filter(None,[host(u.get('href','')) for u in i.get('urls',[])])))
  name=i.get('additional_information','') if i['category']=='LOGIN' else ''
  rows.append(dict(id=i['id'],vault=i['vault']['name'],category=i['category'],title=i['title'],username=name,hosts=hosts,updated=i.get('updated_at',''),created=i.get('created_at',''),favorite=i.get('favorite',False),tags=i.get('tags',[])))
 Path('inventory.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding='utf8')
rows=json.loads(Path('inventory.json').read_text(encoding='utf8'))
if 'history' in sys.argv:
 # A 1PUX file is the whole account in plain text: delete it after this step.
 exports=sorted((ROOT/'export').glob('*.1pux'))
 if not exports:sys.exit('No .1pux export in '+str(ROOT/'export'))
 facts={}
 for f in exports:facts.update(dupes.history_facts(f))
 for i in rows:i.update(facts.get(i['id'],{'pw':None,'pw_since':None,'superseded':[]}))
 print('history matched',sum(i['id'] in facts for i in rows),'of',len(rows),'| export only',len(facts.keys()-{i['id'] for i in rows}),'| password set',Counter(i['pw_since'][:4] for i in rows if i['pw_since']).most_common(),flush=True)
 Path('inventory.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding='utf8')
 print('Delete the export now:',', '.join(str(f.resolve()) for f in exports))
if 'passwords' in sys.argv:
 # Passwords stay in memory; inventory.json gets only same-password labels.
 wanted=[i for i in json.loads(subprocess.run(['op','item','list','--format=json'],stdout=subprocess.PIPE,check=True).stdout) if i['category'] in ('LOGIN','PASSWORD')]
 labels=dupes.password_labels(subprocess.run(['op','item','get','-','--format=json'],input=json.dumps(wanted).encode(),stdout=subprocess.PIPE,check=True).stdout.decode('utf8'))
 for i in rows:i['pw']=labels.get(i['id'])
 print('passwords compared',len(labels),'shared',sum(1 for i in rows if i['pw'] and i['pw']!=i['id']),flush=True)
 Path('inventory.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding='utf8')
print('usernames',sum(bool(i['username']) for i in rows),'hosts',sum(bool(i['hosts']) for i in rows))
import dns.resolver,concurrent.futures,time
from collections import defaultdict
def public(s):
 return '.' in s and get_tld(s,strict=True) and get_tld(s)!=s and re.fullmatch('[a-z0-9.-]+',s) and not s.endswith(('.local','.internal','.home.arpa','.onion'))
def check(s):
 for t in ('A','AAAA','NS'):
  try:
   dns.resolver.resolve(s+'.',t,lifetime=5)
   return 'Resolves' if t!='NS' else 'Delegated only'
  except dns.resolver.NXDOMAIN:return 'NXDOMAIN'
  except dns.resolver.NoAnswer:continue
  except Exception:return 'Inconclusive'
 return 'No address'
for i in rows:
 i['web']=[h for h in i['hosts'] if not h.startswith(('com.apple.','com.google.chrome','com.agilebits.','com.mti.'))]
 title=i['title'].lower().strip()
 i['inferred']=not i['hosts'] and i['category']=='LOGIN' and bool(re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}',title)) and bool(public(site(title)))
 if i['inferred']:i['web']=[title]
known=defaultdict(set)
for i in rows:
 for h in i['web']:known[site(h)].add(i['username'].strip().casefold())
for i in rows:
 if not i['web'] and i['category'] in ('LOGIN','PASSWORD'):
  s=dupes.match_title(i,known)
  if s:i['web'],i['inferred']=[s],True
sites={site(h) for i in rows for h in i['web']}
if 'extra' in sys.argv:
 status=json.loads(Path('dns.json').read_text())
 for s in sites:
  if public(s) and s not in status:
   v=check(s)
   status[s]=v if v=='Resolves' or v==check(s) else 'Inconclusive'
 Path('dns.json').write_text(json.dumps({k:v for k,v in status.items() if k in sites},indent=1))
if 'dns' in sys.argv:
 with concurrent.futures.ThreadPoolExecutor(8) as pool:
  names=sorted(filter(public,sites))
  status=dict(zip(names,pool.map(check,names)))
  print(collections.Counter(status.values()),flush=True)
  time.sleep(3)
  retry=[s for s in names if status[s]!='Resolves']
  for s,res in zip(retry,pool.map(check,retry)):
   if status[s]!=res:status[s]='Inconclusive'
  Path('dns.json').write_text(json.dumps(status,indent=1))

import html
from collections import defaultdict,Counter
status=json.loads(Path('dns.json').read_text()) if Path('dns.json').exists() else {}
work=['fonterra.com','affinityid.co.nz','countdown.co.nz','snapper.co.nz']
def employer(i):
 u=i['username'].strip().lower()
 return next((d for d in work if u.endswith('@'+d) or ('@' in u and u.endswith('.'+d)) or u.startswith((d.split('.')[0]+'\\',d+'\\'))),'')
groups=defaultdict(list)
domains=Counter()
for i in rows:
 u=i['username'].strip().casefold()
 d=u.rpartition('@')[2] if '@' in u else ''
 if d:domains[d]+=1
 i['domain']=d
 for s in dict.fromkeys(map(site,i['web'])) or ['']:
  groups[s].append(i)
verdicts=defaultdict(list)
for s,items in groups.items():
 if s:
  for c in dupes.clusters(items):
   for k,v in dupes.plan(c).items():verdicts[k].append(v)
cleanup={k:dupes.merge(v) for k,v in verdicts.items()}
reuse=Counter(i.get('pw') for i in rows)
report=[]
for s,items in sorted(groups.items()):
 counts=Counter(i['username'].strip().casefold() for i in items)
 for i in sorted(items,key=lambda x:x['username'].casefold()):
  u=i['username'].strip().casefold()
  flags=[]
  if s and u and counts[u]>1:flags.append('Host match' if any(j!=i and j['username'].strip().casefold()==u and set(i['web']) & set(j['web']) for j in items) else 'Domain match')
  elif s and len(items)>1:flags.append('Shared site')
  if employer(i):flags.append('Old work')
  elif s in work:flags.append('Employer site only')
  if i['inferred']:flags.append('From title')
  state=status.get(s,'Unchecked')
  if state=='NXDOMAIN':flags.append('Missing domain')
  elif state not in ('Resolves','Unchecked'):flags.append('Uncertain')
  if not s:flags.append('No site')
  verdict,why=cleanup.get(i['id'],('',''))
  if verdict:flags.insert(0,verdict)
  pw='Not compared' if i.get('pw') is None else 'None saved' if not i['pw'] else 'Reused' if reuse[i['pw']]>1 else 'Unique'
  report.append([' / '.join(flags),s,state,i['title'],i['username'],i['vault'],i['updated'][:10],(i.get('pw_since') or '')[:10],dupes.outcome(i),why,pw,i['category'],', '.join(i['hosts']),i['id']])
esc=html.escape
out="""<!doctype html><meta charset=utf-8><title>1Password review</title>
<style>body{font:15px Segoe UI,sans-serif;margin:28px;color:#18314a}th,td{padding:9px;text-align:left;vertical-align:top;border-bottom:1px solid #ddd;max-width:310px;overflow-wrap:anywhere}th{background:#143653;color:white;position:sticky;top:0}table{border-collapse:collapse;font-size:14px}input,select{padding:9px;margin:6px}tr:hover{background:#eff7ff}td:first-child{color:#944a15;font-weight:600}</style>
<h1>1Password review</h1><p>Host match means the same username and hostname, ignoring case. Domain match includes different subdomains. From title indicates an inferred site. Check the host and vault before merging. Shared sites may have separate accounts. Missing domains returned NXDOMAIN twice. DNS cannot confirm that a service still operates.</p>
<p>Each item appears once per distinct site. The date shows the last edit.</p>
<p>Keep, Delete and Decide cover copies of one account: same site and username, or a blank username with the same password. Edited moves with any change, tags included; Password set comes from the 1PUX history and wins when every copy has it. A Keep anywhere overrides Delete elsewhere. Delete is a suggestion; check the row before deleting in 1Password.</p>
<select id=f><option value="">All items</option>"""
for label in ['Keep','Delete','Decide','Host match','Domain match','Shared site','Old work','Employer site only','From title','Missing domain','Uncertain','No site']:
 out+=f'<option value="{label}">{label} ({sum(label in r[0] for r in report)})</option>'
out+='</select><input type=search placeholder="Search all columns" id=q><select id=d><option value="">All email domains</option>'
for dom,n in domains.most_common():
 out+=f'<option value="{esc(dom)}">{esc(dom)} ({n})</option>'
out+='</select><b id=n></b><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ['Review','Site','DNS','Title','Username','Vault','Edited','Password set','Outcome','Why','Password','Category','Hosts','Item ID'])+'</tr></thead><tbody id=b>'
for row in report:
 out+='<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>'
out+="""</tbody></table><script>
function filter(){let count=0;for(let r of b.rows){
r.hidden=!(r.cells[0].textContent.includes(f.value)&&r.textContent.toLowerCase().includes(q.value.toLowerCase())&&(!d.value||r.cells[4].textContent.trim().toLowerCase().endsWith('@'+d.value)))
if(!r.hidden)count++}n.textContent=count+' rows'}
f.onchange=d.onchange=q.oninput=filter;filter()</script>"""
Path('review.html').write_text(out,encoding='utf8')
print(len(report),Counter(r[0] for r in report))
print('cleanup',Counter(v for v,_ in cleanup.values()))
old=[i for i in rows if employer(i)]
def key(i):
 return (employer(i),tuple(sorted(i['hosts'])),i['username'].strip().casefold())
pairs=Counter(key(i) for i in old if i['hosts'])
batch=[i for i in old if pairs[key(i)]>1]
missing=[i for i in old if i not in batch and any(status.get(site(h))=='NXDOMAIN' for h in i['web'])]
other=[i for i in old if i not in batch+missing]
related=[i for i in rows if not employer(i) and any(site(h) in work for h in i['hosts'])]
print('old, paired, missing, related',len(old),len(batch),len(missing),len(related))
page=out.split('<h1>')[0].replace('1Password review','Former work')+"""<style>body{max-width:1400px;margin:3em auto;padding:0 20px}h2{margin-top:2em;border-top:2px solid #157467;padding-top:14px}small{display:block;color:#455969;margin-top:5px}td{min-width:90px}td:first-child{width:20%}p{line-height:1.55;max-width:80ch}a{color:#056b63}details{margin-top:8px;font-size:12px}</style>
<a href="review.html">Open full inventory</a><h1>Former work accounts</h1>"""
page+=f'<p><b>{len(old)} username matches</b> &nbsp; '+ ' &nbsp; · &nbsp; '.join(f'{d} ({sum(employer(i)==d for i in old)})' for d in work)+'</p>'
def section(title,desc,items):
 global page
 page+=f'<h2>{esc(title)} ({len(items)})</h2><p>{esc(desc)}</p><table><thead><tr><th>Site</th><th>Item and vault</th><th>Username</th><th>Last edit</th><th>Domain DNS</th></tr></thead><tbody>'
 for i in sorted(items,key=lambda i:(key(i),i['updated'])):
  hosts=', '.join(i['web']) or 'No website'
  dns=', '.join(dict.fromkeys(status.get(site(h),'Unchecked') for h in i['web'])) or '—'
  page+=f"""<tr><td>{esc(hosts)}<small>{esc(employer(i))}</small></td><td>{esc(i['title'])}<small>{esc(i['vault'])} · {esc(i['category'])}</small><details><summary>Item ID</summary>{esc(i['id'])}</details></td><td>{esc(i['username']) or '—'}</td><td>{esc(i['updated'][:10])}</td><td>{esc(dns)}</td></tr>"""
 page+='</tbody></table>'
section('Start here · possible duplicates','Each pair shares a hostname and username. Search by title in the listed vault. Compare the entries before archiving either one. The edit date alone cannot tell you which login works.',batch)
section('Check for a retired site','The domain returned NXDOMAIN twice. Confirm whether the service moved before retiring the entry.',missing)
section('Other former-work usernames','For services you still use, check whether the old email is needed for recovery before archiving the login.',other)
section('Employer website only','These entries link to a former employer but lack a matching username. They are excluded from the former-work count.',related)
Path('former-work.html').write_text(page,encoding='utf8')

