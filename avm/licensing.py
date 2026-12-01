"""
Free licences of DNV programs, from the FlexNet licence server through ``lmutil lmstat``.

Asking the server is slow: one ``lmstat`` call took about 16.5 s on a Sevan DWT workstation (2026-12-01), for one
feature or for all of them. So **run the program first, and ask only after a run fails**, to tell "no licence free"
from other failures. Every answer comes from one ``lmstat -a`` call, kept for ``max_age`` seconds (default 60), so
several failures close together ask the server once.

Where ``lmutil`` is found, first match wins:

1. the ``lmutil`` argument;
2. the environment variable ``AVM_LMUTIL``: the full path to ``lmutil.exe``, where it isn't in the usual place;
3. DNV's licence manager ("License Manager") registered in Application Version Manager: ``Bin\\lmutil.exe`` in its
   installation folder (e.g. ``C:\\Program Files\\DNVGL\\Flexlm\\Bin\\lmutil.exe``);
4. ``lmutil`` on ``PATH``.

If ``lmutil`` isn't found, or the server can't be asked, the answer is "unknown" (None), never "no licence":
callers then go ahead as if there were no check.

``lmutil`` asks the server it is configured for (``LM_LICENSE_FILE`` or the vendor's own setting), unless ``server``
is given as ``port@host``. Calls time out after 60 s, or after ``AVM_LMSTAT_TIMEOUT`` seconds if that is set.
"""

import logging
import os
import re
import shutil
import subprocess
import time
from typing import NamedTuple
from xml.parsers.expat import ExpatError

from .avm import registered_applications

logger = logging.getLogger(__name__)

LMUTIL_ENV = "AVM_LMUTIL"
"""Environment variable with the full path to lmutil.exe."""

TIMEOUT_ENV = "AVM_LMSTAT_TIMEOUT"
"""Environment variable with the lmstat timeout in seconds."""

DEFAULT_TIMEOUT = 60.0
"""Seconds to wait for lmstat; one call took about 16.5 s on a Sevan DWT workstation."""

DEFAULT_MAX_AGE = 60.0
"""Seconds a server answer is reused."""

LICENCE_MANAGER = "license manager"
"""DNV's licence manager in Application Version Manager ("License Manager", category Common, no executable; its
installation folder is e.g. C:\\Program Files\\DNVGL\\Flexlm\\)."""

LMUTIL_IN_FOLDER = os.path.join("Bin", "lmutil.exe")
"""Where lmutil sits in the licence manager's installation folder."""

_USERS_OF = re.compile(
    r"^Users of (?P<feature>[^:]+):\s*\(Total of (?P<issued>\d+) licenses? issued;\s*"
    r"Total of (?P<in_use>\d+) licenses? in use\)",
    re.IGNORECASE | re.MULTILINE,
)


class LicenceCount(NamedTuple):
    """Licences of one feature on the server."""

    issued: int
    in_use: int

    @property
    def free(self) -> int:
        return max(self.issued - self.in_use, 0)


def _registered_lmutil(appverxml: str | None) -> str | None:
    """lmutil in the installation folder of DNV's licence manager, if Application Version Manager lists it."""
    try:
        apps = registered_applications(appverxml=appverxml)
    except (FileNotFoundError, TypeError, ExpatError):  # no (readable) Application Version Manager data here
        return None
    versions = list(apps.get(LICENCE_MANAGER, {}).values())
    versions.sort(key=lambda v: not v.get("default"))  # the default version first, then the others
    for version in versions:
        folder = version.get("installdir")
        if not folder:
            continue
        return os.path.join(folder, LMUTIL_IN_FOLDER)
    return None


def lmutil_path(lmutil: str | None = None, appverxml: str | None = None) -> str | None:
    """The path to ``lmutil``, in the order described in the module docstring; None if it isn't found."""
    for source, candidate in (
        ("the lmutil argument", lmutil),
        (LMUTIL_ENV, os.getenv(LMUTIL_ENV)),
        ("Application Version Manager", _registered_lmutil(appverxml)),
        ("PATH", shutil.which("lmutil")),
    ):
        if not candidate:
            continue
        if os.path.isfile(candidate):
            logger.debug(f"Using lmutil from {source}: {candidate}")
            return candidate
        logger.warning(f"lmutil from {source} doesn't exist: '{candidate}'.")
    return None


_cache: dict[tuple[str, str | None], tuple[float, dict]] = {}


