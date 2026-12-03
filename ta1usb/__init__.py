"""Expose the TA1-USB control API to other Python applications."""

__version__ = "0.0.0"

from .client import Client, RemoteError

__all__ = ["Client", "RemoteError", "__version__"]
