# usage: undo_check.py AFTER.json UNDO.json LOG.csv [...]
import csv,json,os,sys
nc=os.path.normcase
after=json.load(open(sys.argv[1],encoding='utf-8')); undo=json.load(open(sys.argv[2],encoding='utf-8'))
U={nc(p):(s,h) for p,s,h in undo}
A=[(nc(p),p,s,h) for p,s,h in after]
rows=0;files=0;back=0;diff=0;left=0;missing_paths=0;fail=[]
for log in sys.argv[3:]:
    for r in list(csv.reader(open(log,encoding='utf-8-sig')))[1:]:
        if len(r)<6 or r[5]!='moved': continue
        rows+=1
        o,a=nc(r[2]),nc(r[3])
        if not os.path.exists(r[2]): missing_paths+=1; fail.append(('orig missing',r[2]))
        if os.path.exists(r[3]): left+=1; fail.append(('archived still exists',r[3]))
        for k,p,s,h in A:
            if k==a or k.startswith(a+os.sep):
                files+=1
                t=o+k[len(a):]
                if t in U:
                    back+=1
                    if U[t]!=(s,h): diff+=1; fail.append(('content differs',t))
                else: fail.append(('file not back',t))
print('moved rows',rows,'| original path exists',rows-missing_paths,'| archived path still exists',left)
print('files under archived paths after run',files,'| back at original place',back,'| content differs',diff)
print('restored %.1f%% of rows, %.1f%% of files' % (100.0*(rows-missing_paths)/max(rows,1),100.0*back/max(files,1)))
for f in fail[:20]: print(' ',f)
