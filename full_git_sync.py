import os
import subprocess
import sys

REMOTE_URL = "https://github.com/david-11111/HFT-.git"
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

def run_cmd(args, ignore_errors=False):
    print(f"[Exec] git {' '.join(args)}")
    try:
        # 使用 shell=True 来确保在某些 Windows 环境下能找到 git
        subprocess.run(["git"] + args, cwd=PROJECT_ROOT, check=True)
    except subprocess.CalledProcessError as e:
        if not ignore_errors:
            print(f"[Error] Command failed: {e}")
            # 如果是 push 失败，可能需要登录
            if "push" in args:
                print("Hint: Check your permissions or internet connection.")
        return False
    return True

def main():
    print("=== Full Git Initialization & Push ===")
    
    # 1. 初始化 (如果还没初始化)
    if not os.path.exists(os.path.join(PROJECT_ROOT, ".git")):
        print("[Step 1] Initializing Repository...")
        run_cmd(["init"])
    else:
        print("[Step 1] Repository already initialized.")

    # 2. 添加文件
    print("[Step 2] Saving files...")
    run_cmd(["add", "."])
    
    # 3. 提交 (忽略 'nothing to commit' 错误)
    run_cmd(["commit", "-m", "Auto-backup: HFT Metacog System"], ignore_errors=True)
    
    # 4. 设置主分支名
    run_cmd(["branch", "-M", "main"])
    
    # 5. 连接远程 (先移除旧的以防万一，再添加新的)
    print("[Step 3] Linking to GitHub...")
    subprocess.run(["git", "remote", "remove", "origin"], cwd=PROJECT_ROOT, stderr=subprocess.DEVNULL)
    run_cmd(["remote", "add", "origin", REMOTE_URL])
    
    # 6. 推送
    print("\n[Step 4] Pushing to Cloud...")
    print(">>> A browser pop-up or login prompt may appear now. Please Login. <<<")
    
    success = run_cmd(["push", "-u", "origin", "main"])
    
    if success:
        print("\n[Success] Your code is now live on GitHub!")
    else:
        print("\n[Failed] Push failed.")
        print("Common fix: If remote has files (like README), try: git push -f origin main")

if __name__ == "__main__":
    main()
