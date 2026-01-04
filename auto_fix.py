import os
import shutil
import glob
import subprocess
import sys

# ==========================================
# 你的库文件所在的已知路径 (Anchor Path)
# ==========================================
LIB_PATH = r"D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_CP_20220809_20220809_winApi\traderapi\20220809_traderapi64_se_windows"

# 目标路径
DST_API = os.path.join("hft_metacog_hybrid", "ctp_api")
DST_FAST = os.path.join("hft_metacog_hybrid", "fast_layer")

def find_headers_recursive(start_path):
    print(f"[Search] Searching for headers (.h) starting near:\n{start_path}")
    
    # 向上回溯 3 层，扩大搜索范围
    search_root = start_path
    for _ in range(3):
        search_root = os.path.dirname(search_root)
        if not search_root or len(search_root) < 10: break
    
    print(f"[Search] Scanning root: {search_root}")
    
    # 查找 ThostFtdcMdApi.h
    found_headers = []
    for root, dirs, files in os.walk(search_root):
        if "ThostFtdcMdApi.h" in files:
            print(f"[Found] Header directory: {root}")
            # 获取该目录下所有 .h
            return glob.glob(os.path.join(root, "*.h"))
            
    return []

def main():
    print("=== Auto Fix & Build System ===")
    
    # 1. 自动寻找缺失的头文件
    headers = find_headers_recursive(LIB_PATH)
    
    if not headers:
        print("\n[Error] Still cannot find .h files!")
        print("Please ensure the 'include' folder exists in your download.")
        return

    # 2. 复制头文件
    os.makedirs(DST_API, exist_ok=True)
    for h in headers:
        shutil.copy2(h, DST_API)
        print(f"[Copy] {os.path.basename(h)}")
        
    print("\n[Fix] Headers restored.")

    # 3. 自动触发编译
    print("[Build] Triggering compilation...")
    try:
        # 直接调用之前的 build_vs.py
        subprocess.run(["python", os.path.join(DST_FAST, "build_vs.py")], check=True)
    except subprocess.CalledProcessError:
        print("\n[Fail] Build failed.")
    except Exception as e:
        print(f"\n[Fail] Error running build script: {e}")

if __name__ == "__main__":
    main()
