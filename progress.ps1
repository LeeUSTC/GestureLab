$work = Join-Path $PSScriptRoot '../../work'
foreach ($file in @('full.log','full.err','queue.log','queue.err')) {
    $path = Join-Path $work $file
    if (Test-Path -LiteralPath $path) {
        Write-Output "[$file]"
        Get-Content -LiteralPath $path -Tail 3
    }
}
Get-ChildItem -Path (Join-Path $work 'runs/full_camera*/results.csv') -ErrorAction SilentlyContinue | ForEach-Object {
    Write-Output $_.FullName
    Get-Content -LiteralPath $_.FullName -Tail 2
}
Get-PSDrive -Name C,D | Select-Object Name,@{Name='FreeGiB';Expression={[math]::Round($_.Free/1GB,1)}}
