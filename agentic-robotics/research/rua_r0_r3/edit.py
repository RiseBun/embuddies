from pathlib import Path
p=Path('cap-runtime/agentic_cap/libero_backend.py')
s=p.read_text()
def change(a,b):
 global s
 assert s.count(a)==1,(a,s.count(a))
 s=s.replace(a,b)
change("class LiberoBackend:", "from . import rua_geometry\n\n\nclass LiberoBackend:")
change("        self.failed_grasp_keys = set()", """        self.failed_grasp_keys = set()
        self.rua_level = {"r1": 1, "r2": 2, "r3": 3}.get(os.environ.get("RUA_TRIAL"), 0)
        self.retired_contacts = []
        self.last_release = None
        self.grasp_depth = None""")
change("    ys, xs = np.nonzero(mask_bool)","    ys, xs = np.nonzero(mask_bool)")
change("            geom['score'] = round(float(s.score), 4)", """            if self.rua_level:
                geom['axis_quat'] = rua_geometry.footprint(_project_cam(cam, mask)[1])
            geom['score'] = round(float(s.score), 4)""")
change("        if min(ex, ey) > 0.072:", """        axis_q = entry.get('axis_quat') if self.rua_level and ez < 0.045 else None
        if min(ex, ey) > 0.072 and axis_q is None:""")
change("            for idx, (q, tag) in enumerate(ori_pair):", """            if self.rua_level:
                gz = rua_geometry.depth(lo[2], hi[2])
                if axis_q is not None:
                    ori_pair = ((axis_q, 'oriented_narrow'),) + tuple(
                        (q, tag) for q, tag in ori_pair if abs(np.dot(q, axis_q)) < .997)
            for idx, (q, tag) in enumerate(ori_pair):""")
change("            if not filtered:\n                # Reset tabu", """            if b.rua_level >= 2:
                filtered = rua_geometry.distinct(all_cands, b.retired_contacts)
                if not filtered:
                    return _finish('execute_grasp_transaction', dict(
                        status='unknown', reason='unchanged_exhausted_contacts_relocalize', attempts=[],
                        target=target_name, arm=a['arm']))
            elif not filtered:
                # Reset tabu""")
change("                att = dict(candidate_key=ckey, provider=cand.get('provider'), approach_xyz=cand['approach_xyz'], contact_xyz=cand['contact_xyz'])", """                att = dict(candidate_key=ckey, provider=cand.get('provider'), approach_xyz=cand['approach_xyz'], contact_xyz=cand['contact_xyz'])
                if b.rua_level >= 2:
                    b.retired_contacts.append((ckey, con.copy()))""")
change("                        return _finish('execute_grasp_transaction', dict(", """                        if b.rua_level >= 2:
                            b.retired_contacts.pop()
                            b.last_release = None
                        if b.rua_level:
                            b.grasp_depth = float(con[2] - entry['bbox_min_xyz'][2])
                        return _finish('execute_grasp_transaction', dict(""")
change("                    if not still_there:", """                    if self.rua_level >= 2 and not still_there:
                        reason = rua_geometry.unresolved_hold(grip_norm, prior_xyz, fresh_insts, tcp)
                        if reason:
                            results.append(dict(condition=cond, status='unknown', reason=reason))
                            continue
                    if not still_there:""")
change("                if not obj_insts or not sup_insts:", """                if self.rua_level >= 2 and pred == 'inside' and not obj_insts and sup_insts:
                    try:
                        _, _, obj_insts = self._segment_instances(_base_query(obj), 'wrist')
                    except (ValueError, RuntimeError):
                        obj_insts = []
                if not obj_insts or not sup_insts:""")
change("                        if pred == 'inside':\n                            in_xy", """                        if self.rua_level >= 2:
                            # A partially visible object must not certify its own support.
                            if np.linalg.norm(oc - sup_center) < .012 and np.linalg.norm((ohi-olo)-(sup_hi-sup_lo)) < .022:
                                continue
                            if pred == 'inside' and (np.any(oc[:2] < sup_lo[:2]) or np.any(oc[:2] > sup_hi[:2])
                                                    or ohi[2] > sup_hi[2]+.012):
                                continue
                            if pred == 'on' and xy_d > max(.028, sup_radius * .60):
                                continue
                        if pred == 'inside':
                            in_xy""")
change("            all_cands = b._build_grasp_candidates(target_name, entry, max_candidates=6)", """            if b.rua_level >= 2 and b.last_release and b.last_release['object'] == target_name:
                # Don't execute stale pre-release coordinates behind an occlusion.
                _, _, observed = b._segment_instances(_base_query(target_name), 'overview')
                if len(observed) != 1:
                    return _finish('execute_grasp_transaction', dict(status='unknown',
                        reason='released_instance_needs_relocalization', target=target_name, attempts=[]))
                entry = observed[0]
                with b._obs_lock:
                    b.objects[target_name] = entry
            all_cands = b._build_grasp_candidates(target_name, entry, max_candidates=6)""")
change("            cands = b._build_place_candidates(dest_name, entry, clearance_m=clearance, offset_xy=a.get('offset_xy'))", """            if b.rua_level and 'clearance_m' not in a and b.held_hint == obj_name and b.grasp_depth is not None:
                # Account for the distance from the contact to the bottom of the held object.
                clearance = float(np.clip(b.grasp_depth + .009, .022, .115))
            cands = b._build_place_candidates(dest_name, entry, clearance_m=clearance, offset_xy=a.get('offset_xy'))""")
change("            # 4. Retract vertically out of sightline", """            if b.rua_level >= 2:
                b.last_release = dict(object=obj_name, destination=dest_name, tick=b.tick)
            b.grasp_depth = None
            # 4. Retract vertically out of sightline""")
p.write_text(s)
