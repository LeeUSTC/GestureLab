# 基于目标检测的手势操控

**基于 YOLO26 与时空轨迹分析的自适应手势交互系统**

本项目研究如何将摄像头连续输出的手部检测框转换为稳定的交互指令。YOLO26m 识别张掌、V 手势和握拳。控制器利用手形变化、运动方向、停留时间及双掌相对位置，完成指针定位、单击、滚动、图片缩放与平移、演示翻页和三维场景控制。

## 结果与验证

| 实验 | 样本与条件 | 主要结果 | 数据 |
|---|---|---|---|
| 单手目标检测 | HaGRIDv2 独立测试集，2,000 张 | mAP50 为 99.67%，mAP50–95 为 88.78% | [检测指标](results/test_metrics.json) |
| 图像扰动 | 验证集 2,000 张，四种配对输入 | 原图漏检 1 个，水平模糊后漏检 9 个 | [扰动实验](results/robustness.json) |
| 双手检测 | 验证集合成图，100 对双掌与 100 对混合手势 | 双掌同时匹配 98 对，混合手势误判为双掌 0 对 | [配对实验](results/pair_metrics.json) |
| 单击事件 | 同一开发录像的 8 个握拳窗口 | 逐帧输出 234 次，上升沿与状态机各 8 次。状态机确认时间中位数为 177 ms | [事件计数](results/click_metrics.json) |
| 平移与倍率耦合 | 80 条合成平移轨迹，成对消融 | 倍率极差中位数由 7.93% 降至 0。同步平移与缩放时可能抑制有意的变焦 | [消融结果](results/pan_metrics.json) |

在仓库根目录执行以下命令。第一条仅依赖 Python 3.11 标准库，复算汇总指标，并重新生成 88 条双手轨迹和 400 条翻页轨迹。第二条在 Windows 环境下执行控制逻辑与界面测试，需安装 Pillow 并具备 Tk 支持。

```powershell
python -m evaluation.verify
python -m unittest discover -s tests -t . -v
```

汇总校验不重新运行神经网络。模型评估、训练与回放的输入条件见[实验复现说明](docs/reproduction.md)。单帧检测精度、合成轨迹结果和单人开发录像的统计量分别报告。

## 实时演示

使用 Windows、支持 CUDA 的 NVIDIA 显卡及摄像头。按[环境与权重配置](docs/reproduction.md#环境与权重)安装依赖，将三类手势检测权重放在仓库根目录并命名为 `best.pt`，或向启动脚本传入 `--weights` 指定路径。一次启动一个模式。

| 启动命令 | 功能 | 观察要点 |
|---|---|---|
| `.\scripts\start.cmd` | 校准、定位、单击与滚动 | K 开始五点校准，Enter 保存。空格启用模拟后先移开双手约半秒，张掌移动，停稳握拳单击，V 手势上下滚动 |
| `.\scripts\zoom.cmd` | 双手图片控制 | 双掌稳定 0.4 秒后，改变间距缩放，同向移动平移 |
| `.\scripts\slides.cmd` | 演示翻页 | 单掌居中停稳，向左越线进入下一页，向右返回上一页。每次翻页后回中 |
| `.\scripts\saturn.cmd` | 三维观测台 | 单掌旋转，握拳切换星环扫描，双掌缩放与平移，V 手势微调倍率 |

空格用于启用或暂停，Esc 退出。鼠标模式默认模拟，F8 仅在练习画布内启用系统鼠标。演示模式默认使用内置页面，外部 PowerPoint 放映需显式连接。直接打开 [saturn.html](gesturelab/assets/saturn.html) 可离线查看鼠标交互场景，摄像头控制需通过启动脚本运行。

## 仓库结构

| 目录 | 内容 |
|---|---|
| [gesturelab/](gesturelab/) | 检测与界面、指令状态机、校准、双手控制、轨迹判别和三维渲染 |
| [training/](training/) | 数据采样、标注转换、完整性审核、训练与增强 |
| [evaluation/](evaluation/) | 检测评估、图像扰动、轨迹回放、合成对照与结果校验 |
| [results/](results/) | [逐轮训练记录](results/training_metrics.csv)及实验统计 |
| [tests/](tests/) | 单元测试和模式切换测试 |
| [scripts/](scripts/) | Windows 启动入口及训练日志监测 |
| [docs/](docs/) | 数据划分、复现步骤、评估口径与适用条件 |

## 数据与实现来源

采用 [HaGRIDv2 数据与标注](https://github.com/hukenovs/hagrid)，使用时遵循[数据许可](https://github.com/hukenovs/hagrid/blob/master/license/en_us.pdf)。复用 [Ultralytics YOLO26](https://docs.ultralytics.com/models/yolo26/) 网络、COCO 预训练权重、训练器和推理接口，适用条款见 [Ultralytics 许可说明](https://www.ultralytics.com/license)。项目扩展训练预处理与验证器，实现数据抽取、时序控制、交互界面、场景渲染及评估程序。星环标注参考 [NASA Saturn Facts](https://science.nasa.gov/saturn/facts/)。

仓库提供源码、测试和汇总数据。数据集、模型权重、个人录像及原始操作轨迹不随仓库分发。
