import threading
import time
import json
import random
import os

# ---------------------------------------------------------
# MOCK Fast System (Python Simulation of C++)
# ---------------------------------------------------------

class HftEngine:
    def __init__(self, config_path):
        self.config_path = config_path
        self.params = {}
        self.price_history = []
        self.load_config()
        print(f"[Fast System] Engine Initialized. Threshold: {self.params.get('entry_threshold')}")

    def load_config(self):
        try:
            with open(self.config_path, 'r') as f:
                data = json.load(f)
                new_params = data['parameters']
                new_risk = data['risk_control']
                
                # Check changes
                if hasattr(self, 'params') and self.params:
                    old_th = self.params.get('entry_threshold')
                    new_th = new_params.get('entry_threshold')
                    if abs(old_th - new_th) > 0.001:
                        print(f"[Fast System] CONFIG RELOADED! Threshold: {old_th:.4f} -> {new_th:.4f}")
                    
                    if new_risk.get('kill_switch') and not self.params.get('kill_switch', False):
                         print(f"[Fast System] !!! KILL SWITCH RECEIVED !!! HALTING TRADING")

                self.params = {**new_params, **new_risk}
        except Exception as e:
            print(f"Config read error: {e}")

    def on_tick(self, price):
        if self.params.get('kill_switch'):
            return

        # 1. Start Timer
        start = time.perf_counter_ns()
        
        # 2. Logic
        self.price_history.append(price)
        if len(self.price_history) > self.params.get('lookback_period', 20):
            self.price_history.pop(0)
            
        ma = sum(self.price_history) / len(self.price_history)
        threshold = self.params.get('entry_threshold', 1.5)
        
        if price > ma + threshold:
            # Signal!
            pass
            
        # 3. Latency
        end = time.perf_counter_ns()
        return end - start

def market_data_simulator(engine, stop_event):
    price = 3500.0
    tick_count = 0
    total_latency = 0
    
    while not stop_event.is_set():
        price += random.gauss(0, 1)
        latency = engine.on_tick(price)
        
        if latency:
            total_latency += latency
            tick_count += 1
            
        if tick_count % 10 == 0 and tick_count > 0:
            # 每 10 个 tick 打印一次，演示速度
            print(f"[Fast System] Tick: {price:.2f} | Avg Latency: {total_latency/10:.0f} ns")
            total_latency = 0
            
        time.sleep(0.5) # 模拟每 0.5 秒一个 tick

def config_watcher(engine, stop_event):
    while not stop_event.is_set():
        engine.load_config()
        time.sleep(1)

def main():
    config_path = os.path.join(os.path.dirname(__file__), "../shared_data/strategy_config.json")
    engine = HftEngine(config_path)
    stop_event = threading.Event()
    
    t1 = threading.Thread(target=market_data_simulator, args=(engine, stop_event))
    t2 = threading.Thread(target=config_watcher, args=(engine, stop_event))
    
    t1.start()
    t2.start()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_event.set()
        t1.join()
        t2.join()

if __name__ == "__main__":
    main()
