import rc12paths
import csv,glob,os,re,collections
num=re.compile(r'(?i)fc2[^0-9]{0,6}(\d{5,8})|(?<!\d)(\d{6,8})(?!\d)')
mis=[];tot=0;why=collections.Counter()
for log in rc12paths.archive_logs():
    for r in list(csv.reader(open(log,encoding='utf-8-sig')))[1:]:
        if r[1]!='已处理残留' or r[5]!='moved': continue
        tot+=1
        bucket=os.path.basename(os.path.dirname(r[3]))
        why[r[4][:40]]+=1
        m=num.search(os.path.basename(r[2]))
        own=(m.group(1) or m.group(2)) if m else None
        if own and ('FC2-'+own)!=bucket:
            mis.append((bucket,os.path.basename(r[2])[:60],r[4][:60],r[6][:80]))
print('residue moved',tot,'| named number differs from bucket',len(mis))
print(why.most_common(8))
for x in mis[:25]: print(x)
