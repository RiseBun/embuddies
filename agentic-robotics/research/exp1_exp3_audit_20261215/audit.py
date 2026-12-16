from pathlib import Path
import json,runpy,hashlib,collections
import cv2,numpy as np,h5py,pyarrow.parquet as pq
from agentic_cap.scene_factory.recording import validate_raw,quality_issue
from agentic_cap.scene_factory.mimic_generator import extract_rua_seed_profile
base=Path('research/exp1_exp3_eua2_20261214')
def read(p): return json.loads(p.read_text())
def lines(p):return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
out=Path('research/exp1_exp3_audit_20261215')
out.mkdir(exist_ok=True)
expected=[('soup_can','on','dest_plate'),('sauce_can','inside','dest_basket'),('blue_mug','on','dest_plate'),('target_butter','inside','dest_basket')]
worlds=[]
for t in sorted(base.rglob('*_eua2_trace.json')):
 d=read(t); spec=read(Path(d['final_spec_path'])); goal=spec['goal']
 w=dict(id=d['world_id'],goal=goal,turns=d['turns'],calls=d['tool_calls'],eua_sec=d['wall_sec'],physics_ok=d['physics_ok'],reached=[bool(d["reachability"].get(goal[k],{}).get('reachable')) for k in ('target_id','destination_id')],blender_calls=sum(r['tool']=='compose_blender_asset' for r in d['trace']),eua_failures=[r['tool'] for r in d['trace'] if not r['ok']])
 w.update(goal_matches=tuple(goal.get(k) for k in ('target_id','relation','destination_id'))==expected[int(w['id'][7:9])-1],task_language=spec.get('task_language'),fixtures=[f['id'] for f in spec['fixtures']],placements={o['id']:o['placement']['surface_name'] for o in spec['objects']},tools=[r['tool'] for r in d['trace'] if r.get('ok')])
 for p in t.parent.glob('rua_v3/arm_verified_v3/ep_t*.json'):
  ep=read(p)
  folder=p.parent/'runtime-records'/ep['episodeId']
  last=(lines(folder/'evaluation-private.jsonl') or [{}])[-1] if (folder/'evaluation-private.jsonl').exists() else {}
  w.update(rua_status=ep['finalStatus'],decisions=ep['decisions'],public=ep['publicClaimedSuccess'],offline=ep['offlineSuccess'],final_success=last.get('check_success'),rua_sec=ep['wallSec'])
  traj=folder/'demo_trajectory.h5'
  if traj.exists():
   try:
    with h5py.File(traj) as h:
     dt=np.diff(h["sim_times"][:])
     w.update(nonuniform_intervals=int((abs(dt-.05)>.001).sum()),largest_interval_s=round(float(dt.max()),3),steps=validate_raw(h),quality_issue=quality_issue(h,ep['trace'],h['actions'][:,7]<0.5))
    w.update(seed_profile=extract_rua_seed_profile(traj))
   except Exception as e:w.update(quality_issue=str(e)[:140])
 worlds.append(w)
 print({k:v for k,v in w.items() if k not in ['tools','placements','task_language']},flush=True)
edir=base/'group_DE_full_factory'
root=edir/'lerobot_v2'
if not (root/'meta/info.json').exists(): raise SystemExit('no dataset yet')
val=runpy.run_path('scripts/linux/export-lerobot-v2.py')['validate_lerobot_v2'](root)
print(val)
meta=root/'meta'
info=read(meta/'info.json');eps=lines(meta/'episodes.jsonl');tasks=lines(meta/'tasks.jsonl');stats=lines(meta/'episodes_stats.jsonl')
assert len(stats)==len(eps)
decoded=0
rows=[]
with h5py.File(edir/'eua2_curated.h5') as hf:
 assert len(hf['data'])==len(eps)
 for i,ep in enumerate(eps):
  g=hf[f'data/demo_{i}']; n=validate_raw(g)
  assert n==ep['length'] and stats[i]['episode_index']==ep['episode_index']==i
  kw=dict(episode_chunk=i//info['chunks_size'],episode_index=i)
  table=pq.read_table(root/info['data_path'].format(**kw))
  assert table['next.done'].to_pylist()==[False]*(n-1)+[True]
  assert table['frame_index'].to_pylist()==list(range(n))
  assert table['index'].to_pylist()==list(range(decoded,decoded+n))
  assert np.allclose(np.array(table['timestamp']),np.arange(n)/info['fps'])
  assert table['episode_index'].to_pylist()==[i]*n
  assert ep['tasks']==[str(g.attrs['task_language'])]==[tasks[int(table['task_index'][0].as_py())]['task']]
  for col,src in [('action','actions'),('action.delta_eef','action_delta_eef')]:
   a=np.array(table[col].to_pylist());assert np.isfinite(a).all() and np.array_equal(a,g[src][:])
  assert ep['has_recovery']==bool(g.attrs['has_recovery']) and ep['success']
  for col,ks in [('observation.state',['qpos','gripper_pos']),('observation.eef_pose',['tcp_xyz','tcp_wxyz'])]:
   a=np.array(table[col].to_pylist()); assert np.isfinite(a).all() and np.array_equal(a,np.concatenate([g['obs/'+k][:] for k in ks],axis=1))
  for cam in ['wrist','agentview']:
   key='observation.images.'+cam
   cap=cv2.VideoCapture(str(root/info['video_path'].format(**kw,video_key=key)))
   assert abs(cap.get(cv2.CAP_PROP_FPS)-info['fps'])<.01
   frames=0
   while True:
    ok,img=cap.read()
    if not ok:break
    frames+=1
    assert list(img.shape)==info['features'][key]['shape']
   cap.release()
   assert frames==n
  decoded+=n
  rows.append(dict(i=i,target=str(g.attrs['target']),relation=str(g.attrs['relation']),destination=str(g.attrs['destination']),max_dt_err_sec=round(float(abs(np.diff(g['sim_times'][:])-1/info['fps']).max()),6),scene=str(g.attrs["scene_name"]),seed=int(g.attrs['seed']),recovery=bool(g.attrs['has_recovery']),n=n,action_sha=hashlib.sha256(g['actions'][:].tobytes()).hexdigest()))
print('QUALITY',len(rows),decoded,'recovery',sum(r['recovery'] for r in rows),'distinct exact action sequences',len({r['action_sha'] for r in rows}),collections.Counter(r['scene'] for r in rows))
res=dict(worlds=worlds,rows=rows,export=val,total_mp4_frames=decoded*2,unique_action_sequences=len({r['action_sha'] for r in rows}),num_recovery=sum(r['recovery'] for r in rows),num_tasks=len(tasks),fps=info['fps'])
(out/'audit.json').write_text(json.dumps(res,ensure_ascii=False,indent=2))
for r in rows:print(r['target'],r['seed'],r['n'],r['recovery'],r['max_dt_err_sec'],r['action_sha'][:10])
