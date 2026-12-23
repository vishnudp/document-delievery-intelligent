import re,sys
s=open(sys.argv[1]).read().split('\n')
for i,l in enumerate(s):
    m=re.search(r'!\[([^\]]*)\]\(img/([A-Za-z0-9_-]+)\.webp\)',l)
    if not m: continue
    k=i-1
    while k>0 and not s[k].strip(): k-=1
    print(f"===== {m.group(2)} | {m.group(1)}\n  before: {s[k][:220]}")
    j=i+1
    while j<len(s) and not s[j].strip(): j+=1
    while j<len(s) and re.match(r'^\d+\. ',s[j]): print("  "+s[j][:200]); j+=1
