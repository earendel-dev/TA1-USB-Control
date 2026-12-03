"""Run the SP/GL generator from another Python program using a worker process."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ta1usb import Client


if __name__ == "__main__":
    # Use backend="native" for hardware. Hex strings follow the vendor BF syntax.
    with Client(backend="demo", device=0, log=True) as adapter:
        adapter.execute("generator-start", channel=1, first_word="0820", fill="AAAA", sp=10000)
        # The worker keeps sending between client requests.
        time.sleep(2)
        print(adapter.execute("generator-status"))
        print(adapter.execute("generator-stop"))
