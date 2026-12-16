"""Focused handoff checks against the isolated bounded placement code."""
import unittest
from unittest.mock import Mock

from test_tabletop_actions import ActionBoundaryTests
from agentic_cap.tabletop_actions import tools


class PlaceHandoffTests(unittest.TestCase):
    def setup_action(self, states, waited):
        backend, segment = ActionBoundaryTests().backend(
            'place_in_region', dict(object='block_a', region='left'))
        backend.verify = Mock(side_effect=[dict(status=status) for status in states])
        backend.wait_public_effect = Mock(return_value=dict(status=waited))
        backend.reference = {'block_a': {'observed_height_m': .04}}
        backend._geometry_packet = Mock(return_value=({}, {}, {
            'surface_q02_xyz': [0., 0., .94], 'surface_q98_xyz': [.03, .03, .98],
        }))
        return backend, segment, tools(backend, segment)['plan_place']

    def test_wait_only_for_unknown_and_use_new_verified_evidence(self):
        backend, segment, place = self.setup_action(['unknown', 'verified'], 'verified')
        identifier = place('block_a', region='left')
        self.assertIn(identifier, backend.plans)
        backend.wait_public_effect.assert_called_once_with(
            segment, {'all': [{'predicate': 'holding', 'object': 'block_a'}]})
        backend._move_trajectory.assert_not_called()

    def test_unknown_timeout_and_contradiction_refuse_placement(self):
        cases = [('unknown', 'unknown', True), ('unknown', 'failed', True),
                 ('failed', 'verified', False)]
        for first, waited, should_wait in cases:
            with self.subTest(first=first, waited=waited):
                backend, _, place = self.setup_action([first], waited)
                with self.assertRaisesRegex(ValueError, 'Current holding evidence'):
                    place('block_a', region='left')
                self.assertEqual(backend.wait_public_effect.called, should_wait)
                backend._geometry_packet.assert_not_called()
                self.assertFalse(backend.plans)

    def test_recheck_after_geometry_acquisition(self):
        backend, _, place = self.setup_action(['verified', 'unknown'], 'verified')
        with self.assertRaisesRegex(ValueError, 'Current holding evidence'):
            place('block_a', region='left')
        backend.wait_public_effect.assert_not_called()
        self.assertFalse(backend.plans)


if __name__ == '__main__':
    unittest.main()
