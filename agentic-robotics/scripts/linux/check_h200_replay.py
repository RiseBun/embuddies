from run_eua34_aligned import *
import json
np.random.seed(SEED)
torch.manual_seed(SEED)
run=REPO/"research/eua34_aligned/20261216-055124"
with h5py.File(run/"eua_lewam_dualview_12d.h5") as h:
    actions=h["action"][:]
    refs=[h[k][:] for k in ("pixels","pixels_r0eih")]
    refs=[x.transpose(0,2,3,1) if x.shape[1]==3 else x for x in refs]
def error(obs,i):
    return [float(np.abs(np.flipud(obs[c]).astype(float)-r[i]).mean()) for c,r in zip(("robot0_agentview_left_image","robot0_eye_in_hand_image"),refs)]
env=make_env()
try:
    for seed in (1000,1001):
        obs=reset_scene(env,seed)
        print(seed,error(obs,0),flush=True)
        if max(error(obs,0))<1: break
    else: raise RuntimeError("No matching scene")
    def height(): return float(env.sim.data.get_joint_qpos(env.objects["obj"].joints[0])[2])
    z=height()
    peak=z
    success=False
    curve={}
    for i,a in enumerate(actions):
        if i%50==0: curve[i]=error(obs,i)
        obs,*_=env.step(a.copy())
        peak=max(height(),peak)
        if env._check_success(): success=True
    report=dict(seed=seed,steps=len(actions),success=success,lift_m=peak-z,view_mae=curve)
    print(report)
    (run/"expert_replay.json").write_text(json.dumps(report,indent=2))
finally: env.close()
