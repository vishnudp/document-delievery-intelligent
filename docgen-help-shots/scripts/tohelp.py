import sys, os
from PIL import Image
D="/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/frontend/src/guide/img"
for n in sys.argv[1:]:
    Image.open(f"/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/{n}.png").convert("RGB").save(f"{D}/{n}.webp","WEBP",quality=82,method=6); print("copied",n, "(new)" if not os.path.exists(f"/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/old-img/{n}.webp") else "")
