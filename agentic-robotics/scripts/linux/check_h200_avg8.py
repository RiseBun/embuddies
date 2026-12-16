from run_eua34_aligned import *
from run_eua34_aligned import _prep_imgs
import json
np.random.seed(SEED)
torch.manual_seed(SEED)
run=REPO/"research/eua34_aligned/20261216-055124"
with h5py.File(run/"eua_lewam_dualview_12d.h5") as h:
    actions=h["action"][:]
    refs=[h[k][:] for k in ("pixels","pixels_r0eih")]
    refs=[x.transpose(0,2,3,1) if x.shape[1]==3 else x for x in refs]
device=torch.device("cuda")
ck=torch.load(run/"lewam_dualview_12d_overfit.pt",map_location="cpu",weights_only=False)
model=build_model(ck["cfg"])
model.load_state_dict(ck["model"])
model.to(device).eval()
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
    z0=height()
    peak=z0
    success=False
    curve={}
    prev=None
    i=0
    with torch.inference_mode():
        while i<560 and not success:
            imgs=np.stack([np.flipud(obs[c]) for c in ("robot0_agentview_left_image","robot0_eye_in_hand_image")])
            z=model.encode(_prep_imgs(imgs,device))
            zh=torch.stack([z if prev is None else prev,z],dim=1).unsqueeze(0).repeat(8,1,1,1)
            pad=torch.tensor([[prev is None,False]]*8,dtype=torch.bool,device=device)
            prev=z
            pred=model.predict_actions(zh,pad).mean(0).cpu().numpy()*ck["act_std"]+ck["act_mean"]
            for a in pred[:4]:
                a[[6,11]]=np.where(a[[6,11]]>0,1.,-1.)
                a[[3,4,5,9,10]]=0.
                obs,*_=env.step(np.clip(a,-1.,1.))
                i+=1
                peak=max(height(),peak)
                if i%40==0: curve[i]=[float(a[6]),float(a[11]),height()-z0]
                if env._check_success():
                    success=True
                    break
    report=dict(seed=seed,steps=i,success=success,lift_m=peak-z0,gripper_mode_lift=curve)
    print(report)
    (run/"avg8_closed_loop.json").write_text(json.dumps(report,indent=2))
finally: env.close()
