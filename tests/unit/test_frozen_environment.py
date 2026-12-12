from pathlib import Path
from runpy import run_path
from subprocess import CalledProcessError, CompletedProcess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def windows_verifier(monkeypatch):
    packaging = Path(__file__).resolve().parents[2] / "packaging"
    monkeypatch.syspath_prepend(str(packaging))
    verify = run_path(str(packaging / "verify_frozen.py"))["verify"]
    parent = {}
    launch = Mock(side_effect=lambda args, **kwargs: CompletedProcess(args, 17, "", ""))
    monkeypatch.setitem(verify.__globals__, "os", SimpleNamespace(environ=parent, pathsep=";"))
    monkeypatch.setitem(verify.__globals__, "sys", SimpleNamespace(platform="win32", stderr=sys.stderr))
    monkeypatch.setitem(verify.__globals__, "subprocess", SimpleNamespace(run=launch))
    return verify, parent, launch


@pytest.mark.parametrize("uppercase", [True, False], ids=["uppercase", "mixed-case"])
def test_frozen_windows_environment_keeps_system_directories(windows_verifier, tmp_path, uppercase):
    verify, parent, launch = windows_verifier
    system = {
        "SystemRoot": r"C:\Windows",
        "windir": r"C:\Windows",
        "ComSpec": r"C:\Windows\System32\cmd.exe",
        "SystemDrive": "C:",
        "Temp": r"C:\Temp",
        "LocalAppData": r"C:\Users\runner\AppData\Local",
    }
    inherited = {
        **system,
        "Path": r"C:\Runner\tools;C:\Directory With Spaces",
        "PythonHome": "host-python",
        "PythonPath": "host-python-modules",
        "Qt_Plugin_Path": "host-qt-plugins",
        "Qt_Qpa_Platform_Plugin_Path": "host-platform-plugins",
        "Ld_Library_Path": "host-libraries",
        "Dyld_Library_Path": "host-libraries",
        "Virtual_Env": "host-venv",
        "UserProfile": "host-profile",
        "Qt_Qpa_Platform": "offscreen",
    }
    parent.update({key.upper(): value for key, value in inherited.items()} if uppercase else inherited)
    original = parent.copy()
    executable = tmp_path / "ssddr.exe"

    with pytest.raises(CalledProcessError) as failure:
        verify(executable, "windows", "skip", None)

    assert failure.value.returncode == 17
    launch.assert_called_once()
    assert launch.call_args.args == ([str(executable), "--version"],)
    work = launch.call_args.kwargs["cwd"]
    assert launch.call_args.kwargs["env"] == {
        **{key.upper(): value for key, value in system.items()},
        "PATH": r"C:\Windows\System32;C:\Windows",
        "HOME": str(work),
        "USERPROFILE": str(work),
        "XDG_CONFIG_HOME": str(work / "config"),
        "XDG_DATA_HOME": str(work / "data"),
        "XDG_CACHE_HOME": str(work / "cache"),
        "QT_QPA_PLATFORM": "windows",
        "PYTHONNOUSERSITE": "1",
    }
    assert parent == original


@pytest.mark.parametrize("system_root", [None, "", "Windows", r"C:\Windows;D:\Other"])
def test_frozen_windows_environment_requires_system_root(windows_verifier, tmp_path, system_root):
    verify, parent, launch = windows_verifier
    parent["PATH"] = r"C:\Runner\tools"
    if system_root is not None:
        parent["SYSTEMROOT"] = system_root

    with pytest.raises(RuntimeError, match="requires an absolute SYSTEMROOT"):
        verify(tmp_path / "ssddr.exe", "windows", "skip", None)

    launch.assert_not_called()
