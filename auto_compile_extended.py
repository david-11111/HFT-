import os
import subprocess
import sys

def find_vcvars64():
    # 扩大搜索范围到 D 和 E 盘
    search_roots = [
        r"C:\Program Files\Microsoft Visual Studio",
        r"C:\Program Files (x86)\Microsoft Visual Studio",
        r"D:\Program Files\Microsoft Visual Studio",
        r"D:\Program Files (x86)\Microsoft Visual Studio",
        r"D:\Microsoft Visual Studio",
        r"E:\Program Files\Microsoft Visual Studio",
        r"E:\Program Files (x86)\Microsoft Visual Studio",
        r"E:\Microsoft Visual Studio"
    ]
    
    print("[System] Searching for vcvars64.bat in C:, D:, E: ...")
    
    for root_dir in search_roots:
        if not os.path.exists(root_dir):
            continue
            
        print(f"  Scanning: {root_dir}")
        for root, dirs, files in os.walk(root_dir):
            if "vcvars64.bat" in files:
                full_path = os.path.join(root, "vcvars64.bat")
                print(f"[Found] {full_path}")
                return full_path
                
    return None

def main():
    vcvars_path = find_vcvars64()
    
    if not vcvars_path:
        print("\n[Error] Still could not find 'vcvars64.bat'.")
        print("It seems Visual Studio C++ tools are not installed or are in a very custom path.")
        return

    # 找到后直接编译
    cmd = f'call "{vcvars_path}" && python finalize_system.py'
    print(f"\n[Exec] {cmd}")
    subprocess.run(cmd, shell=True)

if __name__ == "__main__":
    main()
