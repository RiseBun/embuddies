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
                        reference_captured_at=reference.get('captured_at'),reference_evidence_source=reference.get('evidence_source'),uncertainty_m=.01))
    return result
