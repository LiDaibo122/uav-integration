import json
import unittest

from uav_ground_bridge.core import CommandHandler, TelemetryCache, dumps


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.cache = TelemetryCache({'uav1': '/uav1'}, 3, lambda: self.now, lambda: self.now)
        self.handler = CommandHandler(self.cache, clock=lambda: self.now)
        self.command = dict(schema_version=1, command_id='cmd-1', mission_id='mission-1',
                            vehicle_id='uav1', action='query_state', issued_at=99,
                            expires_at=110, payload={})

    def send(self, **changes):
        return self.handler.handle(json.dumps(dict(self.command, **changes)))

    def test_query_keeps_missing_data_unknown(self):
        result = self.send()
        self.assertEqual(result['phase'], 'completed')
        self.assertFalse(result['executed'])
        self.assertIsNone(result['telemetry']['sources']['state']['data'])
        self.assertTrue(result['telemetry']['sources']['state']['stale'])

    def test_flight_commands_never_claim_execution(self):
        for action in ('takeoff', 'task_path', 'land_home', 'cancel', 'anything'):
            for _ in range(2):
                result = self.send(action=action)
                self.assertEqual(result['code'], 'EXECUTION_NOT_IMPLEMENTED')
                self.assertEqual(result['phase'], 'rejected')
                self.assertFalse(result['executed'])

    def test_expired_unknown_and_future_commands(self):
        self.assertEqual(self.send(expires_at=100)['code'], 'EXPIRED')
        self.assertEqual(self.send(vehicle_id='uav99')['code'], 'UNKNOWN_VEHICLE')
        self.assertEqual(self.send(issued_at=106)['code'], 'CLOCK_SKEW')

    def test_malformed_input_rejected(self):
        for raw in ('[]', '{', '{"issued_at":NaN}', 'x' * 65537):
            self.assertEqual(self.handler.handle(raw)['code'], 'INVALID_COMMAND')
        for changes in ({'issued_at': True}, {'schema_version': True}, {'command_id': ''},
                        {'payload': []}, {'expires_at': 98}, {'issued_at': float('inf')}):
            self.assertEqual(self.send(**changes)['code'], 'INVALID_COMMAND')

    def test_cache_staleness_and_copy_isolation(self):
        data = {'armed': True}
        self.cache.update('uav1', 'state', data, 25)
        data['armed'] = False
        snapshot = self.cache.snapshot('uav1')
        self.assertTrue(snapshot['sources']['state']['data']['armed'])
        self.assertFalse(snapshot['sources']['state']['stale'])
        self.now += 4
        self.assertTrue(self.cache.snapshot('uav1')['sources']['state']['stale'])
        self.assertEqual(self.cache.snapshot('uav1')['sources']['state']['source_stamp_ros'], 25)
        json.loads(dumps(snapshot))


if __name__ == '__main__':
    unittest.main()
