#!/usr/bin/env python3
# Copyright (c) Megvii Inc. All rights reserved.

import ast
import pprint
from abc import ABCMeta, abstractmethod
from typing import Dict, List, Tuple
from tabulate import tabulate

import torch
from torch.nn import Module

from yolox.utils import LRScheduler


class BaseExp(metaclass=ABCMeta):
    """Basic class for any experiment."""

    def __init__(self):
        self.seed = None
        self.output_dir = "./YOLOX_outputs"
        self.print_interval = 100
        self.eval_interval = 10
        self.dataset = None

    @abstractmethod
    def get_model(self) -> Module:
        pass

    @abstractmethod
    def get_dataset(self, cache: bool = False, cache_type: str = "ram"):
        pass

    @abstractmethod
    def get_data_loader(
        self, batch_size: int, is_distributed: bool
    ) -> Dict[str, torch.utils.data.DataLoader]:
        pass

    @abstractmethod
    def get_optimizer(self, batch_size: int) -> torch.optim.Optimizer:
        pass

    @abstractmethod
    def get_lr_scheduler(
        self, lr: float, iters_per_epoch: int, **kwargs
    ) -> LRScheduler:
        pass

    @abstractmethod
    def get_evaluator(self):
        pass

    @abstractmethod
    def eval(self, model, evaluator, weights):
        pass

    def __repr__(self):
        table_header = ["keys", "values"]
        exp_table = [
            (str(k), pprint.pformat(v))
            for k, v in vars(self).items()
            if not k.startswith("_")
        ]
        return tabulate(exp_table, headers=table_header, tablefmt="fancy_grid")

    def merge(self, cfg_list, dry_run=False):
        """Override Exp attributes from a flat ``[key, value, key, value, ...]`` list.

        With ``dry_run=True`` nothing is mutated: a table is printed showing which
        fields would change, how each value is type-converted, and which inputs are
        invalid (unknown keys or values that cannot be converted). The list of
        per-pair resolutions is returned in both modes.
        """
        assert len(cfg_list) % 2 == 0, f"length must be even, check value here: {cfg_list}"
        resolutions = [
            self._resolve_opt(k, v)
            for k, v in zip(cfg_list[0::2], cfg_list[1::2])
        ]
        if dry_run:
            self._print_opts_dry_run(resolutions)
            return resolutions

        for info in resolutions:
            # only update value with same key
            if info["status"] == "ignored":
                continue
            if info["status"] == "error":
                # preserve historical behavior: surface the coercion failure
                raise info["exc"]
            setattr(self, info["key"], info["new_value"])
        return resolutions

    def _resolve_opt(self, k, v):
        """Resolve a single ``key value`` override without mutating ``self``.

        Returns a dict describing what :meth:`merge` would do for this pair, so the
        exact same logic powers both the real update and the ``dry_run`` preview.
        ``status`` is one of ``"ok"`` (would be applied), ``"ignored"`` (unknown key,
        skipped) or ``"error"`` (value could not be converted). This never raises;
        any coercion error is captured in the ``"error"``/``"exc"`` fields.
        """
        info = {
            "key": k,
            "raw": v,
            "exists": hasattr(self, k),
            "old_value": None,
            "old_type": "-",
            "new_value": None,
            "new_type": "-",
            "conversion": "-",
            "status": "ignored",
            "error": "",
            "exc": None,
        }
        if not info["exists"]:
            info["error"] = "unknown key (not an Exp attribute)"
            return info

        src_value = getattr(self, k)
        src_type = type(src_value)
        info["old_value"] = src_value
        info["old_type"] = src_type.__name__
        try:
            new_v = v
            conversion = "str (verbatim)"

            # pre-process input if source type is list or tuple
            if isinstance(src_value, (List, Tuple)):
                new_v = [t.strip() for t in v.strip("[]()").split(",")]
                conversion = "split by ','"

                # find type of items from the existing value
                if len(src_value) > 0:
                    src_item_type = type(src_value[0])
                    new_v = [src_item_type(t) for t in new_v]
                    conversion = f"{src_type.__name__} of {src_item_type.__name__}"

            if src_value is not None and src_type != type(new_v):
                try:
                    new_v = src_type(new_v)
                    conversion = f"{src_type.__name__}(...)"
                except Exception:
                    new_v = ast.literal_eval(new_v)
                    conversion = "ast.literal_eval(...)"

            info["new_value"] = new_v
            info["new_type"] = type(new_v).__name__
            info["conversion"] = conversion
            info["status"] = "ok"
        except Exception as e:
            info["status"] = "error"
            info["error"] = f"{type(e).__name__}: {e}"
            info["exc"] = e
        return info

    def _print_opts_dry_run(self, resolutions):
        """Print a human-readable preview of an ``opts`` override (no changes applied)."""
        n_ok = sum(1 for i in resolutions if i["status"] == "ok")
        n_ignored = sum(1 for i in resolutions if i["status"] == "ignored")
        n_error = sum(1 for i in resolutions if i["status"] == "error")

        print(
            f"\n[opts dry-run] {n_ok} change(s), {n_ignored} ignored, "
            f"{n_error} invalid -- no changes were applied."
        )
        if not resolutions:
            print("No opts were provided.")
            return

        status_label = {"ok": "OK", "ignored": "IGNORED", "error": "ERROR"}
        rows = []
        for info in resolutions:
            if info["exists"]:
                old_repr = "{} ({})".format(
                    pprint.pformat(info["old_value"], width=40, compact=True),
                    info["old_type"],
                )
            else:
                old_repr = "-"
            if info["status"] == "ok":
                new_repr = "{} ({})".format(
                    pprint.pformat(info["new_value"], width=40, compact=True),
                    info["new_type"],
                )
                note = "" if info["old_value"] != info["new_value"] else "no change"
            else:
                new_repr = "-"
                note = info["error"]
            rows.append([
                status_label[info["status"]],
                info["key"],
                old_repr,
                new_repr,
                info["conversion"],
                note,
            ])

        headers = ["status", "key", "from (type)", "to (type)", "conversion", "note"]
        print(tabulate(rows, headers=headers, tablefmt="fancy_grid"))
