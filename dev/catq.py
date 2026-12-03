import json,sys
c=json.load(open('kompas_mcp/api_catalog.json',encoding='utf-8'))
SKIP={'QueryInterface','AddRef','Release','GetTypeInfoCount','GetTypeInfo','GetIDsOfNames','Invoke','Parent','Application','Type','Reference'}
def show(lib,n):
    e=c[lib].get(n)
    if not e: print(n,'-- none'); return
    if e['kind']=='enum': print(n,'ENUM',e['values']); return
    seen=set(); out=[]
    for m in e.get('members',[]):
        if m[0] in SKIP: continue
        k=(m[0]); 
        if m[1]=='put': 
            if m[0] in seen: continue
            out.append(m[0]+'=') ; seen.add(m[0]); continue
        if m[1]=='get' and not m[3]:
            if m[0] in seen: continue
            out.append(m[0]+':'+m[2].replace('ptr ','')); seen.add(m[0]); continue
        out.append(f"{m[0]}({','.join(m[3])})->{m[2].replace('ptr ','')}")
    print(n,'|',' ; '.join(out))
for a in sys.argv[2:]: show(sys.argv[1],a)
