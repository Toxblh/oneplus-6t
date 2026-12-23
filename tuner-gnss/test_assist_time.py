import unittest
from unittest.mock import Mock, patch
import struct

import assist_time


class TimeTest(unittest.TestCase):
    @patch('assist_time.subprocess.check_output', return_value='no\n')
    def test_unsynced(self, state):
        loc = Mock()
        self.assertFalse(assist_time.send_utc(loc))
        loc.call.assert_not_called()

    @patch('assist_time.time.time_ns', return_value=1800000000123456789)
    @patch('assist_time.subprocess.check_output', return_value='yes\n')
    def test_request(self, state, clock):
        loc = Mock(peer=(0, 79))
        packet = bytes.fromhex('04000028000000')
        loc.sock.recvfrom.side_effect = [(packet, (0, 80)), (packet, loc.peer), TimeoutError()]
        assist_time.listen(loc, 5)
        self.assertEqual(loc.call.call_count, 2)
        loc.call.assert_called_with(0x38, struct.pack('<BHQBHI', 1, 8, 1800000000123, 2, 4, 1000))
