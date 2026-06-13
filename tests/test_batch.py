# -*- coding: utf-8 -*-

"""
Audio-free tests for matchering.batch.process_album.

These tests never touch real audio: the heavy :func:`matchering.process` call
is replaced with a lightweight recording fake via monkeypatch. They exercise
the album-batch orchestration only (shared reference, per-track summary,
continue-vs-stop on failure, error isolation, config passthrough).
"""

import os
from types import SimpleNamespace

import pytest

import matchering as mg
from matchering.batch import AlbumResult, TrackResult, process_album
from matchering.log import Code, ModuleError


class RecordingProcess:
    """A stand-in for ``matchering.process``.

    Records every call, simulates writing the requested output files, and
    raises for any target listed in ``fail_targets``.
    """

    def __init__(self, fail_targets=None, exc=None):
        self.calls = []
        self.fail_targets = set(fail_targets or [])
        self.exc = exc

    def __call__(self, target, reference, results, config=None):
        self.calls.append(
            SimpleNamespace(
                target=target,
                reference=reference,
                results=results,
                config=config,
            )
        )
        if target in self.fail_targets:
            raise self.exc if self.exc is not None else RuntimeError(
                f"boom: {target}"
            )
        for result in results:
            with open(result.file, "w") as handle:
                handle.write("fake-audio")

    @property
    def targets(self):
        return [call.target for call in self.calls]


def make_factory(out_dir):
    """Build a results_factory that maps a target to a single 16-bit WAV."""

    def factory(target):
        name = os.path.splitext(os.path.basename(target))[0]
        return [mg.pcm16(os.path.join(out_dir, f"{name}_master.wav"))]

    return factory


@pytest.fixture
def out_dir(tmp_path):
    path = tmp_path / "out"
    path.mkdir()
    return str(path)


def test_all_success(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    targets = ["01.wav", "02.wav", "03.wav"]
    album = process_album(targets, "ref.wav", make_factory(out_dir))

    assert isinstance(album, AlbumResult)
    assert len(album) == 3
    assert album.all_succeeded
    assert [t.target for t in album.succeeded] == targets
    assert album.failed == []

    # The same reference is shared by every track, processed in order.
    assert fake.targets == targets
    assert {call.reference for call in fake.calls} == {"ref.wav"}

    # Each track's requested outputs are forwarded to process and created.
    for call in fake.calls:
        assert len(call.results) == 1
        assert os.path.exists(call.results[0].file)


def test_results_factory_output_paths_are_per_track(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    album = process_album(["a.wav", "b.wav"], "ref.wav", make_factory(out_dir))

    produced = [track.results[0].file for track in album]
    assert produced == [
        os.path.join(out_dir, "a_master.wav"),
        os.path.join(out_dir, "b_master.wav"),
    ]


def test_config_is_passed_through(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    custom = mg.Config(fft_size=2048)
    process_album(["01.wav"], "ref.wav", make_factory(out_dir), config=custom)

    assert fake.calls[0].config is custom


def test_default_config_used_when_none(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    process_album(["01.wav"], "ref.wav", make_factory(out_dir))

    assert isinstance(fake.calls[0].config, mg.Config)


def test_failure_is_isolated_and_processing_continues(monkeypatch, out_dir):
    error = ModuleError(Code.ERROR_TARGET_LOADING)
    fake = RecordingProcess(fail_targets=["02.wav"], exc=error)
    monkeypatch.setattr(mg.batch, "process", fake)

    targets = ["01.wav", "02.wav", "03.wav"]
    album = process_album(targets, "ref.wav", make_factory(out_dir))

    # Default behavior continues: every track is attempted.
    assert fake.targets == targets
    assert len(album) == 3
    assert not album.all_succeeded

    assert [t.target for t in album.succeeded] == ["01.wav", "03.wav"]
    assert [t.target for t in album.failed] == ["02.wav"]

    failed = album.failed[0]
    assert failed.success is False
    assert failed.error is error

    # Outputs exist only for the successful tracks.
    assert os.path.exists(os.path.join(out_dir, "01_master.wav"))
    assert not os.path.exists(os.path.join(out_dir, "02_master.wav"))
    assert os.path.exists(os.path.join(out_dir, "03_master.wav"))


def test_stop_on_error_aborts_remaining_tracks(monkeypatch, out_dir):
    fake = RecordingProcess(fail_targets=["02.wav"])
    monkeypatch.setattr(mg.batch, "process", fake)

    targets = ["01.wav", "02.wav", "03.wav", "04.wav"]
    album = process_album(
        targets, "ref.wav", make_factory(out_dir), stop_on_error=True
    )

    # Stops at the first failure; later targets are never processed.
    assert fake.targets == ["01.wav", "02.wav"]
    assert len(album) == 2
    assert [t.target for t in album.succeeded] == ["01.wav"]
    assert [t.target for t in album.failed] == ["02.wav"]
    assert not album.all_succeeded


def test_results_factory_error_is_isolated(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    boom = ValueError("cannot build results")

    def factory(target):
        if target == "02.wav":
            raise boom
        name = os.path.splitext(os.path.basename(target))[0]
        return [mg.pcm16(os.path.join(out_dir, f"{name}_master.wav"))]

    targets = ["01.wav", "02.wav", "03.wav"]
    album = process_album(targets, "ref.wav", factory)

    # The factory failure is recorded; process is never called for that track.
    assert fake.targets == ["01.wav", "03.wav"]
    assert [t.target for t in album.failed] == ["02.wav"]

    failed = album.failed[0]
    assert failed.error is boom
    assert failed.results == []


def test_empty_targets_is_a_no_op(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    album = process_album([], "ref.wav", make_factory(out_dir))

    assert len(album) == 0
    assert album.all_succeeded  # vacuously true
    assert fake.calls == []


def test_targets_may_be_any_iterable(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    album = process_album(
        (t for t in ["01.wav", "02.wav"]), "ref.wav", make_factory(out_dir)
    )

    assert fake.targets == ["01.wav", "02.wav"]
    assert len(album) == 2


def test_album_result_is_iterable(monkeypatch, out_dir):
    fake = RecordingProcess()
    monkeypatch.setattr(mg.batch, "process", fake)

    album = process_album(["01.wav", "02.wav"], "ref.wav", make_factory(out_dir))

    items = list(album)
    assert len(items) == 2
    assert all(isinstance(item, TrackResult) for item in items)


def test_summary_text(monkeypatch, out_dir):
    error = ModuleError(Code.ERROR_TARGET_LOADING)
    fake = RecordingProcess(fail_targets=["02.wav"], exc=error)
    monkeypatch.setattr(mg.batch, "process", fake)

    album = process_album(
        ["01.wav", "02.wav", "03.wav"], "ref.wav", make_factory(out_dir)
    )
    text = album.summary()

    assert "2/3 succeeded" in text
    assert "[OK]     01.wav" in text
    assert "[FAILED] 02.wav" in text
    assert "[OK]     03.wav" in text
    assert str(error) in text


def test_track_result_error_message():
    ok = TrackResult(target="01.wav", results=[], success=True)
    assert ok.error_message == ""

    err = RuntimeError("nope")
    bad = TrackResult(target="02.wav", results=[], success=False, error=err)
    assert bad.error_message == "nope"
