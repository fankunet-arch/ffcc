import rc12paths
import csv,os,re
R=r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261202\home\reports'
def load(n): return list(csv.DictReader(open(os.path.join(R,n),encoding='utf-8-sig')))
def norm(s): return re.sub(r'（整理后归档）','',re.sub(r'(已|将)?归档到 ','',s))
n=eq=0
for pv,rs in rc12paths.pairs():
    for a,b in zip(load(pv),load(rs)):
        n+=1
        if norm(a['去向'])==norm(b['去向']): eq+=1
        elif a['状态码']=='FAILED': pass
        else: print('DIFF',b['状态码'],'\n  P:',a['去向'][-120:],'\n  R:',b['去向'][-120:])
        if a['状态码']!=b['状态码'] or (a['状态码']=='FAILED'):
            print(a['状态码'],'->',b['状态码'],b['番号'],'| P:',a['原因'][:70],'| R:',b['原因'][:90])
print('rows',n,'去向 equal after wording normalisation',eq)
