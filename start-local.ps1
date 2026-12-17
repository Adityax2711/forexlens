# Start ForexLens locally (Backend on http://localhost:8000, Frontend on http://localhost:5173)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Applying database migrations..." -ForegroundColor Cyan
Push-Location "$root\backend"
& .\.venv\Scripts\alembic.exe upgrade head
Pop-Location

Write-Host "Starting FastAPI backend on http://localhost:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000"

Write-Host "Starting Vite frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; npm run dev -- --host --port 5173"

Write-Host ""
Write-Host "ForexLens is starting!" -ForegroundColor Green
Write-Host "  Website : http://localhost:5173"
Write-Host "  API Docs: http://localhost:8000/docs"
