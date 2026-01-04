import json
import os

config_path = r"D:\20240313整理文件\Desktop\新建文件夹\hft_metacog_hybrid\shared_data\strategy_config.json"

# 标准初始配置
initial_config = {
    "meta": {
        "version": 1,
        "updated_at": 0,
        "active_strategy_id": "baseline_v1"
    },
    "parameters": {
        "symbol": "rb2405",
        "lookback_period": 20,
        "entry_threshold": 1.5,
        "exit_threshold": 0.5,
        "max_position": 10,
        "stop_loss_ticks": 5
    },
    "risk_control": {
        "max_drawdown": 5000.0,
        "daily_loss_limit": 2000.0,
        "kill_switch": False
    }
}

# 确保目录存在
os.makedirs(os.path.dirname(config_path), exist_ok=True)

try:
    with open(config_path, 'w') as f:
        json.dump(initial_config, f, indent=4)
    print(f"[Success] Config file reset at: {config_path}")
    print("Content preview:")
    print(json.dumps(initial_config, indent=2))
except Exception as e:
    print(f"[Error] Failed to write config: {e}")
