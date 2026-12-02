import rc12paths
import csv,glob,os,re
R=r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261202\home\reports'
rows=[]
for p in rc12paths.results():
    rows+=list(csv.DictReader(open(os.path.join(R,p),encoding='utf-8-sig')))
print('== side rows')
for r in rows:
    if r['状态码'] in ('DUPLICATE','HOLD'):
        print(r['状态码'],r['番号'],os.path.basename(r['源文件'])[-50:],'|',r['去向'][-70:])
print('== focus numbers')
for n in ('FC2-4588403','FC2-4569514','FC2-4569231','FC2-4592316','FC2-4601993','FC2-4591021','FC2-4588428','FC2-4595758'):
    for r in rows:
        if r['番号']==n:
            print(n,r['状态码'],os.path.basename(r['源文件'])[-45:],'|',r['去向'][-60:],'|W:',r['警告'][:120])
print('== archive logs')
for log in rc12paths.archive_logs():
    lr=list(csv.reader(open(log,encoding='utf-8-sig')))
    print(log, lr[0]); import collections
    print(collections.Counter((r[1] if len(r)>1 else '', r[5] if len(r)>5 else '') for r in lr[1:]))
print('== files in 重复 with part markers')
part=re.compile(r'(?i)[-_ ](cd|part|pt)?\d\b')
for d,_,fs in os.walk(r'C:\yyy\FC2PPV\_FFCC\重复'):
    for f in fs:
        if f.lower().endswith(('.mp4','.mkv','.avi','.wmv','.ts','.mov')):
            print(' ', os.path.relpath(os.path.join(d,f),r'C:\yyy\FC2PPV\_FFCC')[-90:])
