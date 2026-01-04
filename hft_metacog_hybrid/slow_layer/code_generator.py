import os
import subprocess

class CodeGenerator:
    def generate_strategy_cpp(self, logic_description):
        # 简单模板，实际场景可以用 Jinja2
        code = f"""
#include "../fast_layer/strategy_interface.h"
#include <cmath>

STRATEGY_API Signal on_tick(const TickData& tick, const double* history, int history_len) {{
    Signal sig = {{false, 0, 0.0}};
    
    // AI Generated Logic based on: {logic_description}
    if (history_len < 10) return sig;
    
    double sum = 0;
    for(int i=0; i<10; ++i) sum += history[history_len-1-i];
    double ma = sum / 10.0;
    
    if (tick.price > ma * 1.001) {{
        sig.do_trade = true;
        sig.direction = 1; // Buy
        sig.price = tick.price;
    }}
    
    return sig;
}}
        """
        return code

    def compile_dll(self, cpp_code, output_path):
        # 1. Write Source
        with open("temp_strategy.cpp", "w") as f:
            f.write(cpp_code)
            
        # 2. Compile (Requires g++ or cl in PATH)
        # 示例命令 (MinGW): g++ -shared -o strategy.dll temp_strategy.cpp
        cmd = f"g++ -shared -o {output_path} temp_strategy.cpp"
        print(f"Compiling: {cmd}")
        # subprocess.run(cmd, shell=True) # Uncomment if compiler exists

if __name__ == "__main__":
    gen = CodeGenerator()
    code = gen.generate_strategy_cpp("Simple Moving Average Breakout")
    print("--- Generated C++ Code ---")
    print(code)
    gen.compile_dll(code, "strategy_v1.dll")
