import unittest
from unittest.mock import patch
from pineacam_app.voice_sim import Tags, dispatch


class VoiceTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
