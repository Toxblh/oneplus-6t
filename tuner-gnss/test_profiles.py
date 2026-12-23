import unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack
import struct

from gnss import unpack, number
from op6t_gnss import initial_position, start_request, switch, run


class Profiles(unittest.TestCase):
    def test_hint(self):
        self.assertEqual(initial_position(''), b'')
        for line in ('nan 0', '90 181', '99 0', '0', '51 extra'):
            with self.assertRaises(ValueError):
                initial_position(line)
        data = unpack(initial_position('51.5 -0.1'))
        self.assertEqual(struct.unpack('<d',data[16])[0],51.5)
        self.assertEqual(struct.unpack('<f',data[18])[0],30000)

    def test_start(self):
        args = unpack(start_request())
        self.assertEqual([number(args[i]) for i in range(16,20)], [1,3,2,1000])

    @patch('op6t_gnss.set_checked')
    def test_rollback_even_on_verification_error(self, change):
        change.side_effect = [RuntimeError('bad readback'), None]
        with self.assertRaises(RuntimeError), ExitStack() as stack:
            switch(None, stack, 0x4b, 0x4a, 4, 2)
        self.assertEqual(change.call_args.args[-1],4)

    @patch('op6t_gnss.show')
    @patch('op6t_gnss.send_utc')
    def test_interrupt(self, utc, show):
        supl = 3
        calls = []
        def reply(msg, body=b''):
            nonlocal supl
            calls.append(msg)
            if msg == 0x4b: return {16:b'\4'}
            if msg == 0x3b: return {16:b'\1'}
            if msg == 0x37: return {16:bytes(10)}
            if msg == 0x55: return {18:bytes([supl])}
            if msg == 0x54: supl = number(unpack(body)[18])
        loc = Mock()
        loc.call.side_effect = reply
        loc.receive.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run(loc,'hal',2,initial_position('0 0'))
        utc.assert_called_once()
        self.assertIn(0x39,calls)
        self.assertEqual(calls[-3:],[0x23,0x54,0x55])
        self.assertEqual(supl,3)

    @patch('op6t_gnss.show')
    def test_connection(self, show):
        from op6t_gnss import connection_reply
        loc = Mock()
        fields = {1:b'\x13',2:b'\1',3:b'\1'}
        connection_reply(loc,fields,(1,b'net'))
        msg,body = loc.call.call_args.args
        self.assertEqual(msg,0x53)
        self.assertEqual(unpack(body)[16],struct.pack('<IB',1,3)+b'net')
        fields[3] = b'\2'
        connection_reply(loc,fields,(1,b'net'))
        loc.call.assert_called_once()

    @patch('op6t_gnss.mm_properties')
    def test_no_ims(self, mm):
        from op6t_gnss import internet_bearer
        mm.side_effect = [{'modem.generic.bearers.value[1]':'/a'},
                          {'bearer.status.connected':'yes','bearer.properties.apn':'ims'}]
        with self.assertRaises(RuntimeError):
            internet_bearer()

    def test_atl_request_during_mode_read(self):
        from collections import deque
        from gnss import Loc, tlv
        loc = Loc.__new__(Loc)
        loc.tx,loc.peer,loc.sock,loc.pending = 0,(0,79),Mock(),deque()
        def packet(msg, body):
            return struct.pack('<BHHH',4,0,msg,len(body))+body
        event = packet(0x31,tlv(1,'I',42)+tlv(2,'I',1)+tlv(3,'I',1))
        reply = packet(0x4b,tlv(1,'I',0)+tlv(16,'I',2))
        loc.sock.recvfrom.side_effect = [(event,loc.peer),(reply,loc.peer)]
        self.assertEqual(number(loc.call(0x4b)[16]),2)
        self.assertEqual(loc.receive(),(event,loc.peer))

    @patch('op6t_gnss.internet_bearer',return_value=(1,b'net'))
    @patch('op6t_gnss.show')
    @patch('op6t_gnss.send_utc')
    def test_android_msb(self, utc, show, internet):
        settings = {0x55:3,0x4b:4}
        def reply(msg, body=b''):
            if msg == 0x3b: return {16:b'\1'}
            if msg == 0x37: return {16:bytes(10)}
            if msg == 0x43: return {18:b'supl.google.com:7275'}
            if msg == 0x55: return {18:bytes([settings[msg]])}
            if msg == 0x4b: return {16:bytes([settings[msg]])}
            if msg == 0x54: settings[0x55] = number(unpack(body)[18])
            if msg == 0x4a: settings[0x4b] = number(unpack(body)[1])
            if msg == 0x21: self.assertEqual(number(unpack(body)[1]),0x3002071)
            if msg == 0x22: self.assertEqual(settings,{0x55:2,0x4b:2})
        loc = Mock()
        loc.call.side_effect = reply
        loc.receive.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run(loc,'android-msb',1,b'')
        self.assertEqual(settings,{0x55:3,0x4b:4})
        utc.assert_called_once()
