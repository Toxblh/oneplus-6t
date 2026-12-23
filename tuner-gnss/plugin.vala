public class GnssAddin : Tuner.Addin {
    private Adw.SwitchRow[] rows = {};
    private Gtk.Button start;
    private Gtk.Label result;
    private Adw.PreferencesGroup group;
    private string config;
    private bool running;

    private Adw.PreferencesGroup profiles;
    private Adw.ComboRow profile;
    private Adw.EntryRow hint;
    private Gtk.Label status;
    private Gtk.Button test;
    private Subprocess? worker;

    private void add_profiles (Adw.PreferencesPage content) {
        profiles = new Adw.PreferencesGroup ();
        profiles.title = "Диагностика приёмника";
        profiles.description = "Отдельный тест модема на 60 секунд. Выбор спутников выше действует только на расчёт в Tuner.";
        profile = new Adw.ComboRow ();
        profile.title = "Режим";
        profile.model = new Gtk.StringList ({"ModemManager", "Автономный", "A-GPS MSB", "По образцу HAL", "HAL + A-GPS"});
        profile.selected = 3;
        profiles.add (profile);
        hint = new Adw.EntryRow ();
        hint.title = "Широта и долгота через пробел";
        hint.input_purpose = Gtk.InputPurpose.FREE_FORM;
        profiles.add (hint);
        var note = new Gtk.Label ("");
        note.wrap = true;
        note.margin_top = 8;
        note.xalign = 0;
        note.add_css_class ("dim-label");
        profiles.add (note);
        profile.notify["selected"].connect (() => {
            hint.visible = profile.selected >= 3;
            switch (profile.selected) {
                case 0: note.label = "Наблюдение за NMEA. Запустите GPS Test."; break;
                case 1: note.label = "Высокая точность без сетевой помощи. Закройте GPS Test."; break;
                case 2: note.label = "Возможен обмен данными с supl.google.com через мобильную сеть. Закройте GPS Test."; break;
                case 4: note.label = "MSB, UTC и SUPL 2.0 через supl.google.com. Возможна передача данных о местоположении. Начальная позиция необязательна. Закройте GPS Test."; break;
                default: note.label = "Автономно, с UTC и SUPL 2.0. Закройте GPS Test. Начальная позиция необязательна, например 51.5 -0.1. Радиус 30 км."; break;
            }
        });
        profile.notify_property ("selected");
        test = new Gtk.Button.with_label ("Начать проверку");
        test.halign = Gtk.Align.CENTER;
        test.margin_top = 12;
        test.add_css_class ("pill");
        profiles.add (test);
        status = new Gtk.Label ("");
        status.wrap = true;
        status.margin_top = 12;
        status.selectable = true;
        profiles.add (status);
        test.clicked.connect (() => {
            if (worker != null) {
                test.sensitive = false;
                worker.send_signal (15);
            } else if (!running) {
                check_profile.begin ();
            }
        });
        content.add (profiles);
    }

    private async void check_profile () {
        running = true;
        start.sensitive = profile.sensitive = hint.sensitive = group.sensitive = false;
        test.label = "Остановить";
        status.label = "Подключение…";
        string[] modes = {"system", "standalone", "msb", "hal", "android-msb"};
        try {
            worker = new Subprocess (SubprocessFlags.STDOUT_PIPE | SubprocessFlags.STDIN_PIPE |
                SubprocessFlags.STDERR_SILENCE, "/usr/local/bin/op6t-gnss",
                modes[profile.selected], "--stdin-position");
            var input = new DataOutputStream (worker.get_stdin_pipe ());
            if (profile.selected >= 3)
                input.put_string (hint.text.strip () + "\n");
            input.close ();
            var stream = new DataInputStream (worker.get_stdout_pipe ());
            string? line;
            string sample = "";
            while ((line = yield stream.read_line_async ()) != null) {
                if (line.contains ("Альманах")) sample = line.make_valid ();
                status.label = (sample != "" && line.has_prefix ("Сеанс")) ?
                    sample + "\n" + line : line.make_valid ();
            }
            yield worker.wait_async ();
            if (!worker.get_successful () && !status.label.has_prefix ("Ошибка"))
                status.label = "Проверка прервана. Проверьте режим модема.";
        } catch (Error e) {
            status.label = "Не удалось запустить проверку: " + e.message;
        }
        worker = null;
        running = false;
        profile.sensitive = hint.sensitive = group.sensitive = test.sensitive = true;
        start.sensitive = selection () != 0;
        test.label = "Начать проверку";
    }

    construct {
        config = Path.build_filename (Environment.get_user_config_dir (), "tuner-gnss-mask");
        int mask = 15;
        try {
            string saved;
            FileUtils.get_contents (config, out saved);
            int value = int.parse (saved);
            if (value >= 0 && value <= 15) mask = value;
        } catch (FileError e) {}
        var content = new Adw.PreferencesPage ();
        group = new Adw.PreferencesGroup ();
        group.title = "Спутниковые системы";
        group.description = "Выбранные системы участвуют в отдельном расчёте в Tuner. Системное местоположение и GPS Test работают по-прежнему.";
        content.add (group);
        start = new Gtk.Button.with_label ("Рассчитать координаты");
        start.add_css_class ("suggested-action");
        start.add_css_class ("pill");
        start.halign = Gtk.Align.CENTER;
        start.margin_top = 16;
        result = new Gtk.Label ("");
        result.wrap = true;
        result.margin_top = 12;
        result.selectable = true;
        result.justify = Gtk.Justification.CENTER;
        string[] names = {"GPS", "ГЛОНАСС", "BeiDou", "Galileo"};
        for (int i=0; i<names.length; i++) {
            var row = new Adw.SwitchRow ();
            row.title = names[i];
            row.active = (mask & (1 << i)) != 0;
            rows += row;
            group.add (row);
            row.notify["active"].connect (() => {
                update ();
                try {
                    FileUtils.set_contents (config, selection ().to_string ());
                } catch (FileError e) { result.label = "Не удалось сохранить выбор"; }
            });
        }
        var controls = new Adw.PreferencesGroup ();
        controls.title = "Экспериментальный расчёт";
        controls.description = "До 60 секунд под открытым небом. Если модем занят, закройте другие приложения геолокации и повторите.";
        controls.add (start);
        controls.add (result);
        content.add (controls);
        add_profiles (content);
        update ();
        start.clicked.connect (() => { if (!running) calculate.begin (); });
        var page = new Tuner.Page ();
        page.id = "gnss-page";
        page.title = "Спутники GNSS";
        page.icon_name = "find-location-symbolic";
        page.content = content;
        add_page (page);
    }

    private int selection () {
        int mask = 0;
        for (int i=0; i<rows.length; i++)
            if (rows[i].active) mask |= 1 << i;
        return mask;
    }

    private void update () {
        start.sensitive = selection () != 0;
        result.label = start.sensitive ? "" : "Выберите хотя бы одну систему";
    }

    private async void calculate () {
        running = true;
        profiles.sensitive = group.sensitive = start.sensitive = false;
        result.label = "Запрос измерений…";
        try {
            var proc = new Subprocess (SubprocessFlags.STDOUT_PIPE | SubprocessFlags.STDERR_SILENCE,
                "/usr/bin/python3", "-I", "/usr/local/libexec/tuner-gnss.py", selection ().to_string ());
            var stream = new DataInputStream (proc.get_stdout_pipe ());
            string? line;
            while ((line = yield stream.read_line_async ()) != null)
                result.label = line.make_valid ();
            yield proc.wait_check_async ();
        } catch (Error e) {
            result.label = "Нет доступа к измерениям. Закройте другие приложения геолокации и повторите.";
        }
        running = false;
        profiles.sensitive = group.sensitive = start.sensitive = true;
    }
}

public void peas_register_types (TypeModule module) {
    ((Peas.ObjectModule) module).register_extension_type (typeof (Tuner.Addin), typeof (GnssAddin));
}
