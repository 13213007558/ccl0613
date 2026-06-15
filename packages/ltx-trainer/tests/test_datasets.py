"""Tests for PrecomputedDataset missing pair report feature."""

from pathlib import Path

import torch

from ltx_trainer.datasets import PrecomputedDataset


def _save_dummy(path: Path) -> None:
    """Save a minimal dummy .pt file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"data": torch.zeros(1)}, path)


def _make_dataset_dir(root: Path, dir_name: str, file_names: list[str]) -> None:
    """Create a source directory with the given .pt files."""
    source_dir = root / dir_name
    source_dir.mkdir(parents=True, exist_ok=True)
    for name in file_names:
        _save_dummy(source_dir / name)


class TestMissingReport:
    """Tests for the optional missing pair report."""

    def test_no_missing_pairs(self, tmp_path: Path) -> None:
        """When all companion files exist, missing_pairs is empty and report is empty."""
        _make_dataset_dir(tmp_path, "latents", ["latent_0.pt", "latent_1.pt", "latent_2.pt"])
        _make_dataset_dir(tmp_path, "conditions", ["condition_0.pt", "condition_1.pt", "condition_2.pt"])

        ds = PrecomputedDataset(str(tmp_path), missing_report=True)

        assert ds.missing_pairs == []
        assert ds.get_missing_report() == ""
        assert len(ds) == 3

    def test_missing_conditions_detected(self, tmp_path: Path) -> None:
        """Latents without matching conditions are reported."""
        _make_dataset_dir(tmp_path, "latents", ["latent_0.pt", "latent_1.pt", "latent_2.pt"])
        # Only condition_0 and condition_2 exist; condition_1 is missing
        _make_dataset_dir(tmp_path, "conditions", ["condition_0.pt", "condition_2.pt"])

        ds = PrecomputedDataset(str(tmp_path), missing_report=True)

        assert len(ds.missing_pairs) == 1
        latent_file, dir_name, expected = ds.missing_pairs[0]
        assert latent_file.name == "latent_1.pt"
        assert dir_name == "conditions"
        assert expected.name == "condition_1.pt"

        report = ds.get_missing_report()
        assert "latent_1.pt" in report
        assert "conditions" in report
        assert len(ds) == 2  # Only 2 valid samples

    def test_multiple_missing_sources(self, tmp_path: Path) -> None:
        """With 3 sources, a latent missing both companions produces 2 entries."""
        _make_dataset_dir(tmp_path, "latents", ["latent_0.pt", "latent_1.pt"])
        _make_dataset_dir(tmp_path, "conditions", ["condition_0.pt"])  # missing condition_1
        _make_dataset_dir(tmp_path, "reference_latents", ["latent_0.pt"])  # missing latent_1

        ds = PrecomputedDataset(
            str(tmp_path), data_sources=["latents", "conditions", "reference_latents"], missing_report=True
        )

        # latent_1 is missing both conditions and reference_latents
        assert len(ds.missing_pairs) == 2
        latent_names = {p[0].name for p in ds.missing_pairs}
        assert latent_names == {"latent_1.pt"}
        missing_dirs = {p[1] for p in ds.missing_pairs}
        assert missing_dirs == {"conditions", "reference_latents"}

        assert len(ds) == 1

    def test_default_mode_no_report(self, tmp_path: Path) -> None:
        """Without missing_report=True, _missing_pairs stays empty (default behavior unchanged)."""
        _make_dataset_dir(tmp_path, "latents", ["latent_0.pt", "latent_1.pt"])
        _make_dataset_dir(tmp_path, "conditions", ["condition_0.pt"])  # condition_1 missing

        ds = PrecomputedDataset(str(tmp_path))

        assert ds.missing_pairs == []
        assert ds.get_missing_report() == ""
        assert len(ds) == 1

    def test_report_format(self, tmp_path: Path) -> None:
        """Report string contains expected header and detail lines."""
        _make_dataset_dir(tmp_path, "latents", ["latent_a.pt", "latent_b.pt", "latent_c.pt"])
        _make_dataset_dir(tmp_path, "conditions", ["condition_a.pt"])  # b and c missing

        ds = PrecomputedDataset(str(tmp_path), missing_report=True)

        report = ds.get_missing_report()
        assert "Missing companion files report" in report
        assert "2 latent(s) affected" in report
        assert "2 missing pair(s) total" in report
        assert "latent_b.pt" in report
        assert "latent_c.pt" in report
        assert "missing conditions" in report

    def test_all_latents_missing_still_raises(self, tmp_path: Path) -> None:
        """When ALL latents are missing companions, _validate_setup raises ValueError."""
        _make_dataset_dir(tmp_path, "latents", ["latent_0.pt"])
        _make_dataset_dir(tmp_path, "conditions", [])  # No conditions at all

        import pytest

        with pytest.raises(ValueError, match="No valid samples found"):
            PrecomputedDataset(str(tmp_path), missing_report=True)

    def test_report_with_subdirectories(self, tmp_path: Path) -> None:
        """Missing pairs in nested subdirectories are reported correctly."""
        _make_dataset_dir(tmp_path, "latents", ["sub/latent_0.pt", "latent_1.pt"])
        _make_dataset_dir(tmp_path, "conditions", ["condition_1.pt"])  # sub/condition_0 missing

        ds = PrecomputedDataset(str(tmp_path), missing_report=True)

        assert len(ds.missing_pairs) == 1
        latent_file, _, expected = ds.missing_pairs[0]
        assert latent_file.name == "latent_0.pt"
        assert expected.name == "condition_0.pt"
        assert len(ds) == 1
