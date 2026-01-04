@echo off
set "SRC_DIR=D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809"
set "DST_API=hft_metacog_hybrid\ctp_api"
set "DST_FAST=hft_metacog_hybrid\fast_layer"

echo [Config] Moving CTP API files...

if not exist "%SRC_DIR%" (
    echo [Error] Cannot find source directory: %SRC_DIR%
    echo Please check if the path is correct.
    pause
    exit /b
)

echo [1/3] Copying Header files (.h)...
xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.h" "%DST_API%\"

echo [2/3] Copying Library files (.lib)...
xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.lib" "%DST_API%\"

echo [3/3] Copying Runtime DLLs (.dll)...
xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.dll" "%DST_FAST%\"

echo.

echo [Success] CTP API files configuration complete!
pause
