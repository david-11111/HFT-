import os
import subprocess
import sys

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

def run_git_cmd(args, msg):
    print(f"[Git] {msg}...")
    try:
        result = subprocess.run(["git"] + args, cwd=PROJECT_ROOT, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Error: {result.stderr}")
        else:
            print("OK")
    except FileNotFoundError:
        print("[Error] Git not found! Please install Git first.")
        sys.exit(1)

def create_gitignore():
    gitignore_path = os.path.join(PROJECT_ROOT, ".gitignore")
    content = """
# Python
__pycache__/
*.py[cod]
*.log

# C++ Build Artifacts
*.exe
*.obj
*.pdb
*.ilk
*.idb
*.tlog
*.suo
*.user

# CTP Flow Files
*.con
*.xml
flow/
log_md/
log_trader/

# Config (Keep template, ignore local changes if needed)
*.tmp
    """
    if not os.path.exists(gitignore_path):
        with open(gitignore_path, "w") as f:
            f.write(content.strip())
        print("[Git] Created .gitignore")

def main():
    print(f"Backing up project at: {PROJECT_ROOT}")
    
    # 1. 检查是否已经是 git 仓库
    if not os.path.exists(os.path.join(PROJECT_ROOT, ".git")):
        run_git_cmd(["init"], "Initializing Git repository")
    
    # 2. 创建忽略文件
    create_gitignore()
    
    # 3. 添加所有文件
    run_git_cmd(["add", "."], "Adding files")
    
    # 4. 提交
    commit_msg = "Initial commit: Functional HFT C++ Engine with Python AI Metacognition"
    run_git_cmd(["commit", "-m", commit_msg], f"Committing with message: '{commit_msg}'")
    
    print("-" * 40)
    print("Backup Complete!")
    print("Your code is safely stored in the local .git directory.")

if __name__ == "__main__":
    main()
