import os
import shutil
import glob
import subprocess
import time

# ==========================================
# 1. 强力修复环境 (DLL)
# ==========================================
CTP_SOURCE = r"D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809\v6.6.9_CP_20220809_20220809_winApi\traderapi\20220809_traderapi64_se_windows"
FAST_LAYER = os.path.join("hft_metacog_hybrid", "fast_layer")
SLOW_LAYER = os.path.join("hft_metacog_hybrid", "slow_layer")

def fix_dlls():
    print("[AutoFix] Ensuring DLLs are present...")
    os.makedirs(FAST_LAYER, exist_ok=True)
    
    dlls = glob.glob(os.path.join(CTP_SOURCE, "*.dll"))
    if not dlls:
        print(f"[Error] Could not find DLLs in {CTP_SOURCE}")
        return
        
    for dll in dlls:
        dst = os.path.join(FAST_LAYER, os.path.basename(dll))
        try:
            shutil.copy2(dll, dst)
            # print(f"  - Copied {os.path.basename(dll)}")
        except Exception as e:
            print(f"  - Copy failed: {e}")
    print("[AutoFix] DLL check complete.")

# ==========================================
# 2. 诊断启动模式 (Keep Window Open)
# ==========================================
def run_diagnostic():
    fix_dlls()
    
    print("\n[System] Launching in DIAGNOSTIC MODE...")
    print("If the C++ window crashes, it will now STAY OPEN so you can read the error.")
    
    # 1. 启动 Slow Layer (AI)
    daemon_script = os.path.join(SLOW_LAYER, "metacog_daemon_enhanced.py")
    subprocess.Popen(
        ["python", daemon_script], 
        cwd=SLOW_LAYER,
        creationflags=subprocess.CREATE_NEW_CONSOLE
    )

    # 2. 启动 Fast Layer (C++) - 使用 cmd /k 保持窗口
    exe_path = os.path.join(FAST_LAYER, "hft_engine.exe")
    if not os.path.exists(exe_path):
        print("[Error] hft_engine.exe not found! Did compile fail?")
        return

    # 关键：用 cmd /k 启动，这样程序退出后窗口不会关
    subprocess.Popen(
        f'start "Fast Layer (Diagnostic)" cmd /k "{exe_path}"',
        cwd=FAST_LAYER,
        shell=True
    )
    
    print("\n[Running] Check the new windows.")

if __name__ == "__main__":
    run_diagnostic()
