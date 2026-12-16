"""Public RGB-D geometry and conservative tabletop verification.

Thresholds are development defaults, not yet frozen or a physical benchmark claim.
No simulator handles or object ground truth are accepted by this module.
"""
import copy
import time
import numpy as np
from scipy.spatial.transform import Rotation
from .tabletop_scene import public_catalog

THRESHOLDS=dict(min_pixels=24,max_age_seconds=1.,window_seconds=.6,minimum_samples=3,
                lift_m=.06,tcp_distance_m=.09,relative_drift_m=.015,support_gap_m=.018)


def project(camera,mask=None):
    depth=np.asarray(camera['depth']);rgb=np.asarray(camera['rgb']);K=np.asarray(camera['intrinsics'])
    valid=np.isfinite(depth)&(depth>.05)&(depth<3.)
    if mask is not None:valid &= np.asarray(mask,dtype=bool)
    y,x=np.nonzero(valid);z=depth[valid]
    pts=np.stack([(x-K[0,2])*z/K[0,0],(y-K[1,2])*z/K[1,1],z],axis=1)
    T=np.asarray(camera['camera_to_world']);pts=pts@T[:3,:3].T+T[:3,3]
    return pts,rgb[valid]


def geometry(camera,mask):
    mask=np.asarray(mask,dtype=bool);pts,_=project(camera,mask)
    if len(pts)<THRESHOLDS['min_pixels']:return dict(status='unknown',reason='insufficient_segment_depth')
    y,x=np.nonzero(mask);h,w=mask.shape
    if x.min()<2 or y.min()<2 or x.max()>w-3 or y.max()>h-3:
        return dict(status='unknown',reason='segment_truncated_at_image_boundary')
    lo,hi=np.quantile(pts,[.02,.98],axis=0)
    values,vectors=np.linalg.eigh(np.cov(pts.T));normal=vectors[:,0]
    residual=float(np.sqrt(max(0,values[0])))
    return dict(plane_normal_xyz=normal.tolist(),plane_residual_m=residual,
        camera_center_world=np.asarray(camera['camera_to_world'])[:3,3].tolist(),status='available',surface_q02_xyz=lo.tolist(),surface_q98_xyz=hi.tolist(),
        surface_median_xyz=np.median(pts,axis=0).tolist(),surface_span_xyz=(hi-lo).tolist(),
        point_count=len(pts),scope='visible_surface_only',captured_at=camera['captured_at'])


def support_surface(current,reference):
    """Complete one measured planar side of an upright box using observed size.

    This is a bounded geometry estimate, not an assertion that occluded space
    is free. Entirely missing/truncated segments and two missing axes remain
    unknown. Initial measured dimensions and current RGB-D are both required.
    """
    if not current or not reference:return None
    lo=np.array(current['surface_q02_xyz'],float);hi=np.array(current['surface_q98_xyz'],float)
    expected=np.array(reference['surface_span_xyz'],float)
    missing=np.flatnonzero((hi[:2]-lo[:2])<.65*expected[:2])
    if len(missing)>1:return None
    inferred=[]
    if len(missing)==1:
        axis=int(missing[0]);normal=np.array(current.get('plane_normal_xyz',[0,0,0]))
        if abs(normal[axis])<.95 or current.get('plane_residual_m',1)>.003:return None
        camera=np.array(current.get('camera_center_world',[0,0,0]))
        face=float(current['surface_median_xyz'][axis]);width=float(expected[axis])
        if width<=.015:return None
        if camera[axis]>face:lo[axis],hi[axis]=face-width,face
        else:lo[axis],hi[axis]=face,face+width
        inferred.append(axis)
    height=reference.get('observed_height_m')
    if height and hi[2]-lo[2]<.65*height and abs(np.array(current.get('plane_normal_xyz',[0,0,0]))[2])<.8:
        # A visible lower edge on the calibrated table bounds the hidden top.
        # Without that current lower edge, do not invent a support height.
        if abs(lo[2]-.8)>.012:return None
        hi[2]=.8+height;inferred.append(2)
    result=copy.deepcopy(current)
    result.update(surface_q02_xyz=lo.tolist(),surface_q98_xyz=hi.tolist(),
        completion=dict(axes=inferred,method='current_planar_side_plus_public_observed_size',
                        reference_captured_at=reference.get('captured_at'),uncertainty_m=.01))
    return result


