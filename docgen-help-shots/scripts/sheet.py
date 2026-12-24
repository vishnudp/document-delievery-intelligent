import sys
from PIL import Image, ImageDraw
files=sys.argv[2:]; W=int(sys.argv[1].split('x')[0]); cols=int(sys.argv[1].split('x')[1])
ims=[]
for f in files:
    im=Image.open(f).convert('RGB'); s=W/im.width; im=im.resize((W,max(1,int(im.height*s))))
    if im.height>1400: im=im.crop((0,0,W,1400))
    ims.append((f.split('/')[-1],im))
rows=[ims[i:i+cols] for i in range(0,len(ims),cols)]
H=sum(max(im.height for _,im in r)+24 for r in rows)
out=Image.new('RGB',(cols*(W+10),H),'white'); d=ImageDraw.Draw(out); y=0
for r in rows:
    for i,(n,im) in enumerate(r):
        d.text((i*(W+10)+4,y+4),n,fill='red'); out.paste(im,(i*(W+10),y+20))
    y+=max(im.height for _,im in r)+24
out.save('/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_sheet.png')
