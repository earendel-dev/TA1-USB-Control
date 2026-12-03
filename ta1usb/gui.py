"""Control a separate TA1-USB process from PyQt6 using the shared JSON API."""

import json
import codecs
import sys
from pathlib import Path
from datetime import datetime
from PyQt6.QtCore import QProcess, QTimer, Qt, QUrl, QSettings
from PyQt6.QtGui import QDesktopServices, QFont, QFontDatabase, QPalette, QColor
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QFormLayout, QLabel, QComboBox, QSpinBox, QLineEdit, QPlainTextEdit, QPushButton,
    QCheckBox, QTabWidget, QGroupBox, QSplitter, QGridLayout, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QScrollArea, QFrame, QSizePolicy)
from .model import ROOT, CATALOG
from .generator import hex_word, DEFAULT_COMMAND_WORD, DEFAULT_DATA_WORD, DATA_PATTERNS
from .themes import THEMES, stylesheet
from .ui_text import sdk_description, translate
from .windows_driver import non_factory_drivers


def apply_light_palette(app):
    """Set a readable light palette under either Windows or Linux system themes."""
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#f3f6fb", QPalette.ColorRole.WindowText: "#172f43",
        QPalette.ColorRole.Base: "#ffffff", QPalette.ColorRole.AlternateBase: "#eef4f8",
        QPalette.ColorRole.Text: "#172f43", QPalette.ColorRole.Button: "#e8eef5",
        QPalette.ColorRole.ButtonText: "#172f43", QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Highlight: "#176b87", QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff", QPalette.ColorRole.ToolTipText: "#172f43",
        QPalette.ColorRole.PlaceholderText: "#586d80", QPalette.ColorRole.Link: "#125f80",
        QPalette.ColorRole.Light: "#ffffff", QPalette.ColorRole.Mid: "#a8b9c8",
        QPalette.ColorRole.Dark: "#486177",
    }
    for role, color in colors.items(): palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#42586c"))
    app.setPalette(palette)


