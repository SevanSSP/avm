"""
Read DNV's Application Version Manager: which programs and versions are installed, which version is the default,
and where they are.

Everything is read from the Application Version Manager's 'ApplicationVersions.xml' (by default the one under
%APPDATA%).
"""

import logging
import os
from collections import OrderedDict
from xml.dom import minidom
from xml.parsers.expat import ExpatError

logger = logging.getLogger(__name__)

# Programs whose executable isn't the one registered in ExeFilePath: (sub folder of InstallDir..., executable)
_EXECUTABLES = {
    "simo": ("simo", "bin", "rsimo.exe"),
    "riflex": ("Riflex", "bin", "riflex.bat"),
}


def _load(appverxml: str | None) -> OrderedDict:
    try:
        return registered_applications(appverxml=appverxml)
    except FileNotFoundError:
        logger.error("Failed to load application version data", exc_info=True)
        raise FileNotFoundError("Failed to load application version data") from None


def _application(appname: str, appverxml: str | None) -> OrderedDict | None:
    app = _load(appverxml).get(appname.lower())
    if app is None:
        logger.warning(f"Application '{appname}' is not registered in Application Version Manager.")
    return app


def _version_data(appname: str, version: str | None, appverxml: str | None) -> OrderedDict | None:
    """The data of the requested version, or of the default version; None (with a warning) if there is none."""
    app = _application(appname, appverxml)
    if app is None:
        return None

    if version is not None:
        data = app.get(version.lower())
        if not data:
            logger.warning(
                f"Version '{version}' of application '{appname}' is not registered in Application Version Manager."
            )
        return data or None

    data = None
    for appversion in app.values():
        if appversion.get("default"):
            data = appversion  # the last version marked as default wins, as before
    if data is None:
        logger.warning(
            f"There is no default version registered for application '{appname}' in Application Version Manager."
        )
    return data


def exe_path(appname: str, version: str | None = None, appverxml: str | None = None) -> str | None:
    """
    Return absolute path to a DNV application's executable

    Parameters
    ----------
    appname : str
        Application name
    version : str, optional
        Application version, by default the application marked as default in
        Application Version Manager is used.
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    str or None
        Absolute path to the application executable, in double quotes. None if the application, the version or the
        executable doesn't exist.

    Notes
    -----
    Based on parsing the 'ApplicationVersions.xml' in the AppData directory
    on your local machine.

    """
    data = _version_data(appname, version, appverxml)
    if data is None:
        return None

    parts = _EXECUTABLES.get(appname.lower())
    path = os.path.join(data.get("installdir"), *parts) if parts else data.get("exepath")

    if not os.path.exists(path):
        logger.warning(
            f"The executable path '{path}' for application/version {appname}/{data.get('versionnumber')} "
            "does not exist."
        )
        return None
    return f'"{path}"'


def installation_path(appname: str, version: str | None = None, appverxml: str | None = None) -> str | None:
    """
    Return the installation path of a DNV application

    Parameters
    ----------
    appname : str
        Application name
    version : str, optional
        Application version, by default the application marked as default in
        Application Version Manager is used.
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    str or None
        Absolute path to the installation directory, in double quotes. None if the application, the version or the
        directory doesn't exist.

    Notes
    -----
    Based on parsing the 'ApplicationVersions.xml' in the AppData directory
    on your local machine.

    """
    data = _version_data(appname, version, appverxml)
    if data is None:
        return None

    path = data.get("installdir")
    if not os.path.exists(path):
        logger.warning(
            f"The path '{path}' for application/version {appname}/{data.get('versionnumber')} does not exist."
        )
        return None
    return f'"{path}"'


def default_version(appname: str, appverxml: str | None = None) -> str | None:
    """
    Get the default version of an application registered in Application Version Manager

    Parameters
    ----------
    appname : str
        Application name
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    str or None : f"{major}.{minor}.{patch}"
        Default version of the application; None if the application isn't registered or has no default version
    """
    app = _application(appname, appverxml)
    if app is None:
        return None

    versionnumber = None
    for appversion in app.values():
        if appversion.get("default"):
            versionnumber = appversion.get("versionnumber")
    return versionnumber


