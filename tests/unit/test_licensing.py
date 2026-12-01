import os
import subprocess
import sys

import pytest

import avm.licensing as lic
from avm import LicenceCount, all_licences, licence_available, licences, list_licences, lmutil_path

# lmstat's usual output (FlexNet), shortened; the user line shows that user names are never parsed.
LMSTAT = """lmutil - Copyright (c) 1989-2019 Flexera. All Rights Reserved.
License server status: 27000@licsrv
     DNVS: UP v11.16.2

Feature usage info:

Users of GeniE:  (Total of 3 licenses issued;  Total of 1 license in use)

  "GeniE" v2025.12, vendor: DNVS, expiry: 31-dec-2026
    someone pc01 pc01 (v2025.12) (licsrv/27000 101), start Mon 12/1 9:00

Users of Wadam:  (Total of 2 licenses issued;  Total of 2 licenses in use)
Users of Prefem:  (Error: 2 licenses, unsupported by licensed server)
"""


@pytest.fixture(autouse=True)
def no_cached_answers(monkeypatch):
    monkeypatch.setattr(lic, "_cache", {})
    monkeypatch.delenv(lic.TIMEOUT_ENV, raising=False)


@pytest.fixture
def lmutil(tmp_path, monkeypatch):
    """An lmutil.exe that exists, no AVM_LMUTIL, no Application Version Manager data and nothing on PATH."""
    path = tmp_path / "lmutil.exe"
    path.write_text("")
    monkeypatch.delenv(lic.LMUTIL_ENV, raising=False)
    monkeypatch.setattr(lic, "_registered_lmutil", lambda appverxml: None)
    monkeypatch.setattr(lic.shutil, "which", lambda name: None)
    return str(path)


@pytest.fixture
def server(monkeypatch):
    """Replaces subprocess.run with a licence server; records the commands and the timeouts."""
    calls = []
    reply = {"stdout": LMSTAT, "returncode": 0, "timeouts": []}

    def run(cmd, **kwargs):
        calls.append(cmd)
        reply["timeouts"].append(kwargs.get("timeout"))
        assert "shell" not in kwargs
        if isinstance(reply.get("raise"), BaseException):
            raise reply["raise"]
        return subprocess.CompletedProcess(cmd, reply["returncode"], stdout=reply["stdout"], stderr="")

    monkeypatch.setattr(lic.subprocess, "run", run)
    return calls, reply


# -- finding lmutil


def test_the_argument_comes_first(lmutil, tmp_path, monkeypatch):
    other = tmp_path / "other.exe"
    other.write_text("")
    monkeypatch.setenv(lic.LMUTIL_ENV, str(other))
    assert lmutil_path(lmutil) == lmutil


def test_then_the_environment_variable(lmutil, monkeypatch):
    monkeypatch.setenv(lic.LMUTIL_ENV, lmutil)
    assert lmutil_path() == lmutil


def licence_manager_xml(tmp_path, folder, is_default="true"):
    """Application Version Manager's standard entry: "License Manager", category Common, no executable, and an
    installation folder with a trailing backslash (C:\\Program Files\\DNVGL\\Flexlm\\ on a workstation)."""
    xml = tmp_path / "apps.xml"
    xml.write_text(
        f'<Applications><Application Name="License Manager">'
        f'<Version VersionNumber="11.15.1" InstallDir="{folder}{os.sep}" ExeFilePath="" Platform="64" '
        f'Category="Common" IsDefault="{is_default}"/>'
        f"</Application></Applications>",
        encoding="utf-8",
    )
    return str(xml)


@pytest.mark.parametrize("is_default", ["true", "false"])
def test_then_the_licence_manager_in_application_version_manager(tmp_path, monkeypatch, is_default):
    monkeypatch.delenv(lic.LMUTIL_ENV, raising=False)
    monkeypatch.setattr(lic.shutil, "which", lambda name: None)
    folder = tmp_path / "Flexlm"
    exe = folder / "Bin" / "lmutil.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text("")
    xml = licence_manager_xml(tmp_path, folder, is_default)
    assert os.path.normpath(lmutil_path(appverxml=xml)) == str(exe)


