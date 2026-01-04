@echo off
echo [Build] Compiling using Visual Studio (MSVC)...

REM 检查是否在 VS 开发人员命令行中
where cl >nul 2>nul
if %errorlevel% neq 0 (
    echo [Error] 'cl' command not found!
    echo.
    echo Please run this script inside:
    echo "x64 Native Tools Command Prompt for VS 20xx"
    echo (Search for "x64" in your Windows Start Menu)
    pause
    exit /b 1
)

REM 编译命令 (MSVC 语法)
echo [Compiling] main_ctp.cpp...
cl /EHsc /O2 main_ctp.cpp /I ..\ctp_api /link /LIBPATH:..\ctp_api thostmduserapi_se.lib thosttraderapi_se.lib /OUT:hft_engine.exe

if %errorlevel% neq 0 (
    echo [Error] Compilation Failed!
) else (
    echo [Success] hft_engine.exe created successfully!
    echo You can now use run_simulation.bat to test it (but modify it to run hft_engine.exe instead of python).
)
pause
