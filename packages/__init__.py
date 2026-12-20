"""Engine packages.

The compiled-build guard runs before any module here is imported, so a stale or
foreign mypyc build can never be loaded silently (``packages/accel_guard.py``).
"""

from packages import accel_guard as _accel_guard

_accel_guard.check()
