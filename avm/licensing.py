"""
Free licences of DNV programs, from the FlexNet licence server through ``lmutil lmstat``.

A program can be checked before it starts, so a missing licence is found up front instead of from a failed run.

Where ``lmutil`` is found, first match wins:

1. the ``lmutil`` argument;
2. the environment variable ``AVM_LMUTIL``: the full path to ``lmutil.exe``, where it isn't in the usual place;
3. DNV's licence manager ("License Manager") registered in Application Version Manager: ``Bin\\lmutil.exe`` in its
   installation folder (e.g. ``C:\\Program Files\\DNVGL\\Flexlm\\Bin\\lmutil.exe``);
4. ``lmutil`` on ``PATH``.

If ``lmutil`` isn't found, or the server can't be asked, the answer is "unknown" (None), never "no licence":
callers then go ahead as if there were no check.

``lmutil`` asks the server it is configured for (``LM_LICENSE_FILE`` or the vendor's own setting), unless ``server``
is given as ``port@host``.
"""

import logging
import os
import re
import shutil
import subprocess
from typing import NamedTuple
from xml.parsers.expat import ExpatError

from .avm import registered_applications

logger = logging.getLogger(__name__)

LMUTIL_ENV = "AVM_LMUTIL"
"""Environment variable with the full path to lmutil.exe."""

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


def _lmstat(args: list[str], lmutil: str | None, server: str | None, timeout: float) -> str | None:
    path = lmutil_path(lmutil)
    if path is None:
        logger.debug("lmutil not found; licences can't be checked here.")
        return None
    cmd = [path, "lmstat", *args, *(["-c", server] if server else [])]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603 -- lmutil found above, no shell
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning(f"Couldn't ask the licence server ({' '.join(cmd)}): {error}")
        return None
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


def licences(
    feature: str, lmutil: str | None = None, server: str | None = None, timeout: float = 10
) -> LicenceCount | None:
    """
    Issued and used licences of one feature on the licence server

    Parameters
    ----------
    feature : str
        Licence feature name as the server knows it (case doesn't matter); ``avm-licences --all`` lists them
    lmutil : str, optional
        Path to lmutil; by default found as described in the module docstring
    server : str, optional
        Licence server as ``port@host``; by default lmutil's own setting
    timeout : float, optional
        Seconds to wait for the server

    Returns
    -------
    LicenceCount or None
        None if it can't be told: lmutil not found, the server not reachable, or the feature not on the server
    """
    output = _lmstat(["-f", feature], lmutil, server, timeout)
    if output is None:
        return None
    for name, count in _parse(output).items():
        if name.lower() == feature.lower():
            return count
    logger.warning(f"The licence server doesn't report the feature '{feature}'.")
    return None


def licence_available(
    feature: str, lmutil: str | None = None, server: str | None = None, timeout: float = 10
) -> bool | None:
    """True if a licence of ``feature`` is free now, False if none is, None if it can't be told (see ``licences``)."""
    count = licences(feature, lmutil=lmutil, server=server, timeout=timeout)
    return None if count is None else count.free > 0


def all_licences(
    lmutil: str | None = None, server: str | None = None, timeout: float = 30
) -> dict[str, LicenceCount] | None:
    """Every feature on the licence server with its counts (no user names); None if it can't be told."""
    output = _lmstat(["-a"], lmutil, server, timeout)
    return None if output is None else _parse(output)
