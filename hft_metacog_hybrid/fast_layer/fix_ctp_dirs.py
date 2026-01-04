import os

# 需要创建的日志目录
dirs = ["log_md", "log_trader"]

print("Creating CTP flow directories...")

for d in dirs:
    if not os.path.exists(d):
        os.makedirs(d)
        print(f"[OK] Created: {d}")
    else:
        print(f"[Skip] Already exists: {d}")

print("Fix complete. Try running verify.py again.")
