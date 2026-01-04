@echo off
echo [Build] Starting Compilation of C++ HFT Engine...

REM 检查 g++ 是否存在
where g++ >nul 2>nul
if %errorlevel% neq 0 (
    echo [Error] g++ (MinGW) not found! Please install MinGW-w64 and add to PATH.
    echo Download: https://sourceforge.net/projects/mingw-w64/
    pause
    exit /b 1
)

REM 检查 CTP 头文件
if not exist "..\ctp_api\ThostFtdcMdApi.h" (
    echo [Error] CTP Header files missing in ..\ctp_api\
    echo Please read ..\ctp_api\README.txt
    pause
    exit /b 1
)

REM 编译命令
echo [Build] Compiling main_ctp.cpp...
g++ main_ctp.cpp -o hft_engine.exe -O2 -std=c++17 ^
    -I..\ctp_api ^
    -L..\ctp_api ^
    -lthostmduserapi_se -lthosttraderapi_se

if %errorlevel% neq 0 (
    echo [Error] Compilation Failed!
) else (
    echo [Success] hft_engine.exe created!
    echo [Deploy] Don't forget to copy .dll files to this folder before running.
)
pause
