from gi.repository import Gio, GLib
X='<node><interface name="org.sigxcpu.Feedback"><method name="TriggerFeedback"><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="a{sv}"/><arg direction="in" type="i"/><arg direction="out" type="u"/></method></interface></node>'
def call(c,s,p,i,m,a,inv): print('HAPTIC',a.unpack()[:2],flush=True); inv.return_value(GLib.Variant('(u)',(1,)))
def got(c,n): c.register_object('/org/sigxcpu/Feedback',Gio.DBusNodeInfo.new_for_xml(X).interfaces[0],call,None,None)
Gio.bus_own_name(Gio.BusType.SESSION,'org.sigxcpu.Feedback',0,got,None,None); GLib.MainLoop().run()
