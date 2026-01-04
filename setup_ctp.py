import os
import shutil
import glob

# 定义源路径和目标路径
src_dir = r"D:\20240313整理文件\Downloads\v6.6.9_cp_traderapi_20220809\v6.6.9_cp_traderapi_20220809"
dst_api = os.path.join("hft_metacog_hybrid", "ctp_api")
dst_fast = os.path.join("hft_metacog_hybrid", "fast_layer")

print(f"[Config] Starting CTP file setup...")
print(f"Source: {src_dir}")

# 确保目标目录存在
os.makedirs(dst_api, exist_ok=True)
os.makedirs(dst_fast, exist_ok=True)

if not os.path.exists(src_dir):
    print(f"[Error] Source directory not found: {src_dir}")
    print("Please verify the path manually.")
    exit(1)

# 递归搜索文件并复制的函数
def copy_files(pattern, destination, description):
    print(f"--- Copying {description} ---")
    # 使用 glob 递归搜索
    search_pattern = os.path.join(src_dir, "**", pattern)
    files = glob.glob(search_pattern, recursive=True)
    
    if not files:
        print(f"  [Warning] No files found for pattern: {pattern}")
        return
        
    for file_path in files:
        file_name = os.path.basename(file_path)
        # 过滤掉不需要的文件（如果有重复或垃圾文件）
        try:
            shutil.copy2(file_path, destination)
            print(f"  [OK] Copied {file_name}")
        except Exception as e:
            print(f"  [Fail] Could not copy {file_name}: {e}")

# 执行复制
copy_files("*.h", dst_api, "Header files (.h)")
copy_files("*.lib", dst_api, "Library files (.lib)")
copy_files("*.dll", dst_fast, "Runtime DLLs (.dll)")

print("\n[Success] Setup script finished.")
