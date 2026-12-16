"""Isolated symbolic fault injection for a real-model recovery pilot."""
import argparse
import json
import os
from pathlib import Path

from agentic_cap.core import Manager
from agentic_cap.server import serve
from experiments.model_recovery_fixture import RecoveryFixture


class PilotFixture(RecoveryFixture):
    def tools(self, segment):
        tools = super().tools(segment)
        if self.mode != 'transient':
            return tools
        plan_place = tools['plan_place']

        def plan_region(object_id, support=None, region=None):
            if region is not None and not self.fault_triggered:
                self.episode.checkpoint(segment)
                self.fault_triggered = True
                self.episode.event('fixture_fault_injected', fault='transient_region_planner_failure', fixture_only=True)
                raise ValueError('The region planner timed out before generating a trajectory. No motion was performed.')
            return plan_place(object_id, support=support, region=region)

        tools['plan_place'] = plan_region
        return tools


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--records', required=True, type=Path)
    parser.add_argument('--mode', choices=['recoverable', 'persistent', 'transient'], required=True)
    args = parser.parse_args()
    os.environ['MODEL_RECOVERY_FAULT'] = args.mode
    manager = Manager(str(args.records), PilotFixture)
    server = serve(manager, '127.0.0.1', 0, os.environ['CAP_RUNTIME_TOKEN'])
    print(json.dumps({'port': server.server_address[1]}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        states = []
        for episode in manager.episodes.values():
            episode.close()
            backend = episode.backend
            states.append(dict(id=episode.id, held=backend.held, relations=backend.relations,
                               regions=backend.regions, resets=backend.reset_count,
                               fault_triggered=backend.fault_triggered,
                               fault_active=backend.fault_active, fault_views=backend.fault_views))
        (args.records.parent / 'closed-symbolic-state.json').write_text(json.dumps(states, indent=2))
        server.server_close()


if __name__ == '__main__':
    main()
