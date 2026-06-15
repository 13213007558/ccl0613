# TorchScript Export

YOLOX 支持通过 `torch.jit.trace` 将模型导出为 TorchScript 格式，方便在 C++ (LibTorch)、移动端等环境中部署。

## Quick Start

使用 `-n` 指定模型名称，`-c` 指定训练产出的 checkpoint 路径：

```shell
python tools/export_torchscript.py -n yolox-s -c /path/to/yolox_s.pth
```

也可以使用 `-f` 直接指定实验配置文件：

```shell
python tools/export_torchscript.py -f exps/default/yolox_s.py -c /path/to/yolox_s.pth
```

导出完成后，默认在当前目录生成 `yolox.torchscript.pt`。

## 参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `-n, --name` | `None` | 模型名称，如 `yolox-s`、`yolox-m`、`yolox-l`、`yolox-x`。与 `-f` 二选一 |
| `-f, --exp_file` | `None` | 实验配置 Python 文件路径。与 `-n` 二选一 |
| `-c, --ckpt` | `None` | checkpoint 文件路径（见下方默认路径说明） |
| `--output-name` | `yolox.torchscript.pt` | 导出文件名称 |
| `--batch-size` | `1` | trace 时使用的 batch size |
| `--decode_in_inference` | `False` | 是否在模型 forward 内执行 anchor 解码（详见下文） |
| `-expn, --experiment-name` | `None` | 实验名称，用于定位默认 checkpoint 路径 |

### 默认 Checkpoint 路径

当 `-c / --ckpt` 未指定时，工具会按以下规则自动查找 checkpoint：

```
{output_dir}/{experiment_name}/best_ckpt.pth
```

其中：
- `output_dir` 默认为 `./YOLOX_outputs`（定义在 `yolox/exp/base_exp.py`）
- `experiment_name` 由 `-expn` 指定，若未指定则取实验配置中的 `exp_name`（例如 `yolox-s` 对应 `yolox_s`）

因此，对于 `-n yolox-s`，默认路径为：

```
./YOLOX_outputs/yolox_s/best_ckpt.pth
```

这通常是 YOLOX 训练脚本 `tools/train.py` 保存的最优 checkpoint 位置。如果你是从 GitHub 下载预训练权重，请通过 `-c` 显式指定路径。

## `--decode_in_inference` 详解

该参数控制导出模型在推理时是否对检测头输出执行 **anchor 解码**（`decode_outputs`），直接影响输出格式。

### `--decode_in_inference`（默认行为，不加此 flag 时为 False）

**不添加** `--decode_in_inference` 时，`model.head.decode_in_inference = False`，模型 forward 跳过解码步骤，输出为原始拼接张量：

- 形状：`[batch, n_anchors_all, 5 + num_classes]`
- 内容：`[raw_x, raw_y, raw_w, raw_h, obj_conf, cls_conf_0, ...]`
- 其中 `(raw_x, raw_y)` 是相对于网格的偏移，`(raw_w, raw_h)` 是未经 `exp()` 缩放的值

这种模式适合部署目标（如 TensorRT、自定义 C++ 推理引擎）自行实现高效的解码和后处理逻辑。

### 添加 `--decode_in_inference`

添加此 flag 后，`model.head.decode_in_inference = True`，模型 forward 内部会调用 `decode_outputs()`：

- 形状：`[batch, n_anchors_all, 5 + num_classes]`
- 内容：`[x_center, y_center, width, height, obj_conf, cls_conf_0, ...]`
- 其中坐标已经是像素空间的绝对值：`(grid + offset) * stride`，宽高经过 `exp() * stride` 缩放

这种模式可以直接将输出送入 NMS 后处理，使用更简单。

> **注意**：默认不加 `--decode_in_inference` 时 `decode_in_inference` 为 False（由 `argparse` 的 `action="store_true"` 决定）。这与训练代码中 `YOLOXHead.__init__` 的默认值 `True` 不同，导出时以命令行参数为准。

## 与 ONNX 导出的差异

| 对比项 | TorchScript (`export_torchscript.py`) | ONNX (`export_onnx.py`) |
|--------|---------------------------------------|-------------------------|
| 导出方式 | `torch.jit.trace` | `torch.onnx._export` |
| 默认输出文件 | `yolox.torchscript.pt` | `yolox.onnx` |
| SiLU 激活替换 | 不需要（PyTorch 原生支持 `nn.SiLU`） | 需要（`replace_module(nn.SiLU, SiLU)` 以确保跨框架兼容性） |
| 动态 batch | 不支持（trace 固定输入形状） | 支持（`--dynamic` 开启 dynamic axes） |
| 模型简化 | 无 | 可选 `onnxsim`（默认启用，`--no-onnxsim` 关闭） |
| Opset 版本 | 不适用 | `--opset`（默认 11） |
| 输入/输出节点名 | 不适用 | `--input` / `--output`（默认 `images` / `output`） |
| 适用部署目标 | LibTorch (C++)、PyTorch Mobile、TorchServe | ONNXRuntime、TensorRT、OpenVINO、ncnn、MNN 等 |

### 选择建议

- **LibTorch / C++ 部署**：使用 TorchScript，无需额外依赖
- **TensorRT / ONNXRuntime / 跨框架部署**：使用 ONNX，生态更广泛
- 如果部署目标同时支持两种格式，TorchScript 导出流程更简单（无 onnxsim 依赖），但注意 trace 固定了输入分辨率

## 在 C++ 中加载导出模型

```cpp
#include <torch/script.h>

torch::jit::script::Module module = torch::jit::load("yolox.torchscript.pt");
module.eval();

torch::Tensor input = torch::randn({1, 3, 640, 640});
torch::Tensor output = module.forward({input}).toTensor();
```
