"""Settings dialog: config.json values, language, autostart/launcher, device selection, About and Log."""
from PyQt6.QtCore import QRegularExpression, Qt, QTimer, QUrl
from PyQt6.QtGui import (QColor, QDesktopServices, QFontDatabase, QIcon, QPainter, QPixmap,
                         QRegularExpressionValidator, QTextCursor)
from PyQt6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                             QGroupBox, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QToolButton, QToolTip, QVBoxLayout,
                             QWidget)

from . import __version__
from . import logsetup
from .about import (GITHUB_URL, LICENSE, MIN_HEADSETCONTROL, headsetcontrol_too_old, headsetcontrol_version,
                    install_kind)
from .audio import list_sinks
from .config import DEFAULTS
from .devices import detect_devices
from .keepalive import play_test
from .i18n import AUTO, LANGUAGES, N_, tr

TEXT_COLORS = (("text_color", N_("settings.text_color")), ("text_color_warning", N_("settings.text_color_warning")),
               ("text_color_critical", N_("settings.text_color_critical")))  # config key, label ID
AUDIO_SINKS = (("audio_sink_on", N_("settings.audio_on")), ("audio_sink_off", N_("settings.audio_off")))
MANUAL = "manual"  # data value of the list entry "Enter other IDs manually"


class SettingsDialog(QDialog):
    def __init__(self, config, autostart_enabled, launcher_installed, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("settings.title"))
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # --- Notifications
        form = self._page(tabs, tr("settings.tab.notifications"))
        self.notifications = QCheckBox(tr("settings.notify_low"))
        self.notifications.setChecked(config["notifications"])
        form.addRow(self.notifications)
        self.warn = self._spin(config["warn_threshold"], 0, 100, " %")
        self.critical = self._spin(config["critical_threshold"], 0, 100, " %")
        form.addRow(tr("settings.warn_at"), self.warn)
        form.addRow(tr("settings.critical_at"), self.critical)
        self.notifications.toggled.connect(self.warn.setEnabled)
        self.notifications.toggled.connect(self.critical.setEnabled)
        self.warn.setEnabled(config["notifications"])
        self.critical.setEnabled(config["notifications"])
        self.full = QCheckBox(tr("settings.notify_full"))
        self.full.setChecked(config["full_charge_notification"])
        form.addRow(self.full)

        # --- System
        form = self._page(tabs, tr("settings.tab.system"))
        self.autostart = QCheckBox(tr("settings.autostart"))
        self.autostart.setChecked(autostart_enabled)
        self.launcher = QCheckBox(tr("settings.launcher"))
        self.launcher.setChecked(bool(launcher_installed))
        form.addRow(self.autostart)
        if launcher_installed is not None:  # None: the launcher already comes system-wide with the package
            form.addRow(self.launcher)
        self.language = QComboBox()
        self.language.addItem(tr("settings.language_auto"), AUTO)
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)  # native name, so the language can be found even in a foreign one
        self.language.setCurrentIndex(max(0, self.language.findData(config["language"])))
        form.addRow(tr("settings.language"), self.language)
        self.icon_style = QComboBox()
        self.icon_style.addItem(tr("settings.icon_battery"), "battery")
        self.icon_style.addItem(tr("settings.icon_headset"), "headset")
        self.icon_style.setCurrentIndex(max(0, self.icon_style.findData(config["icon_style"])))
        form.addRow(tr("settings.icon_style"), self.icon_style)
        self.text_colors = {}  # config key -> "#rrggbb", changed through the color dialog
        self.text_color_buttons = {}
        for key, label_id in TEXT_COLORS:
            self.text_colors[key] = config[key]
            button = self.text_color_buttons[key] = QPushButton()
            button.clicked.connect(lambda _checked, k=key: self._choose_text_color(k))
            form.addRow(tr(label_id), button)
            self._show_text_color(key)
        self._audio_group(form, config)

        # --- Advanced
        form = self._page(tabs, tr("settings.tab.advanced"))
        self.poll = self._spin(config["poll_interval_s"], 5, 3600, " s")
        self.relight = self._spin(config["relight_delay_ms"], 0, 10000, " ms")
        self.keep_awake_min = self._spin(config["keep_awake_min"], 1, 60, " min")
        form.addRow(tr("settings.poll_interval"), self.poll)
        form.addRow(tr("settings.relight_delay"), self.relight)
        group = QGroupBox(tr("menu.keep_awake"))
        keep = QFormLayout(group)
        keep.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.addRow(group)
        keep.addRow(tr("settings.keep_awake_min"), self.keep_awake_min)
        self.keep_awake_hz = self._spin(config["keep_awake_hz"], 1, 22000, " Hz")
        self.keep_awake_volume = self._spin(config["keep_awake_volume"], 1, 100, " %")
        self.keep_awake_seconds = self._spin(config["keep_awake_seconds"], 1, 10, " s")
        self.tone_test = QToolButton()  # small play button next to the frequency instead of a wide button
        self.tone_test.setIcon(QIcon.fromTheme("media-playback-start"))
        self.tone_test.setToolTip(tr("settings.tone_test"))
        self.tone_test.clicked.connect(self._test_tone)
        row = QHBoxLayout()
        row.addWidget(self.keep_awake_hz)
        row.addWidget(self.tone_test)
        row.addStretch()
        keep.addRow(tr("settings.keep_awake_hz"), row)
        keep.addRow(tr("settings.keep_awake_volume"), self.keep_awake_volume)
        keep.addRow(tr("settings.keep_awake_seconds"), self.keep_awake_seconds)

        # --- Device
        self._device_page(tabs, config)

        # --- About
        self._about_page(tabs)

        # --- Log
        self._log_page(tabs)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.RestoreDefaults)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("button.ok"))  # independent of Qt's own translations
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("button.cancel"))
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).setText(tr("button.defaults"))
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).setToolTip(
            tr("button.defaults_tooltip"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(self._restore_defaults)
        layout.addWidget(buttons)

    @staticmethod
    def _page(tabs, title):
        """New tab with a form layout; the look comes from the user's application style."""
        page = QWidget()
        form = QFormLayout(page)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        tabs.addTab(page, title)
        return form

    def _audio_group(self, form, config):
        """Output devices for "headset on" and "headset off"."""
        group = QGroupBox(tr("menu.audio_switch"))
        rows = QFormLayout(group)
        rows.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.addRow(group)
        sinks = list_sinks()
        self.audio_sinks = {}  # config key -> combo box
        for key, label_id in AUDIO_SINKS:
            box = self.audio_sinks[key] = QComboBox()
            box.addItem(tr("audio.unchanged"), "")
            for name, description in sinks:
                box.addItem(description, name)
            if box.findData(config[key]) < 0:  # keep a chosen device that is not there at the moment
                box.addItem(tr("audio.missing").format(name=config[key]), config[key])
            box.setCurrentIndex(box.findData(config[key]))
            rows.addRow(tr(label_id), box)

    def _device_page(self, tabs, config):
        form = self._page(tabs, tr("settings.tab.device"))
        hint = QLabel(tr("device.hint"))
        hint.setWordWrap(True)
        form.addRow(hint)

        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(self._device_choice_changed)
        refresh = QPushButton(tr("device.search_again"))
        refresh.clicked.connect(lambda: self._fill_devices(self._current_ids()))
        reset = QPushButton(tr("device.reset"))
        reset.setToolTip(tr("device.reset_tooltip"))
        reset.clicked.connect(self._reset_device_ids)
        row = QHBoxLayout()
        row.addWidget(self.device_combo, 1)
        row.addWidget(refresh)
        row.addWidget(reset)
        form.addRow(tr("device.headset"), row)

        # fallback in case the device does not show up in the list
        self.manual_box = QWidget()
        manual = QFormLayout(self.manual_box)
        manual.setContentsMargins(0, 0, 0, 0)
        manual.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        manual_hint = QLabel(tr("device.manual_hint"))
        manual_hint.setWordWrap(True)
        manual.addRow(manual_hint)
        hex_input = QRegularExpressionValidator(QRegularExpression("[0-9a-fA-F]{1,4}"))
        self.vendor_id = QLineEdit(config["usb_vendor_id"])
        self.product_id = QLineEdit(config["usb_product_id"])
        for field, example in ((self.vendor_id, DEFAULTS["usb_vendor_id"]),
                               (self.product_id, DEFAULTS["usb_product_id"])):
            field.setValidator(hex_input)
            field.setMaxLength(4)
            field.setPlaceholderText(example)
            field.setMaximumWidth(110)
        manual.addRow(tr("device.vendor_id"), self.vendor_id)
        manual.addRow(tr("device.product_id"), self.product_id)
        form.addRow(self.manual_box)

        self.device_note = QLabel(tr("device.note"))
        self.device_note.setWordWrap(True)
        form.addRow(self.device_note)
        self._fill_devices((config["usb_vendor_id"], config["usb_product_id"]))

    def _fill_devices(self, wanted):
        """Rebuild the list: detected devices, the configured one if needed (not found), then "manual"."""
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        devices = detect_devices()
        for device in devices:
            self.device_combo.addItem(device.label, device.ids)
        if f"{wanted[0]}:{wanted[1]}" not in [d.ids for d in devices]:
            known = "Logitech G733 Gaming Headset" if wanted == (DEFAULTS["usb_vendor_id"], DEFAULTS["usb_product_id"]) \
                else tr("device.configured")
            self.device_combo.addItem(tr("device.not_found").format(name=known, ids=f"{wanted[0]}:{wanted[1]}"),
                                      f"{wanted[0]}:{wanted[1]}")
        self.device_combo.addItem(tr("device.manual"), MANUAL)
        self.device_combo.setCurrentIndex(self.device_combo.findData(f"{wanted[0]}:{wanted[1]}"))
        self.device_combo.blockSignals(False)
        self._device_choice_changed()

    def _device_choice_changed(self):
        chosen = self.device_combo.currentData()
        self.manual_box.setVisible(chosen == MANUAL)
        if chosen != MANUAL:  # the fields mirror the selection so that "manual" starts with sensible values
            self.vendor_id.setText(chosen.split(":")[0])
            self.product_id.setText(chosen.split(":")[1])

    def _current_ids(self):
        chosen = self.device_combo.currentData()
        if chosen == MANUAL:
            return self.vendor_id.text(), self.product_id.text()
        return tuple(chosen.split(":"))

    def _reset_device_ids(self):
        self._fill_devices((DEFAULTS["usb_vendor_id"], DEFAULTS["usb_product_id"]))

    def _log_page(self, tabs):
        page = QWidget()
        layout = QVBoxLayout(page)
        bar = QHBoxLayout()
        refresh = QPushButton(tr("log.refresh"))
        refresh.clicked.connect(lambda: self._load_log(full=True))
        self._log_copy_button = QPushButton(tr("log.copy_all"))
        self._log_copy_button.setToolTip(tr("log.copy_all_tooltip"))
        self._log_copy_button.clicked.connect(self._copy_log)
        open_log = QPushButton(tr("log.open"))
        log_file = logsetup.log_path()
        open_log.setEnabled(log_file is not None)
        if log_file is not None:
            open_log.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_file))))
        self._log_live = QCheckBox(tr("log.auto_refresh"))
        self._log_live.setChecked(True)
        for widget in (refresh, self._log_copy_button, open_log, self._log_live):
            bar.addWidget(widget)
        bar.addStretch()
        layout.addLayout(bar)

        path_label = QLabel(f"{tr('common.log_file')}: {log_file if log_file else tr('common.unavailable')}")
        self._selectable(path_label)  # path selectable and copyable
        path_label.setWordWrap(True)
        layout.addWidget(path_label)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)  # selectable and copyable, but not editable
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.log_view.setMinimumSize(640, 280)
        layout.addWidget(self.log_view, 1)
        tabs.addTab(page, tr("settings.tab.log"))

        self._log_offset = 0  # the file has already been shown up to here (bytes)
        self._load_log(full=True)
        timer = QTimer(self)  # belongs to the dialog and ends with it
        timer.timeout.connect(lambda: self._log_live.isChecked() and self._load_log())
        timer.start(1500)

    def _load_log(self, full=False):
        """Shows the log. Normally only new content is appended so that selection and scroll position are kept."""
        path = logsetup.log_path()
        if path is None:
            self.log_view.setPlainText(tr("log.none"))
            return
        try:
            size = path.stat().st_size
            if full or size < self._log_offset:  # re-read, or the file was cleared/rotated
                self._log_offset = 0
                self.log_view.clear()
            if size == self._log_offset:
                return
            with open(path, "rb") as f:
                f.seek(self._log_offset)
                chunk = f.read(size - self._log_offset)
        except OSError as err:
            self.log_view.setPlainText(tr("log.unreadable").format(error=err))
            return
        self._log_offset += len(chunk)
        bar = self.log_view.verticalScrollBar()
        at_bottom = full or bar.value() >= bar.maximum() - 4  # only follow along if the user is at the bottom
        cursor = QTextCursor(self.log_view.document())  # own cursor: does not touch the user's selection
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk.decode("utf-8", errors="replace"))
        if at_bottom:
            bar.setValue(bar.maximum())

    def _copy_log(self):
        QApplication.clipboard().setText(self.log_view.toPlainText())
        self._log_copy_button.setText(tr("common.copied"))
        QTimer.singleShot(1500, lambda: self._log_copy_button.setText(tr("log.copy_all")))

    def _show_text_color(self, key):
        """The button shows the chosen color as a swatch next to its hex value."""
        button = self.text_color_buttons[key]
        swatch = QPixmap(32, 16)
        swatch.fill(QColor(self.text_colors[key]))
        painter = QPainter(swatch)
        painter.setPen(QColor("#808080"))
        painter.drawRect(0, 0, swatch.width() - 1, swatch.height() - 1)
        painter.end()
        button.setIconSize(swatch.size())
        button.setIcon(QIcon(swatch))
        button.setText(self.text_colors[key])

    def _choose_text_color(self, key):
        label_id = dict(TEXT_COLORS)[key]
        color = QColorDialog.getColor(QColor(self.text_colors[key]), self, tr(label_id))
        if color.isValid():
            self.text_colors[key] = color.name()
            self._show_text_color(key)

    def _restore_defaults(self):
        """All fields to default; autostart/launcher are not config values and stay untouched."""
        self.notifications.setChecked(DEFAULTS["notifications"])
        self.full.setChecked(DEFAULTS["full_charge_notification"])
        self.warn.setValue(DEFAULTS["warn_threshold"])
        self.critical.setValue(DEFAULTS["critical_threshold"])
        self.poll.setValue(DEFAULTS["poll_interval_s"])
        self.relight.setValue(DEFAULTS["relight_delay_ms"])
        self.keep_awake_min.setValue(DEFAULTS["keep_awake_min"])
        self.keep_awake_hz.setValue(DEFAULTS["keep_awake_hz"])
        self.keep_awake_volume.setValue(DEFAULTS["keep_awake_volume"])
        self.keep_awake_seconds.setValue(DEFAULTS["keep_awake_seconds"])
        self.language.setCurrentIndex(self.language.findData(DEFAULTS["language"]))
        self.icon_style.setCurrentIndex(self.icon_style.findData(DEFAULTS["icon_style"]))
        for key, _label_id in TEXT_COLORS:
            self.text_colors[key] = DEFAULTS[key]
            self._show_text_color(key)
        for box in self.audio_sinks.values():
            box.setCurrentIndex(0)
        self._reset_device_ids()

    def _about_page(self, tabs):
        form = self._page(tabs, tr("settings.tab.about"))
        name = QLabel("G733 Tray")
        font = name.font()
        font.setBold(True)
        name.setFont(font)
        header = QWidget()  # title on the left, copy button at the top right
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.addWidget(name)
        header_layout.addStretch()
        form.addRow(header)

        headsetcontrol = headsetcontrol_version()
        headsetcontrol_text = headsetcontrol or tr("about.not_found")
        if headsetcontrol_too_old(headsetcontrol):
            headsetcontrol_text += tr("about.too_old").format(
                version=".".join(map(str, MIN_HEADSETCONTROL)))
        log_file = logsetup.log_path()
        rows = [
            (tr("about.version"), __version__),
            (tr("about.install_kind"), tr(install_kind())),
            ("headsetcontrol", headsetcontrol_text),
            (tr("about.license"), LICENSE),
            (tr("common.log_file"), str(log_file) if log_file else tr("common.unavailable")),
        ]
        for label, value in rows:
            form.addRow(f"{label}:", self._selectable(QLabel(value)))
        link = QLabel(f'<a href="{GITHUB_URL}">{GITHUB_URL}</a>')
        link.setOpenExternalLinks(True)
        self._selectable(link)
        form.addRow("GitHub:", link)
        rows.append(("GitHub", GITHUB_URL))

        self._info_text = "G733 Tray\n" + "\n".join(f"{label}: {value}" for label, value in rows)
        self._copy_button = QPushButton(tr("about.copy"))
        self._copy_button.setToolTip(tr("about.copy_tooltip"))
        self._copy_button.clicked.connect(self._copy_info)
        header_layout.addWidget(self._copy_button)

    @staticmethod
    def _selectable(label):
        """Text selectable with the mouse (Ctrl+C) and links still clickable."""
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                      | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        return label

    def _copy_info(self):
        QApplication.clipboard().setText(self._info_text)
        self._copy_button.setText(tr("common.copied"))
        QTimer.singleShot(1500, lambda: self._copy_button.setText(tr("about.copy")))

    @staticmethod
    def _spin(value, low, high, suffix):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(value)
        box.setSuffix(suffix)
        box.setMinimumWidth(150)  # uniform field width on all tabs
        return box

    def _test_tone(self):
        """Plays the tone with the values currently in the dialog (not yet saved)."""
        if not play_test(self.keep_awake_hz.value(), self.keep_awake_volume.value(), self.keep_awake_seconds.value()):
            QToolTip.showText(self.tone_test.mapToGlobal(self.tone_test.rect().bottomLeft()),
                              tr("settings.tone_test_failed"), self.tone_test)

    def values(self):
        """Values for config.json."""
        warn, critical = self.warn.value(), self.critical.value()
        return {
            "language": self.language.currentData(),
            **self.text_colors,
            **{key: box.currentData() for key, box in self.audio_sinks.items()},
            "notifications": self.notifications.isChecked(),
            "full_charge_notification": self.full.isChecked(),
            "warn_threshold": max(warn, critical),
            "critical_threshold": min(warn, critical),
            "poll_interval_s": self.poll.value(),
            "relight_delay_ms": self.relight.value(),
            "keep_awake_min": self.keep_awake_min.value(),
            "keep_awake_hz": self.keep_awake_hz.value(),
            "keep_awake_volume": self.keep_awake_volume.value(),
            "keep_awake_seconds": self.keep_awake_seconds.value(),
            "icon_style": self.icon_style.currentData(),
            "usb_vendor_id": self._current_ids()[0],  # empty/invalid -> config falls back to the default
            "usb_product_id": self._current_ids()[1],
        }
