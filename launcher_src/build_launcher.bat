@echo off
setlocal
cd /d "%~dp0.."

set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"

if not exist "%CSC%" (
    echo [ERROR] .NET Framework 4.x C# compiler ^(csc.exe^) was not found.
    exit /b 1
)

if not exist "assets\studio_icon.ico" (
    python "launcher_src\make_icon.py"
)

echo Compiling DStretch_ImageJ_Studio.exe ...
"%CSC%" /nologo /optimize+ /target:winexe ^
    /out:"DStretch_ImageJ_Studio.exe" ^
    /win32icon:"assets\studio_icon.ico" ^
    /r:System.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll ^
    "launcher_src\StudioLauncher.cs"

if errorlevel 1 (
    echo [ERROR] Compilation failed.
    exit /b 1
)

echo [OK] Built DStretch_ImageJ_Studio.exe
endlocal
