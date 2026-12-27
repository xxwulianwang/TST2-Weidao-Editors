@echo off
setlocal
set "SRC=%~dp0"
set "DST=C:\Program Files\Cheat Engine\languages"

net session >nul 2>&1
if errorlevel 1 (
  echo Requesting administrator privileges...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo Installing Simplified Chinese language pack...
for %%D in (zh_CN ch_cn) do (
  if not exist "%DST%\%%D" mkdir "%DST%\%%D"
  copy /Y "%SRC%%%D\*" "%DST%\%%D\" >nul
  echo   Installed: %DST%\%%D
)
if exist "%DST%\ch_cn\ch_cn" (
  rmdir "%DST%\ch_cn\ch_cn" 2>nul
)
echo.
echo Done. Start Cheat Engine with: --LANG zh_CN
echo (Or just start normally on a zh-CN Windows system.)
pause
