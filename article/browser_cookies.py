"""Read a login cookie out of the local browser, so nobody pastes ``substack.sid`` by hand.

The cookie lives HttpOnly in the browser's cookie store; `rookiepy`_ decrypts it
(on macOS that is one Keychain approval, then "Always Allow"). Everything the
browser read depends on is a seam: pass ``reader`` to replace ``rookiepy`` (tests do).

.. _rookiepy: https://github.com/thewh1teagle/rookie
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .base import AdapterError

#: ``reader(browser, domains, profile)`` -> ``[(profile_label, rookiepy-style cookie dicts)]``.
CookieReader = Callable[[str, list[str], Optional[str]], Iterable[tuple[str, list[dict]]]]

#: Chromium-family data directories (profiles are its ``Default``/``Profile N`` subdirs).
_CHROME_DATA_DIRS = {
    "darwin": "~/Library/Application Support/Google/Chrome",
    "linux": "~/.config/google-chrome",
}

_INSTALL_HINT = "pip install 'article[browser]'  (installs rookiepy)"


@dataclass(frozen=True)
class BrowserCookie:
    """One cookie found in a browser. ``value`` is a secret: never log or print it."""

    name: str
    value: str
    browser: str
    profile: str

    def header(self) -> str:
        return f"{self.name}={self.value}"

    def __repr__(self) -> str:
        return f"BrowserCookie({self.name!r}, <hidden>, {self.browser}/{self.profile})"

    def describe(self) -> str:
        return f"{self.name} from {self.browser} ({self.profile})"


def _chrome_profiles(profile: Optional[str]) -> list[Path]:
    base = Path(_CHROME_DATA_DIRS.get(sys.platform, "")).expanduser()
    dirs = [base / "Default", *sorted(base.glob("Profile *"))]
    if profile:
        dirs = [d for d in dirs if d.name == profile]
    found = []
    for d in dirs:
        db = d / "Network" / "Cookies"
        found.append(db if db.is_file() else d / "Cookies")
    return [db for db in found if db.is_file()]


def rookiepy_reader(browser, domains, profile=None):
    """Default reader: every Chrome profile (or the pinned one); other browsers' default."""
    try:
        import rookiepy
    except ImportError as e:
        raise AdapterError(f"reading cookies from {browser} needs: {_INSTALL_HINT}") from e
    if browser == "chrome" and sys.platform in _CHROME_DATA_DIRS:
        dbs = _chrome_profiles(profile)
        if profile and not dbs:
            raise AdapterError(f"chrome has no profile {profile!r}")
        for db in dbs:
            yield db.parent.parent.name if db.parent.name == "Network" else db.parent.name, (
                rookiepy.chromium_based(str(db), domains)
            )
        return
    if profile:
        raise AdapterError(f"SUBSTACK_BROWSER_PROFILE is only supported for chrome, not {browser}")
    try:
        read = getattr(rookiepy, browser)
    except AttributeError as e:
        raise AdapterError(f"unknown browser {browser!r} (try chrome, firefox, brave, edge, safari)") from e
    yield "default", read(domains)


def read_browser_cookie(
    browser: str,
    *,
    name: str = "substack.sid",
    domain: str = "substack.com",
    profile: Optional[str] = None,
    reader: CookieReader = rookiepy_reader,
) -> BrowserCookie:
    """The first ``name`` cookie for ``domain`` in ``browser``, scanning its profiles.

    >>> fake = lambda b, d, p: [("Default", []), ("Profile 2", [{"name": "substack.sid", "value": "v", "domain": ".substack.com"}])]
    >>> read_browser_cookie("chrome", reader=fake).profile
    'Profile 2'
    """
    for label, rows in reader(browser, [domain], profile):
        for row in rows:
            if row.get("name") == name and row.get("value"):
                return BrowserCookie(name, row["value"], browser, label)
    raise AdapterError(
        f"no {name} cookie for {domain} in {browser}"
        + (f" profile {profile}" if profile else "")
        + f"; log in to {domain} in {browser}, then rerun"
    )
