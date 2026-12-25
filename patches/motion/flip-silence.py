#!/usr/bin/python3
"""Тишина переворотом: во время входящего телефон положили экраном вниз -> звонок замолкает (не сбрасывается).

Датчик включён, только пока звонит. Переворот должен случиться во время звонка: лежавший экраном вниз звонит как обычно.
flip-silence --selftest   проверка логики без железа
"""
import sys

INCOMING = 5   # CallsCallState


class Flip:
    def __init__(self):
        self.up = False

    def tilt(self, value):
        """True один раз: был не лицом вниз и лёг лицом вниз."""
        if value != 'face-down':
            self.up = self.up or value not in ('', 'undefined', None)
            return False
        hit, self.up = self.up, False
        return hit


def main():
    from gi.repository import Gio, GLib
    CALL, PROPS = 'org.gnome.Calls.Call', 'org.freedesktop.DBus.Properties'
    SP = ('net.hadess.SensorProxy', '/net/hadess/SensorProxy', 'net.hadess.SensorProxy')
    system, session = Gio.bus_get_sync(Gio.BusType.SYSTEM), Gio.bus_get_sync(Gio.BusType.SESSION)
    ringing, state = set(), {'flip': None}

    def sensor(method):
        system.call(*SP, method, None, None, 0, 3000, None,
                    lambda c, r: _finish(c, r, method))

    def _finish(conn, res, what):
        try:
            conn.call_finish(res)
        except GLib.Error as e:
            print(f'flip-silence: {what}: {e.message}', flush=True)

    def update():
        if ringing and state['flip'] is None:
            state['flip'] = Flip()
            sensor('ClaimAccelerometer')
        elif not ringing and state['flip'] is not None:
            state['flip'] = None
            sensor('ReleaseAccelerometer')

    def on_tilt(_c, _s, _p, _i, _n, args):
        value = args.unpack()[1].get('AccelerometerTilt')
        if value is None or state['flip'] is None or not state['flip'].tilt(value):
            return
        print('flip-silence: перевернули, звонок без звука', flush=True)
        for path in ringing:
            session.call('org.gnome.Calls', path, CALL, 'Silence', None, None, 0, 3000, None,
                         lambda c, r: _finish(c, r, 'Silence'))

    def on_call(_c, _s, path, _i, name, args):
        a = args.unpack()
        if name == 'InterfacesAdded' and CALL in a[1]:
            path, props = a[0], a[1][CALL]
        elif name == 'InterfacesRemoved' and CALL in a[1]:
            path, props = a[0], {'State': 0}
        elif name == 'PropertiesChanged' and a[0] == CALL:
            props = a[1]
        else:
            return
        if 'State' in props:
            (ringing.add if props['State'] == INCOMING else ringing.discard)(path)
            update()

    def gone(*_):
        ringing.clear()
        update()

    flags = Gio.DBusSignalFlags.NONE
    system.signal_subscribe(SP[0], PROPS, 'PropertiesChanged', SP[1], None, flags, on_tilt)
    for iface in ('org.freedesktop.DBus.ObjectManager', PROPS):
        session.signal_subscribe('org.gnome.Calls', iface, None, None, None, flags, on_call)
    Gio.bus_watch_name_on_connection(session, 'org.gnome.Calls', 0, None, gone)
    GLib.MainLoop().run()


def selftest():
    f = Flip()
    assert [f.tilt(v) for v in ('face-down', 'face-down')] == [False, False], 'лежал лицом вниз: звонит'
    assert [f.tilt(v) for v in ('undefined', 'face-down')] == [False, False], 'датчик ещё молчит'
    assert [f.tilt(v) for v in ('face-up', 'vertical', 'face-down', 'face-down')] == [False, False, True, False]
    print('selftest ok')


if __name__ == '__main__':
    selftest() if sys.argv[1:] == ['--selftest'] else main()