def _timeout(timeout: float | None) -> float:
    if timeout is not None:
        return timeout
    value = os.getenv(TIMEOUT_ENV)
    if value:
        try:
            return float(value)
        except ValueError:
            logger.warning(f"{TIMEOUT_ENV}={value!r} isn't a number of seconds; using {DEFAULT_TIMEOUT}.")
    return DEFAULT_TIMEOUT


def _lmstat(path: str, server: str | None, timeout: float) -> str | None:
    cmd = [path, "lmstat", "-a", *(["-c", server] if server else [])]
    start = time.monotonic()
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603 -- lmutil found above, no shell
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning(f"Couldn't ask the licence server ({' '.join(cmd)}): {error}")
        return None
    logger.debug(f"lmutil lmstat took {time.monotonic() - start:.1f} s")
    if result.returncode != 0:
        logger.warning(f"lmutil lmstat exited with {result.returncode}: {(result.stderr or result.stdout).strip()}")
        return None
    return result.stdout


def _parse(output: str) -> dict[str, LicenceCount]:
    """Every "Users of <feature>: (Total of N licenses issued; Total of M licenses in use)" line, summed per feature
    over servers. Lines for features the server doesn't support (no totals) are left out."""
    counts: dict[str, LicenceCount] = {}
    for match in _USERS_OF.finditer(output):
        feature = match["feature"].strip()
        before = counts.get(feature, LicenceCount(0, 0))
        counts[feature] = LicenceCount(before.issued + int(match["issued"]), before.in_use + int(match["in_use"]))
    return counts


def all_licences(
    lmutil: str | None = None,
    server: str | None = None,
    timeout: float | None = None,
    max_age: float = DEFAULT_MAX_AGE,
) -> dict[str, LicenceCount] | None:
    """
    Every feature on the licence server with its counts (no user names)

    Parameters
    ----------
    lmutil : str, optional
        Path to lmutil; by default found as described in the module docstring
    server : str, optional
        Licence server as ``port@host``; by default lmutil's own setting
    timeout : float, optional
        Seconds to wait for the server; by default ``AVM_LMSTAT_TIMEOUT`` or 60
    max_age : float, optional
        Reuse an answer from the same lmutil and server if it is at most this many seconds old; 0 always asks

    Returns
    -------
    dict or None
        ``{feature: LicenceCount}``; None if it can't be told (lmutil not found, or the server can't be asked)
    """
    path = lmutil_path(lmutil)
    if path is None:
        logger.debug("lmutil not found; licences can't be checked here.")
        return None
    key = (path, server)
    cached = _cache.get(key)
    if cached and max_age > 0 and time.monotonic() - cached[0] <= max_age:
        return cached[1]
    output = _lmstat(path, server, _timeout(timeout))
    if output is None:
        return None  # failures aren't kept: the next call asks again
    counts = _parse(output)
    _cache[key] = (time.monotonic(), counts)
    return counts


def licences(
    feature: str,
    lmutil: str | None = None,
    server: str | None = None,
    timeout: float | None = None,
    max_age: float = DEFAULT_MAX_AGE,
) -> LicenceCount | None:
    """
    Issued and used licences of one feature on the licence server. Slow (see the module docstring): call it after a
    run fails, not before every run.

    Parameters
    ----------
    feature : str
        Licence feature name as the server knows it, case doesn't matter, e.g. GENIE, PREFEM, WADAM; ``avm-licences``
        lists them
    lmutil, server, timeout, max_age
        As for ``all_licences``

    Returns
    -------
    LicenceCount or None
        None if it can't be told: lmutil not found, the server can't be asked, or the feature isn't on the server
    """
    counts = all_licences(lmutil=lmutil, server=server, timeout=timeout, max_age=max_age)
    if counts is None:
        return None
    for name, count in counts.items():
        if name.lower() == feature.lower():
            return count
    logger.warning(f"The licence server doesn't report the feature '{feature}'.")
    return None


def licence_available(
    feature: str,
    lmutil: str | None = None,
    server: str | None = None,
    timeout: float | None = None,
    max_age: float = DEFAULT_MAX_AGE,
) -> bool | None:
    """True if a licence of ``feature`` is free, False if none is, None if it can't be told (see ``licences``)."""
    count = licences(feature, lmutil=lmutil, server=server, timeout=timeout, max_age=max_age)
    return None if count is None else count.free > 0
