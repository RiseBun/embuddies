"""Controlled planning-input faults with real MuJoCo execution and public sensing."""
import argparse
import json
import os
import time

from agentic_cap.core import Manager
from agentic_cap.server import runtime_provenance, serve
from agentic_cap.tabletop_backend import TabletopBackend


class PilotBackend(TabletopBackend):
    def __init__(self, episode, mode):
        super().__init__(episode, evaluation=True)
        self.mode = mode
        self.faulted = False
        self.must_refresh = False

    def tools(self, segment):
        tools = super().tools(segment)
        plan_place = tools['plan_place']
        plan_grasp = tools['plan_grasp']
        inspect_object = tools['inspect_object']
        episode = self.episode

        def place(object_id, support=None, region=None):
            if self.mode == 'transient' and region is not None and not self.faulted:
                episode.checkpoint(segment)
                self.faulted = True
                episode.event('recovery_trial_fault_started', fault='transient_region_planning_timeout',
                              object=object_id, segment_id=segment['id'], before_motion=True)
                raise ValueError('Region placement planning timed out before motion. No trajectory was dispatched.')
            return plan_place(object_id, support=support, region=region)

        def grasp(object_id):
            if self.mode == 'refresh':
                episode.checkpoint(segment)
                if not self.faulted:
                    self.faulted = self.must_refresh = True
                    episode.event('recovery_trial_fault_started', fault='grasp_planner_input_invalidated',
                                  object=object_id, segment_id=segment['id'], before_motion=True)
                if self.must_refresh:
                    raise ValueError('Grasp planner input was invalidated before motion. Current object geometry could not be used for planning.')
            return plan_grasp(object_id)

        def inspect(object_id, evidence='geometry'):
            if self.mode != 'refresh' or not self.must_refresh or evidence != 'geometry':
                return inspect_object(object_id, evidence)
            episode.checkpoint(segment)
            if object_id != self.fault_object:
                return inspect_object(object_id, evidence)
            before = self.tick
            self.reacquire.put(object_id)
            result = inspect_object(object_id, evidence)
            if result.get('status') != 'available':
                return result
            end = time.monotonic() + 5
            requirement = {'all': [dict(predicate='geometry', object=object_id)]}
            with episode.cv:
                while time.monotonic() < end:
                    episode.checkpoint(segment)
                    current = episode.observe()
                    source = current.get('objects', {}).get(object_id, {}).get('evidence_source', {})
                    step = source.get('control_step', -1)
                    if step > before and self.verify(requirement, current).get('status') == 'verified':
                        self.must_refresh = False
                        episode.event('recovery_trial_fault_cleared', fault='grasp_planner_input_invalidated',
                                      object=object_id, segment_id=segment['id'],
                                      source=source, inspection_started_at_control_step=before)
                        return result
                    episode.cv.wait(.05)
            raise ValueError('A new verified object-geometry frame was not obtained inside the inspection window.')

        def bound_grasp(object_id):
            if self.mode == 'refresh' and not self.faulted:
                self.fault_object = object_id
            return grasp(object_id)

        return dict(tools, plan_place=place, plan_grasp=bound_grasp, inspect_object=inspect)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--records', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--mode', choices=['transient', 'refresh'], required=True)
    args = parser.parse_args()
    manager = Manager(args.records, lambda episode: PilotBackend(episode, args.mode))
    server = serve(manager, '127.0.0.1', args.port, os.environ['CAP_RUNTIME_TOKEN'], runtime_provenance('cap'))
    print(json.dumps({'port': server.server_address[1]}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for episode in manager.episodes.values():
            episode.close()
        server.server_close()


if __name__ == '__main__':
    main()
