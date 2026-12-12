param (
    [ValidateSet('skip', 'if-available', 'prepare')]
    [string] $Astronomy = 'if-available'
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
. "$PSScriptRoot/version.ps1"
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Build the Windows installer on native x86_64 Windows.'
}
if (Test-Path 'HKCU:/Software/Microsoft/Windows/CurrentVersion/Uninstall/pl.umk.astro.ssddr_is1') {
    throw 'Use an account without SSDDR installed so the installer test can use its own uninstall registration.'
}

$root = (Resolve-Path "$PSScriptRoot/../..").Path
$work = Join-Path ([System.IO.Path]::GetTempPath()) "ssddr-$([guid]::NewGuid().ToString('N'))"
Push-Location $root
try {
    New-Item -ItemType Directory -Path $work | Out-Null
    $env:UV_GIT_LFS = 'true'
    $env:UV_PROJECT_ENVIRONMENT = "$work/venv"
    $env:PYINSTALLER_CONFIG_DIR = "$work/pyinstaller"
    $env:SSDDR_ICON_DIR = "$work/icons"
    $env:PYTHONHASHSEED = '0'
    $env:SOURCE_DATE_EPOCH = git log -1 --format=%ct
    uv sync --locked --no-dev --group packaging --managed-python --python 3.12.13
    $python = "$work/venv/Scripts/python.exe"
    $version = & $python packaging/release_assets.py version
    $filename = & $python packaging/release_assets.py name windows-x86_64
    & $python packaging/native_icon.py "$work/icons"
    & $python -m PyInstaller --noconfirm --clean --workpath "$work/build" --distpath "$work/dist" packaging/pyinstaller/ssddr.spec

    $iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
    if (-not $iscc) {
        $iscc = "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe"
    }
    $innoVersion = (Get-Item -LiteralPath $iscc).VersionInfo.ProductVersion
    @(
        "Inno Setup compiler version $innoVersion"
        'Upstream licensing and credits https://jrsoftware.org/isinfo.php'
    ) | Set-Content -LiteralPath "$work/dist/ssddr/_internal/licenses/Inno-Setup.txt" -Encoding utf8
    $baseName = [IO.Path]::GetFileNameWithoutExtension($filename)
    $defines = @("/DAppVersion=$version", "/DBundle=$work/dist/ssddr", "/DIcon=$work/icons/ssddr.ico",
                 "/DOutputDir=$work", "/DOutputName=$baseName")
    & $iscc @defines packaging/windows/ssddr.iss

    $installer = "$work/$filename"
    Assert-WindowsVersion $installer $version

    $install = "$work/installed app"
    $arguments = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', ('/DIR="{0}"' -f $install))
    $setup = Start-Process $installer -ArgumentList $arguments -PassThru -Wait
    if ($setup.ExitCode -ne 0) {
        throw "Installer returned $($setup.ExitCode)."
    }
    $uninstaller = (Get-ChildItem "$install/unins*.exe" | Select-Object -First 1).FullName
    try {
        $exe = "$install/ssddr.exe"
        $internal = "$install/_internal"
        $shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Simple Single Dish Data Reductor/Simple Single Dish Data Reductor.lnk'
        if (-not (Test-Path $shortcut)) {
            throw 'The installer did not create its Start Menu shortcut.'
        }
        # A reinstall exercises the same private runtime replacement as an upgrade.
        $stale = "$internal/previous-build"
        New-Item -ItemType File -Path $stale | Out-Null
        $upgrade = Start-Process $installer -ArgumentList $arguments -PassThru -Wait
        if ($upgrade.ExitCode -ne 0 -or (Test-Path $stale)) {
            throw 'The installer failed to replace the previous runtime.'
        }
        Assert-WindowsVersion $exe $version
        $qt = (Get-ChildItem "$internal/PyQt6" -Recurse -Filter qwindows.dll).FullName
        $onnx = (Get-ChildItem "$internal/onnxruntime" -Recurse -Filter 'onnxruntime_pybind11_state*.pyd').FullName
        foreach ($binary in @($exe, $qt, $onnx)) {
            if (-not $binary) { throw 'Windows Qt or ONNX native library is missing.' }
            $stream = [IO.File]::OpenRead($binary)
            try {
                $reader = [IO.BinaryReader]::new($stream)
                $stream.Position = 0x3c
                $stream.Position = $reader.ReadInt32()
                if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
                    throw "Expected an x86_64 PE binary at $binary."
                }
            } finally {
                $stream.Dispose()
            }
        }
        Get-Item "$internal/documentation/README.md", "$internal/licenses/SSDDR/LICENSE",
                 "$internal/licenses/Inno-Setup.txt" | Out-Null
        # The frozen smoke test checks where Windows loaded the required CRT DLLs.
        $previousOutputEncoding = [Console]::OutputEncoding
        try {
            [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
            & $python packaging/verify_frozen.py $exe --astronomy $Astronomy --licenses "$internal/licenses"
        } finally {
            [Console]::OutputEncoding = $previousOutputEncoding
        }
    } finally {
        if ($uninstaller) {
            $remove = Start-Process $uninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru -Wait
            if ($remove.ExitCode -ne 0 -or (Test-Path "$install/ssddr.exe") -or (Test-Path $shortcut)) {
                throw 'Uninstall verification failed.'
            }
        } else {
            throw 'Inno Setup did not create an uninstaller.'
        }
    }
    New-Item -ItemType Directory -Path 'dist/installers' -Force | Out-Null
    Move-Item $installer "dist/installers/$filename" -Force
} finally {
    Pop-Location
    if (Test-Path $work) {
        Remove-Item $work -Recurse -Force
    }
}
