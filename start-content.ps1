param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$settingsPath = Join-Path $PSScriptRoot '.env'
foreach ($settingsLine in Get-Content -LiteralPath $settingsPath) {
    $entry = $settingsLine.Trim()
    if (-not $entry -or $entry.StartsWith('#')) { continue }
    $separator = $entry.IndexOf('=')
    if ($separator -lt 1) { throw 'An environment-file line is invalid.' }
    $settingName = $entry.Substring(0, $separator).Trim()
    if ($settingName -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw 'Invalid environment-file key.' }
    $settingValue = $entry.Substring($separator + 1).Trim()
    if ($settingValue.Length -ge 2 -and (($settingValue.StartsWith('"') -and $settingValue.EndsWith('"')) -or ($settingValue.StartsWith("'") -and $settingValue.EndsWith("'")))) {
        $settingValue = $settingValue.Substring(1, $settingValue.Length - 2)
    }
    [Environment]::SetEnvironmentVariable($settingName, $settingValue, 'Process')
}
$requiredSettings = @('DATABASE_URL','VOXEL1_AUTH_USER','VOXEL1_AUTH_PASSWORD','GEMINI_API_KEY','GEMINI_IMAGE_MODEL','VOXEL1_MONTHLY_GEMINI_REQUESTS','FACEBOOK_PAGE_ID','FACEBOOK_PAGE_ACCESS_TOKEN')
$missingSettings = @($requiredSettings | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) })
if ($missingSettings.Count) { throw ('Missing content settings: ' + ($missingSettings -join ', ')) }
$env:VOXEL1_PORT = '8013'
$env:VOXEL1_HOST = '127.0.0.1'
$env:VOXEL1_PUBLIC_NO_AUTH = '0'
$env:VOXEL1_CONTENT_AUTOMATION = '1'
$env:VOXEL1_CONTENT_ONLY_WORKER = '1'
if ($CheckOnly) { Write-Host 'Content configuration is present. No server or provider request started.'; exit 0 }
Write-Host 'Starting the private Content workspace on http://127.0.0.1:8013. Other sales workers are not started by this instance.'
Push-Location $PSScriptRoot
try { python server.py; if ($LASTEXITCODE -ne 0) { throw 'The Content server exited with an error.' } }
finally { Pop-Location }
