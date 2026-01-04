import os
import subprocess
import sys

# 你的远程仓库地址
REMOTE_URL = "https://github.com/david-11111/HFT-.git"
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

def run_cmd(cmd):
    print(f"[Exec] {' '.join(cmd)}")
    try:
        subprocess.run(cmd, cwd=PROJECT_ROOT, check=True)
    except subprocess.CalledProcessError as e:
        print(f"[Error] Command failed with code {e.returncode}")
        # 不要退出，继续尝试后续步骤
    except FileNotFoundError:
        print("[Error] Git not installed!")
        sys.exit(1)

def main():
    print("=== Git Push Automation ===")
    
    # 1. 确保在主分支 (通常是 master 或 main)
    # 尝试重命名当前分支为 main (GitHub 默认)
    run_cmd(["git", "branch", "-M", "main"])
    
    # 2. 添加远程仓库
    # 先尝试移除旧的 origin (如果存在)，防止报错
    subprocess.run(["git", "remote", "remove", "origin"], cwd=PROJECT_ROOT, stderr=subprocess.DEVNULL)
    run_cmd(["git", "remote", "add", "origin", REMOTE_URL])
    
    # 3. 推送代码
    print("\n[Pushing] Trying to push code to GitHub...")
    print("NOTE: A browser window or login prompt may appear. Please log in.")
    
    run_cmd(["git", "push", "-u", "origin", "main"])
    
    print("\n[Done] If no errors above, your code is now on GitHub!")

if __name__ == "__main__":
    main()

