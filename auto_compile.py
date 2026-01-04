import os
import subprocess
import sys

def find_vcvars64():
    # 常见的搜索路径根目录
    search_roots = [
        r"C:\Program Files\Microsoft Visual Studio",
        r"C:\Program Files (x86)\Microsoft Visual Studio"
    ]
    
    print("[System] Searching for vcvars64.bat (VS Compiler Environment)...")
    
    for root_dir in search_roots:
        if not os.path.exists(root_dir):
            continue
            
        for root, dirs, files in os.walk(root_dir):
            if "vcvars64.bat" in files:
                full_path = os.path.join(root, "vcvars64.bat")
                print(f"[Found] {full_path}")
                return full_path
                
    return None

def main():
    # 1. 找到环境脚本
    vcvars_path = find_vcvars64()
    
    if not vcvars_path:
        print("[Error] Could not find Visual Studio compiler (vcvars64.bat).")
        print("Please ensure you have 'Desktop development with C++' installed.")
        return

    # 2. 构造终极命令
    # 逻辑: call "vcvars64.bat" && python finalize_system.py
    # 这将在同一个 shell 会话中先加载环境，再执行修复和编译
    cmd = f'call "{vcvars_path}" && python finalize_system.py'
    
    print(f"[Exec] {cmd}")
    print("-" * 50)
    
    # 3. 执行
    subprocess.run(cmd, shell=True)

if __name__ == "__main__":
    main()
