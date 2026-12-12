from io import BytesIO, TextIOWrapper
import os
from pathlib import Path
from runpy import run_path
import subprocess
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
    monkeypatch.setitem(verify.__globals__, "sys", SimpleNamespace(platform="win32", stdout=sys.stdout,
                                                                 stderr=sys.stderr))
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


@pytest.mark.parametrize("as_cli", [True, False], ids=["utf8-cli", "cp1252-streams"])
def test_frozen_windows_relays_diagnostics_and_child_failure(windows_verifier, tmp_path, monkeypatch, as_cli):
    verify, parent, launch = windows_verifier
    parent["SYSTEMROOT"] = r"C:\Windows"
    bindings = verify.__globals__
    hook = Path(bindings["__file__"]).parent / "pyinstaller/hooks/pyi_rth_windows_stdio.py"
    script = r"""
import runpy
import sys

assert sys.stdout.encoding == sys.stderr.encoding == 'cp1252'
runpy.run_path(sys.argv[1])
print('stdout \u00b7 \u0141 \ufffd', flush=True)
print('stderr \u00b7 \u0141 \ufffd', file=sys.stderr, flush=True)
sys.stdout.buffer.write(b'bad stdout: \xb7\xff\r\n')
sys.stderr.buffer.write(b'bad stderr: \xf0\x9f\r\n')
raise SystemExit(17)
"""

    def run_child(_args, **kwargs):
        # Use the host's system variables to launch the portable child; the
        # simulated Windows environment is verified separately above.
        kwargs["env"] = {**os.environ, "PYTHONIOENCODING": "cp1252:strict"}
        return subprocess.run([sys.executable, "-c", script, str(hook)], **kwargs)

    launch.side_effect = run_child
    stdout, stderr = BytesIO(), BytesIO()
    bindings["sys"].stdout = TextIOWrapper(stdout, encoding="cp1252", newline="\r\n")
    bindings["sys"].stderr = TextIOWrapper(stderr, encoding="cp1252", newline="\r\n")
    executable = tmp_path / "ssddr.exe"

    with pytest.raises(CalledProcessError) as failure:
        if as_cli:
            monkeypatch.setattr(sys, "argv", [bindings["__file__"], str(executable)])
            bindings["os"].getenv = parent.get
            bindings["main"]()
        else:
            verify(executable, "windows", "skip", None)

    assert failure.value.returncode == 17
    assert failure.value.cmd == [sys.executable, "-c", script, str(hook)]
    assert failure.value.stdout.splitlines()[1] == r"bad stdout: \xb7\xff"
    assert failure.value.stderr.splitlines()[1] == r"bad stderr: \xf0\x9f"
    encoding = "utf-8" if as_cli else "cp1252"
    unicode_text = "· Ł �" if as_cli else r"· \u0141 \ufffd"
    assert stdout.getvalue().decode(encoding).splitlines() == [f"stdout {unicode_text}", r"bad stdout: \xb7\xff"]
    assert stderr.getvalue().decode(encoding).splitlines() == [f"stderr {unicode_text}", r"bad stderr: \xf0\x9f"]


def test_frozen_windows_model_status_rejects_non_utf8_separator(capsys, windows_verifier, tmp_path):
    verify, parent, launch = windows_verifier
    parent["SYSTEMROOT"] = r"C:\Windows"
    verify.__globals__["sys"].stdout = sys.stdout
    verify.__globals__["sys"].stderr = sys.stderr
    outputs = (
        verify.__globals__["read_version"]() + "\n",
        "usage: ssddr\n",
        "Factory model bundle\nVersion 0.1.0 \\xb7 schema 1\n",
    )
    launch.side_effect = [CompletedProcess([], 0, output, "") for output in outputs]

    with pytest.raises(RuntimeError, match="model status did not emit its UTF-8 separator"):
        verify(tmp_path / "ssddr.exe", "windows", "skip", None)

    assert outputs[2] in capsys.readouterr().out
    assert launch.call_count == 3
