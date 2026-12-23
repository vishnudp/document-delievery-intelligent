from api import C; import time
ws=open('ws.txt').read().strip(); P=f'/api/projects/{ws}/delivery'
pm=C('demo.pm')
notes="""Review of Sprint 3 with the product owner.
Decision: receipts stay PDF only in this release
demo.dev will add retry tests for the payment call by 8 January.
demo.qa should check the refund screen on phones before the demo on 6 January.
The product owner liked the search filters.
Risk: the bank's test system is still slow"""
m=pm('POST',P+'/meetings',{"title":"Sprint 3 review","kind":"review","held_on":"2026-12-21","period_id":"1bd0d9bf-7391-4639-b314-6b792f835655","attendees":["demo.pm","demo.dev","demo.qa"],"notes":notes})
print('meeting',m.get('id'),m.get('detail')); t=time.time()
r=pm('POST',P+f"/meetings/{m['id']}/suggest"); print('suggest',round(time.time()-t),'s',str(r.get('suggested',r))[:800])
