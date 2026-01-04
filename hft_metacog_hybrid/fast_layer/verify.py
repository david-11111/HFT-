import os
import subprocess
import sys
import glob

def main():
    print("=== DIRECT DIAGNOSIS MODE ===")
    
    # 获取当前所在目录 (fast_layer)
    current_dir = os.getcwd()
    print(f"Current Directory: {current_dir}")
    
    # 1. 检查 EXE
    exe_path = os.path.join(current_dir, "hft_engine.exe")
    if not os.path.exists(exe_path):
        print("\n[CRITICAL ERROR] hft_engine.exe is MISSING!")
        print("Compilation failed previously. You need to compile first.")
        return
    else:
        print(f"[OK] Found Engine: {exe_path}")
        
    # 2. 检查 DLL
    dlls = glob.glob(os.path.join(current_dir, "*.dll"))
    if len(dlls) < 2:
        print("\n[WARNING] Missing DLL files!")
        print(f"Found: {dlls}")
        print("The engine will likely crash or do nothing.")
    else:
        print(f"[OK] Found {len(dlls)} DLLs.")

    # 3. 检查 Config
    config_path = os.path.join(current_dir, "..", "shared_data", "strategy_config.json")
    if not os.path.exists(config_path):
        print("\n[WARNING] Config file missing. Creating default...")
        # 简单创建一个，防止 crash
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        with open(config_path, 'w') as f:
            f.write('{"meta":{}, "parameters":{"symbol":"rb2405","lookback_period":20,"entry_threshold":1.5,"kill_switch":false}}')

    # 4. 直接运行 (不弹窗)
    print("\n[Action] Running hft_engine.exe directly...")
    print("-" * 40)
    sys.stdout.flush()
    
    try:
        # 直接调用，不弹窗，错误直接输出到屏幕
        result = subprocess.run([exe_path], check=True)
    except subprocess.CalledProcessError as e:
        print(f"\n[Error] Engine crashed with code: {e.returncode}")
    except OSError as e:
        print(f"\n[Error] System refused to run exe: {e}")
        print("Possible cause: Missing DLLs or 32/64 bit mismatch.")

if __name__ == "__main__":
    main()
