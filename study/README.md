# V2.0 结果与复现

[方法和全部参数](../docs/RESEARCH.md)　[实验协议](PROTOCOL.md)　[离线交互报告](https://github.com/wxyAlkl/OpenLiftLab/releases/download/v2.0.0/OpenLiftLab-V2-Report.html)

## 独立验证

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

## 三梯外部对照

两个 [MPC 插件](https://github.com/wxyAlkl/LiftLab-Peak-Research/tree/v1.1.0) 未参与校准。在 48 批三梯十层合成客流和 8 批三梯九层 S16 分布重建上，使用相同的设备和输入编号再跑 224 次。插件通过独立子进程运行，时间开销包含通信。还原表中八个策略的 [896 条工况记录](external/matched.csv) 时，672 条内置策略记录复用自主验证。不要把它们再累计到回放次数中。

| 策略 | 综合分 | 平均候梯 / s | 最慢 5% / s | Wh/人公里 |
|---|---:|---:|---:|---:|
| 高峰 MPC | 58.64 | 14.18 | 40.04 | 552.64 |
| 论文 MPC | 57.03 | 15.26 | 43.95 | 551.66 |
| 高峰增援 | 54.20 | 16.99 | 42.90 | 570.29 |
| 顺向集选 | 52.49 | 18.13 | 46.82 | 569.71 |

高峰 MPC 相对论文 MPC 高 1.61 分，区间 [1.27, 1.93]。二者在该候选集共同组成三目标前沿。五波突发的差值为 +10.37，区间 [10.02, 10.71]。S16 上差值仅约 +0.003，区间 [−0.051, 0.068]。不能断言高峰规则在所有场景有收益。

## 文件与核对

| 内容 | 位置 |
|---|---|
| 180 批校准的原始指标 | [fit.jsonl](fit.jsonl) |
| 冻结参数、相关矩阵、校准摘要 | [model.json](model.json) |
| 300 次校准重抽区间 | [stability.json](stability.json) |
| 152 批独立验证 | [test.jsonl](test.jsonl) |
| 3984 条主实验工况记录 | [measurements.csv](measurements.csv) |
| 总榜、场景、规模和敏感性 | [validation.json](validation.json) |
| 两个三梯插件的 224 次追加回放 | [external/plugins.jsonl](external/plugins.jsonl) |
| 八策略复核汇总 | [external/plugin_summary.json](external/plugin_summary.json) |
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

### 复跑扩展

确认配套研究仓库的插件代码可信并使用 v1.1.0。从本仓库根目录运行。脚本按输入编号验证 56 组已发布样本，再把新插件测量与原有内置策略配对。下列命令默认不修改已归档结果。

```shell
python -B tools/third_party_v2.py --jobs 4 --research ../LiftLab-Peak-Research --out output/three-car
```
