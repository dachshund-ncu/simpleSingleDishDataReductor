import ctypes
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def windows_runtime(tmp_path, monkeypatch):
    entry = Path(__file__).resolve().parents[2] / "packaging/pyinstaller/entry.py"
    check_runtime = run_path(str(entry))["check_windows_runtime"]
    bundle = tmp_path / "installed app" / "_internal"
    qt_bin = bundle / "PyQt6" / "Qt6" / "bin"
    modules = {
        "msvcp140.dll": bundle / "msvcp140.dll",
        "msvcp140_1.dll": qt_bin / "MSVCP140_1.dll",
        "msvcp140_2.dll": qt_bin / "MSVCP140_2.dll",
        "vcruntime140.dll": bundle / "vcruntime140.dll",
        "vcruntime140_1.dll": bundle / "vcruntime140_1.dll",
    }
    for path in modules.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def get_path(module, buffer, size):
        buffer.value = str(module)
        return len(buffer.value)

    kernel32 = SimpleNamespace(GetModuleHandleW=Mock(side_effect=modules.get),
                               GetModuleFileNameW=Mock(side_effect=get_path))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, use_last_error: kernel32, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    return check_runtime, bundle, modules


def test_windows_smoke_accepts_loaded_nested_qt_runtime(windows_runtime, capsys):
    check_runtime, bundle, modules = windows_runtime
    check_runtime()
    assert capsys.readouterr().out.splitlines() == [
        f"Windows runtime loaded from bundle: {path.relative_to(bundle)}" for path in modules.values()
    ]


@pytest.mark.parametrize("name", ["msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                                  "vcruntime140.dll", "vcruntime140_1.dll"])
def test_windows_smoke_rejects_missing_runtime(windows_runtime, name):
    check_runtime, _, modules = windows_runtime
    modules.pop(name).unlink()
    with pytest.raises(RuntimeError, match="Required Windows runtime DLL was not loaded") as failure:
        check_runtime()
    assert str(failure.value).endswith(name)


@pytest.mark.parametrize("location", ["System32", "unrelated bundle subdirectory"])
def test_windows_smoke_rejects_runtime_loaded_from_unexpected_directory(windows_runtime, location):
    check_runtime, bundle, modules = windows_runtime
    private = modules["msvcp140_1.dll"]
    parent = bundle.parent / "Windows" if location == "System32" else bundle
    wrong = parent / location / private.name
    wrong.parent.mkdir(parents=True)
    wrong.touch()
    modules["msvcp140_1.dll"] = wrong
    with pytest.raises(RuntimeError, match="outside the application runtime directories") as failure:
        check_runtime()
    assert private.is_file()
    assert str(failure.value).endswith(str(wrong))