class Window(QMainWindow):
    def __init__(self, args):
        super().__init__()
        # Use one primary font and a fallback for missing symbols.
        for name in ("NotoSans-Regular.ttf", "NotoSansMono-Regular.ttf"):
            font_path = ROOT / "assets/fonts" / name
            if font_path.is_file(): QFontDatabase.addApplicationFont(str(font_path))
        app_font = QFont("Noto Sans", 10)
        app_font.setWeight(QFont.Weight.Normal)
        QApplication.instance().setFont(app_font)
        apply_light_palette(QApplication.instance())
        self.args = args
        # The GUI may run under pythonw.exe, but the worker needs python.exe for its standard streams.
        self.worker_python = str(Path(sys.executable).with_name("python.exe")) if Path(sys.executable).name.lower() == "pythonw.exe" else sys.executable
        self.process = None
        self.ready = False
        self.pending = {}
        self.counter = 0
        self.buffer = ""
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.fields = {}
        self.monitoring = False
        self.generator_active = False
        self.action_buttons = []
        self.page_scrolls = {}
        self.page_layouts = {}
        self.settings = QSettings(str(getattr(args, "settings_file", ROOT / "gui-settings.ini")), QSettings.Format.IniFormat)
        self.language = "ru" if self.settings.value("language", "en") == "ru" else "en"
        self._translations = []
        self._connection_message = "●  Disconnected"
        self._monitor_message = "Monitor stopped"
        self._generator_result = None
        self._results_unread = False
        self._driver_details = ""
        self.setWindowTitle("TA1-USB")
        self.setMinimumSize(640, 420)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)
        self.page_title = QLabel()
        self.page_title.setObjectName("title")
        title_row = QHBoxLayout()
        title_row.addWidget(self.page_title)
        title_row.addStretch()
        title_row.addWidget(self.label("Language"))
        self.language_combo = QComboBox()
        self.language_combo.addItem("English", "en")
        self.language_combo.addItem("\u0420\u0443\u0441\u0441\u043a\u0438\u0439", "ru")
        self.language_combo.setMinimumContentsLength(10)
        self.language_combo.setCurrentIndex(self.language_combo.findData(self.language))
        title_row.addWidget(self.language_combo)
        title_row.addWidget(self.label("Theme"))
        self.theme_combo = QComboBox()
        for label, key in (("Light", "light"), ("Dark", "dark"), ("Grey", "grey")):
            self.add_choice(self.theme_combo, label, key)
        self.theme_combo.setFixedWidth(150)
        title_row.addWidget(self.theme_combo)
        layout.addLayout(title_row)
        row = QHBoxLayout()
        self.backend = QComboBox()
        self.add_choice(self.backend, "Physical adapter", "native")
        self.add_choice(self.backend, "Demo without hardware", "demo")
        self.backend.setCurrentIndex(1 if args.backend == "demo" else 0)
        self.backend.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.backend.setMinimumContentsLength(16)
        self.backend.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.device = QSpinBox()
        self.device.setRange(0, 39)
        self.device.setValue(args.device)
        self.device.setFixedWidth(70)
        self.connect_button = QPushButton(self.text("Connect"))
        self.connect_button.clicked.connect(self.toggle_connection)
        self.search_button = self.push_button("Find devices")
        self.search_button.clicked.connect(self.find_devices)
        row.addWidget(self.backend, 2)
        row.addWidget(self.label("Device"))
        row.addWidget(self.device)
        row.addWidget(self.search_button)
        row.addWidget(self.connect_button)
        row.addStretch()
        layout.addLayout(row)
        status_row = QHBoxLayout()
        self.status = QLabel(self.text(self._connection_message))
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.log_check = QCheckBox()
        self.bind_text(self.log_check.setText, "Log to file")
        self.bind_text(self.log_check.setToolTip, "Write a full log to a file in the application directory")
        self.log_check.setChecked(args.log or bool(args.log_file))
        self.log_check.toggled.connect(self.change_logging)
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.log_check)
        layout.addLayout(status_row)
        self.driver_warning = QLabel()
        self.driver_warning.setTextFormat(Qt.TextFormat.PlainText)
        self.driver_warning.setWordWrap(True)
        self.driver_warning.hide()
        layout.addWidget(self.driver_warning)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        splitter = self.splitter
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)
        self.tabs = QTabWidget()
        self.tabs.setMinimumSize(0, 140)
        self.tabs.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        splitter.addWidget(self.tabs)
        self.build_generator()
        self.build_bc()
        self.build_rt()
        self.build_sdk()
        self.build_monitor()
        self.tabs.currentChanged.connect(lambda index: self.page_title.setText(self.tabs.tabText(index)))
        self.output_box = output_box = QWidget()
        output_layout = QVBoxLayout(output_box)
        output_layout.setContentsMargins(0, 0, 0, 0)
        output_layout.setSpacing(4)
        output_box.setMinimumHeight(120)
        header = QHBoxLayout()
        self.results_button = QPushButton(self.text("Results and events"))
        self.results_button.setCheckable(True)
        self.results_button.toggled.connect(self.toggle_results)
        header.addWidget(self.results_button)
        header.addStretch()
        clear = self.push_button("Clear")
        clear.clicked.connect(lambda: self.output.clear())
        self.clear_results_button = clear
        clear.hide()
        header.addWidget(clear)
        help_button = self.push_button("Tab help")
        help_button.clicked.connect(self.show_tabs_help)
        header.addWidget(help_button)
        docs = self.push_button("Documentation")
        docs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT / "README.md"))))
        header.addWidget(docs)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(4000)
        self.output.setMinimumHeight(64)
        self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.output.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.output.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        output_layout.addWidget(self.output)
        splitter.addWidget(output_box)
        output_box.hide()
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([340, 170])
        self.bind_text(splitter.handle(1).setToolTip, "Drag the divider to resize the panels")
        layout.addWidget(splitter, 1)
        layout.addLayout(header)
        # Keep fields at a comfortable width and size buttons to their labels.
        for field in self.findChildren(QLineEdit):
            field.setMaximumWidth(360)
        for field in self.findChildren(QComboBox):
            field.setMaximumWidth(300)
        for field in self.findChildren(QSpinBox):
            field.setMaximumWidth(260)
        self.backend.setMaximumWidth(320)
        for field in (self.gen_channel, self.gen_sp, self.gen_count, self.gen_first, self.gen_fill):
            field.setFixedWidth(260)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.poll_monitor)
        self.generator_timer = QTimer(self)
        self.generator_timer.setInterval(250)
        self.generator_timer.timeout.connect(self.poll_generator)
        self.base_stylesheet = ("""
            QWidget { font-family: 'Noto Sans'; font-size: 13px; font-weight: 400; color: #172f43; }
            QMainWindow { background: #f3f6fb; }
            QLabel { color: #172f43; background: transparent; }
            QLabel#title { color: #163149; }
            QLabel#status { color: #57687c; padding: 2px 0; }
            QGroupBox { padding-top: 16px; margin-top: 8px; }
            QLineEdit, QSpinBox, QComboBox { min-height: 27px; padding: 3px 6px; color: #172f43; background: #ffffff; border: 1px solid #8fa5b8; border-radius: 4px; }
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 2px solid #176b87; }
            QSpinBox { padding-right: 25px; }
            QSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 21px; height: 16px; background: #e4edf4; border-left: 1px solid #8fa5b8; border-bottom: 1px solid #bdcbd6; }
            QSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 21px; height: 16px; background: #e4edf4; border-left: 1px solid #8fa5b8; }
            QSpinBox::up-arrow { image: url("@ARROW_UP@"); width: 10px; height: 6px; }
            QSpinBox::down-arrow { image: url("@ARROW_DOWN@"); width: 10px; height: 6px; }
            QComboBox { padding-right: 25px; }
            QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 22px; border-left: 1px solid #bdcbd6; background: #e4edf4; }
            QComboBox::down-arrow { image: url("@ARROW_DOWN@"); width: 10px; height: 6px; }
            QComboBox QAbstractItemView { color: #172f43; background: #ffffff; selection-background-color: #176b87; selection-color: #ffffff; }
            QPushButton { min-height: 28px; padding: 4px 12px; color: #172f43; background: #e8eef5; border: 1px solid #8fa5b8; border-radius: 5px; }
            QPushButton:hover { background: #d8e8f2; }
            QPushButton:pressed { background: #c3d9e7; }
            QPushButton:disabled { color: #42586c; background: #e3eaf0; border-color: #b4c3cf; }
            QPushButton#primary { background: #176b87; color: white; border: 1px solid #176b87; }
            QPushButton#primary:hover { background: #105770; }
            QPushButton#primary:disabled { background: #cfdee7; color: #354e63; }
            QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QTableWidget:disabled { color: #42566a; background: #eef2f6; }
            QLabel:disabled, QHeaderView::section:disabled { color: #42586c; }
            QCheckBox { color: #172f43; }
            QCheckBox:disabled { color: #42586c; }
            QTableWidget { color: #172f43; background: #ffffff; alternate-background-color: #eef4f8; gridline-color: #bdcbd6; border: 1px solid #8fa5b8; }
            QTableWidget::item { color: #172f43; }
            QTableWidget::item:selected { color: #102f44; background: #cce6f3; }
            QHeaderView::section { color: #172f43; background: #e2ecf4; border: 1px solid #bdcbd6; padding: 4px; }
            QPlainTextEdit { background: #122638; color: #e0edf4; border: 0; padding: 10px; }
            QTabWidget::pane { background: white; border: 1px solid #d7e1ea; }
            QTabBar::tab { padding: 8px 12px; color: #213e55; background: #e2ebf3; border: 1px solid #bdcbd6; }
            QTabBar::tab:selected { color: #102f44; background: #ffffff; border-bottom: 3px solid #176b87; }
            QScrollArea { background: #ffffff; border: 0; }
            QSplitter::handle { background: #d4e0e9; }
            QSplitter::handle:vertical { height: 6px; }
        """.replace("@ARROW_UP@", (ROOT / "assets/ui/arrow-up.svg").as_posix())
           .replace("@ARROW_DOWN@", (ROOT / "assets/ui/arrow-down.svg").as_posix()))
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.settings.value("theme", "light"))))
        self.apply_theme(self.theme_combo.currentData(), save=False)
        self.theme_combo.currentIndexChanged.connect(lambda: self.apply_theme(self.theme_combo.currentData()))
        self.language_combo.currentIndexChanged.connect(self.change_language)
        self.backend.currentIndexChanged.connect(self.refresh_driver_warning)
        QTimer.singleShot(0, self.refresh_driver_warning)
        self.page_title.setText(self.tabs.tabText(self.tabs.currentIndex()))
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1120, max(640, available.width()-48)), min(700, max(420, available.height()-64)))
        self.refresh_buttons()

    def text(self, message, **values):
        return translate(self.language, message, **values)

    def bind_text(self, setter, message, **values):
        self._translations.append((setter, message, values))
        setter(self.text(message, **values))

    def label(self, message):
        widget = QLabel()
        self.bind_text(widget.setText, message)
        return widget

    def push_button(self, message):
        widget = QPushButton()
        self.bind_text(widget.setText, message)
        return widget

    def add_choice(self, combo, message, value):
        index = combo.count()
        combo.addItem("", value)
        self.bind_text(lambda text: combo.setItemText(index, text), message)

    def change_language(self, _):
        """Update displayed strings in place without rebuilding forms or the worker."""
        self.language = self.language_combo.currentData()
        self.settings.setValue("language", self.language)
        self.settings.sync()
        for setter, message, values in self._translations:
            setter(self.text(message, **values))
        self.page_title.setText(self.tabs.tabText(self.tabs.currentIndex()))
        self.render_connection()
        self.render_generator()
        self.monitor_status.setText(self.text(self._monitor_message))
        self.render_results_button()
        self.render_command_description(self.command.currentText())
        self.render_driver_warning()

    def refresh_driver_warning(self):
        drivers = non_factory_drivers() if sys.platform == "win32" and self.backend.currentData() == "native" else ()
        self._driver_details = "; ".join(dict.fromkeys(
            " / ".join(value for value in (driver.provider, driver.service, driver.inf) if value)
            for driver in drivers
        ))
        self.render_driver_warning()

    def render_driver_warning(self):
        self.driver_warning.setVisible(bool(self._driver_details))
        if self._driver_details:
            self.driver_warning.setText(self.text(
                "Non-factory TA1-USB driver detected ({details}). If the adapter does not connect, use the Elcus EZUSB driver supplied with the application.",
                details=self._driver_details))

    def apply_theme(self, theme, save=True):
        """Apply the theme to all controls and save it in the application directory."""
        apply_light_palette(QApplication.instance())
        palette = QApplication.instance().palette()
        colors = THEMES.get(theme, {})
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
            for role in QPalette.ColorRole:
                if role != QPalette.ColorRole.NColorRoles:
                    color = palette.color(group, role)
                    palette.setColor(group, role, QColor(colors.get(color.name(), color.name())))
            palette.setColor(group, QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        QApplication.instance().setPalette(palette)
        self.setStyleSheet(stylesheet(self.base_stylesheet, theme))
        if save:
            self.settings.setValue("theme", theme)
            self.settings.sync()

    def page(self, title):
        # Keep the scroll area's contents from setting the window's minimum height.
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumSize(0, 0)
        scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        widget = QWidget()
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(widget)
        page_layout.addWidget(scroll, 1)
        self.page_scrolls[title] = scroll
        self.page_layouts[title] = page_layout
        index = self.tabs.addTab(page, "")
        self.bind_text(lambda text: self.tabs.setTabText(index, text), title)
        return layout

    def show_tabs_help(self):
        """Describe each mode in plain text using the application font."""
        dialog = QMessageBox(self)
        dialog.setWindowTitle(self.text("Tab help"))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        help_sections = (
            "Generator",
            "Repeat a message on channel 1 or 2. Enter the command word at address 0 "
            "and data words in the table at addresses 1–32. SP sets the pause and GL starts repetition.",
            "",
            "Bus controller",
            "The adapter acts as the bus controller (BC) and sends data to or requests data from a "
            "remote terminal (RT) once to check communication.",
            "",
            "Remote terminal",
            "The adapter waits for commands from an external bus controller, then receives data "
            "or replies. Keep the connection open while using this mode.",
            "",
            "SDK commands",
            "Call the library directly to read and write memory or access flags, timers, status, "
            "and settings. Use the Generator tab for normal generator operation.",
            "",
            "Monitor",
            "Capture messages from the bus. Select Log to file to save them.",
            "",
            "Stop GL or the monitor before using another mode. "
            "The application runs commands through the ELCUS shared library.",
        )
        dialog.setText("\n".join(map(self.text, help_sections)))
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.button(QMessageBox.StandardButton.Ok).setText(self.text("OK"))
        dialog.exec()

    @staticmethod
    def spin(low, high, value):
        widget = QSpinBox()
        widget.setRange(low, high)
        widget.setValue(value)
        return widget

    def button(self, label, callback, layout):
        button = self.push_button(label)
        button.setObjectName("primary")
        button.clicked.connect(callback)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self.action_buttons.append(button)
        return button

    def build_bc(self):
        layout = self.page("Bus controller")
        explanation = self.label("Check communication with a single send or request to a remote terminal. "
                             "Set the RT address, subaddress, and bus. The result appears when the exchange completes.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        self.bc_direction = QComboBox()
        self.add_choice(self.bc_direction, "Send data (BC → RT)", "bc-send")
        self.add_choice(self.bc_direction, "Request data (RT → BC)", "bc-receive")
        self.bc_address = self.spin(0, 31, 1)
        self.bc_direction.currentIndexChanged.connect(self.update_bc_address_range)
        self.bc_subaddress = self.spin(1, 30, 1)
        self.bc_bus = QComboBox()
        self.bc_bus.addItems(["A", "B"])
        self.bc_data = QLineEdit("0x1234 0xABCD")
        self.bc_length = self.spin(1, 32, 2)
        self.bc_timeout = self.spin(1, 60000, 1000)
        for label, widget in [("Operation", self.bc_direction), ("RT address (31 for broadcast)", self.bc_address),
            ("Data subaddress", self.bc_subaddress), ("Bus", self.bc_bus), ("Words to send", self.bc_data),
            ("Words to receive", self.bc_length), ("Timeout (ms)", self.bc_timeout)]: form.addRow(self.label(label), widget)
        layout.addLayout(form)
        self.button("Run exchange", self.exchange, layout)
        layout.addStretch()

    def build_generator(self):
        layout = self.page("Generator")
        note = self.label("Repeat a message on the selected bus. Enter the command word and the data below. "
                      "The generator uses SC 0000 (BC → RT). The sequence is BF 0 0 → BF 1 32 → SP → GL.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.gen_config = QWidget()
        config_layout = QVBoxLayout(self.gen_config)
        config_layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.gen_channel = QComboBox()
        self.add_choice(self.gen_channel, "1 (primary bus A)", 1)
        self.add_choice(self.gen_channel, "2 (backup bus B)", 2)
        self.gen_sp = self.spin(0, 27461, 10000)
        self.bind_text(self.gen_sp.setSuffix, " µs")
        self.gen_count = self.spin(0, 2147483647, 0)
        self.bind_text(self.gen_count.setSpecialValueText, "Until stopped")
        self.gen_first = QLineEdit(f"0x{DEFAULT_COMMAND_WORD:04X}")
        self.gen_first.setObjectName("commandWordField")
        self.bind_text(self.gen_first.setToolTip, "Enter a hex command word such as 0820. BF 0 0 writes it to address 0.")
        self.gen_fill = QComboBox()
        self.gen_fill.setEditable(True)
        self.gen_fill.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.gen_fill.addItems([f"0x{word:04X}" for word in DATA_PATTERNS])
        self.bind_text(self.gen_fill.setToolTip, "Select a test pattern for all 32 words or enter a hex value.")
        self.gen_fill.activated.connect(lambda: self.fill_generator())
        self.gen_fill_button = self.push_button("Fill data words 1–32")
        self.gen_fill_button.clicked.connect(self.fill_generator)
        form.addRow(self.label("Channel"), self.gen_channel)
        form.addRow("SP", self.gen_sp)
        command_label = self.label("Command word (address 0)")
        command_label.setBuddy(self.gen_first)
        form.addRow(command_label, self.gen_first)
        form.addRow(self.label("GL repeat count"), self.gen_count)
        form.addRow(self.label("Data at addresses 1–32 (hex)"), self.gen_fill)
        config_layout.addLayout(form)
        config_layout.addWidget(self.gen_fill_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.gen_words = QTableWidget(8, 4)
        for column, span in enumerate(("1–8", "9–16", "17–24", "25–32")):
            header = QTableWidgetItem()
            self.gen_words.setHorizontalHeaderItem(column, header)
            self.bind_text(header.setText, "Data {range}", range=span)
        self.gen_words.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.gen_words.verticalHeader().hide()
        self.gen_words.verticalHeader().setDefaultSectionSize(23)
        self.gen_words.setFixedHeight(235)
        self.gen_words.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for index in range(32):
            item = QTableWidgetItem(f"0x{DEFAULT_DATA_WORD:04X}")
            self.bind_text(item.setToolTip, "Data word {index} at buffer address {index}", index=index+1)
            self.gen_words.setItem(index % 8, index // 8, item)
        config_layout.addWidget(self.gen_words)
        layout.addWidget(self.gen_config)
        timing = self.label("SP 10000 pauses for 10 ms after each message. Timing accuracy depends on the OS and USB. "
                        "GL counts remote terminal response errors and keeps running.")
        timing.setWordWrap(True)
        layout.addWidget(timing)
        # Keep the start and stop controls visible while the table scrolls.
        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 4, 10, 4)
        footer_layout.setSpacing(4)
        buttons = QHBoxLayout()
        self.gen_start_button = self.push_button("Start generator (GL)")
        self.gen_start_button.setObjectName("primary")
        self.gen_start_button.clicked.connect(self.start_generator)
        self.action_buttons.append(self.gen_start_button)
        self.gen_stop_button = self.push_button("Stop generator")
        self.gen_stop_button.clicked.connect(self.stop_generator)
        buttons.addWidget(self.gen_start_button)
        buttons.addWidget(self.gen_stop_button)
        buttons.addStretch()
        footer_layout.addLayout(buttons)
        self.gen_status = QLabel(self.text("Generator stopped · SP 10000 µs"))
        self.gen_status.setWordWrap(True)
        footer_layout.addWidget(self.gen_status)
        self.page_layouts["Generator"].addWidget(footer)

    def fill_generator(self):
        try:
            value = hex_word(self.gen_fill.currentText())
        except ValueError as exc:
            self.append("Could not fill data words", str(exc))
            return
        for index in range(32):
            self.gen_words.item(index % 8, index // 8).setText(f"0x{value:04X}")

    def start_generator(self):
        data = [self.gen_words.item(index % 8, index // 8).text() for index in range(32)]
        self.send("generator-start", {"channel": self.gen_channel.currentData(),
                  "first-word": self.gen_first.text(), "data": data,
                  "sp": self.gen_sp.value(), "count": self.gen_count.value()}, self.generator_response)

    def generator_response(self, item):
        if not item.get("ok"):
            return
        result = item["result"]
        self._generator_result = result
        self.generator_active = result["running"]
        self.render_generator()
        if self.generator_active:
            self.generator_timer.start()
        else:
            self.generator_timer.stop()
        self.refresh_buttons()

    def render_generator(self):
        result = self._generator_result
        if result is None:
            text = self.text("Generator stopped · SP 10000 µs")
        else:
            text = self.text("GL running" if result["running"] else "Generator stopped")
            text += self.text(
                " · {started} started · {completed} completed · {exchange_errors} exchange errors · {timeouts} timeouts",
                **result)
            if result["last_error"]:
                text += f" · {result['last_error']}"
        self.gen_status.setText(text)

    def poll_generator(self):
        if self.generator_active and not self.pending:
            self.send("generator-status", {}, self.generator_response)

    def stop_generator(self):
        self.generator_timer.stop()
        self.send("generator-stop", {}, self.generator_response, allow_busy=True)

    def update_bc_address_range(self):
        self.bc_address.setMaximum(31 if self.bc_direction.currentData() == "bc-send" else 30)

    def exchange(self):
        command = self.bc_direction.currentData()
        params = {"address": self.bc_address.value(), "subaddress": self.bc_subaddress.value(),
                  "bus": self.bc_bus.currentText(), "timeout": self.bc_timeout.value()}
        params.update({"data": self.bc_data.text()} if command == "bc-send" else {"length": self.bc_length.value()})
        self.send(command, params)

    def build_rt(self):
        layout = self.page("Remote terminal")
        explanation = self.label("The adapter waits for commands from an external bus controller, then receives data or replies. "
                             "Settings apply while connected. Use the SDK commands tab to read memory.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        self.rt_address = self.spin(0, 30, 5)
        self.rt_subaddress = self.spin(1, 30, 1)
        self.rt_direction = QComboBox()
        self.add_choice(self.rt_direction, "Receive from controller", "receive")
        self.add_choice(self.rt_direction, "Transmit to controller", "transmit")
        self.rt_data = QLineEdit("0x0001 0x0002")
        for label, widget in [("RT address", self.rt_address), ("Subaddress", self.rt_subaddress),
                              ("Direction", self.rt_direction), ("Initial data words", self.rt_data)]: form.addRow(self.label(label), widget)
        layout.addLayout(form)
        self.button("Configure and enable RT", lambda: self.send("rt-config", {
            "address": self.rt_address.value(), "subaddress": self.rt_subaddress.value(),
            "direction": self.rt_direction.currentData(), "data": self.rt_data.text()}), layout)
        layout.addStretch()

    def build_sdk(self):
        layout = self.page("SDK commands")
        explanation = self.label("Access device memory, flags, timers, and settings. Select an SDK function and enter "
                             "its parameters. Use the Generator tab for normal generator operation.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        line = QHBoxLayout()
        self.filter = QLineEdit()
        self.bind_text(self.filter.setPlaceholderText, "Search commands or descriptions…")
        self.filter.textChanged.connect(self.filter_commands)
        self.command = QComboBox()
        self.command.setMinimumWidth(230)
        self.command.currentTextChanged.connect(self.render_fields)
        line.addWidget(self.filter, 2)
        line.addWidget(self.command, 1)
        layout.addLayout(line)
        self.command_description = QLabel()
        self.command_description.setWordWrap(True)
        layout.addWidget(self.command_description)
        self.form = QFormLayout()
        layout.addLayout(self.form)
        self.preview = QLineEdit()
        self.preview.setReadOnly(True)
        layout.addWidget(self.preview)
        self.button("Run SDK command", self.execute_sdk, layout)
        layout.addStretch()
        self.filter_commands("")

    def filter_commands(self, query):
        previous = self.command.currentText()
        needle = query.casefold()
        self.command.blockSignals(True)
        self.command.clear()
        self.command.addItems([name for name, spec in sorted(CATALOG.items()) if needle in
            (name + " " + spec["description"] + " " + sdk_description(self.language, spec["description"])).casefold()])
        index = self.command.findText(previous)
        if index >= 0: self.command.setCurrentIndex(index)
        self.command.blockSignals(False)
        self.render_fields(self.command.currentText())

    def render_fields(self, name):
        while self.form.rowCount(): self.form.removeRow(0)
        self.fields = {}
        self.render_command_description(name)
        if name not in CATALOG:
            self.preview.clear()
            return
        spec = CATALOG[name]
        for param in spec["params"]:
            edit = QLineEdit("0x1234 0xABCD" if param["type"] == "words" else "0")
            edit.textChanged.connect(self.update_preview)
            self.fields[param["name"]] = edit
            self.form.addRow("--"+param["name"], edit)
        self.update_preview()

    def render_command_description(self, name):
        spec = CATALOG.get(name)
        if not spec:
            self.command_description.setText(self.text("No commands found"))
            return
        description = sdk_description(self.language, spec["description"])
        self.command_description.setText(description + (self.text(" · Windows only") if not spec["linux"] else ""))

    def update_preview(self):
        self.preview.setText("main.py " + self.command.currentText() + " " + " ".join("--"+name+" "+field.text() for name, field in self.fields.items()))

    def execute_sdk(self):
        if self.command.currentText() in CATALOG:
            self.send(self.command.currentText(), {name: field.text() for name, field in self.fields.items()})

    def build_monitor(self):
        layout = self.page("Monitor")
        note = self.label("Capture bus traffic between other devices. File logging saves messages, status, timers, and overflow flags.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.monitor_status = QLabel(self.text(self._monitor_message))
        layout.addWidget(self.monitor_status)
        self.monitor_start = self.button("Start capture", self.start_monitor, layout)
        self.monitor_stop = self.push_button("Stop capture")
        self.monitor_stop.clicked.connect(self.stop_monitor)
        self.monitor_stop.setEnabled(False)
        layout.addWidget(self.monitor_stop, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def toggle_results(self, visible):
        """Free space for settings by showing the results only on request."""
        self.output_box.setVisible(visible)
        self.clear_results_button.setVisible(visible)
        self._results_unread = False
        self.render_results_button()
        if visible:
            self.splitter.setSizes([max(180, self.splitter.height()-180), 180])

    def render_results_button(self):
        message = "Results and events •" if self._results_unread else "Results and events"
        self.results_button.setText(self.text("Hide results" if self.results_button.isChecked() else message))

    def append(self, label, value):
        self.output.appendPlainText(f"{datetime.now():%H:%M:%S}  {self.text(label)}\n" + json.dumps(value, ensure_ascii=False, indent=2))
        if not self.results_button.isChecked():
            self._results_unread = True
            self.render_results_button()

    def find_devices(self):
        self.refresh_driver_warning()
        self.search_button.setEnabled(False)
        process = QProcess(self)
        self.search_process = process
        process.setProgram(self.worker_python)
        process.setArguments([str(ROOT / "main.py"), "--backend", self.backend.currentData(), "--json", "devices"])
        def done(*_):
            self.append("Devices", process.readAllStandardOutput().data().decode("utf-8", "replace"))
            errors = process.readAllStandardError().data().decode("utf-8", "replace")
            if errors: self.append("Diagnostics", errors)
            self.search_button.setEnabled(True)
            process.deleteLater()
        process.finished.connect(done)
        process.errorOccurred.connect(lambda _: self.search_button.setEnabled(True))
        process.start()

    def toggle_connection(self):
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.monitoring = False
            self.timer.stop()
            self.send("close", {}, allow_busy=True)
            return
        self.refresh_driver_warning()
        self.buffer, self.pending, self.ready = "", {}, False
        self.decoder.reset()
        process = QProcess(self)
        self.process = process
        process.setProgram(self.worker_python)
        options = ["-u", str(ROOT / "main.py"), "--backend", self.backend.currentData(), "--device", str(self.device.value())]
        if self.args.library: options += ["--library", self.args.library]
        if self.log_check.isChecked():
            options += ["--log-file", self.args.log_file] if self.args.log_file else ["--log"]
        process.setArguments(options + ["session"])
        process.readyReadStandardOutput.connect(self.read_output)
        process.readyReadStandardError.connect(lambda: self.append("stderr", process.readAllStandardError().data().decode("utf-8", "replace")))
        process.finished.connect(self.disconnected)
        def failed(error):
            self.append("Worker process error", process.errorString())
            if error == QProcess.ProcessError.FailedToStart:
                self.disconnected()
        process.errorOccurred.connect(failed)
        self._connection_message = "●  Connecting…"
        self.render_connection()
        self.connect_button.setEnabled(False)
        self.backend.setEnabled(False)
        self.device.setEnabled(False)
        process.start()

    def read_output(self):
        self.buffer += self.decoder.decode(self.process.readAllStandardOutput().data())
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            try: item = json.loads(line)
            except json.JSONDecodeError:
                self.append("Invalid response", line)
                continue
            if item.get("event") == "ready":
                self.ready = True
                self._connection_message = "●  Demo mode (no physical adapter)" if item.get("backend") == "demo" else "●  Connected"
                self.render_connection()
            label, callback = self.pending.pop(item.get("id"), ("Session", None))
            if label != "generator-status" or not item.get("ok"):
                self.append(label, item)
            if callback: callback(item)
            self.refresh_buttons()

    def send(self, command, params, callback=None, allow_busy=False):
        if not self.ready or (self.pending and not allow_busy): return
        self.counter += 1
        self.pending[self.counter] = (command, callback)
        self.process.write((json.dumps({"id": self.counter, "command": command, "params": params}, ensure_ascii=False)+"\n").encode("utf-8"))
        self.refresh_buttons()

    def refresh_buttons(self):
        available = self.ready and not self.pending and not self.monitoring and not self.generator_active
        for button in self.action_buttons: button.setEnabled(available)
        self.connect_button.setEnabled(not self.pending)
        self.log_check.setEnabled(not self.pending)
        if hasattr(self, "monitor_stop"): self.monitor_stop.setEnabled(self.ready and self.monitoring)
        self.gen_stop_button.setEnabled(self.ready and self.generator_active)
        self.gen_config.setEnabled(not self.generator_active and not self.pending)

    def disconnected(self, *_):
        self.ready = self.monitoring = False
        self.generator_active = False
        self.generator_timer.stop()
        self.pending.clear()
        self.timer.stop()
        self._connection_message = "●  Disconnected"
        self.render_connection()
        self.backend.setEnabled(True)
        self.device.setEnabled(True)
        self.refresh_driver_warning()
        self.refresh_buttons()

    def render_connection(self):
        self.status.setText(self.text(self._connection_message))
        self.connect_button.setText(self.text("Disconnect" if self.ready else "Connect"))

    def change_logging(self, enabled):
        if self.ready:
            self.send("logging", {"enabled": enabled, **({"file": self.args.log_file} if self.args.log_file else {})})

    def start_monitor(self):
        def started(item):
            if item.get("ok"):
                self.monitoring = True
                self.set_monitor_message("Capture running")
                self.timer.start()
        self.send("stream-start", {}, started)

    def poll_monitor(self):
        if self.monitoring and not self.pending:
            def received(item):
                if not item.get("ok"):
                    self.stop_monitor()
                elif item["result"]["overflow_device"] or item["result"]["overflow_driver"]:
                    self.set_monitor_message("Buffer overflow. Some messages were lost. See the log for details.")
            self.send("stream-read", {}, received)

    def stop_monitor(self):
        self.monitoring = False
        self.timer.stop()
        self.send("stream-stop", {}, allow_busy=True)
        self.set_monitor_message("Monitor stopped")

    def set_monitor_message(self, message):
        self._monitor_message = message
        self.monitor_status.setText(self.text(message))

    def closeEvent(self, event):
        self.timer.stop()
        self.generator_timer.stop()
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.write(b'{"id":"close","command":"close"}\n')
            self.process.closeWriteChannel()
            if not self.process.waitForFinished(3000):
                self.process.kill()
                self.process.waitForFinished(1000)
        event.accept()


def run(args):
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    window = Window(args)
    window.show()
    return app.exec()
