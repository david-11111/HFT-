[关键步骤] 请从上期所技术服务官网 (SFIT) 下载 CTP API。

下载地址: https://www.shfe.com.cn/sfit/
路径通常为: 首页 -> 相关下载 -> CTP相关 -> CTP API (看穿式监管版本)
推荐版本: v6.6.9 (当前主流) 或 v6.3.19_P1 (稳定版)

你需要将以下文件放入当前目录 (hft_metacog_hybrid/ctp_api):

1. 头文件 (.h) [从 include 文件夹中复制]:
   - ThostFtdcMdApi.h
   - ThostFtdcTraderApi.h
   - ThostFtdcUserApiDataType.h
   - ThostFtdcUserApiStruct.h

2. 库文件 (.lib) [从 win64 文件夹中复制]:
   - thostmduserapi_se.lib
   - thosttraderapi_se.lib

3. 运行时动态库 (.dll) [从 win64 文件夹中复制]:
   *注意：请将 .dll 文件复制到 fast_layer 目录 (与 hft_engine.exe 同级)*
   - thostmduserapi_se.dll
   - thosttraderapi_se.dll

特别说明:
- 官方 SimNow 环境仅在【交易日】的【交易时间】开放。
- 非交易时间连接可能会失败或无数据。