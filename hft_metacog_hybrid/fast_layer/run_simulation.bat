@echo off
echo [Sim] Starting HFT + Metacog Hybrid Simulation...

REM 1. 重置配置文件
echo { "meta": { "version": 1, "updated_at": 0 }, "parameters": { "symbol": "rb2405", "lookback_period": 20, "entry_threshold": 1.5, "kill_switch": false }, "risk_control": { "kill_switch": false } } > ..\shared_data\strategy_config.json

REM 2. 启动 Fast Layer (Mock C++)
start "Fast Layer (C++ Mock)" cmd /k "python main_mock.py"

REM 3. 等待 3 秒让快系统先跑起来
timeout /t 3

REM 4. 启动 Slow Layer (Metacog Enhanced)
start "Slow Layer (Metacog AI)" cmd /k "python ..\slow_layer\metacog_daemon_enhanced.py"

echo [Sim] Both systems running. Watch the two new windows!
