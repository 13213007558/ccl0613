# Check Custom Data

Before launching a (possibly long) training run, you can verify that your custom
`Dataset` and `Exp` actually satisfy every interface YOLOX relies on for
**training**, **evaluation** and **caching**. The helper
[`tools/check_custom_dataset.py`](../tools/check_custom_dataset.py) exercises the
exact code paths the real pipelines use — `MosaicDetection`, `TrainTransform` /
`ValTransform`, the `DataLoader` collate, the evaluator construction and the
`CacheDataset.read_img` contract — but only on **one sample / one batch**, so it
runs in seconds and **does not require a full training run**.

It is the fastest way to turn the vague "did I implement the dataset correctly?"
question into a concrete pass/fail checklist.

## 0. Before you start

- Read [Training on custom data](./train_custom_data.md) and, if you plan to use
  `--cache`, [Cache custom data](./cache.md) first.
- Install YOLOX (`pip install -v -e .`) so `import yolox` works from anywhere, or
  run the tool with `PYTHONPATH=.` from the repo root.

## 1. Run the checker

```bash
# Point it at your Exp file (same -f / -n as tools/train.py and tools/eval.py)
python tools/check_custom_dataset.py -f exps/example/custom/yolox_s.py

# ...or a built-in exp by name
python tools/check_custom_dataset.py -n yolox-s

# Override Exp fields on the fly (e.g. dataset location / class count)
python tools/check_custom_dataset.py -f /path/to/your_exp.py data_dir datasets/mydata num_classes 3

# Also build a REAL cache of the whole dataset and read it back
python tools/check_custom_dataset.py -f /path/to/your_exp.py --cache ram
python tools/check_custom_dataset.py -f /path/to/your_exp.py --cache disk
```

Useful flags:

| Flag | Meaning |
| --- | --- |
| `-f` / `-n` | Exp file path / built-in exp name (exactly like `tools/train.py`). |
| `--cache {ram,disk}` | In addition to the interface checks, build a real cache over the **whole** dataset and read it back. Off by default so the tool stays cheap. |
| `--samples N` | How many dataset indices to probe per check (default `4`). |
| `--skip exp,train,eval,cache` | Skip whole sections, e.g. `--skip cache`. |
| `opts ...` | Trailing `key value` pairs forwarded to `exp.merge(...)`. |

## 2. Reading the output

Each check prints one of:

- `[PASS]` — the interface is satisfied.
- `[FAIL]` — a hard problem that will break training/eval/caching. The message
  tells you which method/return value is wrong.
- `[WARN]` — likely a mistake but not fatal (e.g. a `num_classes` mismatch, or a
  plain `Dataset` that cannot be cached).
- `[SKIP]` — a check that could not run because a prerequisite was unavailable
  (e.g. the dataset failed to construct) or was gated behind a flag.

The process **exits `1` if there is any `FAIL`** and `0` otherwise (warnings do
not fail the run), so you can wire it into CI.

A healthy run on a COCO-format custom dataset looks like:

```
==== Exp configuration ====
  [PASS] exp.num_classes is set: num_classes=2
  [PASS] input_size multiple of 32: input_size=(320, 320)
  [PASS] get_model() builds with num_classes: model builds, head.num_classes=2

==== Training dataset interface ====
  [PASS] get_dataset(cache=False) constructs: COCODataset
  [PASS] pull_item() returns (img, labels, img_info, img_id): pull_item ok on idx [0, 1, 2, 3, 5]
  [PASS] load_anno() returns (N,5) labels: load_anno ok
  [PASS] MosaicDetection getitem (mosaic + close-mosaic): ...
  [PASS] get_data_loader yields one collated batch: imgs=(2, 3, 320, 320), targets=(2, 120, 5)

==== Evaluation dataset & evaluator interface ====
  [PASS] get_evaluator() constructs: COCOEvaluator
  [PASS] evaluator <-> dataset back-references: COCO evaluator: dataset.coco present
  ...

==== Caching interface ====
  [PASS] dataset inherits CacheDataset: dataset subclasses CacheDataset
  [PASS] read_img honors use_cache kwarg (@cache_read_img): ...

==== Summary ====
  [PASS] 24  [FAIL] 0  [WARN] 0  [SKIP] 0
  Overall: PASSED
```

## 3. The interface checklist

The checks are derived directly from the reference
[`COCODataset`](../yolox/data/datasets/coco.py),
[`VOCDetection`](../yolox/data/datasets/voc.py) and
[`CacheDataset`](../yolox/data/datasets/datasets_wrapper.py) implementations.
If you implement the items below, your dataset will pass.

