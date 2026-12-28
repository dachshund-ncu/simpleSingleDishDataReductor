function Get-InnoCompiler {
    $compiler = "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe"
    if (-not (Test-Path -LiteralPath $compiler)) {
        $compiler = (Get-Command ISCC.exe -ErrorAction Stop).Source
    }
    # The Chocolatey shim's own ProductVersion describes the wrapper.
    $engine = Join-Path (Split-Path $compiler) 'ISCmplr.dll'
    if (-not (Test-Path -LiteralPath $engine)) {
        throw 'Add the actual Inno Setup 6 directory to PATH or install under Program Files (x86).'
    }
    $version = (Get-Item -LiteralPath $engine).VersionInfo.ProductVersion
    if ($version -notmatch '^6\.') {
        throw "Unexpected Inno Setup compiler engine version $version."
    }
    [pscustomobject]@{ Path = $compiler; Version = $version }
}
