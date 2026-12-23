import struct
import unittest
from unittest.mock import Mock

from diagnose import SV, measurements, settings


class Diagnostics(unittest.TestCase):
    def test_reports_without_satellite_time(self):
        row = SV.pack(6,0,0,0,0,0,0xff,0x11,227,0,0,0,0,*([0]*13))
        result = measurements({3:b'\1', 27:b'\1'+row})
        self.assertEqual(result['code_phase'],1)
        self.assertEqual(result['max_cn0'],22.7)
        self.assertEqual(result['milliseconds'],0)
        self.assertEqual(result['direction'],0)
        with self.assertRaises(ValueError):
            measurements({3:b'\1', 27:b'\2'+row})

    def test_no_writes(self):
        def reply(msg, body=None):
            if msg == 0x1e:
                return {16:struct.pack('<H',22)+(1<<0x88).to_bytes(22,'little')}
            if msg == 0x55:
                bit = int.from_bytes(body[3:], 'little').bit_length()-1
                return {16+bit:b'\0'}
            if msg == 0x5f:
                raise RuntimeError('busy')
            self.assertIn(msg, (0x3b,0x3d,0x3f,0x41,0x4b))
            return {16:b'\1'}
        client = Mock()
        client.call.side_effect = reply
        data = settings(client)
        self.assertTrue(data['supported']['0x88'])
        self.assertFalse(data['supported']['0xb8'])
        self.assertEqual(data['a_glonass'],0)
        self.assertEqual(data['0x5f'],'busy')
