param([string]$Output = '桌宠.exe')
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    if (!(Test-Path "$framework\csc.exe")) {
        $framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319'
    }
    $refs = 'PresentationCore','PresentationFramework','WindowsBase' | ForEach-Object { "/reference:$framework\WPF\$_.dll" }
    $iconPath = [IO.Path]::ChangeExtension($Output, '.ico')
    $iconArgs = @()
    if (Test-Path -LiteralPath $iconPath -PathType Leaf) {
        $iconArgs += "/win32icon:$((Resolve-Path -LiteralPath $iconPath).Path)"
    }
    & "$framework\csc.exe" /nologo /target:winexe /platform:anycpu /codepage:65001 /optimize+ "/out:$Output" /reference:System.Web.Extensions.dll /reference:System.Xaml.dll /reference:System.Device.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll @refs @iconArgs Pet.cs Cast.cs Packages.cs Motions.cs Walk.cs Behavior.cs Cloth.cs Greetings.cs Weather.cs Clock.cs Bells.cs AudioFocus.cs InputSync.cs Settings.cs Magic.cs SwitchTest.cs /resource:Settings.xaml,Settings.xaml /resource:Clock.xaml,Clock.xaml /resource:starlight.wav,starlight.wav /resource:pulse.wav,pulse.wav
    if ($LASTEXITCODE -ne 0) { throw 'Compilation failed.' }
    Write-Output "Built $Output"
} finally { Pop-Location }
