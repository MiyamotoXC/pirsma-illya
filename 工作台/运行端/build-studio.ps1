param(
    [string]$Output = '..\..\星光工房.exe',
    [string]$Icon = '..\..\产品\魔伊\桌宠.ico',
    [switch]$UserEdition
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    if (!(Test-Path "$framework\csc.exe")) {
        $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319'
    }
    $refs = 'PresentationCore','PresentationFramework','WindowsBase' | ForEach-Object { "/reference:$framework\WPF\$_.dll" }
    $iconArgs = @()
    if ($Icon -and (Test-Path -LiteralPath $Icon -PathType Leaf)) {
        $iconArgs += "/win32icon:$((Resolve-Path -LiteralPath $Icon).Path)"
    }
    $defineArgs = @()
    if ($UserEdition) {
        $defineArgs += '/define:USER_EDITION'
    }
    & "$framework\csc.exe" /nologo /target:winexe /platform:anycpu /codepage:65001 /optimize+ "/out:$Output" /reference:System.Web.Extensions.dll /reference:System.Xaml.dll @refs @iconArgs @defineArgs StudioApp.cs /resource:Studio.xaml,Studio.xaml
    if ($LASTEXITCODE -ne 0) { throw 'Studio WPF compilation failed.' }
    $mode = if ($UserEdition) { '用户分发版' } else { '本机开发者版' }
    Write-Output "Built $Output ($mode)"
} finally {
    Pop-Location
}
