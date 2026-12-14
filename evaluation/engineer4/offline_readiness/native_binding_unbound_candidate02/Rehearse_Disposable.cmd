@echo off
setlocal
REM T1/T2: Absolute-path disposable rehearsal launcher for E4_NATIVE_BINDING_CANDIDATE01_UNBOUND.
REM Native execution is hard-disabled in unbound_supervisor.py.
set "E4_ACTION=status"
if /i "%~1"=="status" set "E4_ACTION=status"
if /i "%~1"=="check-env" set "E4_ACTION=check-env"
if /i "%~1"=="run-native" set "E4_ACTION=run-native"
if not "%~1"=="" if /i not "%~1"=="status" if /i not "%~1"=="check-env" if /i not "%~1"=="run-native" exit /b 2
if not "%~2"=="" exit /b 2
set "E4_BASE_PYTHON="
for /f "usebackq delims=" %%P in (`py -3.11 -I -S -B -c "import sys; print(sys.executable)"`) do set "E4_BASE_PYTHON=%%P"
if not defined E4_BASE_PYTHON exit /b 2
"%E4_BASE_PYTHON%" -B "%~dp0unbound_supervisor.py" %E4_ACTION%
exit /b %errorlevel%
