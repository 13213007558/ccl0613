#!/usr/bin/env python3
# Copyright (c) Megvii Inc. All rights reserved.

import ast
import pprint
from abc import ABCMeta, abstractmethod
from typing import Dict, List, Tuple
from loguru import logger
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

    @staticmethod
    def _coerce_value(src_value, raw_v):
        """Coerce *raw_v* (a string from the CLI) to match *src_value*'s type.

        Returns ``(coerced_value, conversion_note)`` where *conversion_note* is
        a short human-readable string describing what happened (empty when the
        value was kept as-is).
        """
        src_type = type(src_value)

        # --- list / tuple ------------------------------------------------
        if isinstance(src_value, (List, Tuple)):
            stripped = raw_v.strip("[]()")
            parts = [t.strip() for t in stripped.split(",")]
            if len(src_value) > 0:
                src_item_type = type(src_value[0])
                try:
                    parts = [src_item_type(t) for t in parts]
                except (ValueError, TypeError):
                    parts = [ast.literal_eval(t) for t in parts]
            container_name = type(src_value).__name__
            note = f"str -> {container_name}[{type(src_value[0]).__name__}]" if src_value else "str -> list"
            return parts, note

        # --- None (no type info) -----------------------------------------
        if src_value is None:
            try:
                v = ast.literal_eval(raw_v)
            except (ValueError, SyntaxError):
                v = raw_v
            return v, f"None source, kept as {type(v).__name__}"

        # --- bool (must come before scalar cast because bool("False")==True)
        if src_type is bool:
            low = raw_v.lower()
            if low in ("true", "1", "yes"):
                return True, "str -> bool"
            elif low in ("false", "0", "no"):
                return False, "str -> bool"
            else:
                return bool(raw_v), f"str -> bool (unrecognised literal '{raw_v}')"

        # --- scalar type coercion ----------------------------------------
        if src_type != type(raw_v):
            try:
                v = src_type(raw_v)
                return v, f"str -> {src_type.__name__}"
            except Exception:
                try:
                    v = ast.literal_eval(raw_v)
                    return v, f"str -> {type(v).__name__} (via literal_eval)"
                except Exception:
                    return raw_v, f"conversion failed, kept as str"
        return raw_v, ""

    def merge(self, cfg_list):
        assert len(cfg_list) % 2 == 0, f"length must be even, check value here: {cfg_list}"
        for k, v in zip(cfg_list[0::2], cfg_list[1::2]):
            # only update value with same key
            if hasattr(self, k):
                v, _ = self._coerce_value(getattr(self, k), v)
                setattr(self, k, v)

    # ------------------------------------------------------------------
    # dry-run / explain
    # ------------------------------------------------------------------

    def explain_opts(self, cfg_list, verbose=True):
        """Preview what :meth:`merge` would do **without** modifying the exp.

        Parameters
        ----------
        cfg_list : list[str]
            The same flat ``[key, value, ...]`` list that ``merge()`` accepts.
        verbose : bool
            When *True* (default) a human-readable table is printed via
            ``loguru.logger``.

        Returns
        -------
        dict
            ``{"applied": [...], "ignored": [...], "warnings": [...]}``

            * **applied** – list of dicts with keys ``field``, ``old``,
              ``new``, ``old_type``, ``new_type``, ``note``.
            * **ignored** – list of unknown key strings.
            * **warnings** – list of human-readable warning strings.
        """
        assert len(cfg_list) % 2 == 0, (
            f"length must be even, check value here: {cfg_list}"
        )

        applied, ignored, warnings = [], [], []

        for k, raw_v in zip(cfg_list[0::2], cfg_list[1::2]):
            if not hasattr(self, k):
                ignored.append(k)
                continue

            src_value = getattr(self, k)
            new_v, note = self._coerce_value(src_value, raw_v)

            # build warnings for risky conversions
            if src_value is None:
                warnings.append(
                    f"'{k}' is None by default — no type info, value parsed as "
                    f"{type(new_v).__name__} ({new_v!r}). Verify this is correct."
                )
            if isinstance(src_value, bool) and raw_v.lower() not in (
                "true", "false", "1", "0", "yes", "no",
            ):
                warnings.append(
                    f"'{k}' bool coercion from '{raw_v}' is ambiguous; "
                    f"prefer 'true'/'false'."
                )

            applied.append({
                "field": k,
                "old": src_value,
                "new": new_v,
                "old_type": type(src_value).__name__,
                "new_type": type(new_v).__name__,
                "note": note,
            })

        # ---- pretty-print --------------------------------------------------
        if verbose:
            if applied:
                rows = [
                    [
                        e["field"],
                        f"{e['old']!r} ({e['old_type']})",
                        f"{e['new']!r} ({e['new_type']})",
                        e["note"],
                    ]
                    for e in applied
                ]
                logger.info(
                    "opts dry-run — fields that WILL change:\n"
                    + tabulate(
                        rows,
                        headers=["Field", "Old value", "New value", "Conversion"],
                        tablefmt="fancy_grid",
                    )
                )
            else:
                logger.info("opts dry-run — no valid fields to change.")

            if ignored:
                logger.warning(
                    "opts dry-run — IGNORED keys (not an Exp attribute): %s",
                    ", ".join(ignored),
                )
            if warnings:
                for w in warnings:
                    logger.warning("opts dry-run — %s", w)

        return {"applied": applied, "ignored": ignored, "warnings": warnings}
