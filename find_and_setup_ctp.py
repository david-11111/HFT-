import os
import shutil
import glob

# ==========================================
# 配置搜索范围
# ==========================================
# 这里我们搜索整个 Downloads 文件夹
# 如果你知道大概在哪，可以改得更具体，比如 r"D:\\下载"
SEARCH_ROOT = r"D:\\20240313整理文件\\Downloads"

# 目标路径
DST_API = os.path.join("hft_metacog_hybrid", "ctp_api")
DST_FAST = os.path.join("hft_metacog_hybrid", "fast_layer")

def find_ctp_files():
    print(f"[Search] Looking for CTP win64 files in: {SEARCH_ROOT} ...")
    print("This might take a few seconds...")

    # 1. 寻找包含 'win64' 字样的目录，并且里面有 .lib 文件
    # 这是一个启发式搜索
    found_lib_dir = None
    
    for root, dirs, files in os.walk(SEARCH_ROOT):
        # 优化：跳过一些明显无关的深层目录
        if "node_modules" in root or ".git" in root:
            continue
            
        # 检查目录名是否像 CTP 的目录 (通常包含 win64)
        if "win64" in root.lower() or "x64" in root.lower():
            # 检查里面是否有关键文件
            if "thostmduserapi_se.lib" in files or "thostmduserapi.lib" in files:
                found_lib_dir = root
                break
    
    if not found_lib_dir:
        print("\n[Error] Could not find any CTP win64 folder automatically.")
        print("Please verify you have UNZIPPED the file.")
        return False

    print(f"\n[Found] CTP Library Source: {found_lib_dir}")
    
    # 2. 开始搬运
    print("[Copy] Moving files...")
    
    # 确保目标存在
    os.makedirs(DST_API, exist_ok=True)
    os.makedirs(DST_FAST, exist_ok=True)

    # 复制 .h (通常在上一级目录的 include 或者同级)
    # 先在当前目录找 .h
    h_files = glob.glob(os.path.join(found_lib_dir, "*.h"))
    if not h_files:
        # 如果不在 lib 目录，可能在兄弟目录 include 里
        parent = os.path.dirname(found_lib_dir)
        h_files = glob.glob(os.path.join(parent, "**", "*.h"), recursive=True)
    
    for f in h_files:
        print(f"  -> Copying Header: {os.path.basename(f)}")
        shutil.copy2(f, DST_API)

    # 复制 .lib 到 ctp_api
    lib_files = glob.glob(os.path.join(found_lib_dir, "*.lib"))
    for f in lib_files:
        print(f"  -> Copying Lib: {os.path.basename(f)}")
        shutil.copy2(f, DST_API)

    # 复制 .dll 到 fast_layer
    dll_files = glob.glob(os.path.join(found_lib_dir, "*.dll"))
    for f in dll_files:
        print(f"  -> Copying Dll: {os.path.basename(f)}")
        shutil.copy2(f, DST_FAST)

    print("\n[Success] Files have been updated to 64-bit versions!")
    return True

if __name__ == "__main__":
    if find_ctp_files():
        print("You can now try running 'python build_vs.py' again.")
    else:
        print("Setup failed.")
