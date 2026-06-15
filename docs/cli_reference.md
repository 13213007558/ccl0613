<!--
  AUTO-GENERATED FILE — DO NOT EDIT BY HAND

  Regenerate with:
      python tools/generate_cli_docs.py

  Verify (CI-friendly, no GPU needed):
      python tools/generate_cli_docs.py --check
-->

# CLI Reference

This page documents every command-line argument accepted by the YOLOX tool
scripts.  The tables are **auto-generated** from the ``argparse`` definitions
in each script's ``make_parser()`` function, so they always reflect the
current source code.

All scripts share a common workflow:

1. Specify the experiment config with ``-f <exp_file>`` **or** ``-n <model_name>``.
2. Provide a checkpoint via ``-c <ckpt_path>`` (except for ``train.py`` which
   can train from scratch).
3. Append ``key=value`` pairs at the end to override any experiment config
   field on the fly.

---


## Contents

1. [Training](#training)
2. [Evaluation](#evaluation)
3. [Demo](#demo)
4. [Export ONNX](#export-onnx)
5. [Export TorchScript](#export-torchscript)

---

## Training (``tools/train.py``)

Train a YOLOX model with distributed / multi-node support.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| ``opts`` | list | - | Modify config options using the command-line |
| ``-expn``, ``--experiment-name`` | ``str`` | - |  |
| ``-n``, ``--name`` | ``str`` | - | model name |
| ``--dist-backend`` | ``str`` | ``nccl`` | distributed backend |
| ``--dist-url`` | ``str`` | - | url used to set up distributed training |
| ``-b``, ``--batch-size`` | ``int`` | ``64`` | batch size |
| ``-d``, ``--devices`` | ``int`` | - | device for training |
| ``-f``, ``--exp_file`` | ``str`` | - | plz input your experiment description file |
| ``--resume`` | flag | ``False`` | resume training |
| ``-c``, ``--ckpt`` | ``str`` | - | checkpoint file |
| ``-e``, ``--start_epoch`` | ``int`` | - | resume training start epoch |
| ``--num_machines`` | ``int`` | ``1`` | num of node for training |
| ``--machine_rank`` | ``int`` | ``0`` | node rank for multi-node training |
| ``--fp16`` | flag | ``False`` | Adopting mix precision training. |
| ``--cache`` | ``str`` | - | Caching imgs to ram/disk for fast training. (nargs=?; const=``ram``) |
| ``-o``, ``--occupy`` | flag | ``False`` | occupy GPU memory first for training. |
| ``-l``, ``--logger`` | ``str`` | ``tensorboard`` | Logger to be used for metrics. Implemented loggers include `tensorboard`, `mlflow` and `wandb`. |

> **Tip:** trailing ``opts`` arguments allow overriding any experiment config field, e.g. ``max_epoch=300 data_num_workers=8``.

## Evaluation (``tools/eval.py``)

Evaluate a trained YOLOX model on COCO or custom dataset.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| ``opts`` | list | - | Modify config options using the command-line |
| ``-expn``, ``--experiment-name`` | ``str`` | - |  |
| ``-n``, ``--name`` | ``str`` | - | model name |
| ``--dist-backend`` | ``str`` | ``nccl`` | distributed backend |
| ``--dist-url`` | ``str`` | - | url used to set up distributed training |
| ``-b``, ``--batch-size`` | ``int`` | ``64`` | batch size |
| ``-d``, ``--devices`` | ``int`` | - | device for training |
| ``--num_machines`` | ``int`` | ``1`` | num of node for training |
| ``--machine_rank`` | ``int`` | ``0`` | node rank for multi-node training |
| ``-f``, ``--exp_file`` | ``str`` | - | please input your experiment description file |
| ``-c``, ``--ckpt`` | ``str`` | - | ckpt for eval |
| ``--conf`` | ``float`` | - | test conf |
| ``--nms`` | ``float`` | - | test nms threshold |
| ``--tsize`` | ``int`` | - | test img size |
| ``--seed`` | ``int`` | - | eval seed |
| ``--fp16`` | flag | ``False`` | Adopting mix precision evaluating. |
| ``--fuse`` | flag | ``False`` | Fuse conv and bn for testing. |
| ``--trt`` | flag | ``False`` | Using TensorRT model for testing. |
| ``--legacy`` | flag | ``False`` | To be compatible with older versions |
| ``--test`` | flag | ``False`` | Evaluating on test-dev set. |
| ``--speed`` | flag | ``False`` | speed test only. |

> **Tip:** trailing ``opts`` arguments allow overriding any experiment config field, e.g. ``max_epoch=300 data_num_workers=8``.

## Demo (``tools/demo.py``)

Run YOLOX inference on images, video files, or a webcam stream.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| ``demo`` | ``str`` | ``image`` | demo type, eg. image, video and webcam |
| ``-expn``, ``--experiment-name`` | ``str`` | - |  |
| ``-n``, ``--name`` | ``str`` | - | model name |
| ``--path`` | ``str`` | ``./assets/dog.jpg`` | path to images or video |
| ``--camid`` | ``int`` | ``0`` | webcam demo camera id |
| ``--save_result`` | flag | ``False`` | whether to save the inference result of image/video |
| ``-f``, ``--exp_file`` | ``str`` | - | please input your experiment description file |
| ``-c``, ``--ckpt`` | ``str`` | - | ckpt for eval |
| ``--device`` | ``str`` | ``cpu`` | device to run our model, can either be cpu or gpu |
| ``--conf`` | ``float`` | ``0.3`` | test conf |
| ``--nms`` | ``float`` | ``0.3`` | test nms threshold |
| ``--tsize`` | ``int`` | - | test img size |
| ``--fp16`` | flag | ``False`` | Adopting mix precision evaluating. |
| ``--legacy`` | flag | ``False`` | To be compatible with older versions |
| ``--fuse`` | flag | ``False`` | Fuse conv and bn for testing. |
| ``--trt`` | flag | ``False`` | Using TensorRT model for testing. |

## Export ONNX (``tools/export_onnx.py``)

Export a trained YOLOX model to ONNX format for deployment.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| ``opts`` | list | - | Modify config options using the command-line |
| ``--output-name`` | ``str`` | ``yolox.onnx`` | output name of models |
| ``--input`` | ``str`` | ``images`` | input node name of onnx model |
| ``--output`` | ``str`` | ``output`` | output node name of onnx model |
| ``-o``, ``--opset`` | ``int`` | ``11`` | onnx opset version |
| ``--batch-size`` | ``int`` | ``1`` | batch size |
| ``--dynamic`` | flag | ``False`` | whether the input shape should be dynamic or not |
| ``--no-onnxsim`` | flag | ``False`` | use onnxsim or not |
| ``-f``, ``--exp_file`` | ``str`` | - | experiment description file |
| ``-expn``, ``--experiment-name`` | ``str`` | - |  |
| ``-n``, ``--name`` | ``str`` | - | model name |
| ``-c``, ``--ckpt`` | ``str`` | - | ckpt path |
| ``--decode_in_inference`` | flag | ``False`` | decode in inference or not |

> **Tip:** trailing ``opts`` arguments allow overriding any experiment config field, e.g. ``max_epoch=300 data_num_workers=8``.

## Export TorchScript (``tools/export_torchscript.py``)

Export a trained YOLOX model to TorchScript format.

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| ``opts`` | list | - | Modify config options using the command-line |
| ``--output-name`` | ``str`` | ``yolox.torchscript.pt`` | output name of models |
| ``--batch-size`` | ``int`` | ``1`` | batch size |
| ``-f``, ``--exp_file`` | ``str`` | - | experiment description file |
| ``-expn``, ``--experiment-name`` | ``str`` | - |  |
| ``-n``, ``--name`` | ``str`` | - | model name |
| ``-c``, ``--ckpt`` | ``str`` | - | ckpt path |
| ``--decode_in_inference`` | flag | ``False`` | decode in inference or not |

> **Tip:** trailing ``opts`` arguments allow overriding any experiment config field, e.g. ``max_epoch=300 data_num_workers=8``.
