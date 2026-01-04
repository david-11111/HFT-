import json
import time
import os
import random
import statistics
from collections import deque

# 尝试导入 openai，如果还没安装也不要崩，方便演示
try:
    import openai
except ImportError:
    openai = None

# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------
API_KEY = "sk-80d605e5a0154632a4d8cb6174bfc1cc"  # <--- 请在这里填入你的 DeepSeek Key
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-chat"

# ---------------------------------------------------------
# Enhanced Metacog Daemon with Memory & Smart Triggers
# ---------------------------------------------------------
class EnhancedMetacog:
    def __init__(self, config_path):
        self.config_path = config_path
        
        # 记忆缓存：存储最近 60 次观测值 (假设 5秒一次，即 5分钟记忆)
        self.history_len = 60
        self.vol_history = deque(maxlen=self.history_len)
        self.pnl_history = deque(maxlen=self.history_len)
        self.price_history = deque(maxlen=self.history_len)
        
        # 状态追踪
        self.consecutive_loss_count = 0
        self.last_api_call_ts = 0
        self.min_interval_seconds = 30  # 冷却时间，避免两秒钟调用一次把钱烧光

        # 初始化 OpenAI Client
        if openai and API_KEY != "YOUR_DEEPSEEK_API_KEY":
            self.client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL)
            print("[Init] DeepSeek Client Configured.")
        else:
            self.client = None
            print("[Init] Running in Simulation Mode (No valid API Key found).")

    def get_market_snapshot(self):
        """
        在真实系统中，这里应该从 Shared Memory 读取 C++ 发来的实时状态。
        这里我们生成一些 '有剧情' 的模拟数据。
        """
        # 模拟：价格随机游走，偶尔出现剧烈波动
        last_price = self.price_history[-1] if self.price_history else 3500.0
        
        # 模拟一个突发事件概率
        shock = 0
        if random.random() < 0.05: shock = random.uniform(-10, 10) # 突发跳价
        
        price = last_price + random.gauss(0, 1) + shock
        
        # 模拟 PnL：跟价格变动有点关系
        pnl_tick = random.uniform(-5, 7) - abs(shock) # 波动大时容易亏钱
        
        # 计算即时波动率 (标准差)
        current_vol = 0.5
        if len(self.price_history) > 10:
            current_vol = statistics.stdev(list(self.price_history)[-10:])

        return {
            "price": price,
            "pnl_tick": pnl_tick,
            "volatility": current_vol,
            "ts": time.time()
        }

    def update_memory(self, snap):
        self.price_history.append(snap['price'])
        self.vol_history.append(snap['volatility'])
        self.pnl_history.append(snap['pnl_tick'])
        
        # 更新连续亏损计数
        if snap['pnl_tick'] < 0:
            self.consecutive_loss_count += 1
        else:
            self.consecutive_loss_count = 0

    def check_trigger(self):
        """
        智能触发器：决定是否需要打扰 AI
        """
        now = time.time()
        if now - self.last_api_call_ts < self.min_interval_seconds:
            return False, None

        # 触发条件 1: 连续亏损 (风控)
        if self.consecutive_loss_count >= 3:
            return True, "Alert: Consecutive Losses Detected (3 ticks)"

        # 触发条件 2: 波动率剧烈放大 (市场状态改变)
        if len(self.vol_history) > 10:
            avg_vol = statistics.mean(list(self.vol_history)[:-1])
            curr_vol = self.vol_history[-1]
            if curr_vol > avg_vol * 1.5 and curr_vol > 1.0: # 突增 50%
                return True, f"Alert: Volatility Spike ({avg_vol:.2f} -> {curr_vol:.2f})"

        return False, None

    def construct_prompt(self, trigger_reason, current_params):
        """
        构建包含上下文记忆的 Prompt
        """
        # 计算统计特征，让 AI 看到全局
        recent_pnl_sum = sum(self.pnl_history)
        avg_vol = statistics.mean(self.vol_history)
        price_trend = "Flat"
        if len(self.price_history) > 10:
            start = self.price_history[0]
            end = self.price_history[-1]
            if end > start + 5: price_trend = "Up"
            elif end < start - 5: price_trend = "Down"

        prompt = f"""
        You are an advanced HFT Strategy Manager. The trading system has triggered an alert.
        Analyze the recent market history and adjust the parameters.

        [Trigger Reason]: {trigger_reason}

        [Market Context (Last 5 mins)]:
        - Price Trend: {price_trend}
        - Average Volatility: {avg_vol:.2f}
        - Cumulative PnL: {recent_pnl_sum:.2f}
        - Consecutive Losses: {self.consecutive_loss_count}
        
        [Current Strategy Parameters]:
        {json.dumps(current_params, indent=2)}

        [Goal]:
        - If volatility is high, increase 'entry_threshold' to filter noise.
        - If losing money, temporarily enable 'kill_switch' or tighten logic.
        - If market is stable but profitable, 'maintain' or slightly 'loosen'.

        [Output JSON Only]:
        {{
            "analysis": "Short reasoning...",
            "action": "tighten" | "loosen" | "protect" | "maintain",
            "threshold_multiplier": 1.1
        }}
        """
        return prompt

    def consult_llm(self, prompt):
        if not self.client:
            # 模拟模式 (Mock)
            print("[MockAI] Simulating response...")
            return {
                "analysis": "Simulation: Trigger received. Adjusting defensively.",
                "action": "tighten" if "Volatility" in prompt else "protect",
                "threshold_multiplier": 1.15
            }
        
        try:
            print("[DeepSeek] Sending Request...")
            response = self.client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": "You are a JSON-speaking HFT assistant."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=200
            )
            content = response.choices[0].message.content
            # 清洗 Markdown
            if "```" in content:
                content = content.replace("```json", "").replace("```", "")
            return json.loads(content)
        except Exception as e:
            print(f"[Error] API Call Failed: {e}")
            return None

    def run_cycle(self):
        # 1. 读取配置 (为了获取当前参数)
        try:
            with open(self.config_path, 'r') as f:
                full_cfg = json.load(f)
        except Exception:
            return # 配置读取失败暂不处理

        # 2. 观测市场 & 更新记忆
        snap = self.get_market_snapshot()
        self.update_memory(snap)
        
        print(f"\r[Monitor] Px={snap['price']:.1f} Vol={snap['volatility']:.2f} Loss={self.consecutive_loss_count} ", end="")

        # 3. 检查触发器
        should_trigger, reason = self.check_trigger()
        
        if should_trigger:
            print(f"\n[TRIGGER] {reason}")
            
            # 4. 只有触发时才构建 Prompt 并调用 API
            prompt = self.construct_prompt(reason, full_cfg['parameters'])
            decision = self.consult_llm(prompt)
            
            self.last_api_call_ts = time.time()
            
            if decision:
                print(f"[Decision] {decision.get('action')}: {decision.get('analysis')}")
                
                # 5. 执行修改
                action = decision.get("action")
                changed = False
                params = full_cfg['parameters']
                
                if action == "tighten":
                    params['entry_threshold'] *= float(decision.get("threshold_multiplier", 1.1))
                    changed = True
                elif action == "loosen":
                    params['entry_threshold'] *= 0.9
                    changed = True
                elif action == "protect":
                    full_cfg['risk_control']['kill_switch'] = True
                    changed = True
                
                if changed:
                    print(f" -> CONFIG UPDATED. New Threshold: {params['entry_threshold']:.4f}")
                    full_cfg['meta']['updated_at'] = int(time.time())
                    # 原子写入
                    tmp_path = self.config_path + ".tmp"
                    with open(tmp_path, 'w') as f:
                        json.dump(full_cfg, f, indent=4)
                    os.replace(tmp_path, self.config_path)

if __name__ == "__main__":
    config_path = os.path.join(os.path.dirname(__file__), "../shared_data/strategy_config.json")
    
    # 简单的启动等待，让用户看清
    print("------------------------------------------------")
    print("Enhanced Metacog Daemon (DeepSeek Ready)")
    print("Memory Buffer: 60 ticks")
    print("Smart Triggers: Volatility Spike / Consecutive Loss")
    print("------------------------------------------------")
    time.sleep(2)
    
    bot = EnhancedMetacog(config_path)
    
    while True:
        bot.run_cycle()
        time.sleep(1) # 1秒观测一次 (不必太快，太快模拟数据会太乱)