#include <iostream>
#include <vector>
#include <chrono>
#include <thread>
#include <atomic>
#include <cmath>
#include <fstream>
#include <string>
#include <random>

// 模拟 CTP 的数据结构
struct CThostFtdcDepthMarketDataField {
    char InstrumentID[31];
    double LastPrice;
    double AskPrice1;
    double BidPrice1;
    int Volume;
    // ... 其他字段忽略
};

// 简单的 JSON 解析 (为了不引入外部依赖，手动简单解析)
struct StrategyParams {
    std::string symbol;
    int lookback_period = 20;
    double entry_threshold = 1.5;
    bool kill_switch = false;
};

StrategyParams load_config(const std::string& path) {
    StrategyParams params;
    std::ifstream f(path);
    if (f.is_open()) {
        std::string line;
        while (std::getline(f, line)) {
            if (line.find("entry_threshold") != std::string::npos) {
                size_t pos = line.find(":");
                std::string val = line.substr(pos + 1);
                // remove comma if exists
                if (val.find(",") != std::string::npos) val = val.substr(0, val.find(","));
                params.entry_threshold = std::stod(val);
            }
            if (line.find("kill_switch") != std::string::npos) {
                if (line.find("true") != std::string::npos) params.kill_switch = true;
                else params.kill_switch = false;
            }
        }
    }
    return params;
}

// ---------------------------------------------------------
// Fast System Core
// ---------------------------------------------------------

class HftEngine {
private:
    std::vector<double> price_history;
    StrategyParams params;
    long long total_latency_ns = 0;
    long long tick_count = 0;
    
public:
    void init(const std::string& config_path) {
        params = load_config(config_path);
        std::cout << "[C++] Engine Initialized. Threshold: " << params.entry_threshold << std::endl;
        price_history.reserve(10000);
    }

    void reload_config(const std::string& config_path) {
        StrategyParams new_params = load_config(config_path);
        // 只在参数变化时更新，避免锁竞争 (模拟)
        if (std::abs(new_params.entry_threshold - params.entry_threshold) > 1e-6 || new_params.kill_switch != params.kill_switch) {
            params = new_params;
            std::cout << "[C++] Config Reloaded! New Threshold: " << params.entry_threshold 
                      << " Kill: " << params.kill_switch << std::endl;
        }
    }

    // 核心：OnTick 回调
    void OnRtnDepthMarketData(const CThostFtdcDepthMarketDataField* pDepthMarketData) {
        // 1. 记录开始时间 (纳秒级)
        auto start = std::chrono::high_resolution_clock::now();

        if (params.kill_switch) return;

        // 2. 策略逻辑 (模拟计算移动平均)
        double price = pDepthMarketData->LastPrice;
        price_history.push_back(price);
        if (price_history.size() > params.lookback_period) {
            price_history.erase(price_history.begin());
        }

        double sum = 0;
        for (double p : price_history) sum += p;
        double ma = price_history.empty() ? price : sum / price_history.size();

        // 3. 信号生成
        bool buy_signal = false;
        if (price > ma + params.entry_threshold) {
            buy_signal = true;
            // 模拟发单 (ThostFtdcTraderApi->ReqOrderInsert)
            // send_order(...)
        }

        // 4. 记录结束时间并计算延迟
        auto end = std::chrono::high_resolution_clock::now();
        auto duration = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();

        total_latency_ns += duration;
        tick_count++;

        if (tick_count % 1000 == 0) {
            std::cout << "[C++] Processed 1000 ticks. Avg Latency: " << (total_latency_ns / 1000.0) << " ns. Last Price: " << price << std::endl;
            total_latency_ns = 0; // reset for rolling avg
        }
    }
};

// 模拟 CTP 行情推送线程
void market_data_simulator(HftEngine& engine, std::atomic<bool>& running) {
    std::mt19937 gen(42);
    std::normal_distribution<> d(0, 1);
    double price = 3500.0;
    CThostFtdcDepthMarketDataField tick;

    while (running) {
        price += d(gen);
        tick.LastPrice = price;
        
        engine.OnRtnDepthMarketData(&tick);

        // 模拟高频行情到达间隔 (例如每 500 微秒一个 tick)
        // 在真实 HFT 中，这里是被动的回调
        std::this_thread::sleep_for(std::chrono::microseconds(50)); 
    }
}

// 模拟 配置热加载监控线程 (Slow System Bridge)
void config_watcher(HftEngine& engine, std::atomic<bool>& running) {
    while (running) {
        // 每 1 秒检查一次配置变化
        engine.reload_config("../shared_data/strategy_config.json");
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
}

int main() {
    std::cout << "Starting Fast System (C++ Mock CTP)..." << std::endl;
    HftEngine engine;
    engine.init("../shared_data/strategy_config.json");

    std::atomic<bool> running(true);

    // 启动行情模拟
    std::thread md_thread(market_data_simulator, std::ref(engine), std::ref(running));
    
    // 启动配置监控 (连接 Slow System)
    std::thread cfg_thread(config_watcher, std::ref(engine), std::ref(running));

    // 运行 10 秒后停止
    std::this_thread::sleep_for(std::chrono::seconds(10));
    running = false;

    md_thread.join();
    cfg_thread.join();

    std::cout << "Fast System Stopped." << std::endl;
    return 0;
}