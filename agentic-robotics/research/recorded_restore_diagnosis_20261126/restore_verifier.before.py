            obj=goal['all'][0]['object'];record=self.recorded_descent
            ok=bool(record and record['object']==obj and record['revision']==self.episode.revision
                and snapshot.get('last_gripper_command')=='closed'
                and max(abs(self.encoder-np.array(record['trajectory'].joint_positions[-1])))<.05
                and all(snapshot.get('object_versions',{}).get(k)==v for k,v in record['other_versions'].items()))
            return dict(status='verified' if ok else 'unknown',reason='recorded_reverse_path' if ok else 'recorded_restore_not_available',scope='same_goal_and_observed_scene; not_new_motion_certification')