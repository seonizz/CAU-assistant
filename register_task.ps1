# Windows 작업 스케줄러에 'CAU 학사 비서'를 등록합니다 (매일 08:30, 20:30).
# 사용법: 이 폴더에서  ->  powershell -ExecutionPolicy Bypass -File .\register_task.ps1
# 해제:  Unregister-ScheduledTask -TaskName "CAU 학사 비서" -Confirm:$false

$ErrorActionPreference = "Stop"
# 지금 쓰는 python의 실제 실행 파일 경로 (Microsoft Store판·conda 모두)
$py = (& python -c "import sys; print(sys.executable)").Trim()
if (-not (Test-Path $py)) { $py = (Get-Command python).Source }
$dir = $PSScriptRoot

$action = New-ScheduledTaskAction -Execute $py -Argument "-m cau_assistant run" -WorkingDirectory $dir
$triggers = @(
    (New-ScheduledTaskTrigger -Daily -At "08:30"),
    (New-ScheduledTaskTrigger -Daily -At "20:30")
)
# PC가 꺼져 있어 놓친 실행은 켜지면 바로 실행, 한 번 실행은 최대 20분
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 20)

Register-ScheduledTask -TaskName "CAU 학사 비서" -Action $action -Trigger $triggers -Settings $settings `
    -Description "e-Advisor·레인보우 → Ollama → 구글 캘린더·Gmail" -Force | Out-Null

Write-Host "등록 완료: 매일 08:30, 20:30에 실행됩니다. (python: $py)"
Write-Host "지금 한 번 시험 실행:  Start-ScheduledTask -TaskName 'CAU 학사 비서'"
