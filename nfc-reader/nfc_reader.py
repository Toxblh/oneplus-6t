#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
# NFC Reader — GTK4/libadwaita front-end for nfcd (talks to it over
# /run/nfc-reader.sock, one JSON object per line).

import json, os, sys, time
if sys.flags.isolated:
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import dumps
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

SOCK = os.environ.get("NFC_READER_SOCK", "/run/nfc-reader.sock")
APP_ID = "org.oneplus6t.NfcReader"


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="NFC", default_width=400, default_height=760)
        self.status = Adw.StatusPage(icon_name="auth-smartcard-symbolic", title="Подключение…")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                           margin_top=12, margin_bottom=24, margin_start=12, margin_end=12)
        clamp = Adw.Clamp(child=self.box, maximum_size=700)
        self.results = Gtk.ScrolledWindow(child=clamp, vexpand=True)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.status, "status")
        self.stack.add_named(self.results, "results")
        self.header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title="NFC", subtitle="")
        self.header.set_title_widget(self.title)
        tv = Adw.ToolbarView(content=self.stack)
        tv.add_top_bar(self.header)
        self.overlay = Adw.ToastOverlay(child=tv)
        self.set_content(self.overlay)
        self.sections = None
        self.offline = False
        self.latest = None
        self.folder = os.path.join(GLib.get_user_data_dir(), "nfc-reader", "dumps")
        self.save_button = Gtk.Button(icon_name="document-save-symbolic", sensitive=False,
                                      tooltip_text="Сохранить результат")
        self.save_button.connect("clicked", self.save_dump)
        self.header.pack_end(self.save_button)
        self.emulate_button = Gtk.Button(icon_name="media-playback-start-symbolic", sensitive=False,
                                         tooltip_text="Эмулировать NDEF")
        self.emulate_button.connect("clicked", self.emulate)
        self.header.pack_end(self.emulate_button)
        opener = Gtk.Button(icon_name="document-open-symbolic", tooltip_text="Открыть дамп")
        opener.connect("clicked", self.open_dump)
        self.header.pack_start(opener)
        self.live = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Сканировать", visible=False)
        self.live.connect("clicked", self.resume)
        self.header.pack_start(self.live)
        self.busy = False
        self.sharing = False
        self.banner = Adw.Banner(title="Эмуляция NDEF", button_label="Остановить")
        self.banner.connect("button-clicked", self.stop_share)
        tv.add_top_bar(self.banner)
        self.menu = Gtk.Popover()
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.menu.set_child(actions)
        self.header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", popover=self.menu))
        for label, callback in (("Библиотека", self.library), ("Экспорт .nfc", self.export),
                                ("Эмулировать", self.emulate),
                                ("Записать NDEF", self.write_dialog),
                                ("Эмуляция NDEF", lambda: self.write_dialog(True))):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _, fn=callback: (self.menu.popdown(), fn()))
            actions.append(button)
        self.connect_daemon()

    def toast(self, message):
        self.overlay.add_toast(Adw.Toast(title=message))

    def prompt(self, heading, body, child, accept, callback, destructive=False):
        dialog = Adw.AlertDialog(heading=heading, body=body, extra_child=child)
        dialog.add_response("cancel", "Отмена")
        dialog.add_response("ok", accept)
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE
                                       if destructive else Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _, choice: callback() if choice == "ok" else None)
        dialog.present(self)

    def save_dump(self, button=None, export=False):
        if not self.sections:
            self.toast("Сначала прочитайте карту")
            return
        sections = self.sections
        entry = Gtk.Entry(placeholder_text="Название карты", max_length=40)
        uid = dict(sections[0].get("rows", [])).get("UID", "")
        entry.set_text(uid.replace(" ", ""))

        def save():
            try:
                name = entry.get_text()
                if uid and uid.replace(" ", "") not in name:
                    name = name[:18] + " " + uid.replace(" ", "")
                path = dumps.save(self.folder, sections, name, export)
                self.toast("Сохранено · " + os.path.basename(path))
            except (OSError, ValueError, IndexError, RecursionError) as e:
                self.toast(str(e))

        self.prompt("Экспорт .nfc" if export else "Сохранить в библиотеку",
                    "Файлы хранятся без шифрования на телефоне.", entry, "Сохранить", save)

    def export(self):
        self.save_dump(export=True)

    def library(self):
        dialog = Adw.Dialog(title="Библиотека", content_width=380, content_height=560)
        search = Gtk.SearchEntry(placeholder_text="Название или UID")
        items = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        items.set_placeholder(Gtk.Label(label="Нет сохранённых карт", margin_top=20, margin_bottom=20))
        for path in dumps.library(self.folder):
            parts = path.stem.split("-")
            title = "-".join(parts[2:-1]) or path.stem
            row = Adw.ActionRow(title=title, subtitle=" · ".join(parts[:2]) + "  " + path.suffix,
                                use_markup=False, activatable=True)
            row.connect("activated", lambda _, f=path: (dialog.close(), self.open_path(str(f))))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            items.append(row)
        items.set_filter_func(lambda row: search.get_text().casefold() in
                              (row.get_title() + row.get_subtitle()).casefold())
        search.connect("search-changed", lambda _: items.invalidate_filter())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12,
                      margin_end=12, margin_top=12, margin_bottom=12)
        box.append(search)
        box.append(Gtk.ScrolledWindow(child=items, vexpand=True))
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        dialog.present(self)

    def ndef_for_emulation(self):
        for sec in self.sections or []:
            if sec["title"].startswith("NDEF") and sec.get("rows"):
                for key, value in sec["rows"]:
                    if key == "URI" or key.startswith("Текст"):
                        return key, value
        return None

    def uid_for_emulation(self):
        for sec in self.sections or []:
            if sec["title"] == "Метка":
                uid = dict(sec.get("rows", [])).get("UID", "").replace(" ", "").lower()
                if (len(uid) in (8, 14, 20) and
                        all(c in "0123456789abcdef" for c in uid)):
                    return uid
        return ""

    def emulate(self, *_):
        if not self.sections:
            self.toast("Сначала прочитайте карту или откройте сохранённый дамп")
            return
        if not self.ndef_for_emulation() and not self.uid_for_emulation():
            self.toast("В этом дампе нет UID или NDEF для эмуляции")
            return
        self.write_dialog(True)

    def stop_share(self, *_):
        try:
            self.conn.get_output_stream().write_all(b'{"op":"stop"}\n', None)
        except GLib.Error as e:
            self.toast(str(e))

    def write_dialog(self, share=False):
        if self.busy:
            self.toast("Дождитесь завершения операции")
            return
        if not getattr(self, "conn", None) or self.conn.is_closed():
            self.toast("Нет связи с NFC")
            return
        if not share and not self.latest:
            self.toast("Поднесите NTAG213, 215 или 216 для записи")
            return
        uid = self.latest["uid"] if self.latest else ""
        model = next((dict(s["rows"]).get("Тип") for s in (self.latest or {}).get("sections", [])
                      if s["title"] == "MIFARE Ultralight / NTAG"), None)
        if not share and model not in ("NTAG213", "NTAG215", "NTAG216"):
            self.toast("Запись доступна для NTAG213, 215 и 216")
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kind = Gtk.DropDown.new_from_strings(["Текст", "Ссылка HTTP/HTTPS"])
        entry = Gtk.Entry(placeholder_text="Новое содержимое")
        has_ndef = False
        for sec in self.sections or []:
            if sec["title"].startswith("NDEF") and sec.get("rows"):
                key, value = sec["rows"][0]
                if key == "URI" or key.startswith("Текст"):
                    kind.set_selected(int(key == "URI"))
                    entry.set_text(value)
                    has_ndef = True
        box.append(kind)
        box.append(entry)
        uid_entry = None
        if share:
            uid_entry = Gtk.Entry(placeholder_text="UID для эмуляции: 8, 14 или 20 hex-цифр (пусто — UID контроллера)",
                                  max_length=20)
            uid_entry.set_text(self.uid_for_emulation())
            box.append(uid_entry)

        def send():
            import tagops
            name = "uri" if kind.get_selected() else "text"
            try:
                if not self.conn or self.conn.is_closed():
                    raise ValueError("Нет связи с NFC")
                if not share and (not self.latest or self.latest["uid"] != uid):
                    raise ValueError("Верните исходную метку")
                text = entry.get_text()
                if share and not text.strip():
                    text = "NFC"
                nfcid1 = uid_entry.get_text().strip().lower() if uid_entry else ""
                if nfcid1 and (len(nfcid1) not in (8, 14, 20) or
                               any(c not in "0123456789abcdef" for c in nfcid1)):
                    raise ValueError("UID: нужно 8, 14 или 20 hex-цифр")
                tagops.record(name, text)
                msg = dict(op="share" if share else "write", uid=uid, kind=name, text=text, time=time.monotonic())
                if share:
                    msg["nfcid1"] = nfcid1
                self.conn.get_output_stream().write_all((json.dumps(msg, ensure_ascii=False) + "\n").encode(), None)
                self.busy = True
                self.toast("Запуск эмуляции…" if share else "Идёт запись, удерживайте метку")
            except (GLib.Error, ValueError) as e:
                self.toast(str(e))

        if share:
            body = ("Эмуляция NDEF Type 4 (ISO-DEP) на 60 секунд. "
                    "UID можно задать как NFCID1; это не MIFARE Classic.")
            if not has_ndef:
                body = ("Эмуляция UID через NDEF Type 4 (ISO-DEP) на 60 секунд. "
                        "Сработает, только если считыватель смотрит лишь UID; "
                        "MIFARE Classic/Troika не эмулируется.")
            self.prompt("Эмуляция UID / NDEF", body, box, "Начать", send)
            return
        self.prompt("Заменить содержимое?", f"{model} · {uid.upper()}\nВсе записи NDEF будут заменены. "
                    "Удерживайте метку до подтверждения.", box, "Перезаписать", send, True)

    def open_dump(self, button):
        dialog = Gtk.FileChooserNative.new("Открыть JSON или .nfc", self,
                                            Gtk.FileChooserAction.OPEN, "Открыть", "Отмена")
        if os.path.isdir(self.folder):
            dialog.set_current_folder(Gio.File.new_for_path(self.folder))
        dialog.connect("response", self.open_response)
        self.dialog = dialog
        dialog.show()

    def open_response(self, dialog, response):
        if response != Gtk.ResponseType.ACCEPT:
            return
        self.open_path(dialog.get_file().get_path())

    def open_path(self, path):
        try:
            if not path or not os.path.isfile(path):
                raise ValueError("Выберите локальный файл")
            sections = dumps.load(path)
        except (OSError, ValueError, IndexError, RecursionError) as e:
            self.toast("Ошибка чтения · " + str(e))
            return
        self.offline = True
        self.live.set_visible(True)
        self.show_tag(sections)
        self.title.set_subtitle("Файл · " + GLib.markup_escape_text(os.path.basename(path)))

    def resume(self, button):
        self.offline = False
        self.live.set_visible(False)
        if self.latest:
            self.handle(self.latest)
        else:
            self.title.set_subtitle("")
            self.show_status("auth-smartcard-symbolic", "Поднесите карту")

    def connect_daemon(self):
        self.cancel = Gio.Cancellable()
        Gio.SocketClient().connect_async(Gio.UnixSocketAddress.new(SOCK), self.cancel, self.on_connected)

    def on_connected(self, client, res):
        try:
            self.conn = client.connect_finish(res)
        except GLib.Error as e:
            self.show_status("dialog-error-symbolic", "Служба nfcd недоступна",
                             "%s\n\nsudo systemctl enable --now nfc-reader.socket" % e.message)
            GLib.timeout_add_seconds(3, lambda: self.connect_daemon() and False)
            return
        self.inp = Gio.DataInputStream.new(self.conn.get_input_stream())
        self.inp.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_line)

    def on_line(self, stream, res):
        try:
            line, _ = stream.read_line_finish_utf8(res)
        except GLib.Error as e:
            line = None
        if line is None:
            self.busy = self.sharing = False
            self.banner.set_revealed(False)
            self.conn = None
            self.show_status("dialog-error-symbolic", "Соединение с nfcd потеряно", "Переподключение…")
            GLib.timeout_add_seconds(2, lambda: self.connect_daemon() and False)
            return
        try:
            self.handle(json.loads(line))
        finally:
            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_line)

    def show_status(self, icon, title, desc=""):
        self.latest = None
        if self.offline:
            return
        self.save_button.set_sensitive(False)
        self.emulate_button.set_sensitive(False)
        self.status.set_icon_name(icon)
        self.status.set_title(title)
        self.status.set_description(desc)
        self.stack.set_visible_child_name("status")

    def handle(self, ev):
        kind = ev.get("event")
        if kind == "share":
            self.busy = self.sharing = ev["active"]
            self.banner.set_revealed(self.sharing)
            self.latest = None
            if not self.offline and not self.sharing:
                self.title.set_subtitle("ожидание метки")
            self.toast(ev["message"])
            return
        if kind == "write":
            self.busy = False
            self.toast(ev["message"])
            return
        self.latest = ev if kind == "tag" else None
        if self.offline:
            if kind == "tag":
                self.toast("Метка в поле · " + ev.get("uid", "").upper())
            return
        if kind == "status":
            self.show_status("auth-smartcard-symbolic", "Поднесите карту",
                             "Приложите метку к задней крышке телефона.\n\nПоддерживается: "
                             + ", ".join(ev.get("protocols", [])))
            self.title.set_subtitle("ожидание метки")
        elif kind == "lost":
            self.title.set_subtitle("метка убрана — поднесите следующую")
        elif kind == "tag":
            self.show_tag(ev["sections"])
            self.title.set_subtitle("метка в поле")

    def show_tag(self, sections):
        self.sections = sections
        self.save_button.set_sensitive(True)
        self.emulate_button.set_sensitive(True)
        while (c := self.box.get_first_child()):
            self.box.remove(c)
        for sec in sections:
            g = Adw.PreferencesGroup(title=GLib.markup_escape_text(sec["title"]))
            for k, v in sec.get("rows", []):
                row = Adw.ActionRow(title=GLib.markup_escape_text(k), subtitle=GLib.markup_escape_text(v),
                                    subtitle_selectable=True, use_markup=True)
                row.add_css_class("property")
                g.add(row)
            if sec.get("mono"):
                lbl = Gtk.Label(label=sec["mono"], selectable=True, xalign=0, wrap=False,
                                margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
                lbl.add_css_class("monospace")
                lbl.add_css_class("caption")
                g.add(Gtk.ScrolledWindow(child=lbl, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                         vscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["card"]))
            self.box.append(g)
        self.stack.set_visible_child_name("results")
        self.results.get_vadjustment().set_value(0)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
