import json
import time
import random
import os
import sys

# 模拟引用 Metacog 的核心类 (为了演示，这里简化重写)
# 在实际集成中，这里会 import metacog.reflection 等模块

class LLMReflector:
    """
    Mock LLM-as-a-Judge capability.
    在真实场景中，这里会调用 OpenAI/Claude API。
    """
    def analyze_market_state(self, volatility, pnl_trend):
        # 模拟 LLM 的思维链
        prompt = f"""
        Market Volatility: {volatility}
        PnL Trend: {pnl_trend}
        Task: Adjust HFT parameters.
        """
        print(f"[Slow System] LLM Analyzing: {prompt.strip()}")
        
        # 模拟 LLM 决策逻辑
        if volatility > 2.0:
            explanation = "High volatility detected. Increasing entry threshold to avoid noise."
            action = "tighten"
        elif pnl_trend < 0:
            explanation = "Negative PnL. Activating protective mode."
            action = "protect"
        else:
            explanation = "Market stable. Loosening threshold for more fills."
            action = "loosen"
            
        return {"explanation": explanation, "action": action}

class StrategyEvolver:
    def __init__(self, config_path):
        self.config_path = config_path
        self.reflector = LLMReflector()
        self.current_volatility = 1.0
        
    def read_config(self):
        with open(self.config_path, 'r') as f:
            return json.load(f)
            
    def write_config(self, cfg):
        # 原子写入：先写临时文件再重命名，防止 C++ 读到只有一半的文件
        tmp_path = self.config_path + ".tmp"
        with open(tmp_path, 'w') as f:
            json.dump(cfg, f, indent=4)
        os.replace(tmp_path, self.config_path)
        
    def step(self):
        # 1. 模拟从 Fast System 获取监控数据 (Shared Memory)
        # 这里随机生成模拟数据
        self.current_volatility += random.uniform(-0.1, 0.1)
        self.current_volatility = max(0.5, self.current_volatility)
        mock_pnl_trend = random.uniform(-100, 150)
        
        # 2. LLM 反思
        decision = self.reflector.analyze_market_state(self.current_volatility, mock_pnl_trend)
        print(f"[Slow System] Decision: {decision['explanation']}")
        
        # 3. 策略参数进化 (Self-Reprogramming Lite)
        current_cfg = self.read_config()
        params = current_cfg['parameters']
        
        old_threshold = params['entry_threshold']
        
        if decision['action'] == "tighten":
            params['entry_threshold'] *= 1.1
        elif decision['action'] == "loosen":
            params['entry_threshold'] *= 0.9
        elif decision['action'] == "protect":
             current_cfg['risk_control']['kill_switch'] = True
             print("[Slow System] KILL SWITCH ACTIVATED via Metacog")
             
        # 简单的恢复逻辑
        if decision['action'] != "protect":
            current_cfg['risk_control']['kill_switch'] = False

        # 更新元数据
        current_cfg['meta']['updated_at'] = int(time.time())
        
        if abs(params['entry_threshold'] - old_threshold) > 0.01:
            print(f"[Slow System] Evolving Parameters: threshold {old_threshold:.2f} -> {params['entry_threshold']:.2f}")
            self.write_config(current_cfg)

def main():
    config_path = os.path.join(os.path.dirname(__file__), "../shared_data/strategy_config.json")
    evolver = StrategyEvolver(config_path)
    
    print("[Slow System] Metacog Guardian Started...")
    try:
        while True:
            evolver.step()
            time.sleep(2) # 慢系统每 2 秒运行一次循环
    except KeyboardInterrupt:
        print("[Slow System] Stopping.")

if __name__ == "__main__":
    main()
