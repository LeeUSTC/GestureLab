param([switch]$Once,[ValidateRange(2,300)][int]$Interval=5)
$work = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../work'))
function Show-GestureTraining {
    $log = Join-Path $work 'queue.log'
    $errFile = Join-Path $work 'queue.err'
    $runs = Get-ChildItem -Path (Join-Path $work 'runs/full_camera*') -Directory -ErrorAction SilentlyContinue |
        Sort-Object CreationTime -Descending | Select-Object -First 1
    Write-Output ("GestureLab | YOLO26m | {0:HH:mm:ss}   (Ctrl+C closes monitor only)" -f (Get-Date))
    if (!(Test-Path -LiteralPath $log)) { Write-Output 'Waiting for queue.log'; return }
    $lines = @(Get-Content -LiteralPath $log -Tail 80)
    $age = [int]((Get-Date)-(Get-Item -LiteralPath $log).LastWriteTime).TotalSeconds
    $ended = $lines -contains 'Finished'
    $last = $lines | Where-Object { $_ -match 'Epoch \d+/\d+ batch \d+/\d+' } | Select-Object -Last 1
    if ($last -match 'Epoch (\d+)/(\d+) batch (\d+)/(\d+)') {
        $epoch=[int]$Matches[1]; $limit=[int]$Matches[2]; $batch=[int]$Matches[3]; $total=[int]$Matches[4]
        $fraction=($epoch-1+$batch/$total)/$limit
        $width=[int][Math]::Floor(32*$fraction)
        Write-Output ("[{0}{1}] {2:P1}   Epoch {3}/{4}   Batch {5}/{6}" -f ('#'*$width),('-'*(32-$width)),$fraction,$epoch,$limit,$batch,$total)
        $times=@(foreach ($line in $lines) {
            if ($line -match "^(\d+:\d+:\d+) Epoch $epoch/$limit batch (\d+)/") {
                [pscustomobject]@{t=[TimeSpan]::Parse($Matches[1]); b=[int]$Matches[2]}
            }
        }) | Select-Object -Last 10
        if (!$ended -and $age -lt 120 -and $times.Count -ge 2) {
            $seconds=($times[-1].t-$times[0].t).TotalSeconds
            $steps=$times[-1].b-$times[0].b
            if ($seconds -gt 0 -and $steps -gt 0) {
                $minutes=($limit*$total*(1-$fraction))*$seconds/$steps/60
                Write-Output ("{0:N1} batches/s   ~{1:N0} min left (excludes validation, pauses and early stop)" -f ($steps/$seconds),$minutes)
            }
        }
    }
    if ($ended) {Write-Output 'FINISHED'}
    elseif ($age -ge 120) {Write-Output "No new log for $age s. Check validation, sleep or errors."}
    else {Write-Output "Last update $age s ago   $($lines[-1])"}
    if ($runs) {
        $file = Join-Path $runs.FullName 'results.csv'
        if (Test-Path -LiteralPath $file) {
            $rows=@(Import-Csv -LiteralPath $file | Where-Object {$_.'metrics/mAP50-95(B)' -match '^\d+(\.\d+)?$'})
            if ($rows.Count -gt 0) {
                $best=$rows | Sort-Object {[double]$_.'metrics/mAP50-95(B)'} -Descending | Select-Object -First 1
                Write-Output ("{0}   Validation     Best mAP50-95: {1:P2} at epoch {2}" -f $runs.Name,[double]$best.'metrics/mAP50-95(B)',$best.epoch)
                Write-Output 'Epoch    P(%)    R(%)  mAP50(%)  mAP50-95(%) TrainBox  ValBox   mAP50-95'
                foreach ($r in $rows) {
                    $map=[double]$r.'metrics/mAP50-95(B)'
                    Write-Output ('{0,4}  {1,7:N2} {2,7:N2}  {3,7:N2}    {4,7:N2}   {5,7:N3} {6,7:N3}   {7}' -f $r.epoch,(100*[double]$r.'metrics/precision(B)'),(100*[double]$r.'metrics/recall(B)'),(100*[double]$r.'metrics/mAP50(B)'),(100*$map),[double]$r.'train/box_loss',[double]$r.'val/box_loss',('#'*[int](24*$map)))
                }
            }
        }
    }
    if (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue) {
        $gpu = nvidia-smi.exe --query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits
        Write-Output "GPU usage %, VRAM used MiB, total MiB, temp C   $gpu"
    }
    if ((Test-Path -LiteralPath $errFile) -and (Get-Item -LiteralPath $errFile).Length -gt 0) {
        Write-Output 'Last messages from queue.err'
        Get-Content -LiteralPath $errFile -Tail 3
    }
}
do {
    if (!$Once) {Clear-Host}
    Show-GestureTraining
    if (!$Once) {Start-Sleep -Seconds $Interval}
} while (!$Once)