def test_a_licence_manager_without_lmutil_is_skipped(tmp_path, monkeypatch):
    monkeypatch.delenv(lic.LMUTIL_ENV, raising=False)
    monkeypatch.setattr(lic.shutil, "which", lambda name: None)
    (tmp_path / "Flexlm").mkdir()
    assert lmutil_path(appverxml=licence_manager_xml(tmp_path, tmp_path / "Flexlm")) is None


def test_then_path(tmp_path, monkeypatch):
    on_path = tmp_path / "lmutil.exe"
    on_path.write_text("")
    monkeypatch.delenv(lic.LMUTIL_ENV, raising=False)
    monkeypatch.setattr(lic, "_registered_lmutil", lambda appverxml: None)
    monkeypatch.setattr(lic.shutil, "which", lambda name: str(on_path))
    assert lmutil_path() == str(on_path)


def test_a_path_that_does_not_exist_is_skipped(lmutil, tmp_path, monkeypatch):
    monkeypatch.setenv(lic.LMUTIL_ENV, str(tmp_path / "missing.exe"))
    assert lmutil_path() is None
    assert lmutil_path(str(tmp_path / "missing.exe")) is None


def test_no_application_version_manager_data_means_not_registered(monkeypatch):
    monkeypatch.delenv("appdata", raising=False)
    assert lic._registered_lmutil(None) is None


# -- asking the server


def test_counts_for_one_feature(lmutil, server):
    calls, _ = server
    assert licences("genie", lmutil=lmutil) == LicenceCount(issued=3, in_use=1)
    assert calls == [[lmutil, "lmstat", "-a"]]  # -f is no faster than -a, so avm always asks for all


def test_free_and_available(lmutil, server):
    assert licences("GeniE", lmutil=lmutil).free == 2
    assert licence_available("GeniE", lmutil=lmutil) is True
    assert licence_available("Wadam", lmutil=lmutil) is False


def test_a_server_can_be_given(lmutil, server):
    calls, _ = server
    licences("GeniE", lmutil=lmutil, server="27000@licsrv")
    assert calls[-1][-2:] == ["-c", "27000@licsrv"]


def test_counts_from_several_servers_add_up(lmutil, server):
    _, reply = server
    reply["stdout"] = LMSTAT + "\nUsers of GeniE:  (Total of 2 licenses issued;  Total of 2 licenses in use)\n"
    lic._cache.clear()
    assert licences("GeniE", lmutil=lmutil) == LicenceCount(issued=5, in_use=3)


def test_all_features_without_user_names(lmutil, server):
    calls, _ = server
    assert all_licences(lmutil=lmutil) == {"GeniE": LicenceCount(3, 1), "Wadam": LicenceCount(2, 2)}
    assert calls[-1][1:] == ["lmstat", "-a"]


@pytest.mark.parametrize(
    "reply",
    [
        {"returncode": 1, "stdout": "lmgrd is not running"},
        {"raise": subprocess.TimeoutExpired("lmutil", 10)},
        {"raise": OSError("not a program")},
    ],
)
def test_a_server_that_cannot_be_asked_means_unknown(lmutil, server, reply):
    server[1].update(reply)
    assert licences("GeniE", lmutil=lmutil) is None
    assert licence_available("GeniE", lmutil=lmutil) is None
    assert all_licences(lmutil=lmutil) is None


@pytest.mark.parametrize("feature", ["Prefem", "Sestra"])  # unsupported on the server; not on the server
def test_a_feature_without_totals_means_unknown(lmutil, server, feature):
    assert licence_available(feature, lmutil=lmutil) is None


