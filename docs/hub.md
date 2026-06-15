# Loading YOLOX from Torch Hub

YOLOX provides a [`hubconf.py`](../hubconf.py) entry, so every released model can
be loaded with a single `torch.hub.load` call without cloning this repository.

> The dependencies, entrypoint table and examples below are generated from
> `hubconf.py` by `tools/gen_hub_doc.py`. After changing the hub entrypoints, run
> `python tools/gen_hub_doc.py` to refresh this page, and
> `python tools/gen_hub_doc.py --check` to verify it is in sync.

<!-- BEGIN AUTO-GENERATED HUB ENTRYPOINTS -->

**Dependencies:** `torch`

Entrypoints published in `hubconf.py` (imported from `yolox.models`):

| Entrypoint | Signature |
| --- | --- |
| `yolox_tiny` | `yolox_tiny(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_nano` | `yolox_nano(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_s` | `yolox_s(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_m` | `yolox_m(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_l` | `yolox_l(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_x` | `yolox_x(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolov3` | `yolov3(pretrained: bool = True, num_classes: int = 80, device: str = None) -> nn.Module` |
| `yolox_custom` | `yolox_custom(ckpt_path: str = None, exp_path: str = None, device: str = None) -> nn.Module` |

Load a released model (weights are downloaded on the first call):

```python
import torch

# downloads the released checkpoint on first use
model = torch.hub.load("Megvii-BaseDetection/YOLOX", "yolox_s")

# build the architecture only, without downloading any checkpoint
model = torch.hub.load("Megvii-BaseDetection/YOLOX", "yolox_s", pretrained=False)
```

Load your own model trained from a custom `Exp` file:

```python
import torch

model = torch.hub.load(
    "Megvii-BaseDetection/YOLOX", "yolox_custom",
    exp_path="your_exp.py", ckpt_path="your_ckpt.pth",
)
```

<!-- END AUTO-GENERATED HUB ENTRYPOINTS -->
