# OpenLiftLab 2.0 电梯算法实验平台

用 Python 或自己的本地程序编写控制器，在同一套仿真中做单梯验收、群控调试和完整客流评分。无需博途、WinCC、EET 或实体 PLC。控制端只使用 Python 标准库，浏览器使用随包提供的 Three.js。

[Windows 免安装包](https://github.com/wxyAlkl/OpenLiftLab/releases/download/v2.0.0/OpenLiftLab-Windows-x64.zip)　[交互报告 HTML](https://github.com/wxyAlkl/OpenLiftLab/releases/download/v2.0.0/OpenLiftLab-V2-Report.html)　[控制器 API](docs/API.md)　[V2 方法](docs/RESEARCH.md)　[实验数据与复现](study/README.md)　[配套论文与 MPC 插件](https://github.com/wxyAlkl/LiftLab-Peak-Research)

## V2.0 科研评测

Windows 解压后双击 `Run-Research.cmd`，打开 [本机科研页](http://127.0.0.1:8775/research.html)。其他系统可运行 `python -m openlift serve --research-page --port 8775 --open`。普通实验台顶部也有“科研 V2”入口。下载离线交互报告后可直接浏览已发布的验证结果，无需安装或运行本地服务。

![独立验证结果与三目标 Pareto 前沿](docs/research.png)

1. 在“独立验证”中对比 6 种策略，切换场景、楼宇规模和目标，点选图中的算法或排名查看得分来源。主试验涵盖 332 批名单、3,984 次回放。校准与验证使用互不重叠的种子。
2. “三梯扩展”在相同的 56 批三梯输入中另测两款未参与拟合的 MPC。高峰 MPC 得 58.64 分，原 MPC 得 57.03 分，均在默认三目标前沿。更多数据见[实验结果](study/README.md)。
3. “新建算法对照”可调整设备参数、上传逐人 CSV，或按 S16 调查分布重建。每种策略运行正常与首梯停用 60 秒两个工况，可下载逐人、逐项和时延数据。选用单批只是诊断，完整排名请运行固定套件。
4. V2 的 100 分是相对刻度，顺向集选通常接近 52.5 分。[V1.0 评分](docs/SCORING.md) 继续使用原 `score` 命令和网页“评分 V1”，两版不可横比。需要原始二进制可下载 [v1.0.0](https://github.com/wxyAlkl/OpenLiftLab/releases/tag/v1.0.0)。

在根目录用以下命令运行 V2。默认比较全部六种内置策略，注册插件时还会加入 custom。报告写入指定目录，单批含逐人明细，多批含分层区间、敏感性和逐批测量。自定义程序只应来自可信来源。

```shell
python -m openlift research --scene pulse --count 120 --duration 360 --seed 210400 --out output/pulse
python -m openlift research --scene mixed --cars 5 --floors 18 --repeat 8 --policies nearest,relay,zone --out output/repeated
python -m openlift research --csv examples/trips.csv --plugin examples/my_controller.py --policies collective,relay,custom --axes wait,energy --out output/compare
python -m openlift research --suite --out output/full
python -m openlift research --suite --suite-cars 3 --plugin ../LiftLab-Peak-Research/openlift_peak.py --policies collective,custom --out output/three
```

`--suite` 按已登记的 152 批验证输入重新计算，包含 S16 时需要联网读取固定调查资料，或另传 `--data-dir local` 提供原始文件。按三梯筛选时仅运行 56 批。默认 V2 结果写入 `output/research`。单批可以指定任意两个或更多不同的指标作为前沿维度。指标键为 wait、ride、p95、cvar、excess、energy、deadhead、clear、p99_ms、recovery。

![三梯十层实时实验界面](docs/lab.png)

## 开始第一轮实验

**Windows**　下载上方发行包并解压到空目录，双击 `OpenLiftLab.exe`。保留控制台，访问 [本地实验台](http://127.0.0.1:8771/)。要加载自己的算法，先改 `examples/my_controller.py`，再双击 `Run-My-Controller.cmd`。它在 8773 端口启动独立实例。程序未签名，源码和构建方法见下文。

**从源码运行**　使用 Python 3.10 或更新版本。在仓库根目录运行命令，Windows、Linux、macOS 均可使用源码版。若系统将 Python 3 命名为 python3，请相应替换。

```shell
python -m openlift serve --open
python -m openlift serve --port 8773 --plugin examples/my_controller.py --open
```

两个命令各自启动一个前台服务。只需运行其中一条。按 Ctrl+C 停止。若只想用命令行，下文的测试和评分均独立运行。

1. **单梯验收** 选择控制器并运行 8 项测试，展开每项查看到站与门机时序。点“进入单梯调试”可手动添加呼叫、乘客和故障，暂停后逐步执行，导出 50 ms 的单梯信号。
2. **群控实验** 填写电梯数量、楼层数量、载重、速度、层高、加速度、门机时间和起始层。点“应用并重开实验”。可切换井道、层站、随梯或二维监控。点击三维厅门旁的箭头会登记外呼。“添加乘客”才会产生乘客。
3. **评分 V1** 选择同一楼宇的逐人 CSV、S16 调查分布重建或合成客流，点“开始独立评分”。程序分别跑完顺向集选和参评算法，输出 V1 成绩。点“本轮评分”则使用当前实验中包含人工添加乘客的名单。临时按键、检修和故障不复制到评分环节。
4. **复核** 下载 ZIP，核对两版的逐人候梯、乘梯、能耗、时序和原始名单。同一份名单可重复导入其他控制器。成绩仅适合同一场景和设备条件下的比较。

## 换成自己的算法

复制 [Python 群控示例](examples/my_controller.py) 或 [单梯示例](examples/single_controller.py)，修改 `decide(frame)`。控制器只看得到当前可观察状态，不会收到未到乘客名单或未上梯者的目的层。下面的例子使用两个独立的控制器进程完成测试与评分。

```shell
python -m openlift test --plugin examples/single_controller.py --floors 12 --out output/one
python -m openlift score --plugin examples/my_controller.py --csv examples/trips.csv --out output/custom
python -m openlift score --cars 5 --floors 24 --scene day --count 600 --policy relay --out output/day
```

也可以用 `--program` 指定会读写 JSON Lines 的本地程序，见 [C++ 示例](examples/dispatch.cpp)。Windows 免安装版可用 `OpenLiftLab.exe` 替换上述 `python -m openlift`。自定义程序由用户在命令行显式注册，网页不执行上传的源代码。**请只运行可信的代码。子进程与当前用户具有相同的系统权限。**

## 实验边界

- 网页提供 1–128 部梯、2–500 层、每批最多 20,000 人。命令行没有固定梯数或层数上限，受本机内存、算力和试验时长约束。
- 三维监控最多同时显示 12 部梯、60 层、240 个梯层组合。超过任何一项或缺少 WebGL 2 时使用二维监控，调度与评分逻辑不变。三维模型按统一层高示意，真实仿真高度读数由配置决定。
- 内置最近空梯、顺向集选、高峰增援、手动控制。高峰增援是便于教学的启发式方法。研究论文的 MPC、固定参数和原始试验在独立的[研究仓库](https://github.com/wxyAlkl/LiftLab-Peak-Research)中。
- 除可选的 S16 数据读取外，核心实验可离线运行。导入真实日志前请移除身份信息，使用相对秒数。样例 CSV 为手写用例。S16 来源于 [NUS S16 调查](https://github.com/jerome-neo/LiftSim/tree/1297f2509b554994b77f12ca68a7f8a336fcc063/back-end/src/data)，以实测分布进行随机重建，原始工作簿未随项目发布。
- 实验只在本地运行。多个浏览器标签共享同一服务的现场和最近一次成绩，请在下次评分前保存报告。服务端只监听 127.0.0.1。该项目用于教学仿真，没有实机驱动接口，也不提供任何比赛官方评分。

## 测试与构建

```shell
python -B -m unittest discover -s tests
node tests/animation.mjs
```

第二行仅用于三维插值测试，需要 Node.js 22.7 或更高版本。生成 Windows 版时另需 PyInstaller 6，在 Windows x64 上用干净的构建目录运行 `python tools/build_windows.py`。该步骤生成 `dist/v2.0.0/OpenLiftLab-Windows-x64.zip`。

原始代码采用 [MIT 许可](LICENSE)。Three.js r169 按其 [MIT 许可](web/vendor/THREE-LICENSE.txt) 随包发布。第三方数据的权利归原作者所有。
