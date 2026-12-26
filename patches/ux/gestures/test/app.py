import gi, sys
gi.require_version('Gtk','4.0'); gi.require_version('Adw','1')
from gi.repository import Gtk, Adw, GLib, Gio
def log(*a): print('APP', *a, flush=True)
def act(app):
    w = Adw.ApplicationWindow(application=app, title='nav')
    nav = Adw.NavigationView()
    nav.connect('popped', lambda n,p: log('popped', p.get_title()))
    def page(title, child):
        tb = Adw.ToolbarView(); tb.add_top_bar(Adw.HeaderBar()); tb.set_content(child)
        return Adw.NavigationPage(title=title, child=tb)
    entry = Gtk.Entry(valign=Gtk.Align.CENTER)
    mb = Gtk.MenuButton(label='menu', valign=Gtk.Align.CENTER, popover=Gtk.Popover(child=Gtk.Label(label='popover', width_request=425 if 'wide' in sys.argv else -1)))
    mb.get_popover().connect('closed', lambda p: log('popover closed'))
    btn = Gtk.Button(label='edge', halign=Gtk.Align.START, vexpand=True)
    btn.connect('clicked', lambda b: log('edge button clicked'))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); [box.append(x) for x in (btn, mb, entry)]
    for i in range(3): nav.push(page(f'page{i}', box if i == 2 else Gtk.Label(label=str(i))))
    w.set_content(nav); w.present()
    k = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    k.connect('key-pressed', lambda c,v,kc,m: log('key', v) and False)
    w.add_controller(k)
    def cmd(ch, cond):
        c = sys.stdin.readline().strip()
        if c == 'dialog':
            d = Adw.Dialog(title='dlg', child=Gtk.Label(label='dialog')); d.connect('closed', lambda d: log('dialog closed')); d.present(w)
        elif c == 'popover': mb.popup()
        elif c == 'entry': entry.grab_focus()
        elif c == 'repush': nav.push_by_tag('x') if 0 else nav.push(page('again', Gtk.Label(label='again')))
        log('did', c); return True
    GLib.io_add_watch(sys.stdin, GLib.IO_IN, cmd)
a = Adw.Application(application_id=sys.argv[1] if len(sys.argv) > 1 else 'test.Nav', flags=Gio.ApplicationFlags.NON_UNIQUE); a.connect('activate', act); a.run([])
