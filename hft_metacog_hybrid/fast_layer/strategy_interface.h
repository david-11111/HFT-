#pragma once

#ifdef _WIN32
  #define STRATEGY_API extern "C" __declspec(dllexport)
#else
  #define STRATEGY_API extern "C"
#endif

struct TickData {
    double price;
    int volume;
    double bid1;
    double ask1;
};

struct Signal {
    bool do_trade;
    int direction; // 1=Buy, -1=Sell
    double price;
};

// 策略接口函数类型定义
typedef Signal (*StrategyFunc)(const TickData& tick, const double* history, int history_len);

// 默认导出函数名
// STRATEGY_API Signal on_tick(const TickData& tick, const double* history, int history_len);
