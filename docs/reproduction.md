# 实验复现说明

## 环境与权重

实验环境为 Windows、Python 3.11.15、RTX 5060 Laptop GPU、PyTorch 2.11.0+cu128、torchvision 0.26.0、Ultralytics 8.4.236。以下命令从仓库根目录运行，假定当前 Python 已包含 tkinter。PowerPoint 联动另需安装桌面版 PowerPoint 与 pywin32，三维视图需要 WebGL 2。

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
& $py -m pip install -r requirements.txt
& $py -m evaluation.verify
& $py -m unittest discover -s tests -t . -v
```

两类权重的用途如下。可使用 `Get-FileHash -Algorithm SHA256` 核对。

| 文件 | 用途 | SHA-256 |
|---|---|---|
| [yolo26m.pt](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26m.pt) | COCO 初始化 | `401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7` |
| best.pt | 本实验三类手势权重 | `68c785fbfcc8a1e5bf7532f889ec2726e00fa3fce5f723a34a52250a80bd3e3a` |

训练结果的哈希标识本次实验文件。即便设置相同随机种子，重新训练仍可能因硬件、算子与数据版本而产生差异。启动脚本优先使用仓库的 .venv，其次为 GESTURELAB_PYTHON 指定的解释器或当前环境中的 python。

## 数据与训练

[采样程序](../training/fetch.py)读取官方图像分包与 HaGRIDv2 标注。对每组候选按字符串 42 与图像 ID 拼接后的 SHA-256 排序，保留官方划分并排除跨集合用户。按[排除清单](../training/duplicate_ids.txt)过滤重复项。图像等比例缩至长边不超过 960 像素，按质量系数 92 保存为 JPEG。中心坐标和宽高相对图像尺寸归一化。非指令图不含三个目标类别的有效框。

| 集合 | palm | peace | fist | no_gesture | like | two_up | 参与者 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 训练 | 5000 | 5000 | 5000 | 1200 | 900 | 900 | 6896 |
| 验证 | 500 | 500 | 500 | 150 | 175 | 175 | 482 |
| 测试 | 500 | 500 | 500 | 400 | 50 | 50 | 935 |

采样需要网络及支持 HTTP Range 的官方分包，保留 20 GiB 数据盘空闲空间。审核检查图像、标签、图像 ID、用户划分与 JPEG 哈希。训练命令在通过审核后启动 20 轮训练，初始化权重须预先准备。已有完整数据时可跳过采样。

```powershell
$data = "./data"
& $py -m training.fetch --root $data --mode full --workers 6
& $py -m training.pipeline --root $data --audit-only
& $py -m training.pipeline --root $data --weights ./yolo26m.pt
```

首次运行时权重通常输出至 `runs/full_camera/weights/best.pt`，重复运行时使用框架实际生成的目录。训练器配置见 [train.py](../training/train.py)。消融自定义增强可直接调用 `python -m training.train --mode full --root ./data --weights ./yolo26m.pt --epochs 20 --batch 4 --workers 2`。此项为复现实验设计，未报告未完成训练的数值。

## 评估

```powershell
$weights = "./runs/full_camera/weights/best.pt"
New-Item -ItemType Directory -Force runs/recheck | Out-Null
& $py -m evaluation.evaluate --root $data --weights $weights --report runs/recheck/test.json
& $py -m evaluation.probe_pairs --root $data --weights $weights --report runs/recheck/pairs.json
& $py -m evaluation.robustness --root $data --weights $weights --report runs/recheck/robustness.json
& $py -m evaluation.pan_ablation
& $py -m evaluation.evaluate_swipe
& $py -m gesturelab.practice --weights $weights --bench 20
```

- **独立测试。** AP 由框架在候选置信度 0.001 下计算。工作点计数使用置信度至少 0.65、同类且 IoU 至少 0.50 的一对一匹配。每张正图只有一个真实框。负图出现至少一个强检测即计为一张误检图。
- **图像扰动。** 每张验证图与其暗化、噪声、水平模糊版本组成同批输入。按图像 ID 派生噪声种子。统计原先命中而后漏检及相反方向的样本数。该实验检验固定权重的敏感性，不能估计训练增强的独立贡献。
- **双手合成。** 从验证集选取不同参与者的两幅图，置于 1280 × 720 画布两侧。要求恰有两个强预测框，且从左至右类别、位置均匹配。合成图不包含真实手部交叉。
- **平移消融。** 两条路径只改变是否启用平移倍率锁定，合成输入覆盖平移、缩放及同步操作。记录相对初始倍率的峰谷差和图像中心净位移。公开脚本可重建合成对照。
- **实时吞吐。** 隐藏窗口基准需要摄像头。计时从读取第一幅处理帧开始，读帧至界面更新的时间不含曝光、屏幕扫描与人体动作持续时间。

## 交互录像的统计边界

点击实验使用一段开发录像的 1,963 帧。检测表字段为 frame、t（秒）、label、conf、x、y、w、h（416 × 234 预览框中心与尺寸）和 count。用 [compare_clicks.py](../evaluation/compare_clicks.py) 比较逐帧直接触发、上升沿触发和完整控制器。首次高置信握拳帧后 1.8 秒为匹配窗口，前两条路径首帧响应按定义为零。检测表来自叠框后的小窗，结果不表示独立操作准确率。

双手开发轨迹可通过 `scripts\zoom-trace.cmd` 记录，按 JSON Lines 保存时间、检测框和控制状态。平移实验的 `--trace` 选项使用特定录制场次的已标记时间段。更换录像须重新标注片段与动作起点。公开统计可复核事件计数、延迟中位数和倍率极差，私人片段无法从仓库逐帧还原。
