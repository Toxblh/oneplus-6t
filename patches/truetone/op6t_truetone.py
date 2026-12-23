"""Tuner: the True Tone switch, a group on the Appearance page of mobile-tweaks."""
import os
import gi
gi.require_version("Adw", "1")
gi.require_version("Tuner", "1")
from gi.repository import Adw, Gio, GLib, Tuner

UNIT = "op6t-truetone.service"
OFF = os.path.expanduser("~/.config/op6t-truetone-off")     # the unit does not start while it exists


def on_active(row, _):
    if row.get_active():
        if os.path.exists(OFF):
            os.remove(OFF)
    else:
        os.makedirs(os.path.dirname(OFF), exist_ok=True)
        open(OFF, "w").close()
    Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
        "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
        "StartUnit" if row.get_active() else "StopUnit", GLib.Variant("(ss)", (UNIT, "replace")), None, 0, -1, None, None)


class Switch(Tuner.Widget):
    def do_create(self):
        row = Adw.SwitchRow(title="Белый под цвет освещения", active=not os.path.exists(OFF),
                            subtitle="При тёплом свете экран становится теплее. Ночной свет важнее")
        row.connect("notify::active", on_active)
        return row


class Op6tTruetone(Tuner.Addin):
    def do_activate(self):
        group = Tuner.Group(id="op6t-truetone", title="True Tone")
        group.add(Switch(id="op6t-truetone-switch"))
        # Tuner keeps the title and icon of whichever plugin came first: the same as in mobile-tweaks
        page = Tuner.Page(id="appearance", title="Внешний вид", icon_name="brush-monitor-symbolic")
        page.add_group(group)
        self.add_page(page)
