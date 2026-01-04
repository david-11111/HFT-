#include <iostream>
#include <vector>
#include <string>
#include <thread>
#include <atomic>
#include <mutex>
#include <fstream>
#include <chrono>
#include <cstring>
#include <cmath>

// 假设 CTP 头文件在这个目录下
#include "../ctp_api/ThostFtdcMdApi.h"
#include "../ctp_api/ThostFtdcTraderApi.h"

// ---------------------------------------------------------
// Shared Configuration Logic
// ---------------------------------------------------------
struct StrategyParams {
    std::string symbol = "rb2405";
    int lookback_period = 20;
    double entry_threshold = 1.5;
    bool kill_switch = false;
    
    // SimNow 账号信息 (请修改此处)
    std::string broker_id = "9999";
    std::string user_id = "YOUR_SIMNOW_INVESTOR_ID";  // <--- 替换为 SimNow 账号
    std::string password = "YOUR_SIMNOW_PASSWORD";    // <--- 替换为 SimNow 密码
};

StrategyParams load_config(const std::string& path) {
    StrategyParams params;
    std::ifstream f(path);
    if (f.is_open()) {
        std::string line;
        while (std::getline(f, line)) {
            if (line.find("symbol") != std::string::npos) {
                size_t start = line.find(":") + 2;
                size_t end = line.find_last_of("\"");
                if (end > start) params.symbol = line.substr(start, end - start);
            }
            if (line.find("entry_threshold") != std::string::npos) {
                size_t pos = line.find(":");
                std::string val = line.substr(pos + 1);
                if (val.find(",") != std::string::npos) val = val.substr(0, val.find(","));
                params.entry_threshold = std::stod(val);
            }
            if (line.find("kill_switch") != std::string::npos) {
                params.kill_switch = (line.find("true") != std::string::npos);
            }
        }
    }
    return params;
}

// ---------------------------------------------------------
// CTP Market Data Handler
// ---------------------------------------------------------
class MdHandler : public CThostFtdcMdSpi {
public:
    CThostFtdcMdApi* api;
    StrategyParams* params; 
    int reqId = 0;

    MdHandler(CThostFtdcMdApi* _api, StrategyParams* _params) : api(_api), params(_params) {}

    void connect(const char* front_addr) {
        api->RegisterSpi(this);
        api->RegisterFront((char*)front_addr);
        api->Init();
        std::cout << "[MD] Init called to " << front_addr << std::endl;
    }

    void OnFrontConnected() override {
        std::cout << "[MD] Connected to front." << std::endl;
        CThostFtdcReqUserLoginField req = {0};
        strcpy(req.BrokerID, params->broker_id.c_str());
        strcpy(req.UserID, params->user_id.c_str());
        strcpy(req.Password, params->password.c_str());
        api->ReqUserLogin(&req, ++reqId);
    }

    void OnRspUserLogin(CThostFtdcRspUserLoginField *pRspUserLogin, CThostFtdcRspInfoField *pRspInfo, int nRequestID, bool bIsLast) override {
        if (pRspInfo && pRspInfo->ErrorID == 0) {
            std::cout << "[MD] Login Success. Subscribing to " << params->symbol << std::endl;
            char* instruments[] = { (char*)params->symbol.c_str() };
            api->SubscribeMarketData(instruments, 1);
        } else {
            std::cout << "[MD] Login Failed: " << (pRspInfo ? pRspInfo->ErrorMsg : "Unknown") << std::endl;
        }
    }

    void OnRtnDepthMarketData(CThostFtdcDepthMarketDataField *pDepthMarketData) override {
        if (!pDepthMarketData) return;
        
        // 1. 延迟测量起点
        auto start = std::chrono::high_resolution_clock::now();

        if (params->kill_switch) return;

        double price = pDepthMarketData->LastPrice;
        // 仅打印关键信息减少刷屏
        // std::cout << "[Tick] " << pDepthMarketData->InstrumentID << " Price:" << price << std::endl;
        
        // 2. 策略逻辑 (Fast Path)
        static std::vector<double> history;
        if (history.size() > 200) history.erase(history.begin());
        history.push_back(price);

        double ma = 0;
        int len = std::min((int)history.size(), params->lookback_period);
        for(int i=0; i<len; ++i) ma += history[history.size()-1-i];
        ma /= len;

        bool signal = (price > ma + params->entry_threshold);

        if (signal) {
             // 模拟触发信号
        }
    }
};

std::atomic<bool> running(true);
StrategyParams global_params;
std::mutex params_mutex;

void config_watcher_thread() {
    std::string config_path = "../shared_data/strategy_config.json";
    while (running) {
        StrategyParams new_p = load_config(config_path);
        {
            std::lock_guard<std::mutex> lock(params_mutex);
            if (std::abs(new_p.entry_threshold - global_params.entry_threshold) > 1e-6) {
                std::cout << "[CFG] Threshold Updated: " << global_params.entry_threshold 
                          << " -> " << new_p.entry_threshold << std::endl;
                global_params.entry_threshold = new_p.entry_threshold;
            }
            if (new_p.kill_switch != global_params.kill_switch) {
                std::cout << "[CFG] Kill Switch Changed: " << new_p.kill_switch << std::endl;
                global_params.kill_switch = new_p.kill_switch;
            }
        }
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
}

int main() {
    std::cout << "[Main] Starting CTP Fast System (SimNow)..." << std::endl;
    
    global_params = load_config("../shared_data/strategy_config.json");

    // ==========================================
    // 配置 SimNow 账号 (需要你去 simnow.com.cn 注册)
    // ==========================================
    global_params.broker_id = "9999"; 
    global_params.user_id = "YOUR_SIMNOW_INVESTOR_ID";   // <--- 请修改
    global_params.password = "YOUR_SIMNOW_PASSWORD";     // <--- 请修改
    
    // SimNow 环境地址 (通常有几组，可以根据 SimNow 官网公告切换)
    // 第一套 Market Front: 180.168.146.187:10131
    // 第二套 Market Front: 180.168.146.187:10202
    std::string front_addr = "tcp://180.168.146.187:10131"; 

    CThostFtdcMdApi* mdApi = CThostFtdcMdApi::CreateFtdcMdApi("./log_md/");
    MdHandler mdSpi(mdApi, &global_params);
    
    std::thread cfg_thread(config_watcher_thread);

    mdSpi.connect(front_addr.c_str()); 

    mdApi->Join();

    running = false;
    cfg_thread.join();
    return 0;
}