def test_no_lmutil_means_unknown_and_nothing_runs(lmutil, server, tmp_path):
    calls, _ = server
    assert licence_available("GeniE", lmutil=str(tmp_path / "missing.exe")) is None
    assert calls == []


# -- the avm-licences command


def run_cli(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["avm-licences", *args])
    try:
        list_licences()
        code = 0
    except SystemExit as stop:
        code = stop.code
    return code, capsys.readouterr().out


def test_cli_lists_every_feature(lmutil, server, monkeypatch, capsys):
    code, out = run_cli(monkeypatch, capsys, "--lmutil", lmutil)
    assert code == 0
    assert f"lmutil: {lmutil}" in out
    assert "GeniE" in out and "Wadam" in out
    assert "someone" not in out


def test_cli_shows_unknown_features(lmutil, server, monkeypatch, capsys):
    code, out = run_cli(
        monkeypatch, capsys, "GeniE", "Sestra", "--lmutil", lmutil, "--server", "27000@licsrv", "--timeout", "90"
    )
    assert code == 0
    assert "unknown" in out.splitlines()[-1]
    assert server[1]["timeouts"] == [90]  # both features from one call


def test_cli_without_lmutil(lmutil, monkeypatch, capsys, tmp_path):
    code, out = run_cli(monkeypatch, capsys, "--lmutil", str(tmp_path / "missing.exe"))
    assert code == 2
    assert lic.LMUTIL_ENV in out


def test_cli_when_the_server_cannot_be_asked(lmutil, server, monkeypatch, capsys):
    server[1].update({"returncode": 1, "stdout": ""})
    code, out = run_cli(monkeypatch, capsys, "--lmutil", lmutil)
    assert code == 1
    assert "Couldn't ask the licence server" in out


# -- one cached answer, timeouts


def test_answers_are_reused_within_max_age(lmutil, server):
    calls, _ = server
    assert licence_available("GeniE", lmutil=lmutil) is True
    assert licence_available("Wadam", lmutil=lmutil) is False
    assert all_licences(lmutil=lmutil)["GeniE"] == LicenceCount(3, 1)
    assert len(calls) == 1


def test_max_age_zero_always_asks(lmutil, server):
    calls, _ = server
    licences("GeniE", lmutil=lmutil, max_age=0)
    licences("GeniE", lmutil=lmutil, max_age=0)
    assert len(calls) == 2


def test_an_old_answer_is_asked_again(lmutil, server, monkeypatch):
    calls, _ = server
    now = [1000.0]
    monkeypatch.setattr(lic.time, "monotonic", lambda: now[0])
    licences("GeniE", lmutil=lmutil)
    now[0] += 61
    licences("GeniE", lmutil=lmutil)
    assert len(calls) == 2


def test_each_server_has_its_own_answer(lmutil, server):
    calls, _ = server
    licences("GeniE", lmutil=lmutil, server="1@a")
    licences("GeniE", lmutil=lmutil, server="2@b")
    licences("GeniE", lmutil=lmutil, server="1@a")
    assert len(calls) == 2


def test_a_failed_call_is_not_kept(lmutil, server):
    calls, reply = server
    reply.update({"returncode": 1, "stdout": ""})
    assert licences("GeniE", lmutil=lmutil) is None
    reply.update({"returncode": 0, "stdout": LMSTAT})
    assert licences("GeniE", lmutil=lmutil) == LicenceCount(3, 1)
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("env", "argument", "expected"),
    [
        (None, None, 60.0),  # one lmstat call took about 16.5 s on a workstation
        ("120", None, 120.0),
        ("120", 30, 30),  # the argument wins
        ("soon", None, 60.0),  # not a number: the default
    ],
)
def test_timeouts(lmutil, server, monkeypatch, env, argument, expected):
    _, reply = server
    if env is not None:
        monkeypatch.setenv(lic.TIMEOUT_ENV, env)
    licences("GeniE", lmutil=lmutil, timeout=argument)
    assert reply["timeouts"] == [expected]
