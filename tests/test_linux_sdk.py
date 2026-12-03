"""Compare Linux ctypes against the vendor header and built SDK library."""

import ctypes
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from ta1usb.model import ROOT, CATALOG
from ta1usb.native import NativeBackend, Config, LinuxEvent


@unittest.skipUnless(sys.platform.startswith("linux"), "The Linux SDK checks require Linux")
class LinuxSdkTests(unittest.TestCase):
    def test_structure_layout_matches_original_c_header(self):
        compiler = shutil.which("cc")
        if not compiler:
            self.skipTest("The vendor header check requires a C compiler")
        include_dir = ROOT / "vendor/sdk/ta1usblin0109m/include"
        if not (include_dir / "ltmk.h").is_file():
            self.skipTest("The vendor SDK header is missing")
        source = r'''/* Print ABI sizes and offsets from the original ELCUS header. */
#include <stdio.h>
#include <stddef.h>
#include "ltmk.h"
int main(void) {
    printf("{\"config\":%zu,\"event\":%zu,\"mode_offset\":%zu,\"event_data_offset\":%zu}",
           sizeof(TTmkConfigData), sizeof(TTmkEventData),
           offsetof(TTmkEventData, wMode), offsetof(TTmkEventData, bc));
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "abi.c").write_text(source, encoding="utf-8")
            subprocess.run([compiler, "-I", str(include_dir),
                            str(path / "abi.c"), "-o", str(path / "abi")], check=True, capture_output=True)
            data = json.loads(subprocess.check_output([str(path / "abi")], text=True))
        self.assertEqual(data, {"config": ctypes.sizeof(Config), "event": ctypes.sizeof(LinuxEvent),
                                "mode_offset": LinuxEvent.mode.offset, "event_data_offset": LinuxEvent.data.offset})

    def test_shared_library_has_documented_exports(self):
        if not (ROOT / "native/linux/libta1usb.so").is_file():
            self.skipTest("The SDK shared library has not been built")
        backend = NativeBackend()
        backend._load()
        for name, spec in CATALOG.items():
            if spec["linux"]:
                with self.subTest(command=name):
                    self.assertTrue(hasattr(backend.lib, spec.get("alias", name)))
        self.assertTrue(hasattr(backend.lib, "TmkOpen"))
        self.assertTrue(hasattr(backend.lib, "MT_GetMessage"))


if __name__ == "__main__":
    unittest.main()
