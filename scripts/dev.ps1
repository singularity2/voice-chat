$Root = Split-Path $PSScriptRoot -Parent
$CertDir = "$Root\frontend\certs"
New-Item -ItemType Directory -Force -Path $CertDir | Out-Null

$OpenSSL = (Get-Command openssl -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue)
if (-not $OpenSSL) { $OpenSSL = "C:\Program Files\Git\usr\bin\openssl.exe" }

$LocalIP = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.InterfaceAlias -notmatch "Loopback|vEthernet|Virtual|WSL|Hyper-V" -and $_.IPAddress -notmatch "^169\." } |
    Select-Object -First 1).IPAddress

$NeedsCert = $true
if (Test-Path "$CertDir\cert.pem") {
    $CertText = & $OpenSSL x509 -in "$CertDir\cert.pem" -noout -text 2>$null
    if ($CertText -match [regex]::Escape($LocalIP)) { $NeedsCert = $false }
}

if ($NeedsCert) {
    Write-Host "Generating SSL cert for $LocalIP..."
    & $OpenSSL req -x509 -newkey rsa:2048 -keyout "$CertDir\key.pem" -out "$CertDir\cert.pem" -days 365 -nodes -subj "/CN=voice-assistant" -addext "subjectAltName=IP:$LocalIP,DNS:localhost" 2>$null
    Write-Host "SSL cert generated."
} else {
    Write-Host "SSL cert OK (IP: $LocalIP)"
}

$EnvFile = "$Root\backend\.env"
if (-not (Test-Path $EnvFile)) {
    Copy-Item "$Root\backend\.env.example" $EnvFile
    Write-Host "Created backend\.env - edit it with your API keys."
}

Write-Host ""
Write-Host "Starting backend..."
$PythonExe = "$Root\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }
$BackendProc = Start-Process -FilePath $PythonExe -ArgumentList "main.py" -WorkingDirectory "$Root\backend" -PassThru -NoNewWindow

# The backend's startup event imports torch and warms up the TTS engine (Kokoro,
# and previously Fish Speech) before uvicorn serves any routes, including /ws.
# Wait for /health so the frontend doesn't connect before the backend is ready —
# otherwise the browser shows "WebSocket connection failed — is the backend running?".
Write-Host "Waiting for backend to be ready..."
$BackendReady = $false
$Deadline = (Get-Date).AddSeconds(180)
while ((Get-Date) -lt $Deadline) {
    if ($BackendProc.HasExited) {
        Write-Host "Backend exited during startup (code $($BackendProc.ExitCode))." -ForegroundColor Red
        exit 1
    }
    try {
        $Resp = Invoke-WebRequest -Uri "http://127.0.0.1:8765/health" -TimeoutSec 2 -UseBasicParsing
        if ($Resp.StatusCode -eq 200) { $BackendReady = $true; break }
    } catch {}
    Start-Sleep -Milliseconds 500
}
if (-not $BackendReady) {
    Write-Host "Backend did not become ready within 180s." -ForegroundColor Red
    if (-not $BackendProc.HasExited) { Stop-Process -Id $BackendProc.Id -ErrorAction SilentlyContinue }
    exit 1
}
Write-Host "Backend ready."

Write-Host "Starting frontend..."
$FrontendProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/c","npm run dev" -WorkingDirectory "$Root\frontend" -PassThru -NoNewWindow

Write-Host ""
Write-Host "Backend:  http://localhost:8765"
Write-Host "Frontend: https://localhost:3000"
Write-Host "Network:  https://$LocalIP`:3000"
Write-Host ""
Write-Host "Press Ctrl+C to stop."

try { Wait-Process -Id $BackendProc.Id }
finally {
    if ($BackendProc.Id) { Stop-Process -Id $BackendProc.Id -ErrorAction SilentlyContinue }
    if ($FrontendProc.Id) { Stop-Process -Id $FrontendProc.Id -ErrorAction SilentlyContinue }
}