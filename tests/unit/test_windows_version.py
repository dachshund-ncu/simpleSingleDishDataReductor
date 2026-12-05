import os
from pathlib import Path
import shutil
import subprocess

import pytest


def test_windows_version_metadata():
    powershell = shutil.which("pwsh")
    if powershell is None:
        pytest.skip("PowerShell 7 is needed to test Windows version verification")

    script = Path(__file__).resolve().parents[2] / "packaging/windows/version.ps1"
    command = r"""
$ErrorActionPreference = 'Stop'
. $env:SSDDR_VERSION_SCRIPT
$metadata = @{
    ProductVersion = '1.30    '; FileVersion = '1.30.0.0'
    ProductMajorPart = 1; ProductMinorPart = 30; ProductBuildPart = 0; ProductPrivatePart = 0
    FileMajorPart = 1; FileMinorPart = 30; FileBuildPart = 0; FilePrivatePart = 0
}
function Get-Item([string] $LiteralPath) { @{ VersionInfo = $metadata } }
Assert-WindowsVersion 'test.exe' '1.30'
foreach ($change in @(
    @{ ProductVersion = '1.3' },
    @{ FileVersion = '1.30.0.1' },
    @{ ProductBuildPart = 1 },
    @{ FilePrivatePart = 1 },
    @{ ProductVersion = '' }
)) {
    $key = @($change.Keys)[0]
    $original = $metadata[$key]
    $metadata[$key] = $change[$key]
    try {
        Assert-WindowsVersion 'test.exe' '1.30'
        throw "Accepted mismatched $key"
    } catch {
        if ($_.Exception.Message -notlike '*does not match pyproject.toml.*') { throw }
    } finally {
        $metadata[$key] = $original
    }
}
Write-Output 'Version regression checks passed'
"""
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        env={**os.environ, "SSDDR_VERSION_SCRIPT": str(script)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Expected from pyproject.toml '1.30' (numeric 1.30.0.0)" in result.stdout
    assert "ProductVersion '1.30    ' (numeric 1.30.0.0)" in result.stdout
    assert "FileVersion '1.30.0.0' (numeric 1.30.0.0)" in result.stdout
    assert "Version regression checks passed" in result.stdout
