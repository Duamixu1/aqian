import unittest
from unittest.mock import patch
from pineacam_app.voice_sim import Tags, dispatch, command_from_heard, TextFilter, ToolRejected, LinkHealth


class VoiceTests(unittest.TestCase):
    def test_gesture_authorization_expires_and_is_single_use(self):
        from pineacam_app.voice_sim import GestureGate
        gate = GestureGate()
        self.assertIsNone(gate.resolve('', 'open_palm', now=1))
        self.assertIsNone(gate.resolve('不要开启手势控制', 'none', now=1))
        self.assertIsNone(gate.resolve('', 'fist', now=2))
        gate.resolve('开启手势控制', 'none', now=3)
        self.assertIsNone(gate.resolve('不要起飞', 'open_palm', now=3.5))
        self.assertEqual(gate.resolve('', 'open_palm', now=4), 'takeoff')
        self.assertIsNone(gate.resolve('', 'open_palm', now=5))
        gate.resolve('开启手势控制', 'none', now=6)
        self.assertIsNone(gate.resolve('', 'fist', now=21))
        gate.resolve('开启手势控制', 'none', now=22)
        gate.resolve('关闭手势控制', 'fist', now=23)
        self.assertIsNone(gate.resolve('', 'fist', now=24))

    def test_visual_tags_require_authorization_and_preserve_voice_priority(self):
        from pineacam_app.voice_sim import GestureGate
        gate = GestureGate()
        def turn(text):
            return Tags(strict=True, gestures=gate).add(text)
        self.assertEqual(turn('[gesture:open_palm][action:none]'), ('none', 'unknown'))
        turn('[heard:开启手势控制][gesture:none][action:none]')
        parser = Tags(strict=True, gestures=gate)
        self.assertIsNone(parser.add('[heard:看看手势][gesture:open_'))
        self.assertIsNone(parser.add('palm]'))
        self.assertEqual(parser.add('[action:none]'), ('takeoff', 'unknown'))
        self.assertIsNone(parser.add('[gesture:open_palm][action:none]'))
        self.assertEqual(turn('[gesture:fist][action:none]'), ('none', 'unknown'))
        turn('[heard:开启手势控制][action:none]')
        self.assertEqual(turn('[gesture:fist][action:none]'), ('land', 'unknown'))
        turn('[heard:开启手势控制][action:none]')
        self.assertEqual(turn('[heard:危险][gesture:open_palm][action:estop]'), ('estop', 'unknown'))

    def test_heartbeat_retries_transport_once_but_not_rejection(self):
        import urllib.error
        from pineacam_app.voice_sim import control_heartbeat
        with patch('pineacam_app.voice_sim.tool_request', side_effect=[urllib.error.URLError('timeout'), {'ok': True}]) as request:
            self.assertEqual(control_heartbeat({}, 'session'), {'ok': True})
            self.assertEqual(request.call_count, 2)
            self.assertEqual(request.call_args.kwargs['timeout'], 0.8)
        with patch('pineacam_app.voice_sim.tool_request', side_effect=ToolRejected(409, 'locked')) as request:
            with self.assertRaises(ToolRejected):
                control_heartbeat({}, 'session')
            self.assertEqual(request.call_count, 1)
        with patch('pineacam_app.voice_sim.tool_request', side_effect=TimeoutError) as request:
            with self.assertRaises(TimeoutError):
                control_heartbeat({}, 'session')
            self.assertEqual(request.call_count, 2)

    def test_complete_text_cleanup_remains_available_to_board_ui(self):
        from pineacam_app.voice_sim import clean_text
        self.assertEqual(clean_text('收到[heard:起飞][emotion:calm][gesture:open_palm][action:takeoff]'), '收到')

    def test_delayed_cloud_ping_does_not_expire_healthy_lan_link(self):
        health = LinkHealth(now=100)
        health.media_seen = 102.4
        self.assertTrue(health.ready(now=102.5))
        health.media_seen = 105
        self.assertTrue(health.ready(now=105.9))
        self.assertFalse(health.ready(now=106))

    def test_media_stall_or_missing_capture_prevents_flight(self):
        health = LinkHealth(now=100)
        self.assertFalse(health.ready(now=100))
        health.media_seen = 100
        health.cloud_seen = 102.9
        self.assertFalse(health.ready(now=103))

    def test_split_tags_and_no_repeated_command(self):
        parser = Tags()
        self.assertIsNone(parser.add('收到 [emotion:happy][act'))
        self.assertEqual(parser.add('ion:spin]'), ('spin', 'happy'))
        self.assertIsNone(parser.add(' [action:spin]'))
        self.assertEqual(parser.add('[action:estop]'), ('estop', 'happy'))
        self.assertIsNone(parser.add('[action:estop]'))

    def test_unknown_and_unlabelled_text_do_not_act(self):
        parser = Tags()
        self.assertIsNone(parser.add('不要起飞 [action:flip]'))
        self.assertEqual(parser.add('[emotion:uncertain][action:none]'), ('none', 'unknown'))

    def test_real_server_refused_before_post(self):
        config = {'tools': {'custom': {'http': [
            {'name': 'drone_action', 'url': 'http://localhost/action', 'headers': {'Authorization': 'Bearer test'}},
            {'name': 'drone_state', 'url': 'http://localhost/state'}]}}}
        with patch('urllib.request.urlopen') as request:
            request.return_value.__enter__.return_value.read.return_value = b'{"dry_run":false}'
            with self.assertRaisesRegex(RuntimeError, 'refuses'):
                dispatch(config, 'takeoff', 'unknown')
            self.assertEqual(request.call_count, 1)

    def test_strict_voice_gate_rejects_negation_quotes_and_hypotheticals(self):
        for heard in ('不要起飞', '别起飞', '他说起飞', '如果起飞', '你能起飞吗', '不要转圈', '不要降落'):
            self.assertEqual(command_from_heard(heard), 'none')
            for name in ('takeoff', 'spin', 'land', 'estop'):
                parser = Tags(strict=True)
                self.assertIsNone(parser.add(f'[heard:{heard}][emotion:unknown][action:{name}]'))

    def test_live_commands_require_matching_heard_tag(self):
        for heard, name in [('起飞', 'takeoff'), ('转个圈', 'spin'), ('降落', 'land'), ('危险', 'estop')]:
            parser = Tags(strict=True)
            self.assertIsNone(parser.add(f'[heard:{heard}][emotion:calm][act'))
            self.assertEqual(parser.add(f'ion:{name}]'), (name, 'calm'))
            self.assertIsNone(parser.add(f'[action:{name}]'))
        self.assertIsNone(Tags(strict=True).add('[action:takeoff]'))
        self.assertIsNone(Tags(strict=True).add('[heard:降落][action:takeoff]'))

    def test_split_tags_never_leak_to_screen(self):
        visible = TextFilter()
        self.assertEqual(visible.add('收到[hea'), '收到')
        self.assertEqual(visible.add('rd:起飞][emotion:calm][act'), '')
        self.assertEqual(visible.add('ion:takeoff]。'), '。')

    def test_live_requires_watchdog_and_real_server(self):
        with patch('pineacam_app.voice_sim.tool_request', return_value={'dry_run': True}) as request:
            with self.assertRaisesRegex(RuntimeError, 'requires real-flight'):
                dispatch({}, 'takeoff', 'unknown', simulation=False, session='test')
            self.assertEqual(request.call_count, 1)

    def test_rejection_preserves_server_reason_without_headers(self):
        import io
        import urllib.error
        from pineacam_app.voice_sim import tool_request
        cfg = {'tools': {'custom': {'http': [
            {'name': 'drone_action', 'headers': {'Authorization': 'Bearer test'}},
            {'name': 'drone_state', 'url': 'http://localhost/state'}]}}}
        error = urllib.error.HTTPError('http://localhost/action', 409, 'Conflict', {},
                                      io.BytesIO(b'{"error":"take off first; motion is disabled on the ground"}'))
        with patch('urllib.request.urlopen', side_effect=error):
            with self.assertRaises(ToolRejected) as result:
                tool_request(cfg, '/action', {'name': 'spin'})
            self.assertEqual(result.exception.status, 409)
            self.assertIn('take off first', result.exception.reason)


if __name__ == '__main__':
    unittest.main()
