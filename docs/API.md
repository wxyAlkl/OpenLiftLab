# 控制器接口 v1

## 运行方式

```shell
python -m openlift serve --plugin examples/my_controller.py --open
python -m openlift test --plugin examples/single_controller.py --out output/test
python -m openlift score --plugin examples/my_controller.py --scene pulse --count 200 --seed 25 --out output/score
```

一次启动可接入一个外部控制器，网页里显示为“我的算法”。内置算法可同时选用。开始新实验、重置、运行单梯各项验收、执行独立评分时均创建新进程。状态可保存在 `Controller` 对象里，算法的随机数需要自行固定种子。插件脚本既可提供顶层 `decide(frame)` 函数，也可定义带同名方法、无参数构造的 `Controller` 类。

每 50 ms 更新物理状态。有任务时每 250 ms 复查，客流到达、按键、到站、开关门等事件会在下个步长前提前请求决策。所有梯已闲置且没有请求时不调用控制器，离线评分可直接跳到下一位乘客出现的时间，仍累计待机电耗。以输入的仿真时刻为准，避免依赖系统时钟。

## 输入

每次传递独立字典。初始楼层从 1 开始，方向 −1 为下行，0 表示无偏好，1 为上行。下面为一梯六层的示意输入。

```json
{
  "time": 0.0,
  "building": {"cars":1,"floors":6,"capacity":800,"speed":2.5,"height":3.42,"accel":1.2,"dwell":2.2,"door_time":0.85,"start":1},
  "cars":[{"id":1,"floor":1,"pos":1.0,"speed":0.0,"direction":0,"goal":0,"pickup":0,"phase":"idle","door":0.0,"locked":true,"level":true,"available":true,"held":false,"capacity":800,"count":0,"kg":0,"inside":[],"alarm":"","status":"待机","stops":0,"delivered":0,"meters":0,"wh":0,"light":true,"dwell":0.0,"transfer_time":0.0}],
  "calls":[{"floor":4,"direction":-1,"count":2,"first_kg":68,"age":0.0}]
}
```

| 字段 | 含义 |
|---|---|
| time | 从本次试验开始算起的秒数 |
| building | 梯数、层数、单梯额定 kg、额定 m/s、层高 m、加减速度 m/s²、停留和门机单程秒数、起始层。各梯使用相同参数 |
| floor / pos | 最近楼层和连续层坐标。平层应检查 level |
| phase | idle 静止关门、run 运行、opening 开门、open 全开、closing 关门 |
| speed / direction / goal | 有符号 m/s、运行或最近服务方向、目标层。没有运动目标时 goal 为 0 |
| pickup | 到站后要接的外呼方向。0 表示无指定方向 |
| door / locked / level | 门开度 0–1、锁闭和平层信号 |
| dwell / transfer_time | 距自动关门时间和不可提前结束的上下客时间，单位秒 |
| available / held / alarm | 是否可用、保持开门、故障代码。beam、lock、overload、service 分别为光幕、门锁、超载和检修 |
| inside / count / kg | 已登记内选、在梯人数及实际模拟载重。超载故障单独用 alarm 标志，载重字段不伪造人数 |
| calls | 每个楼层每个方向一条队列。count 为 0 可表示纯按键。first_kg 是队首重量，age 是队首已等秒数 |
| stops / delivered / meters / wh | 单梯累计停车、送达、里程和估算电耗 |

## 输出

每次返回动作数组。没有新动作返回 `[]`，同一轮每部梯最多一条，其他梯保留既有运动。目标层和梯号是整数，禁止发送未定义字段。

| 示例 | 效果 |
|---|---|
| `[{"car":1,"target":4,"direction":-1}]` | 默认 go，到四层自动开门，接下行队列。direction 指乘客方向，与轿厢去四层的运动方向可不同 |
| `[{"car":1,"action":"park","target":4}]` | 到四层平层，不自动开门。适合自行设计停站逻辑 |
| `[{"car":1,"action":"open"}]` | 平层时开门或解除保持。未指定接客方向时从本层最早登记的方向接客 |
| `[{"car":1,"action":"hold"}]` | 保持开门，暂时不参与自动接客 |
| `[{"car":1,"action":"close"}]` | 全开且无故障时请求关门。不能跳过上下客时间 |

途中只允许改到行进方向内、原目标之前且保留制动距离的楼层。到达指定层全开后，先下后上，按队首逐人核对载重，不跳过暂时装不下的人。空按钮也需正确响应。若收到非法动作，实验停止并记录原因。可在手动模式中注入故障，运动中的故障注入会被拒绝。

## 其他语言与调试

`--program` 后指定可执行文件路径，输入输出均为 UTF-8 JSON Lines。每次读一行，写一行数组并刷新，不输出提示符。调试信息走 stderr。每次响应默认最多 2 秒，首帧至少留出 8 秒启动时间，可用 `--timeout` 调整，响应上限 1 MiB。协议进程隔离用于限制错误扩散，不提供恶意代码沙箱。请自行审阅第三方控制器，避免把本地服务暴露到公网。

[C++17 示例](../examples/dispatch.cpp) 使用 [nlohmann/json](https://github.com/nlohmann/json) 单头文件。假设头文件放在 include/nlohmann/json.hpp，可在 Windows 使用以下命令。

```shell
g++ -std=c++17 -I include examples/dispatch.cpp -o dispatch.exe
python -m openlift score --program ./dispatch.exe --scene mixed --floors 12 --cars 4 --count 85
```

Rust、Go 等也可按相同协议实现。Python 免安装版仅包含程序运行所需模块，若算法需第三方 Python 包，建议从有这些包的 Python 解释器启动源码版。

## 单梯验收

8 个用例分别验证内选与平层、上行载客、下行返程、中途追加内选、关门中光幕遮挡、门锁故障恢复、超载联锁恢复及满载分批运送。固定 1 梯 1 层起始，其余参数取界面配置。用例要求轿厢实际到站开门并完成服务。保护用例还检查恢复前禁止运行，分批用例检查顶层至少到达两次。测试结果保留每项前 120 个状态转换。单梯实时调试允许另外导出最近 60,000 帧 CSV。
