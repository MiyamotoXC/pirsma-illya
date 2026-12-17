param(
    [string]$Output = '..\..\星光工房.exe',
    [string]$Icon = '..\..\产品\魔伊\桌宠.ico'
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    if (!(Test-Path "$framework\csc.exe")) {
        $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319'
    }
    $iconArgs = @()
    if ($Icon -and (Test-Path -LiteralPath $Icon -PathType Leaf)) {
        $iconArgs += "/win32icon:$((Resolve-Path -LiteralPath $Icon).Path)"
    }
    & "$framework\csc.exe" /nologo /target:winexe /platform:anycpu /codepage:65001 /optimize+ "/out:$Output" /reference:System.Windows.Forms.dll @iconArgs StudioLauncher.cs
    if ($LASTEXITCODE -ne 0) { throw 'Studio launcher compilation failed.' }
    Write-Output "Built $Output"
} finally {
    Pop-Location
}
