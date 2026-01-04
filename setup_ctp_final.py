import os
import shutil
import glob

# ==========================================
# 精准源路径 (用户提供)
# ==========================================
SRC_DIR = r"D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809\v6.6.9_CP_20220809_20220809_winApi\traderapi\20220809_traderapi64_se_windows"

# 目标路径
DST_API = os.path.join("hft_metacog_hybrid", "ctp_api")
DST_FAST = os.path.join("hft_metacog_hybrid", "fast_layer")

print(f"[Config] Moving CTP 64-bit files from:\n{SRC_DIR}\n")

if not os.path.exists(SRC_DIR):
    print("[Error] The source path does not exist on disk!")
    print("Please double check if the folder name is correct.")
    exit(1)

# 确保目标目录存在
os.makedirs(DST_API, exist_ok=True)
os.makedirs(DST_FAST, exist_ok=True)

# 1. 复制 .lib 到 ctp_api
print("[1/3] Copying .lib files...")
libs = glob.glob(os.path.join(SRC_DIR, "*.lib"))
if not libs:
    print("  [Warning] No .lib files found! Check the source folder.")
for f in libs:
    shutil.copy2(f, DST_API)
    print(f"  -> {os.path.basename(f)}")

# 2. 复制 .dll 到 fast_layer
print("[2/3] Copying .dll files...")
dlls = glob.glob(os.path.join(SRC_DIR, "*.dll"))
for f in dlls:
    shutil.copy2(f, DST_FAST)
    print(f"  -> {os.path.basename(f)}")

# 3. 复制 .h (头文件通常在上一级或者同级的 include 目录，或者就在当前目录)
print("[3/3] Copying .h files...")
# 策略：先在当前目录找，找不到去上一级找
headers = glob.glob(os.path.join(SRC_DIR, "*.h"))
if not headers:
    # 尝试去父目录搜索
    print("  (Searching in parent directories for headers...)")
    parent = os.path.dirname(SRC_DIR) # traderapi
    grandparent = os.path.dirname(parent) # ...winApi
    headers = glob.glob(os.path.join(grandparent, "**", "*.h"), recursive=True)

for f in headers:
    shutil.copy2(f, DST_API)
    print(f"  -> {os.path.basename(f)}")

print("\n[Success] CTP 64-bit files setup complete!")
