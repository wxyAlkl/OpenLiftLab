# V2.0 平台基准与复现

[方法和全部参数](../docs/RESEARCH.md)　[实验协议](PROTOCOL.md)　[离线交互报告](https://github.com/wxyAlkl/OpenLiftLab/releases/download/v2.0.1/OpenLiftLab-V2-Report.html)

## 独立验证

本页记录评分标准的校准和验证。基准仅包含六种内置算法。使用外部算法的实验请单独保存，便于追溯参评集合和版本。

六种内置策略在 152 批验证名单上均完成全部运送。表内均值和分差先逐批计算，再按场景和楼宇规模加权。分差为本策略相对顺向集选，区间为分层配对重采样的 95% 百分位区间。

| 策略 | 总分 | 分差 | 分差区间 | 平均候梯 / s | 最慢 5% / s | Wh/人公里 |
|---|---:|---:|---:|---:|---:|---:|
| 高峰增援 | 54.25 | +1.91 | [1.80, 2.03] | 16.43 | 42.69 | 600.38 |
| 顺向集选 | 52.34 | 0.00 | 参照 | 18.24 | 48.56 | 599.86 |
| 先到先服务 | 41.98 | −10.36 | [−10.94, −9.70] | 24.43 | 69.56 | 675.86 |
| 短时合乘 | 41.74 | −10.60 | [−11.24, −9.93] | 25.09 | 70.43 | 661.74 |
| 软分区 | 41.50 | −10.84 | [−11.43, −10.18] | 24.75 | 70.37 | 680.46 |
| 最近空梯 | 41.31 | −11.03 | [−11.71, −10.30] | 25.98 | 102.62 | 618.69 |

高峰增援平均候梯缩短，但单位电耗略增，与顺向集选同处默认三目标 Pareto 前沿。152 批中，37 批得分更高，6 批更低，109 批绝对分差不足 0.01。五波突发的配对分差为 +10.67，区间 [10.42, 10.92]，其他多种客流接近持平。调整权重混合、曲线斜率、计时口径时前两名保持不变，其余名次会交换。

## 文件与核对

2.0.1 将协议中外部对照的称呼统一为“第三方插件”，并将默认报告限定为平台基准。实验设计、数据划分、评分参数和六种策略的测量值均未改动。[首次采样前的协议快照](https://github.com/wxyAlkl/OpenLiftLab/blob/84b972482a5a1cf49a9cbce33066df09da68b919/study/PROTOCOL.md)保留在原提交中。

| 内容 | 位置 |
|---|---|
| 180 批校准的原始指标 | [fit.jsonl](fit.jsonl) |
| 冻结参数、相关矩阵、校准摘要 | [model.json](model.json) |
| 300 次校准重抽区间 | [stability.json](stability.json) |
| 152 批独立验证 | [test.jsonl](test.jsonl) |
| 3984 条主实验工况记录 | [measurements.csv](measurements.csv) |
| 总榜、场景、规模和敏感性 | [validation.json](validation.json) |
| 仪表板数据 | [dashboard.json](dashboard.json) |

JSONL 每行对应一批，包含种子、设备、输入编号和全部策略的两种工况。CSV 的 score、points_* 和 front 在同一策略的两行工况记录中重复，应每批每策略只取一次。arm_score 和各测量值按工况独立。原始输入未在文件中保存，可由种子和指定版本的数据源重新生成。

### 离线重算已保存指标

从仓库根目录执行。以下步骤不访问网络，刷新相应汇总文件。拟合只读取校准数据，不读取验证成绩选择参数。

```shell
python -B tools/stability_v2.py
python -B tools/validate_v2.py
python -B tools/dashboard_v2.py
python -B -m unittest discover -s tests
```

### 从头复跑

使用新目录。取样程序默认拒绝覆盖已有日志，中断后可用 `--resume` 从上一个完整批次继续。S16 可联网读取，或用 `--data-dir local` 指向两份固定版本的工作簿。计时指标与硬件有关，重新采样时摘要会改变。若只比较固定标准下的新算法，请直接使用 `python -m openlift research --suite`，无需重新拟合。

```shell
python -B tools/collect_v2.py fit --jobs 7 --out output/study
python -B tools/calibrate_v2.py --dir output/study
python -B tools/collect_v2.py test --jobs 7 --out output/study
python -B tools/stability_v2.py --dir output/study
python -B tools/validate_v2.py --dir output/study
python -B tools/dashboard_v2.py --dir output/study --out output/study/report.html
```
