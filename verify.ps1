<#
.SYNOPSIS
    一键编译桌面端（模板 + 魔伊正式版）并执行 Python 与 C# 全量离线回归测试。
.EXAMPLE
    .\verify.ps1
    .\verify.ps1 -SkipBuild
#>
param(
    [switch]$SkipBuild,
    [switch]$SkipFrameTest
)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $running = Get-Process -Name '桌宠' -ErrorAction SilentlyContinue
    if ($running -and -not $SkipBuild) {
        throw "检测到桌宠正在运行（PID: $($running.Id -join ', ')），请先从右下角托盘正常退出保存设置后再编译。"
    }

    $py = Join-Path $PSScriptRoot '.runtime\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $py)) {
        throw "未找到运行环境 Python：$py"
    }

    Write-Output "=== [1/3] Python 语法检查与单元测试 ==="
    $pyFiles = Get-ChildItem -LiteralPath '工作台\studio' -Filter '*.py' | ForEach-Object { $_.FullName }
    & $py -m py_compile $pyFiles
    if ($LASTEXITCODE -ne 0) { throw "Python py_compile 失败" }
    Write-Output "  [OK] py_compile ($($pyFiles.Count) files)"

    foreach ($t in @('工作台\studio\test_p0.py', '工作台\studio\test_binding.py', '工作台\studio\test_pipeline.py')) {
        & $py $t
        if ($LASTEXITCODE -ne 0) { throw "$t 失败" }
        Write-Output "  [OK] $t"
    }

    $exe = (Resolve-Path -LiteralPath '产品\魔伊\桌宠.exe').Path
    if (-not $SkipBuild) {
        Write-Output "`n=== [2/3] 编译工作台应用、运行端模板与魔伊正式版 ==="
        & '.\工作台\运行端\build-studio.ps1'
        & '.\工作台\运行端\build.ps1'
        & '.\工作台\运行端\build.ps1' -Output $exe
    }

    Write-Output "`n=== [3/3] C# 运行端自动化回归测试 ==="
    $tests = @(
        '--self-test',
        '--lifecycle-test',
        '--clock-test',
        '--settings-test',
        '--bell-test',
        '--model-test illya',
        '--model-test kuro',
        '--model-test miyu',
        '--team-model-test'
    )
    if (-not $SkipFrameTest) {
        $tests += '--frame-test'
    }

    foreach ($arg in $tests) {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $exe
        $psi.Arguments = $arg
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        $outTask = $p.StandardOutput.ReadToEndAsync()
        $errTask = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit(45000)) {
            $p.Kill()
            throw "[TIMEOUT] $arg"
        }
        $out = $outTask.Result.Trim()
        $err = $errTask.Result.Trim()
        if ($p.ExitCode -ne 0) {
            if ($out) { Write-Output $out }
            if ($err) { Write-Output $err }
            throw "$arg 失败（退出码 $($p.ExitCode)）"
        }
        Write-Output "  [OK] $arg"
        if ($arg -eq '--frame-test' -and $out) {
            $summary = ($out -split "`r?`n") | Select-Object -Last 2
            foreach ($line in $summary) { Write-Output "       $line" }
        }
    }

    Write-Output "`n全部检查与测试通过！"
} finally {
    Pop-Location
}
