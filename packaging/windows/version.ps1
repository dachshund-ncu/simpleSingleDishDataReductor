function ConvertTo-WindowsVersion([string] $Value) {
    $parsed = $null
    if ([version]::TryParse($Value.Trim(), [ref] $parsed)) {
        return [version]::new($parsed.Major, $parsed.Minor,
            [Math]::Max(0, $parsed.Build), [Math]::Max(0, $parsed.Revision))
    }
}

function Assert-WindowsVersion([string] $Path, [string] $Expected) {
    $info = (Get-Item -LiteralPath $Path).VersionInfo
    $version = ConvertTo-WindowsVersion $Expected
    $product = [version]::new($info.ProductMajorPart, $info.ProductMinorPart,
        $info.ProductBuildPart, $info.ProductPrivatePart)
    $file = [version]::new($info.FileMajorPart, $info.FileMinorPart,
        $info.FileBuildPart, $info.FilePrivatePart)
    Write-Host "Version metadata for '$Path'"
    Write-Host "  Expected from pyproject.toml '$Expected' (numeric $version)"
    Write-Host "  ProductVersion '$($info.ProductVersion)' (numeric $product)"
    Write-Host "  FileVersion '$($info.FileVersion)' (numeric $file)"
    if ($product -ne $version -or $file -ne $version -or
        (ConvertTo-WindowsVersion $info.ProductVersion) -ne $version -or
        (ConvertTo-WindowsVersion $info.FileVersion) -ne $version) {
        throw "Version metadata for '$Path' does not match pyproject.toml."
    }
}
