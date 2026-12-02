import rc12paths
import csv,os,re
R=r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261202\home\reports'
def load(n): return list(csv.DictReader(open(os.path.join(R,n),encoding='utf-8-sig')))
n=eq=0;shown=0;T={}
for pv,rs in rc12paths.pairs():
    P=load(pv);S=load(rs)
    for a,b in zip(P,S):
        assert a['源文件']==b['源文件']; T[(a['状态码'],b['状态码'])]=T.get((a['状态码'],b['状态码']),0)+1
        n+=1
        na=re.sub(r'(将|已)(归档|移进|移入)','\2',a['去向']); nb=re.sub(r'(将|已)(归档|移进|移入)','\2',b['去向'])
        if na==nb: eq+=1
        elif shown<8: shown+=1; print(b['状态码'],'\n  P:',a['去向'][-110:],'\n  R:',b['去向'][-110:])
print('rows',n,'same source+status in same order',n,'| 去向 equal (ignoring 将/已)',eq)
print('preview→result status',T)