def all_versions(appname: str, appverxml: str | None = None) -> OrderedDict | None:
    """
    Get all versions of an application registered in Application Version Manager

    Parameters
    ----------
    appname : str
        Application name
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    OrderedDict or None
        The application's versions, in the order they are registered; None if the application isn't registered
    """
    return _application(appname, appverxml)


def _numeric_version(version: str) -> tuple[int, ...] | None:
    """(major, minor, patch) for a version like '9.5.3'; None for other forms, such as '6.2-08'."""
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def latest_version(appname: str, below: str | None = None, appverxml: str | None = None) -> str:
    """
    Get the latest version of an application registered in Application Version Manager

    Parameters
    ----------
    appname : str
        Application name
    below : str, optional, f"{major}[.{minor}[.{patch}]]"
        Version below which to return the latest version, by default the latest installed version is returned.
        "9.5" means below 9.5.0; "10" means below 10.0.0.
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    str : f"{major}.{minor}.{patch}"
        Latest available version of the application, optionally below a certain version

    Raises
    ------
    ValueError
        If `below` isn't a version like "9", "9.5" or "9.5.3", or if no registered version qualifies.

    Notes
    -----
    Versions that aren't of the form major.minor.patch (e.g. '6.2-08') are skipped.
    """
    limit = None
    if below is not None:
        parts = below.split(".")
        if not 1 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
            raise ValueError(f"Incorrect version definition used: below={below}")
        limit = tuple(int(p) for p in parts)

    versions = all_versions(appname, appverxml) or {}
    candidate, candidate_key = None, None
    for version in versions:
        key = _numeric_version(version)
        if key is None:
            logger.debug(f"Skipping version '{version}' of '{appname}': not of the form major.minor.patch.")
            continue
        if limit is not None and key[: len(limit)] >= limit:
            continue
        if candidate_key is None or key > candidate_key:
            candidate, candidate_key = version, key

    if candidate is None:
        raise ValueError(f"No {appname} version below {below} found")
    return candidate


def registered_applications(appverxml: str | None = None) -> OrderedDict:
    """
    Get all applications registered in Application Version Manager

    Parameters
    ----------
    appverxml : str, optional
        XML file listing application-versions. By default the file in APPDATA is applied.

    Returns
    -------
    OrderedDict
        Registered applications and versions
    """
    # Locate ApplicationVersions.xml in APPDATA unless a file is given
    if appverxml is None:
        appdata = os.getenv("appdata")
        if not appdata:
            logger.error("No environmental variable called 'APPDATA'. Unable to find 'ApplicationVersions.xml'.")
            raise TypeError("No environmental variable called 'APPDATA'. Unable to find 'ApplicationVersions.xml'.")
        for vendor_dir in ("DNVGL", "DNV"):
            path = os.path.join(appdata, vendor_dir, "ApplicationVersionManager", "ApplicationVersions.xml")
            if os.path.exists(path):
                appverxml = path
                break
        else:
            raise FileNotFoundError("Unable to automatically find 'ApplicationVersions.xml'")

    if os.path.exists(appverxml):
        logger.debug(f"Using the xml file '{appverxml}'.")
    else:
        logger.error(f"The xml file '{appverxml}' does not exist.")
        raise FileNotFoundError(f"The xml file '{appverxml}' does not exist.")

    # The file is the user's own Application Version Manager file, not untrusted input.
    try:
        apps = minidom.parse(appverxml).getElementsByTagName("Application")  # noqa: S318 -- local AVM file
    except (AttributeError, ExpatError):
        logger.error(f"Failed to parse {appverxml}", exc_info=True)
        raise

    data = OrderedDict()
    for app in apps:
        appname = app.getAttribute("Name").lower()  # lowercase for increased robustness
        appdata = OrderedDict()
        for version in app.getElementsByTagName("Version"):
            vnumber = version.getAttribute("VersionNumber").lower()  # lowercase for increased robustness
            isdefault = version.getAttribute("IsDefault").lower() == "true"
            appdata[vnumber] = OrderedDict(
                versionnumber=vnumber,
                exepath=version.getAttribute("ExeFilePath"),
                default=isdefault,
                installdir=version.getAttribute("InstallDir"),
                platform=version.getAttribute("Platform"),
                producttype=version.getAttribute("ProductType"),
                category=version.getAttribute("Category"),
            )
            logger.debug(f"Application '{appname}' - version '{vnumber}'- is default {isdefault}")
        data[appname] = appdata

    return data
