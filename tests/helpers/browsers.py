"""Find the local Node and Chrome that the few browser tests need.

Two kinds of browser test exist. A page dump runs one Chrome binary with
``--dump-dom``; any headless-capable build will do, including a Playwright
headless shell. A scripted journey runs a Node client that launches Chrome
through ``tools/presentation_harness/lib/chrome.mjs``, which looks only at
the installed browser paths listed in ``INSTALLED_CHROME``. Each test asks
for the kind it uses, so a machine with only a headless shell skips the
journeys instead of failing them.

The lookups are cached and only check file paths.
"""

from __future__ import annotations

import shutil
from functools import cache
from pathlib import Path

# The same paths, in the same order, as ``chrome.mjs``.
INSTALLED_CHROME = (
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
    Path("/usr/bin/google-chrome"),
    Path("/usr/bin/google-chrome-stable"),
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
)

_HEADLESS_SHELL = "chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"


@cache
def node() -> str | None:
    """The Node executable on ``PATH``, if any."""
    return shutil.which("node")


@cache
def installed_chrome() -> str | None:
    """An installed Chrome or Chromium that the Node harness can launch."""
    return next((str(path) for path in INSTALLED_CHROME if path.is_file()), None)


@cache
def dump_chrome() -> str | None:
    """A Chrome binary that can run ``--headless --dump-dom``.

    A Playwright headless shell is preferred because it starts fastest.
    """
    shells = [
        *sorted(Path.home().glob("Library/Caches/ms-playwright/" + _HEADLESS_SHELL), reverse=True),
        *sorted(Path.home().glob(".cache/ms-playwright/" + _HEADLESS_SHELL), reverse=True),
    ]
    found = next((str(path) for path in shells if path.is_file()), None)
    return (found or installed_chrome() or shutil.which("google-chrome")
            or shutil.which("chromium") or shutil.which("chromium-browser"))


def journeys_available() -> bool:
    """Node and an installed Chrome, as a scripted journey needs."""
    return node() is not None and installed_chrome() is not None
