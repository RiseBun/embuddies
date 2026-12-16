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
ids=np.arange(0,len(actions)-3,4)
with torch.inference_mode():
    img=np.stack(refs,axis=1)[ids]
    z=torch.cat([model.encode(_prep_imgs(x,device).reshape(-1,3,224,224)) for x in np.array_split(img,5)]).reshape(len(ids),2,-1)
    zh=torch.stack([torch.cat([z[:1],z[:-1]]),z],dim=2).contiguous()
    pad=torch.zeros((len(ids),2),dtype=torch.bool,device=device)
    pad[0,0]=True
    pred=np.stack([model.predict_actions(zh,pad)[:,:4].cpu().numpy().reshape(-1,12) for _ in range(8)])*ck["act_std"]+ck["act_mean"]
truth=actions[:pred.shape[1]]
def metrics(p):
    err=p-truth
    return dict(mode_error=((p[...,11]>0)!=(truth[:,11]>0)).mean().item(),mae=np.abs(err).mean(axis=tuple(range(err.ndim-1))).round(5).tolist(),sign_error=((p[...,6]>0)!=(truth[:,6]>0)).mean().item(),arm_accum=np.linalg.norm(err[...,:3].cumsum(axis=-2),axis=-1).max(axis=-1).mean().item())
report=dict(steps=len(truth),std=truth.std(0).round(4).tolist(),single=metrics(pred),avg8=metrics(pred.mean(0)))
print(report)
(run/"offline_actions.json").write_text(json.dumps(report,indent=2))
