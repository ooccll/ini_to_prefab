$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$targetExe = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'dist\UIDependencyTool.exe'))
# Close only an instance running this exact default build output.
Get-CimInstance Win32_Process | Where-Object {
    $_.ExecutablePath -and [string]::Equals([IO.Path]::GetFullPath($_.ExecutablePath), $targetExe, [StringComparison]::OrdinalIgnoreCase)
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --clean --onefile --windowed --name UIDependencyTool --distpath dist --workpath build --specpath build --collect-all tree_sitter_lua --collect-all tree_sitter run.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "已生成 $targetExe"
