## YOLOX-ONNXRuntime in Python

This doc introduces how to convert your pytorch model into onnx, and how to run an onnxruntime demo to verify your convertion.

### Step1: Install onnxruntime

run the following command to install onnxruntime:
```shell
pip install onnxruntime
```

### Step2: Get ONNX models

Users might download our pre-generated ONNX models or convert their own models to ONNX.

#### Download ONNX models.

| Model | Parameters | GFLOPs | Test Size | mAP | Weights |
|:------| :----: | :----: | :---: | :---: | :---: |
|  YOLOX-Nano |  0.91M  | 1.08 | 416x416 | 25.8 |[github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx) |
|  YOLOX-Tiny | 5.06M     | 6.45 | 416x416 |32.8 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx) |
|  YOLOX-S | 9.0M | 26.8 | 640x640 |40.5 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx) |
|  YOLOX-M | 25.3M | 73.8 | 640x640 |47.2 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_m.onnx) |
|  YOLOX-L | 54.2M | 155.6 | 640x640 |50.1 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_l.onnx) |
|  YOLOX-Darknet53| 63.72M | 185.3 | 640x640 |48.0 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_darknet.onnx) |
|  YOLOX-X | 99.1M | 281.9 | 640x640 |51.5 | [github](https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_x.onnx) |

#### Convert Your Model to ONNX

First, you should move to <YOLOX_HOME> by:
```shell
cd <YOLOX_HOME>
```
Then, you can:

1. Convert a standard YOLOX model by -n:
```shell
python3 tools/export_onnx.py --output-name yolox_s.onnx -n yolox-s -c yolox_s.pth
```
Notes:
* -n: specify a model name. The model name must be one of the [yolox-s,m,l,x and yolox-nano, yolox-tiny, yolov3]
* -c: the model you have trained
* -o: opset version, default 11. **However, if you will further convert your onnx model to [OpenVINO](https://github.com/Megvii-BaseDetection/YOLOX/demo/OpenVINO/), please specify the opset version to 10.**
* --no-onnxsim: disable onnxsim
* --dynamic: enable dynamic batch axis
* --decode_in_inference: bake anchor decode into the ONNX graph
* --check: print a configuration report and exit without exporting
* --dry-run: export with random weights (no checkpoint needed) for pipeline validation
* To customize an input shape for onnx model,  modify the following code in tools/export.py:

    ```python
    dummy_input = torch.randn(1, 3, exp.test_size[0], exp.test_size[1])
    ```

1. Convert a standard YOLOX model by -f. When using -f, the above command is equivalent to:

```shell
python3 tools/export_onnx.py --output-name yolox_s.onnx -f exps/default/yolox_s.py -c yolox_s.pth
```

3. To convert your customized model, please use -f:

```shell
python3 tools/export_onnx.py --output-name your_yolox.onnx -f exps/your_dir/your_yolox.py -c your_yolox.pth
```

### Configuration Self-Check

Before exporting, you can verify your configuration with `--check`:

```shell
# Quick config review
python3 tools/export_onnx.py -n yolox-s --check

# Review with dynamic batch and custom opset
python3 tools/export_onnx.py -n yolox-s --check --dynamic --opset 13

# Or use the standalone check tool
python3 tools/onnx_export_check.py -n yolox-s --dynamic --decode_in_inference
```

This prints a report including:
* All export parameters (opset, batch, dynamic, decode mode, etc.)
* Derived info (input/output shape, anchor count)
* Diagnostic warnings for common misconfigurations
* The matching ONNXRuntime inference command

### Export Without Real Weights (Dry Run)

Use `--dry-run` to verify the full export pipeline without a trained checkpoint:

```shell
# Basic dry-run
python3 tools/export_onnx.py -n yolox-s --dry-run --output-name /tmp/yolox_s.onnx

# Dry-run with decode baked in
python3 tools/export_onnx.py -n yolox-s --dry-run --decode_in_inference --output-name /tmp/yolox_s_decode.onnx
```

This will:
1. Initialize the model with random weights (no `-c` needed)
2. Export to ONNX and run `onnx.checker.check_model`
3. Run a dummy inference through ONNXRuntime and print the output shape

Useful for CI pipelines, environment setup verification, and testing export flags.

### Decode Mode & ONNXRuntime

The `--decode_in_inference` flag controls whether anchor decode is baked into the ONNX graph:

| Export Flag | ONNX Output | ONNXRuntime Post-processing |
|:---|:---|:---|
| `--decode_in_inference` **not set** (default) | Raw predictions `[batch, n_anchors, 85]` | Must call `demo_postprocess()` (default demo does this) |
| `--decode_in_inference` **set** | Decoded predictions `[batch, n_anchors, 85]` (xywh in pixel coords) | Must **NOT** call `demo_postprocess()` — use `--decode_in_inference` in `onnx_inference.py` |

Matching ONNXRuntime commands:

```shell
# For models exported WITHOUT --decode_in_inference (default):
python3 onnx_inference.py -m yolox_s.onnx -i test.jpg -s 0.3 --input_shape 640,640

# For models exported WITH --decode_in_inference:
python3 onnx_inference.py -m yolox_s_decode.onnx -i test.jpg -s 0.3 --input_shape 640,640 --decode_in_inference
```

> **Warning**: Calling `demo_postprocess()` on an already-decoded model will double-decode and produce garbage bounding boxes.

### Common Pitfalls

| Symptom | Cause | Fix |
|:---|:---|:---|
| Bounding boxes are scattered/garbage | Called `demo_postprocess()` on a model exported with `--decode_in_inference` | Add `--decode_in_inference` to `onnx_inference.py` |
| ORT error: "Invalid feed shape" | Input shape mismatch between export and inference | Ensure `--input_shape` matches `exp.test_size` |
| ORT error with dynamic batch | Used `--dynamic` but fixed batch in ORT input | ORT auto-handles dynamic; check your custom code |
| Export fails with onnxsim error | onnxsim version incompatible with opset | Try `--no-onnxsim` or upgrade onnxsim |
| OpenVINO conversion fails | Opset version too high | Use `-o 10` for OpenVINO |

### Step3: ONNXRuntime Demo

Step1.
```shell
cd <YOLOX_HOME>/demo/ONNXRuntime
```

Step2.
```shell
python3 onnx_inference.py -m <ONNX_MODEL_PATH> -i <IMAGE_PATH> -o <OUTPUT_DIR> -s 0.3 --input_shape 640,640
```
Notes:
* -m: your converted onnx model
* -i: input_image
* -s: score threshold for visualization.
* --input_shape: should be consistent with the shape you used for onnx convertion.
* --decode_in_inference: set this if the model was exported with `--decode_in_inference`.
