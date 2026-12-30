"""Music bars and live lyrics on a QMK keyboard."""
import sys

WINDOWS = sys.platform == "win32"
APP = getattr(sys, "frozen", False)  # the Windows app: one file with Python inside, and no terminal
__version__ = "0.3.2"
