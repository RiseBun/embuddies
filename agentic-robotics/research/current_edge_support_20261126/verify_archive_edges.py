from pathlib import Path
import sys,json,numpy as np,cv2,os
os.environ['TABLETOP_EDGE_SUPPORT']='1'
from scipy.spatial.transform import Rotation
p=Path('/home/li/projects/agentic-robotics');sys.path.insert(0,str(p/'cap-runtime'))
from cap_harness.contracts import CameraObservation,Pose
from cap_harness.providers.sam3.client import Sam3Provider
from agentic_cap.tabletop_sensors import provider_depth,project,geometry,support_surface
from agentic_cap.tabletop_multiview import measure_object
from agentic_cap.tabletop_evidence import stamp_packet,source_for
from agentic_cap.tabletop_multiview import fixed_reference_mask,refresh_identity,track_mask
from agentic_cap.tabletop_scene import public_catalog
out=p/'research/current_edge_support_20261126';ep=next((p/'research/held_inspection_envelope_20261126/fault202-evidence/physical').glob('*/episode.json')).parent
es=[json.loads(l) for l in (ep/'events.jsonl').read_text().splitlines()];selection=next(e for e in es if e['kind']=='inspection_selection_inputs');center=np.array(selection['aim_xyz']);span=np.array(selection['measured_span']);ref=dict(surface_q02_xyz=(center-span/2).tolist(),surface_q98_xyz=(center+span/2).tolist())
initial_step=next(k for k in sorted(int(f.stem.split('-')[-1]) for f in ep.glob('frame-*.npz')) if k>=300)
with np.load(ep/f'frame-{initial_step:06d}.npz',allow_pickle=False) as z:
 initial={k:z[k].copy() for k in ['rgb','depth','intrinsics','camera_to_world']};initial['captured_at']=float(z['camera_captured_at'])
T=initial['camera_to_world'];q=Rotation.from_matrix(T[:3,:3]).as_quat()[[3,0,1,2]]
initial_obs=CameraObservation(initial['rgb'],provider_depth(initial['depth']),initial['intrinsics'],'overview',Pose(T[:3,3],q,'world'),initial['captured_at'])
identities={};provider=Sam3Provider('http://127.0.0.1:8114',timeout_s=30,max_retries=0)
for ident,spec in public_catalog()['objects'].items():
 if ident!='table':
  identity_mask=refresh_identity(initial,ident,identities,provider.segment_text(initial_obs,spec['label']))
  if ident=='platform':
   ref=geometry(initial,identity_mask);ref['observed_height_m']=ref['surface_q98_xyz'][2]-.8
assert 'platform' in identities
releases=[e for e in es if e['kind']=='release_admission_checked'];rows=[]
for release in releases:
 step=release['result']['geometry_evidence_source']['control_step'];file=ep/f'view-robot0_eye_in_hand-{step:06d}.npz'
 with np.load(file,allow_pickle=False) as z:cam={k:z[k].copy() for k in ['rgb','depth','intrinsics','camera_to_world']};cam['captured_at']=float(z['camera_captured_at'])
 packet={'captured_at':release['result']['geometry_evidence_source']['captured_at'],'control_step':step,'cameras':{'wrist':cam},'episode_id':ep.name};stamp_packet(packet,ep.name)
 measured=measure_object(packet,'platform',identities,center,ref,False);measured['evidence_source']=source_for(packet,measured.get('contributing_cameras',['wrist']))
 completed=support_surface(measured,ref) if measured['status']=='available' else None
 row=dict(step=step,geometry_status=measured['status'],edge_diagnostics=measured.get('edge_support_diagnostics'),accepted=completed is not None,completion=completed.get('completion') if completed else None)
 rows.append(row);print('ARCHIVE',json.dumps(row),flush=True)
(out/'archive-edge-verification.json').write_text(json.dumps(dict(scope='offline exploratory fresh initial SAM identity and current color tracking; valid top-to-calibrated-table neighbors only; no verifier modification or release permission',rows=rows),indent=2))
