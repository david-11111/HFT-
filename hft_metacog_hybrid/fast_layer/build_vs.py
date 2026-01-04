import subprocess
import os
import sys

def main():
    print("[Build] Starting MSVC Compilation...")
    
    # 检查 cl.exe 是否存在
    try:
        subprocess.run(["cl"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        print("\n[Error] 'cl.exe' not found!")
        print("Please run this script inside: 'x64 Native Tools Command Prompt for VS'")
        return

    # 编译命令
    # cl /EHsc /O2 main_ctp.cpp /I ..\ctp_api /link /LIBPATH:..\ctp_api thostmduserapi_se.lib thosttraderapi_se.lib /OUT:hft_engine.exe
    cmd = [
        "cl",
        "/EHsc", "/O2",                # 异常处理标准, 优化等级2
        "main_ctp.cpp",                # 源代码
        "/I", r"..\ctp_api",           # 头文件路径
        "/link",                       # 链接阶段参数
        f"/LIBPATH:{os.path.join('..', 'ctp_api')}", # 库文件路径
        "thostmduserapi_se.lib",       # 行情库
        "thosttraderapi_se.lib",       # 交易库
        "/OUT:hft_engine.exe"          # 输出文件名
    ]
    
    print(f"Executing: {' '.join(cmd)}")
    
    result = subprocess.run(cmd)
    
    if result.returncode == 0:
        print("\n[Success] hft_engine.exe created!")
    else:
        print(f"\n[Fail] Compilation failed with code {result.returncode}")

if __name__ == "__main__":
    main()
