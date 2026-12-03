"""Control a TA1-USB worker directly from a Python application."""

import sys
from pathlib import Path

# Import from the checkout even when running under another Python environment.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ta1usb import Client

if __name__ == "__main__":
    # Use backend="native" for hardware. Enable full logging with log=True.
    with Client(device=0, backend="demo", log=True) as adapter:
        print(adapter.execute("info"))
        print(adapter.execute("bc-send", address=5, subaddress=1, data=[0x1234, 0xABCD], bus="A"))
        print(adapter.execute("bc-receive", address=5, subaddress=1, length=4, bus="B"))
        adapter.execute("rtreset")
        adapter.execute("rtdefaddress", address=5)
        print(adapter.execute("rtgetaddress"))
