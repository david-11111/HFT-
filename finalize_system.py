import os
import shutil
import glob
import subprocess
import sys

# ==========================================
# 硬编码路径 (基于之前你提供的信息)
# ==========================================
# 你的项目根目录 (自动获取当前脚本所在位置)
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 你的 CTP 下载解压路径 (已知)
CTP_SOURCE_DIR = r"D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809\v6.6.9_CP_20220809_20220809_winApi\traderapi\20220809_traderapi64_se_windows"

# 项目内部结构
FAST_LAYER_DIR = os.path.join(PROJECT_ROOT, "hft_metacog_hybrid", "fast_layer")
API_DIR = os.path.join(PROJECT_ROOT, "hft_metacog_hybrid", "ctp_api")

def log(msg):
    print(f"[System] {msg}")

def fix_files():
    log("Verifying and repairing file structure...")
    
    # 1. 确保目录存在
    os.makedirs(FAST_LAYER_DIR, exist_ok=True)
    os.makedirs(API_DIR, exist_ok=True)

    # 2. 暴力搜索并复制头文件 (.h)
    # 不管它在哪，只要在 CTP 源目录里，就抓过来
    log(f"Scanning for headers in {CTP_SOURCE_DIR}...")
    headers = glob.glob(os.path.join(CTP_SOURCE_DIR, "*.h"))
    if not headers:
        # 尝试去上一级找 (CTP 结构有时候很乱)
        parent = os.path.dirname(CTP_SOURCE_DIR)
        headers = glob.glob(os.path.join(parent, "**", "*.h"), recursive=True)
    
    if not headers:
        log("CRITICAL ERROR: Could not find .h files in source!")
        return False
        
    for h in headers:
        shutil.copy2(h, API_DIR)
        # log(f"Restored: {os.path.basename(h)}")

    # 3. 复制库文件 (.lib)
    libs = glob.glob(os.path.join(CTP_SOURCE_DIR, "*.lib"))
    for l in libs:
        shutil.copy2(l, API_DIR)
        # log(f"Restored: {os.path.basename(l)}")

    # 4. 复制动态库 (.dll)
    dlls = glob.glob(os.path.join(CTP_SOURCE_DIR, "*.dll"))
    for d in dlls:
        shutil.copy2(d, FAST_LAYER_DIR)
        # log(f"Restored: {os.path.basename(d)}")
        
    log("File structure repair complete.")
    return True

def compile_engine():
    log("Starting Compilation...")
    
    # 切换工作目录到 fast_layer，这样编译器就能找到 main_ctp.cpp
    os.chdir(FAST_LAYER_DIR)
    
    # 构造编译命令 (使用相对路径，因为已经 chdir 了)
    cmd = [
        "cl", 
        "/EHsc", "/O2", 
        "main_ctp.cpp", 
        "/I", "../ctp_api", 
        "/link", 
        f"/LIBPATH:../ctp_api", 
        "thostmduserapi_se.lib", 
        "thosttraderapi_se.lib", 
        "/OUT:hft_engine.exe"
    ]
    
    try:
        # 检查编译器
        subprocess.run(["cl"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except Exception:
        log("ERROR: 'cl.exe' (Visual Studio Compiler) not found.")
        log("Please ensure you are running this in the 'x64 Native Tools Command Prompt'.")
        return False

    # 执行编译
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    
    if result.returncode != 0:
        log("Compilation FAILED:")
        print(result.stdout)
        return False
    else:
        log("COMPILATION SUCCESS! 'hft_engine.exe' created.")
        return True

def main():
    if fix_files():
        if compile_engine():
            print("\n" + "="*40)
            print("   SYSTEM READY FOR LAUNCH")
            print("="*40)
            print("Run 'python launcher.py' to start trading system.")

if __name__ == "__main__":
    main()
