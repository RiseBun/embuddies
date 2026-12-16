from pathlib import Path
from PIL import Image, ImageFont, ImageDraw
import cv2
root=Path("research/eua_loop_20261214")
out=root/"deliver"
out.mkdir(exist_ok=True)
paths=sorted((root/"hybrid/control/teacher").rglob("frame-*.png"))
img=Image.new("RGB",(1304,552),"#132635")
d=ImageDraw.Draw(img)
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',22)
for i,(path,desc) in enumerate([(paths[0],"01    Qwen scene   /   seed 6139"),(paths[-1],"02    RUA   /   verified placement")]):
    x=8+648*i
    img.paste(Image.open(path),(x,64))
    d.text((x+15,18),desc,fill="#e6f5f1",font=font)
img.save(out/"rua.png")
w=cv2.VideoWriter(str(out/"rua.mp4"),cv2.VideoWriter_fourcc(*"mp4v"),20,(640,480))
for p in paths:w.write(cv2.imread(str(p)))
w.release()
cap=cv2.VideoCapture(str(out/"rua.mp4"))
assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT))==len(paths)
print("video frames",len(paths))