### Training (consumed by `MosaicDetection` and the training `DataLoader`)

- `__len__(self) -> int` — number of images (`> 0`).
- `input_dim` property returning a length-2 `(w, h)`. You get this for free by
  calling `super().__init__(input_dimension=img_size)` from
  `Dataset` / `CacheDataset`.
- `pull_item(self, index) -> (img, labels, img_info, img_id)`:
  - `img`: `np.ndarray`, `HxWx3`, **`uint8`** (an unnormalized cv2/BGR image).
  - `labels`: `np.ndarray` of shape `(N, 5)` as `[x1, y1, x2, y2, class]` in
    **pixel xyxy**. Class ids must be in `[0, num_classes)`.
  - `img_info`: `(height, width)` of the original image.
  - `img_id`: any scalar id (only used at evaluation time).
- `load_anno(self, index) -> np.ndarray` of shape `(N, 5)` — required by the
  MixUp augmentation, which samples annotations independently of `pull_item`.
- `__getitem__` decorated with `@Dataset.mosaic_getitem` and returning
  `(img, target, img_info, img_id)`. The decorator lets the sampler pass a
  `(enable_mosaic, index)` tuple; with `TrainTransform` the `target` becomes a
  `(max_labels, 5)` array of `[class, cx, cy, w, h]`.

> `get_data_loader` / `get_eval_loader` are already implemented in
> [`yolox_base.py`](../yolox/exp/yolox_base.py) and normally need no changes.

### Evaluation (consumed by the evaluator)

- `__getitem__` returns the same 4-tuple; with `ValTransform` the `img` is a
  `CxHxW float32` array. `img_info` and `img_id` are read by the evaluator.
- `class_ids`: a list mapping model class index → dataset category id. Its length
  should equal `num_classes`.
- Depending on the evaluator your `Exp.get_evaluator` returns:
  - **COCOEvaluator** reads `dataset.coco` (a `pycocotools` `COCO` object) in
    `evaluate_prediction()`.
  - **VOCEvaluator** calls `dataset.evaluate_detections(all_boxes, output_dir)`.
  - A custom evaluator may read whatever you expose — the checker only verifies
    it constructs and has an `evaluate(...)` method, and prints an `[INFO]` note.

### Caching (only if you want `--cache`)

- The dataset must subclass
  [`CacheDataset`](../yolox/data/datasets/datasets_wrapper.py). A plain `Dataset`
  trains and evaluates fine but **cannot be cached** (the checker emits a
  `[WARN]` and `--cache` is ignored).
- Its `__init__` must call
  `super().__init__(input_dimension, num_imgs, data_dir, cache_dir_name, path_filename, cache, cache_type)`.
- Implement `read_img(self, index)` decorated with `@cache_read_img(use_cache=True)`.
  The decorator adds the `use_cache` keyword that `cache_images()` /
  `cal_cache_occupy()` call as `read_img(index, use_cache=False)`; it must return
  a non-empty `np.ndarray`. Put fixed, repetitive post-processing (e.g. resize)
  here so it is done once at cache time.
- For `cache_type="disk"` you additionally need `data_dir`, `cache_dir_name` and
  a `path_filename` list (one relative path per image, `len == num_imgs`).

### Exp

- Inherit from `yolox.exp.Exp` ([`yolox_base.py`](../yolox/exp/yolox_base.py)) and
  set `num_classes`, `depth`, `width`, and `input_size` / `test_size` (multiples
  of 32).
- Override `get_dataset(cache, cache_type)`, `get_eval_dataset(**kwargs)` and
  `get_evaluator(batch_size, is_distributed, testdev, legacy)` to return your
  custom objects. See [`exps/example/custom`](../exps/example/custom) and the
  [VOC example](../exps/example/yolox_voc/yolox_voc_s.py).

## 4. Common findings

- **`pull_item` img is not `uint8`** — you normalized/transposed too early. Keep
  `pull_item`/`read_img` returning the raw `uint8` image; let `TrainTransform` /
  `ValTransform` do the normalization.
- **`load_anno` missing** — MixUp will crash mid-training. Add it (it can simply
  return `self.annotations[index][0]`).
- **class index `>= num_classes`** — your label ids are 1-based or `num_classes`
  is wrong. The model head is sized by `num_classes`, so this corrupts training.
- **`--cache` ignored** — your dataset does not inherit `CacheDataset`, or
  `read_img` is not decorated with `@cache_read_img`.
