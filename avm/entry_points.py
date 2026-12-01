"""
Console entry points for the avm package
"""

import argparse
import logging

from .avm import registered_applications
from .licensing import LMUTIL_ENV, TIMEOUT_ENV, all_licences, licences, lmutil_path

# setup logging levels
LOGGING_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def list_applications():
    """
    Get all applications registered in Application Version Manager
    """
    # create console argument parser
    parser = argparse.ArgumentParser(
        prog="avm-list", description="List applications registered in DNV's Application Version Manager."
    )
    parser.add_argument(
        "--all-versions", action="store_true", help="List all versions, not just the ones marked as default."
    )
    parser.add_argument("--xml-file", dest="xml_file", action="store", help="XML file listing application-versions.")

    parser.add_argument(
        "-l", "--logging-level", default="info", choices=list(LOGGING_LEVELS.keys()), help="Set logging level."
    )

    # parse command line arguments
    args = parser.parse_args()

    # grab and configure logger
    logger = logging.getLogger()
    logger.setLevel(LOGGING_LEVELS.get(args.logging_level))
    ch = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s:%(levelname)s:%(name)s: %(message)s")
    ch.setFormatter(formatter)
    ch.setLevel(LOGGING_LEVELS.get(args.logging_level))
    logger.addHandler(ch)

    # get application version data
    data = registered_applications(appverxml=args.xml_file)

    # print application details to screen
    print(115 * "=")
    print("{:20} {:10} {:8} {}".format("Application", "Version", "Default", "Executable"))
    print(115 * "-")
    for appname, app in data.items():
        for versionnumber, version in app.items():
            isdefault = version.get("default")
            exepath = version.get("exepath")
            defmark = "*" if isdefault else ""

            if args.all_versions:
                # list all versions
                print(f"{appname:20} {versionnumber:10} {defmark:8} {exepath}")
            if not args.all_versions and isdefault:
                # list only default versions
                print(f"{appname:20} {versionnumber:10} {defmark:8} {exepath}")
            else:
                logger.debug(f"Skipping non-default application/version '{appname}'/'{versionnumber}'")
                continue

    print(115 * "=")


def list_licences():
    """
    Show free licences on the licence server, for the given features or for all of them
    """
    parser = argparse.ArgumentParser(
        prog="avm-licences",
        description="Show free licences of DNV programs on the licence server (lmutil lmstat). No user names.",
    )
    parser.add_argument("features", nargs="*", help="Licence feature names; none lists every feature on the server.")
    parser.add_argument("--lmutil", help=f"Path to lmutil.exe (default: ${LMUTIL_ENV}, the licence manager, PATH).")
    parser.add_argument("--server", help="Licence server as port@host (default: lmutil's own setting).")
    parser.add_argument(
        "--timeout", type=float, help=f"Seconds to wait for the licence server (default: ${TIMEOUT_ENV} or 60)."
    )
    parser.add_argument(
        "-l", "--logging-level", default="warning", choices=list(LOGGING_LEVELS.keys()), help="Set logging level."
    )
    args = parser.parse_args()
    logging.basicConfig(level=LOGGING_LEVELS.get(args.logging_level), format="%(levelname)s:%(name)s: %(message)s")

    path = lmutil_path(args.lmutil)
    if path is None:
        print(f"lmutil not found. Set {LMUTIL_ENV} to the full path of lmutil.exe, or pass --lmutil.")
        raise SystemExit(2)
    print(f"lmutil: {path}")

    if args.features:
        counts = {
            feature: licences(feature, lmutil=path, server=args.server, timeout=args.timeout)
            for feature in args.features
        }
    else:
        counts = all_licences(lmutil=path, server=args.server, timeout=args.timeout)
        if counts is None:
            print("Couldn't ask the licence server; run with -l debug for details, or try a longer --timeout.")
            raise SystemExit(1)

    print(f"{'Feature':30} {'Issued':>7} {'In use':>7} {'Free':>7}")
    for feature, count in sorted(counts.items(), key=lambda item: item[0].lower()):
        if count is None:
            print(f"{feature:30} {'unknown':>23}")
        else:
            print(f"{feature:30} {count.issued:7} {count.in_use:7} {count.free:7}")
