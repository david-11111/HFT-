@echo off
REM 定义源路径 (注意: 路径两端加引号以防万一)
set "SRC_DIR=D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809"
set "DST_API=hft_metacog_hybrid\ctp_api"
set "DST_FAST=hft_metacog_hybrid\fast_layer"

echo [Config] Moving CTP API files...
echo Source: "%SRC_DIR%"

if not exist "%SRC_DIR%" (
    echo [Error] Cannot find source directory: "%SRC_DIR%"
    echo Please confirm the folder name is exactly as above.
    echo Sometimes unzipping creates an extra folder layer.
    pause
    exit /b
)

echo [1/3] Copying Header files (.h)...
REM 尝试直接复制根目录下的 include (如果解压结构不同，需要探测)
if exist "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.h" (
    xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.h" "%DST_API%\"
) else (
    echo Searching subfolders for headers...
    for /r "%SRC_DIR%" %%f in (*.h) do xcopy /Y "%%f" "%DST_API%\"
)

echo [2/3] Copying Library files (.lib)...
if exist "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.lib" (
    xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.lib" "%DST_API%\"
) else (
    echo Searching subfolders for libs...
    for /r "%SRC_DIR%" %%f in (*.lib) do xcopy /Y "%%f" "%DST_API%\"
)

echo [3/3] Copying Runtime DLLs (.dll)...
if exist "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.dll" (
    xcopy /Y "%SRC_DIR%\20220809_api_trade_v6.6.9_win64\*.dll" "%DST_FAST%\"
) else (
    echo Searching subfolders for dlls...
    for /r "%SRC_DIR%" %%f in (*.dll) do xcopy /Y "%%f" "%DST_FAST%\"
)

echo.
echo [Success] CTP API files configuration attempt complete!
pause
