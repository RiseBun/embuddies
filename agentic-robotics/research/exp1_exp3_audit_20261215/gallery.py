from PIL import Image,ImageFont,ImageDraw
import numpy as np,h5py,json
from pathlib import Path
here=Path('research/exp1_exp3_audit_20261215')
root=Path('research/exp1_exp3_eua2_20261214')
data=json.loads((here/'audit.json').read_text())
def font(n,b=False):
 return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if b else 'Regular')+'.ttc',n,index=2)
im=Image.new("RGB",(1200,1092),"#F1F5F9")
draw=ImageDraw.Draw(im)
def label(x,y,txt,n=18,c="#15263C",b=False):
 draw.text((x,y),txt,font=font(n,b),fill=c,anchor="lm")
draw.rectangle((0,0,1200,86),fill='#12253E')
label(30,40,'EUA 造景与 RUA 自主操作',30,'white',True)
label(720,42,'MuJoCo  /  Franka Panda     ·     2026.12.15',19,'#DDE6ED')
for x,s in zip([30,298,520,742,964],['任务与验收结果','RUA 开始','RUA 执行中','RUA 末帧','扩增入库样本末帧']):
 label(x,117,s,18,"#334963",True)
def frame(x,y,f):
 im.paste(Image.fromarray(f).resize((202,202),Image.Resampling.LANCZOS),(x,y))
titles=['杂物旁的汤罐','隔板旁的酱罐','双层货架旁的蓝杯','抽屉柜旁的黄油']
for i,w in enumerate(data['worlds']):
 y=148+225*i
 draw.rectangle((20,y-7,1178,y+209),fill='white')
 label(32,y+29,'0%d   %s'%(i+1,titles[i]),21,b=True)
 dest='放入篮中' if i in [1,3] else '放到盘上'
 label(32,y+65,dest,18)
 passed=w.get('offline',False)
 label(32,y+113,'RUA 离线验收'+('通过' if passed else '未通过'),17,'#06745E' if passed else '#B74418',True)
 rows=[r for r in data['rows'] if r['target']==w['goal']['target_id']]
 label(32,y+152,'扩增入库  %d 条'%len(rows),17)
 label(32,y+179,'不同动作序列  %d 条'%len({r['action_sha'] for r in rows}),16,'#53617B')
 folder=root/'group_C_eua2_rua3'/w['id']
 files=list(folder.rglob('demo_trajectory.h5'))
 if files:
  with h5py.File(max(files,key=lambda p:p.stat().st_mtime)) as f:
   obs=f['obs/agentview_rgb']; closed=np.flatnonzero(f['actions'][:,7]<.5)
   idx=closed[len(closed)//2] if len(closed) else len(obs)//2
   for x,j in zip([298,520,742],[0,int(idx),-1]):frame(x,y,obs[j])
 else:label(326,y+97,'未记录原始轨迹')
 if rows:
  with h5py.File(root/'group_DE_full_factory'/'eua2_curated.h5') as f:
   frame(964,y,f['data/demo_%d/obs/agentview_rgb'%rows[0]['i']][-1])
 else:label(993,y+97,'无入库样本',18,'#B74418')
label(30,1064,'取自 agentview 原始相机。按每条轨迹完整的 8 维动作数组精确去重，画面均为仿真观测。',16,'#53617B')
im.save(here/'trajectories.png')
