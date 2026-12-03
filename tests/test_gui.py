"""Exercise the PyQt6 interface and its JSON worker in demo mode."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import argparse
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from ta1usb.gui import Window
from ta1usb.windows_driver import DriverBinding


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def wait_until(self, condition, seconds=8):
        deadline = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > deadline:
                self.fail("Timed out waiting for the GUI or its worker process")
            QTest.qWait(15)

    def test_language_switch_preserves_a_running_session_and_form_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = str(Path(tmp) / "settings.ini")
            args = argparse.Namespace(device=0, backend="demo", log=False,
                                      log_file=None, library=None, settings_file=settings)
            window = Window(args)
            try:
                window.toggle_connection()
                self.wait_until(lambda: window.ready)
                worker = window.process
                window.tabs.setCurrentIndex(3)
                window.command.setCurrentText("rtdefaddress")
                window.fields["address"].setText("7")
                window.language_combo.setCurrentIndex(window.language_combo.findData("ru"))
                self.assertEqual(window.tabs.tabText(0), "\u0413\u0435\u043d\u0435\u0440\u0430\u0442\u043e\u0440")
                self.assertEqual(window.connect_button.text(), "\u041e\u0442\u043a\u043b\u044e\u0447\u0438\u0442\u044c")
                self.assertIn("--address 7", window.preview.text())
                self.assertEqual(window.command.currentText(), "rtdefaddress")
                self.assertIs(window.process, worker)
                self.assertTrue(window.ready)
            finally:
                window.close()
            restored = Window(args)
            try:
                self.assertEqual(restored.language, "ru")
                restored.language_combo.setCurrentIndex(restored.language_combo.findData("en"))
                self.assertEqual(restored.tabs.tabText(0), "Generator")
            finally:
                restored.close()

    def test_driver_warning_refreshes_without_disabling_connection(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ta1usb.gui.sys.platform", "win32"), patch(
            "ta1usb.gui.non_factory_drivers", return_value=[DriverBinding("Cypress", "CyUSB3", "oem16.inf")]
        ) as drivers:
            args = argparse.Namespace(device=0, backend="native", log=False,
                                      log_file=None, library=None, settings_file=str(Path(tmp) / "settings.ini"))
            window = Window(args)
            try:
                window.show()
                self.wait_until(lambda: window.driver_warning.isVisible())
                self.assertIn("Cypress / CyUSB3 / oem16.inf", window.driver_warning.text())
                self.assertTrue(window.connect_button.isEnabled())
                window.language_combo.setCurrentIndex(window.language_combo.findData("ru"))
                self.assertIn("\u0434\u0440\u0430\u0439\u0432\u0435\u0440", window.driver_warning.text())
                window.resize(640, 460)
                self.wait_until(lambda: (window.width(), window.height()) == (640, 460))
                drivers.return_value = []
                window.refresh_driver_warning()
                self.assertFalse(window.driver_warning.isVisible())
                self.assertTrue(window.connect_button.isEnabled())
                drivers.reset_mock()
                window.backend.setCurrentIndex(window.backend.findData("demo"))
                drivers.assert_not_called()
            finally:
                window.close()

    def test_language_selector_fits_labels_with_the_arrow_and_focus_border(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(device=0, backend="demo", log=False,
                                      log_file=None, library=None, settings_file=str(Path(tmp) / "settings.ini"))
            window = Window(args)
            try:
                window.show()
                window.resize(640, 460)
                window.tabs.setCurrentIndex(2)
                combo = window.language_combo
                combo.setFocus()
                for theme in ("light", "dark", "grey"):
                    window.theme_combo.setCurrentIndex(window.theme_combo.findData(theme))
                    for index in range(combo.count()):
                        combo.setCurrentIndex(index)
                        self.app.processEvents()
                        option = QStyleOptionComboBox()
                        combo.initStyleOption(option)
                        field = combo.style().subControlRect(
                            QStyle.ComplexControl.CC_ComboBox, option,
                            QStyle.SubControl.SC_ComboBoxEditField, combo)
                        self.assertGreaterEqual(
                            field.width(), combo.fontMetrics().horizontalAdvance(combo.currentText()) + 4,
                            (theme, combo.currentData(), field.width()))
                self.assertEqual(window.width(), 640)
            finally:
                window.close()

    def test_connected_gui_forms_logging_and_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"gui.log"
            args = argparse.Namespace(device=0, backend="demo", log=False, log_file=str(log), library=None)
            window = Window(args)
            window.log_check.setChecked(False)
            window.show()
            try:
                window.toggle_connection()
                self.assertFalse(window.backend.isEnabled())
                self.assertFalse(window.device.isEnabled())
                self.wait_until(lambda: window.ready)
                self.assertIn("demo mode", window.status.text().casefold())
                window.log_check.setChecked(True)
                self.wait_until(lambda: not window.pending)
                window.tabs.setCurrentIndex(3)
                window.command.setCurrentText("rtreset")
                window.execute_sdk()
                self.wait_until(lambda: not window.pending)
                window.command.setCurrentText("rtdefaddress")
                window.fields["address"].setText("7")
                self.assertIn("--address 7", window.preview.text())
                window.execute_sdk()
                self.wait_until(lambda: not window.pending)
                responses = []
                window.send("rtgetaddress", {}, responses.append)
                self.wait_until(lambda: not window.pending)
                self.assertEqual(responses[0]["result"], 7)
                window.tabs.setCurrentIndex(1)
                window.bc_address.setValue(31)
                window.bc_direction.setCurrentIndex(window.bc_direction.findData("bc-receive"))
                self.assertEqual((window.bc_address.value(), window.bc_address.maximum()), (30, 30))
                window.bc_direction.setCurrentIndex(window.bc_direction.findData("bc-send"))
                self.assertEqual(window.bc_address.maximum(), 31)
                window.bc_address.setValue(1)
                window.exchange()
                self.wait_until(lambda: not window.pending)
                qa = os.environ.get("TA1USB_QA_DIR")
                if qa:
                    Path(qa).mkdir(parents=True, exist_ok=True)
                    window.grab().save(str(Path(qa)/"gui-exchange.png"))
                    window.tabs.setCurrentIndex(3)
                    window.grab().save(str(Path(qa)/"gui-sdk.png"))
                window.tabs.setCurrentIndex(4)
                window.start_monitor()
                self.wait_until(lambda: window.monitoring)
                QTest.qWait(120)
                window.stop_monitor()
                self.wait_until(lambda: not window.pending)
                self.assertFalse(window.monitoring)
                window.log_check.setChecked(False)
                self.wait_until(lambda: not window.pending)
                self.assertTrue(log.is_file())
                rows = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()]
                self.assertTrue(any(r["details"].get("command") == "stream-read" for r in rows))
                self.assertTrue(any(r["details"].get("params", {}).get("data") == "0x1234 0xABCD" for r in rows))
                window.toggle_connection()
                self.wait_until(lambda: not window.ready)
                self.assertTrue(window.backend.isEnabled())
                self.assertTrue(window.device.isEnabled())
            finally:
                window.close()
                QTest.qWait(20)

    def test_primary_generator_tab_and_stop(self):
        args = argparse.Namespace(device=0, backend="demo", log=False, log_file=None, library=None)
        window = Window(args)
        window.show()
        try:
            self.assertIn("Generator", window.tabs.tabText(0))
            self.assertEqual(window.tabs.currentIndex(), 0)
            self.assertEqual(window.gen_sp.value(), 10000)
            self.assertEqual(window.gen_first.text(), "0x0AA0")
            self.assertEqual(window.gen_words.item(0, 0).text(), "0x8000")
            self.assertEqual([window.gen_fill.itemText(i) for i in range(window.gen_fill.count())],
                             ["0x8000", "0x7FFF", "0x0000", "0xFFFF", "0x5555", "0xAAAA"])
            for index in range(window.gen_fill.count()):
                window.gen_fill.setCurrentIndex(index)
                window.gen_fill.activated.emit(index)
                self.assertTrue(all(window.gen_words.item(i % 8, i // 8).text() == window.gen_fill.currentText()
                                    for i in range(32)))
            window.gen_fill.setCurrentText("AAAA")
            window.fill_generator()
            self.assertEqual(window.gen_words.item(7, 3).text(), "0xAAAA")
            window.gen_words.item(7, 3).setText("0xBEEF")
            window.gen_first.setText("0820")
            window.gen_channel.setCurrentIndex(1)
            window.toggle_connection()
            self.wait_until(lambda: window.ready)
            window.start_generator()
            self.wait_until(lambda: window.generator_active)
            self.assertFalse(window.gen_config.isEnabled())
            self.assertTrue(window.gen_stop_button.isEnabled())
            self.wait_until(lambda: not window.pending)
            responses = []
            window.send("generator-status", {}, responses.append)
            self.wait_until(lambda: bool(responses))
            self.assertEqual(responses[0]["result"]["config"]["buffer_address"], 0)
            self.assertEqual(responses[0]["result"]["config"]["word0"], 0x0820)
            self.assertEqual(len(responses[0]["result"]["config"]["data"]), 32)
            self.assertEqual(responses[0]["result"]["config"]["data"][-1], 0xBEEF)
            QTest.qWait(350)
            qa = os.environ.get("TA1USB_QA_DIR")
            if qa:
                Path(qa).mkdir(parents=True, exist_ok=True)
                window.grab().save(str(Path(qa)/"gui-generator.png"))
            window.stop_generator()
            self.wait_until(lambda: not window.generator_active and not window.pending)
            self.assertTrue(window.gen_config.isEnabled())
        finally:
            window.close()
            QTest.qWait(20)

    def test_laptop_resize_keeps_results_visible_with_vertical_scroll_only(self):
        args = argparse.Namespace(device=0, backend="demo", log=False, log_file=None, library=None)
        window = Window(args)
        window.show()
        try:
            self.assertFalse(window.output_box.isVisible())
            window.append("Test", {"ok": True})
            self.assertIn("•", window.results_button.text())
            window.results_button.click()
            self.assertTrue(window.output_box.isVisible())
            QTest.qWait(180)
            for width, height in ((1120, 660), (800, 520), (640, 460)):
                window.resize(width, height)
                self.wait_until(lambda: (window.width(), window.height()) == (width, height))
                QTest.qWait(40)
                self.assertEqual((window.width(), window.height()), (width, height))
                bottom = window.output.mapTo(window, window.output.rect().bottomRight())
                self.assertLess(bottom.y(), window.height())
                self.assertGreaterEqual(window.output.height(), 64)
                for index in range(window.tabs.count()):
                    window.tabs.setCurrentIndex(index)
                    QTest.qWait(15)
                    scroll = window.page_scrolls[window.tabs.tabText(index)]
                    self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                    self.assertEqual(scroll.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                window.tabs.setCurrentIndex(0)
                scroll = window.page_scrolls["Generator"]
                self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
                scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
                QTest.qWait(15)
                stop_bottom = window.gen_stop_button.mapTo(window, window.gen_stop_button.rect().bottomRight())
                self.assertLess(stop_bottom.y(), window.output.mapTo(window, window.output.rect().topLeft()).y())
                self.assertTrue(window.gen_stop_button.isVisible())
            window.output.setPlainText("\n".join(["ABCD"*100 for _ in range(100)]))
            QTest.qWait(30)
            self.assertGreater(window.output.verticalScrollBar().maximum(), 0)
            self.assertTrue(window.output.verticalScrollBar().isVisible())
            self.assertEqual(window.output.horizontalScrollBar().maximum(), 0)
            saved = window.output.toPlainText()
            window.results_button.click()
            self.assertFalse(window.output_box.isVisible())
            window.results_button.click()
            self.assertEqual(window.output.toPlainText(), saved)
        finally:
            window.close()


if __name__ == "__main__": unittest.main()
