"""Driver warning tests using PnP metadata fixtures, without opening an adapter."""

import sys
import unittest
from unittest.mock import patch

from ta1usb import windows_driver as driver


class Inventory:
    def __init__(self, devices):
        self.devices = devices

    def instances(self, hardware_id):
        return [node for node, (identifier, _) in self.devices.items() if identifier == hardware_id]

    def node(self, instance):
        return instance

    def read(self, node, key):
        return self.devices[node][1].get(key.pid, "")


class DriverWarningTests(unittest.TestCase):
    def test_factory_oem_inf_and_unbound_adapter_do_not_warn(self):
        inventory = Inventory({
            1: (driver._TA1_ID, {5: "oem23.inf", 6: "EZUSB", 9: "Elcus Electronic Company"}),
            2: (driver._TA1_ID, {6: "WinUSB", 9: "Microsoft"}),
            3: (driver._TA1_ID, {5: "oem24.inf"}),
        })
        self.assertEqual(driver._find_non_factory(inventory), [])

    def test_replacement_cypress_and_generic_windows_driver_warn_for_ta1(self):
        inventory = Inventory({
            1: (driver._TA1_ID, {5: "oem81.inf", 6: "CyUSB3", 9: "Cypress Semiconductor"}),
            2: (driver._TA1_ID, {5: "winusb.inf", 6: "WinUSB", 9: "Microsoft"}),
        })
        self.assertEqual(driver._find_non_factory(inventory), [
            driver.DriverBinding("Cypress Semiconductor", "CyUSB3", "oem81.inf"),
            driver.DriverBinding("Microsoft", "WinUSB", "winusb.inf"),
        ])

    def test_shared_cypress_id_requires_bus_reported_ta1_identity(self):
        inventory = Inventory({
            1: (driver._CYPRESS_ID, {4: "Cypress FX2", 5: "oem81.inf", 6: "CyUSB3", 9: "Cypress"}),
            2: (driver._CYPRESS_ID, {4: "TA1-USB", 5: "oem81.inf", 6: "CyUSB3", 9: "Cypress"}),
        })
        self.assertEqual(driver._find_non_factory(inventory), [
            driver.DriverBinding("Cypress", "CyUSB3", "oem81.inf"),
        ])

    def test_non_windows_and_unavailable_pnp_api_do_not_warn(self):
        with patch.object(sys, "platform", "linux"), patch.object(driver, "_DeviceInventory") as inventory:
            self.assertEqual(driver.non_factory_drivers(), [])
            inventory.assert_not_called()
        with patch.object(sys, "platform", "win32"), patch.object(
            driver, "_DeviceInventory", side_effect=OSError("lookup unavailable")
        ):
            self.assertEqual(driver.non_factory_drivers(), [])


if __name__ == "__main__":
    unittest.main()
