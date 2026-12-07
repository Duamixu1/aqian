"""Integration regressions: persistence, control ownership and live client/server contract."""
import http.client
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from pet_server.actions import FlightCheck
from pet_server.config import Config
from pet_server.drone import Drone
from pet_server.server import Service, make_server
from pet_server.skills import SkillStore
from pineacam_app.commands import parse_skill_command
from pineacam_app.voice_sim import Tags, ToolRejected, control_heartbeat, dispatch


class PersistenceTests(unittest.TestCase):
    def test_restart_keeps_sequence_and_requires_explicit_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'skills.json'
            store = SkillStore(path)
            store.save('得意一下', ['spin', 'nod'])
            loaded = SkillStore(path)
            self.assertEqual(loaded.get('得意一下'), ['spin', 'nod'])
            with self.assertRaises(ValueError):
                loaded.save('得意一下', ['hover'])
            self.assertEqual(SkillStore(path).get('得意一下'), ['spin', 'nod'])
            loaded.save('得意一下', ['hover'], overwrite=True)
            self.assertEqual(SkillStore(path).get('得意一下'), ['hover'])

    def test_failed_atomic_write_preserves_memory_and_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'skills.json'
            store = SkillStore(path)
            store.save('原动作', ['hover'])
            with patch('pet_server.skills.os.replace', side_effect=OSError('disk unavailable')):
                with self.assertRaises(OSError):
                    store.save('新动作', ['nod'])
            self.assertEqual(store.list(), SkillStore(path).list())
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_skill_language_never_accepts_flight_toggles_or_code(self):
        store = SkillStore()
        for name, steps in [('x', ['takeoff']), ('x', ['land']), ('x', ['estop']),
                            ('x', ['eval(1)']), ('x', []), ('x', ['nod'] * 9),
                            ('../file', ['nod']), ('x', [None])]:
            with self.subTest(name=name, steps=steps), self.assertRaises(ValueError):
                store.save(name, steps)
        self.assertEqual(store.list(), [])

    def test_corrupt_file_does_not_silently_reset_user_skills(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'skills.json'
            path.write_text('{broken', encoding='utf-8')
            with self.assertRaises(ValueError):
                SkillStore(path)
            self.assertEqual(path.read_text(), '{broken')


class ControlFixture(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        config = replace(Config(), arm_hold=0, arm_release=0, climb_time=0,
                         shutdown_wait=0, spin_time=.3, nod_time=.01)
        self.drone = Drone(dry_run=True, config=config)
        self.flight = FlightCheck(self.drone)
        self.service = Service(self.flight, 'test-token', voice_watchdog=True, clock=lambda: self.now)

    def tearDown(self):
        self.service.close()

    def ready(self):
        self.service.heartbeat({'session':'voice-1', 'connected':True})

    def takeoff(self):
        self.ready()
        self.service.action({'name':'takeoff'}, 'voice-1')
        self.flight._worker.join(1)

class ControlTests(ControlFixture):
    def test_fresh_voice_session_required_before_movement(self):
        with self.assertRaisesRegex(RuntimeError, 'fresh heartbeat'):
            self.service.action({'name':'takeoff'}, 'voice-1')
        self.ready()
        with self.assertRaises(RuntimeError):
            self.service.action({'name':'takeoff'}, 'other')
        self.service.action({'name':'takeoff'}, 'voice-1')
        self.flight._worker.join(1)
        self.assertTrue(self.flight.flying)

    def test_voice_timeout_cannot_be_cleared_by_reconnection(self):
        self.takeoff()
        self.now += 3
        self.service.check_watchdog()
        self.assertIn('heartbeat timeout', self.drone.error)
        with self.assertRaises(RuntimeError):
            self.ready()
        self.assertEqual(self.drone._axes, (0.0,) * 4)

    def test_manual_owner_blocks_voice_motion_but_not_landing(self):
        self.takeoff()
        self.service.control({'mode':'manual','session':'page-1'})
        with self.assertRaisesRegex(RuntimeError, 'another page'):
            self.service.control({'mode':'manual','session':'page-2'})
        with self.assertRaises(RuntimeError):
            self.service.action({'name':'nod'}, 'voice-1')
        with self.assertRaises(RuntimeError):
            self.service.action({'name':'nod'}, 'page-2', manual=True)
        self.service.action({'name':'land'}, 'voice-1')
        self.flight._worker.join(1)
        self.assertFalse(self.flight.flying)

    def test_voice_disconnect_does_not_kill_manual_owner(self):
        self.ready()
        self.service.control({'mode':'manual','session':'page-1'})
        self.service.heartbeat({'session':'voice-1','connected':False})
        self.assertIsNone(self.drone.error)
        self.service.action({'name':'takeoff'}, 'page-1', manual=True)
        self.flight._worker.join(1)
        self.assertTrue(self.flight.flying)

    def test_manual_timeout_is_latched_without_voice_watchdog(self):
        self.service.voice_watchdog = False
        self.service.control({'mode':'manual','session':'page-1'})
        self.now += 3
        self.service.check_watchdog()
        self.assertIn('manual heartbeat timeout', self.drone.error)
        with self.assertRaises(RuntimeError):
            self.service.control({'mode':'manual','session':'page-1'})

    def test_release_requires_ground_confirmation_and_new_voice_heartbeat(self):
        self.takeoff()
        self.service.control({'mode':'manual','session':'page-1'})
        with self.assertRaises(RuntimeError):
            self.service.control({'mode':'voice','session':'page-1','confirm_grounded':True})
        self.service.action({'name':'land'}, 'page-1', manual=True)
        self.flight._worker.join(1)
        with self.assertRaises(RuntimeError):
            self.service.control({'mode':'voice','session':'page-1'})
        self.service.control({'mode':'voice','session':'page-1','confirm_grounded':True})
        with self.assertRaises(RuntimeError):
            self.service.action({'name':'takeoff'}, 'voice-1')
        self.ready()
        self.assertTrue(self.service.state()['voice_ready'])

    def test_foreign_disconnect_cannot_clear_voice_owner(self):
        self.ready()
        self.service.heartbeat({'session':'foreign','connected':False})
        self.assertTrue(self.service.state()['voice_ready'])
        self.assertIsNone(self.drone.error)

    def test_saving_is_nonflight_and_ground_execution_is_rejected(self):
        self.service.save_skill({'name':'得意一下','steps':['spin','nod']})
        self.assertIsNone(self.flight.busy)
        self.assertFalse(self.flight.flying)
        self.ready()
        with self.assertRaisesRegex(RuntimeError, 'take off first'):
            self.service.run_skill({'name':'得意一下'}, 'voice-1')

    def test_sequence_order_and_neutral_axes_on_completion(self):
        self.takeoff()
        self.service.save_skill({'name':'点头两次','steps':['nod','nod']})
        original = self.flight._execute
        with patch.object(self.flight, '_execute', wraps=original) as execute:
            self.service.run_skill({'name':'点头两次'}, 'voice-1')
            self.flight._worker.join(2)
        self.assertFalse(self.flight._worker.is_alive())
        self.assertEqual([call.args[0] for call in execute.call_args_list], ['nod','nod'])
        self.assertEqual(self.drone._axes, (0.0,) * 4)
        self.assertIsNone(self.flight.busy)

    def test_land_interrupts_sequence_without_resuming_remaining_steps(self):
        self.takeoff()
        self.service.save_skill({'name':'打断测试','steps':['spin','nod','nod']})
        started = threading.Event()
        proceed = threading.Event()
        original = self.flight._execute
        def execute(action):
            if action == 'spin':
                started.set()
                if not proceed.wait(2):
                    raise RuntimeError('test worker barrier timed out')
            return original(action)
        with patch.object(self.flight, '_execute', side_effect=execute) as calls:
            self.service.run_skill({'name':'打断测试'}, 'voice-1')
            self.assertTrue(started.wait(1))
            with self.assertRaisesRegex(RuntimeError, 'busy:'):
                self.service.run_skill({'name':'打断测试'}, 'voice-1')
            self.service.action({'name':'land'}, 'voice-1')
            self.service.action({'name':'hover'}, 'voice-1')
            proceed.set()
            self.flight._worker.join(2)
        self.assertEqual([call.args[0] for call in calls.call_args_list], ['spin','land'])
        self.assertFalse(self.flight.flying)
        self.assertEqual(self.drone._axes, (0.0,) * 4)

    def test_estop_cancels_sequence_and_does_not_toggle_arm(self):
        self.takeoff()
        with patch.object(self.drone, 'press_arm') as arm:
            self.flight.request_sequence('停控测试', ['spin', 'nod'])
            self.flight.emergency()
            self.flight._worker.join(1)
        arm.assert_not_called()
        self.assertIsNotNone(self.drone.error)
        self.assertIsNone(self.flight.busy)

    def test_shutdown_flag_does_not_skip_transport_cleanup(self):
        self.service.stopping = True
        self.service.close()
        self.assertFalse(self.service._watchdog.is_alive())
        self.assertFalse(self.drone._thread.is_alive())

    def test_long_sequence_budget_rejected_before_movement(self):
        self.drone.config = replace(self.drone.config, spin_time=3)
        self.takeoff()
        with self.assertRaises(ValueError):
            self.flight.request_sequence('过长', ['spin'] * 8)
        self.assertIsNone(self.flight.busy)


class SkillSpeechTests(unittest.TestCase):
    def test_exact_grammar_and_split_stream_execute_once(self):
        parser = Tags(strict=True)
        self.assertIsNone(parser.add('[heard:记住动作得意一下：转圈，点头，点头][emotion:happy][action:no'))
        result = parser.add('ne]')
        self.assertEqual(result, ({'kind':'save','name':'得意一下','steps':['spin','nod','nod']}, 'happy'))
        self.assertIsNone(parser.add('下一句[action:none]'))
        self.assertEqual(Tags(strict=True).add('[heard:执行动作得意一下][action:none]'),
                         ({'kind':'run','name':'得意一下'}, 'unknown'))

    def test_negations_quotes_and_unknown_motion_never_become_a_skill(self):
        for heard in ['不要执行动作得意一下','他说执行动作得意一下','如果执行动作得意一下',
                      '记住动作翻跟头：翻滚','记住动作起飞：起飞','记住动作停：紧急停控',
                      '记住动作太多：'+','.join(['点头']*9)]:
            with self.subTest(heard=heard):
                self.assertIsNone(parse_skill_command(heard))
                self.assertEqual(Tags(strict=True).add('[heard:'+heard+'][action:none]'), ('none','unknown'))


class HTTPContractTests(ControlFixture):
    def setUp(self):
        super().setUp()
        self.server = make_server(('127.0.0.1', 0), self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval':.01})
        self.thread.start()
        origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.config = {'tools':{'custom':{'http':[
            {'name':'drone_action','headers':{'Authorization':'Bearer test-token'}},
            {'name':'drone_state','url':origin+'/state'}]}}}

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        super().tearDown()

    def test_live_client_and_checked_in_server_share_heartbeat_and_skill_contract(self):
        # Present real-flight state through HTTP, while the transport remains dry-run.
        original = self.service.state
        with patch.object(self.service, 'state', side_effect=lambda: dict(original(), dry_run=False)):
            self.assertTrue(control_heartbeat(self.config, 'voice-1')['ok'])
            self.assertEqual(dispatch(self.config, {'kind':'save','name':'得意一下','steps':['nod']},
                                      'happy', simulation=False, session='voice-1')['status'], 'saved_not_executed')
            with self.assertRaises(ToolRejected) as error:
                dispatch(self.config, {'kind':'run','name':'得意一下'}, 'unknown', simulation=False, session='voice-1')
            self.assertEqual(error.exception.status, 409)
            self.assertIn('take off first', str(error.exception))
            dispatch(self.config, 'takeoff', 'unknown', simulation=False, session='voice-1')
            self.flight._worker.join(1)
            dispatch(self.config, {'kind':'run','name':'得意一下'}, 'unknown', simulation=False, session='voice-1')
            self.flight._worker.join(1)
            self.assertIsNone(self.flight.busy)
            self.assertTrue(self.flight.flying)

    def test_dashboard_assets_public_but_all_project_data_requires_token(self):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        for path in ['/', '/app.js', '/style.css', '/state', '/skills', '/events']:
            connection.request('GET', path)
            response = connection.getresponse()
            content = response.read()
            self.assertEqual(response.status, 200 if path in ['/', '/app.js', '/style.css'] else 401)
            self.assertNotIn(b'Bearer test-token', content)
        connection.close()

    def test_malformed_json_body_gets_bounded_error(self):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        connection.request('POST', '/skills', b'{bad', {'Authorization':'Bearer test-token'})
        response = connection.getresponse()
        self.assertEqual(response.status, 400)
        self.assertFalse(json.loads(response.read())['ok'])
        connection.close()
