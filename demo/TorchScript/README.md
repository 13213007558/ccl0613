## YOLOX-TorchScript in Python

This doc introduces how to convert your PyTorch model into a TorchScript model with
[`tools/export_torchscript.py`](../../tools/export_torchscript.py), and how to run a
lightweight check to verify the conversion. A TorchScript model is a serialized,
Python-free representation of the network that can be loaded with `torch.jit.load`
and run anywhere LibTorch/PyTorch is available (C++ runtime, mobile, server inference, etc.).

### Step1: Convert your model to TorchScript

First, move to `<YOLOX_HOME>`:
```shell
cd <YOLOX_HOME>
```

1. Convert a standard YOLOX model by `-n`:
```shell
python3 tools/export_torchscript.py --output-name yolox_s.torchscript.pt -n yolox-s -c yolox_s.pth
```

2. The above command is equivalent to using `-f`:
```shell
python3 tools/export_torchscript.py --output-name yolox_s.torchscript.pt -f exps/default/yolox_s.py -c yolox_s.pth
```

3. To convert your customized model, use `-f` with your experiment file:
```shell
python3 tools/export_torchscript.py --output-name your_yolox.torchscript.pt -f exps/your_dir/your_yolox.py -c your_yolox.pth
```

Notes:
* `--output-name`: output file path. **Default: `yolox.torchscript.pt`** (written to the current working directory).
* `-n`: model name, one of `[yolox-s, yolox-m, yolox-l, yolox-x, yolox-nano, yolox-tiny, yolov3]`.
* `-f`: experiment description file (use this for customized models). Provide either `-n` or `-f`.
* `-c`: checkpoint to export. **If omitted, it defaults to `./YOLOX_outputs/<experiment-name>/best_ckpt.pth`** (i.e. `<exp.output_dir>/<experiment-name>/best_ckpt.pth`), where `<experiment-name>` falls back to the exp's name when `-expn` is not given.
* `--batch-size`: batch size baked into the trace. Default `1`. The model is traced with a dummy input of shape `[batch_size, 3, test_h, test_w]`, where `test_h, test_w` come from `exp.test_size` (640×640 for the standard models, 416×416 for nano/tiny).
* `--decode_in_inference`: see below. Off by default.
* trailing `opts`: override any exp config from the command line, e.g. `... test_size "(416,416)"`.

The script traces the model with `torch.jit.trace` and saves it via `mod.save(...)`. There is no
external dependency beyond PyTorch itself.

### Step2: Understand `--decode_in_inference`

This flag controls `model.head.decode_in_inference` on the detection head before tracing:

* **Without `--decode_in_inference` (default):** the exported model returns the **raw** head
  output, a tensor of shape `[batch, n_anchors, 5 + num_classes]`. The box predictions are still
  grid-relative and need to be decoded by your downstream code. This matches what the C++ deploy
  pipelines (TensorRT/ONNX demos) expect, since they decode in their own post-processing.
* **With `--decode_in_inference`:** the box-decoding step (`decode_outputs`) is baked into the
  traced graph. The exported model then returns boxes already mapped to input-image pixel space
  (`cx, cy, w, h` per anchor), ready to be fed straight into NMS in pure PyTorch.

Important: this flag changes the **values** of the output, **not** its shape. Both modes produce a
tensor of shape `[batch, n_anchors, 5 + num_classes]` (e.g. `[1, 8400, 85]` for a 640×640 COCO
model), so the output shape alone cannot tell you which mode was used.

### Step3: Verify the exported model

A quick sanity check is to load the saved `.pt` and run a single forward pass on a dummy input,
confirming it loads and produces an output of the expected shape:

```python
import torch

# Load the TorchScript model exported in Step1.
model = torch.jit.load("yolox_s.torchscript.pt")
model.eval()

# Input shape must match the test_size used at export time.
# 640x640 for the standard models; 416x416 for yolox-nano / yolox-tiny.
dummy = torch.randn(1, 3, 640, 640)

with torch.no_grad():
    out = model(dummy)

print(type(out), out.shape)
# Expected: torch.Tensor torch.Size([1, 8400, 85])  for a 640x640 COCO model
```

Where the numbers come from:
* `8400` = number of anchors = `(640/8)^2 + (640/16)^2 + (640/32)^2` = `6400 + 1600 + 400`.
  For a 416×416 model (nano/tiny) this is `3549` = `52^2 + 26^2 + 13^2`.
* `85` = `5 + num_classes` = `4` box coords + `1` objectness + `80` COCO classes. For a custom
  dataset, replace `80` with your own `num_classes`.

If the model loads, runs without error, and the output shape matches the expectation above, the
export succeeded. (As noted in Step2, use the *values* — not the shape — to confirm whether
decoding was baked in.)

### Differences from the ONNX export

Both [`export_torchscript.py`](../../tools/export_torchscript.py) and
[`export_onnx.py`](../../tools/export_onnx.py) share the same checkpoint-loading logic, the same
`-n / -f / -c / -expn / --batch-size / --decode_in_inference / opts` arguments, and the same default
checkpoint path. The main differences are:

| | TorchScript (`export_torchscript.py`) | ONNX (`export_onnx.py`) |
|---|---|---|
| Export API | `torch.jit.trace(model, dummy)` + `mod.save(...)` | `torch.onnx._export(...)` |
| Default output name | `yolox.torchscript.pt` | `yolox.onnx` |
| Activation handling | keeps `nn.SiLU` as-is | replaces `nn.SiLU` with a custom `SiLU` (`replace_module`) for op compatibility |
| Post-processing | none | runs onnx-simplifier on the graph (unless `--no-onnxsim`) |
| Graph I/O names | n/a (traced module) | configurable via `--input` / `--output` |
| Dynamic batch axis | fixed (traced at `--batch-size`) | optional via `--dynamic` |
| Opset version | n/a | `-o / --opset` (default `11`; use `10` for OpenVINO) |
| Extra dependencies | none beyond PyTorch | `onnx`, `onnxsim` (for simplification) |
| Runtime to load | PyTorch / LibTorch (`torch.jit.load`) | onnxruntime / TensorRT / OpenVINO / etc. |

In short: use **TorchScript** when you want a self-contained PyTorch/LibTorch artifact with no extra
runtime; use **ONNX** when you need to target a cross-framework runtime such as ONNXRuntime,
TensorRT, or OpenVINO. See [demo/ONNXRuntime](../ONNXRuntime) for the ONNX flow.
