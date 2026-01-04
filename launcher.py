import subprocess
import time
import os
import sys
import json

# 路径定义
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FAST_LAYER_DIR = os.path.join(BASE_DIR, "hft_metacog_hybrid", "fast_layer")
SLOW_LAYER_DIR = os.path.join(BASE_DIR, "hft_metacog_hybrid", "slow_layer")
SHARED_DATA_DIR = os.path.join(BASE_DIR, "hft_metacog_hybrid", "shared_data")
CONFIG_PATH = os.path.join(SHARED_DATA_DIR, "strategy_config.json")

def reset_config():
    """确保配置文件存在且格式正确"""
    if os.path.exists(CONFIG_PATH):
        return # 如果已存在，就不重置了，保留上次的参数
        
    initial_config = {
        "meta": {"version": 1, "updated_at": 0},
        "parameters": {
            "symbol": "rb2405", 
            "lookback_period": 20, 
            "entry_threshold": 1.5, 
            "kill_switch": False
        },
        "risk_control": {"kill_switch": False}
    }
    os.makedirs(SHARED_DATA_DIR, exist_ok=True)
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(initial_config, f, indent=4)
    except Exception as e:
        print(f"[Launcher] Error checking config: {e}")

def run_process(cmd_list, cwd, title):
    """启动子进程并打印输出"""
    print(f"[Launcher] Starting {title}...")
    try:
        # Windows 上使用 CREATE_NEW_CONSOLE 弹出新窗口
        subprocess.Popen(
            cmd_list, 
            cwd=cwd,
            creationflags=subprocess.CREATE_NEW_CONSOLE
        )
    except Exception as e:
        print(f"[Launcher] Failed to start {title}: {e}")

def main():
    print("=== Metacog Hybrid System Launcher (Real C++) ===")
    
    reset_config()
    
    # 1. 优先寻找 C++ 引擎
    exe_name = "hft_engine.exe"
    exe_path = os.path.join(FAST_LAYER_DIR, exe_name)
    
    mock_name = "main_mock.py"
    
    daemon_name = "metacog_daemon_enhanced.py"
    
    # 2. 启动 Fast Layer
    if os.path.exists(exe_path):
        print(f"[Launcher] Found compiled C++ Engine: {exe_name}")
        print("[Launcher] Launching REAL CTP Trading System...")
        # 直接运行 exe
        run_process([exe_path], FAST_LAYER_DIR, "Fast Layer (C++ CTP)")
    else:
        print(f"[Launcher] C++ Engine not found. Falling back to Python Simulation.")
        run_process(["python", mock_name], FAST_LAYER_DIR, "Fast Layer (Mock)")
    
    # 等待一下让快系统初始化
    time.sleep(2)
    
    # 3. 启动 Slow Layer (AI)
    print("[Launcher] Launching AI Guardian...")
    run_process(["python", daemon_name], SLOW_LAYER_DIR, "Slow Layer (AI)")
    
    print("\n[System Running]")
    print("Look at the two new windows.")
    print("If C++ window closes immediately, it might be due to Login Failed (Check credentials).")
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Exiting...")

if __name__ == "__main__":
    main()