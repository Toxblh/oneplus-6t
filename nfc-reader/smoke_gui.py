# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile, os
from nfc_reader import Window, Gtk, Adw, Gio
from unittest.mock import Mock
import dumps
app=Adw.Application(application_id="org.oneplus6t.ReaderSmoke",flags=Gio.ApplicationFlags.NON_UNIQUE)
app.register(None)
Window.connect_daemon=lambda _:None
win=Window(app)
win.conn=Mock()
win.conn.is_closed.return_value=False
with tempfile.TemporaryDirectory() as temp:
    win.folder=temp
    sections=[{"title":"Метка","rows":[("UID","04010203040506")]},{"title":"MIFARE Ultralight / NTAG","rows":[("Тип","NTAG213")]},{"title":"NDEF","rows":[("Текст","пример")]}]
    win.handle(dict(event="tag",uid="04010203040506",sections=sections))
    file=dumps.save(temp, sections, "Тест")
    win.library()
    win.save_dump()
    win.write_dialog()
    win.write_dialog(True)
    win.open_path(file)
    win.resume(None)
    win.handle(dict(event="share",active=True,message="test"))
    assert win.banner.get_revealed()
    win.handle(dict(event="share",active=False,message="end"))
    assert not win.banner.get_revealed()
    print("GUI smoke ok")
win.destroy()
