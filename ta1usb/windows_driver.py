"""Identify the driver Windows has bound to a connected TA1-USB."""

import ctypes as C
import sys
from dataclasses import dataclass
from uuid import UUID


_TA1_ID = r"USB\VID_28F0&PID_0005"
_CYPRESS_ID = r"USB\VID_04B4&PID_8613"
_FACTORY_PROVIDER = "elcus electronic company"
_FACTORY_SERVICE = "ezusb"
_PRESENT_USB_ID = 0x00000101  # FILTER_PRESENT | FILTER_ENUMERATOR
_SUCCESS, _BUFFER_SMALL = 0, 0x1A
_TYPE_STRING = 0x12
_U32 = C.c_uint32
_U32_PTR = C.POINTER(_U32)
_WSTR = C.POINTER(C.c_wchar)


@dataclass(frozen=True)
class DriverBinding:
    provider: str
    service: str
    inf: str


class _PropertyKey(C.Structure):
    _fields_ = [("fmtid", C.c_ubyte * 16), ("pid", _U32)]

    def __init__(self, fmtid, pid):
        super().__init__((C.c_ubyte * 16).from_buffer_copy(UUID(fmtid).bytes_le), pid)


_DRIVER_KEY = "a8b865dd-2e3d-4094-ad97-e593a70c75d6"
_INF = _PropertyKey(_DRIVER_KEY, 5)  # DEVPKEY_Device_DriverInfPath
_PROVIDER = _PropertyKey(_DRIVER_KEY, 9)  # DEVPKEY_Device_DriverProvider
_SERVICE = _PropertyKey("a45c254e-df1c-4efd-8020-67d146a850e0", 6)
_BUS_DESC = _PropertyKey("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4)


class _DeviceInventory:
    """Read only the present USB instance IDs and their bound driver properties."""

    def __init__(self):
        api = C.WinDLL("cfgmgr32")
        self._size = api.CM_Get_Device_ID_List_SizeW
        self._size.argtypes = [_U32_PTR, C.c_wchar_p, _U32]
        self._list = api.CM_Get_Device_ID_ListW
        self._list.argtypes = [C.c_wchar_p, _WSTR, _U32, _U32]
        self._locate = api.CM_Locate_DevNodeW
        self._locate.argtypes = [_U32_PTR, C.c_wchar_p, _U32]
        self._property = api.CM_Get_DevNode_PropertyW
        self._property.argtypes = [_U32, C.POINTER(_PropertyKey), _U32_PTR, C.c_void_p, _U32_PTR, _U32]
        for function in (self._size, self._list, self._locate, self._property):
            function.restype = _U32

    def instances(self, hardware_id):
        """Allow for a hotplug between the size query and enumeration."""
        size = _U32()
        for _ in range(2):
            if self._size(C.byref(size), hardware_id, _PRESENT_USB_ID) != _SUCCESS or not 1 <= size.value <= 8192:
                return []
            buffer = C.create_unicode_buffer(size.value)
            status = self._list(hardware_id, buffer, size.value, _PRESENT_USB_ID)
            if status == _SUCCESS:
                prefix = hardware_id.casefold() + "\\"
                return [item for item in buffer[:].split("\0") if item.casefold().startswith(prefix)]
            if status != _BUFFER_SMALL:
                break
        return []

    def node(self, instance):
        node = _U32()
        return node.value if self._locate(C.byref(node), instance, 0) == _SUCCESS else None

    def read(self, node, key):
        value = C.create_unicode_buffer(512)
        kind, size = _U32(), _U32(C.sizeof(value))
        status = self._property(node, C.byref(key), C.byref(kind), value, C.byref(size), 0)
        if status == _SUCCESS and kind.value == _TYPE_STRING:
            return value.value.strip()
        return ""


def _find_non_factory(inventory):
    bindings = []
    for hardware_id in (_TA1_ID, _CYPRESS_ID):
        for instance in inventory.instances(hardware_id):
            node = inventory.node(instance)
            if node is None:
                continue
            # The Cypress FX2 bootloader ID is shared with unrelated hardware.
            if hardware_id == _CYPRESS_ID and inventory.read(node, _BUS_DESC).casefold() != "ta1-usb":
                continue
            inf = inventory.read(node, _INF)
            if not inf:
                continue
            provider = inventory.read(node, _PROVIDER)
            service = inventory.read(node, _SERVICE)
            if ((provider and provider.casefold() != _FACTORY_PROVIDER)
                    or (service and service.casefold() != _FACTORY_SERVICE)):
                bindings.append(DriverBinding(provider, service, inf))
    return bindings


def non_factory_drivers():
    """List confirmed non-Elcus bindings; an absent or unreadable driver is unknown."""
    if sys.platform != "win32":
        return []
    try:
        inventory = _DeviceInventory()
    except (AttributeError, OSError):
        return []
    return _find_non_factory(inventory)
