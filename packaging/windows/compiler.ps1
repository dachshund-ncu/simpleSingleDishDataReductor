function Get-InnoCompiler {
    $compiler = "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe"
    if (-not (Test-Path -LiteralPath $compiler)) {
        $compiler = (Get-Command ISCC.exe -ErrorAction Stop).Source
    }
    # The Chocolatey shim and engine DLL can both report version 0.0.0.0.
    # Ask the compiler itself using a minimal script with output disabled.
    $probe = [IO.Path]::GetTempFileName()
    try {
        @('[Setup]', 'AppName=Version probe', 'AppVersion=1', 'DefaultDirName={tmp}\probe', 'Output=no') |
            Set-Content -LiteralPath $probe -Encoding ascii
        $banner = (& $compiler $probe) -join "`n"
        if ($banner -notmatch 'Compiler engine version: Inno Setup (6\.\d+\.\d+)') {
            throw "Could not identify Inno Setup 6 from $banner"
        }
        [pscustomobject]@{ Path = $compiler; Version = $Matches[1] }
    } finally {
        Remove-Item -LiteralPath $probe
    }
}
