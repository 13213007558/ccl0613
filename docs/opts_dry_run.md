
# Opts Dry-Run

## Overview

YOLOX uses a positional `opts` mechanism to override experiment fields from the
command line. For example:

```shell
python tools/train.py -n yolox-s -d 8 -b 64 --fp16 max_epoch 100 basic_lr_per_img 0.001
```

Because **unknown keys are silently ignored** and **type conversions happen
implicitly**, it is easy to introduce typos or unexpected behaviour without
realising it.

The `--dry-run` flag lets you preview exactly what `merge()` would do **before**
any training, evaluation, or export actually starts.

## Usage

Append `--dry-run` to any of `train.py`, `eval.py`, `export_onnx.py`, or
`export_torchscript.py`:

```shell
python tools/train.py -n yolox-s -b 64 --dry-run \
    max_epoch 100 \
    input_size 416,416 \
    ema False \
    typo_key 42
```

The script prints a table and exits without launching training:

```
╒═════════════════╤═══════════════════════╤═══════════════════════╤══════════════════════╕
│ Field           │ Old value             │ New value             │ Conversion           │
╞═════════════════╪═══════════════════════╪═══════════════════════╪══════════════════════╡
│ max_epoch       │ 300 (int)             │ 100 (int)             │ str -> int           │
├─────────────────┼───────────────────────┼───────────────────────┼──────────────────────┤
│ input_size      │ (640, 640) (tuple)    │ [416, 416] (list)     │ str -> tuple[int]    │
├─────────────────┼───────────────────────┼───────────────────────┼──────────────────────┤
│ ema             │ True (bool)           │ False (bool)          │ str -> bool          │
╘═════════════════╧═══════════════════════╧═══════════════════════╧══════════════════════╛

WARNING  - opts dry-run - IGNORED keys (not an Exp attribute): typo_key
```

## What it reports

| Category   | Description                                                        |
|------------|--------------------------------------------------------------------|
| **applied**| Each field that would be changed, with old/new values and types.   |
| **ignored**| Keys that are **not** an `Exp` attribute (likely typos).           |
| **warnings**| Risky conversions, e.g. a `None` default where no type info exists.|

## Programmatic use

`explain_opts` is a method on every `BaseExp` instance and returns a structured
dict, so you can also use it in custom scripts or notebooks:

```python
from yolox.exp import get_exp

exp = get_exp(exp_file=None, exp_name="yolox-s")
report = exp.explain_opts(["max_epoch", "100", "bad_key", "1"], verbose=False)

print(report["ignored"])   # ["bad_key"]
for entry in report["applied"]:
    print(f"{entry['field']}: {entry['old']} -> {entry['new']}")
```