def verify(goal,snapshot,history,reference,custody=None):
    now=time.time();cat=public_catalog();objects=snapshot.get('objects',{})
    def unknown(reason):return dict(status='unknown',reason=reason)
    def known(ok,reason):return dict(status='verified' if ok else 'failed',reason=reason)
    if now-snapshot.get('captured_at',0)>THRESHOLDS['max_age_seconds']:return unknown('stale_public_observation')
    def visible(obj):
        o=objects.get(obj,{})
        if o.get('status')!='available' or now-o.get('captured_at',0)>1:return None
        return o
    recent=[h for h in history if h['control_step']<=snapshot['control_step'] and h['captured_at']>=snapshot['captured_at']-.9]
    temporal=len(recent)>=THRESHOLDS['minimum_samples'] and recent[-1]['captured_at']-recent[0]['captured_at']>=THRESHOLDS['window_seconds']
    def check(c):
        pred=c['predicate'];obj=c.get('object');o=visible(obj)
        if pred=='region':return known(c['region'] in cat['regions'],'calibrated_static_region')
        if pred=='visible':return known(True,'current_rgbd_segment') if o else unknown('object_not_observed')
        if pred=='geometry':
            ref=reference.get(obj)
            return known(True,'current_rgbd_surface_geometry') if o else unknown('extent_reference_unavailable')
        if pred=='accessible':
            if not o:return unknown('target_geometry_unavailable_for_access')
            if not temporal:return unknown('accessibility_requires_public_temporal_window')
            blockers=[];unobserved=[]
            for other,d in cat['objects'].items():
                if other!=obj and d.get('movable',False) and visible(other) is None:unobserved.append(other)
                if other==obj or not d.get('movable',False):continue
                relation=check(dict(predicate='on',object=other,support=obj))
                if relation['status']=='verified':blockers.append(other)
            if not blockers and unobserved:return dict(status='unknown',reason='catalog_objects_unobserved_in_access_check',objects=unobserved)
            result=known(not blockers,'observed_top_grasp_blockers' if blockers else 'no_observed_top_grasp_blocker')
            result.update(blockers=blockers,scope='known_catalog_upright_top_grasp; not_collision_certification')
            return result
        if pred=='empty_gripper':
            q=snapshot.get('gripper_joint_positions',[])
            if len(q)!=2:return unknown('gripper_encoder_unavailable')
            return known(max(q)>.03 or max(q)<.006,'gripper_encoder_open_or_closed_empty')
        if not temporal:return unknown('public_temporal_window_incomplete')
        if pred=='holding':
            if not o or obj not in reference:return unknown('holding_surface_or_reference_unavailable')
            offsets=[];lift=[]
            for h in recent:
                v=h.get('objects',{}).get(obj,{})
                if v.get('status')!='available':return unknown('holding_window_occluded')
                point=np.array(v['surface_median_xyz']);tcp=np.array(h['tcp_xyz'])
                q=np.array(h.get('tcp_wxyz',[1.,0.,0.,0.]))
                offsets.append(Rotation.from_quat(q[[1,2,3,0]]).inv().apply(point-tcp))
                lift.append(point[2]-reference[obj]['surface_median_xyz'][2])
            drift=float(np.max(np.linalg.norm(np.array(offsets)-np.mean(offsets,axis=0),axis=1)))
            if snapshot.get('last_gripper_command')!='closed':return known(False,'gripper_not_closed')
            near=max(np.linalg.norm(v) for v in offsets)<.09
            if custody and custody.get('object')==obj:
                fingers=snapshot.get('gripper_joint_positions',[])
                if len(fingers)!=2:return unknown('current_gripper_encoder_missing')
                if max(fingers)<.006:return known(False,'closed_empty_gripper_contradicts_custody')
                if not near or drift>=.015:return unknown('partial_surface_or_motion_does_not_establish_custody')
                return known(True,'current_relative_surface_and_gripper_support_custody')
            return known(min(lift)>.06 and near and drift<.015,'elevated_near_tcp_and_consistent_public_window')
        if pred in {'on','in_region'}:
            if not o or obj not in reference:return unknown('placed_object_geometry_unavailable')
            if snapshot.get('last_gripper_command')!='open' and (not custody or custody.get('object')==obj):return unknown('placement_requires_release_evidence')
            observed=[]
            for h in recent:
                v=h.get('objects',{}).get(obj,{})
                if v.get('status')!='available' or h['captured_at']-v.get('captured_at',0)>1:
                    return unknown('placement_window_occluded_or_stale')
                observed.append(np.array(v['surface_median_xyz']))
            if np.max(np.linalg.norm(np.array(observed)-observed[-1],axis=1))>.012:
                return unknown('placed_object_not_stable_in_public_window')
            lo=np.array(o['surface_q02_xyz']);hi=np.array(o['surface_q98_xyz']);ref=reference[obj]
            height=ref.get('observed_height_m')
            if height is None:return unknown('object_height_unavailable')
            bottom=hi[2]-height
            if pred=='on':
                support=c['support'];sup=visible(support)
                if support=='table':return known(abs(bottom-.8)<.018,'public_object_bottom_at_calibrated_table')
                if not sup:return unknown('support_geometry_unavailable')
                if cat['objects'][support]['shape']=='box':
                    sup=support_surface(sup,reference.get(support))
                    if sup is None:return unknown('support_extent_not_established_from_current_surface')
                slo=np.array(sup['surface_q02_xyz']);shi=np.array(sup['surface_q98_xyz'])
                center=(lo[:2]+hi[:2])/2
                overlap=np.maximum(0,np.minimum(hi[:2],shi[:2])-np.maximum(lo[:2],slo[:2]))
                contained=np.all(center>=slo[:2]+.003) and np.all(center<=shi[:2]-.003) and np.prod(overlap)/max(1e-9,np.prod(hi[:2]-lo[:2]))>.4
                return known(contained and abs(bottom-shi[2])<.018,'visible_footprint_and_support_height')
            region=cat['regions'][c['region']];rlo,rhi=np.array(region['bounds_xy'])
            return known(np.all(lo[:2]>=rlo) and np.all(hi[:2]<=rhi) and abs(bottom-region['surface_z'])<.018,'visible_footprint_inside_calibrated_region')
        return unknown('predicate_has_no_public_verifier')
    results=[dict(condition=c,**check(c)) for c in goal['all']]
    status='failed' if any(c['status']=='failed' for c in results) else 'unknown' if any(c['status']=='unknown' for c in results) else 'verified'
    return dict(status=status,conditions=results,evidence_ref=snapshot.get('evidence_ref'),scope='observed_supported_tabletop_relations')
