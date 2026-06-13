# -*- coding: utf-8 -*-

"""Round-trip tests for the Config / LimiterConfig snapshot feature."""

import inspect
import json
import os
import tempfile
import unittest

from matchering import Config, LimiterConfig


class LimiterConfigSnapshotTest(unittest.TestCase):
    def test_to_dict_contains_every_field(self):
        data = LimiterConfig().to_dict()
        self.assertEqual(
            set(data),
            {
                "attack",
                "hold",
                "release",
                "attack_filter_coefficient",
                "hold_filter_order",
                "hold_filter_coefficient",
                "release_filter_order",
                "release_filter_coefficient",
            },
        )

    def test_dict_round_trip_default(self):
        original = LimiterConfig()
        restored = LimiterConfig.from_dict(original.to_dict())
        self.assertEqual(original.to_dict(), restored.to_dict())

    def test_dict_round_trip_custom(self):
        original = LimiterConfig(
            attack=5,
            hold=2,
            release=1500,
            attack_filter_coefficient=-3,
            hold_filter_order=2,
            hold_filter_coefficient=9,
            release_filter_order=3,
            release_filter_coefficient=950,
        )
        restored = LimiterConfig.from_dict(original.to_dict())
        for name in original.to_dict():
            self.assertEqual(getattr(original, name), getattr(restored, name), name)

    def test_json_round_trip(self):
        original = LimiterConfig(attack=4, release=1234)
        restored = LimiterConfig.from_json(original.to_json())
        self.assertEqual(original.to_dict(), restored.to_dict())


class ConfigSnapshotTest(unittest.TestCase):
    def assert_same_state(self, a, b):
        # Constructor-space snapshot (seconds for scaled fields, nested limiter).
        self.assertEqual(a.to_dict(), b.to_dict())
        # Internal stored attributes must match exactly - this is where the
        # seconds -> samples conversion lives, so it proves there is no drift.
        names = [
            name
            for name in inspect.signature(Config.__init__).parameters
            if name not in ("self", "limiter")
        ]
        for name in names:
            self.assertEqual(getattr(a, name), getattr(b, name), name)
        self.assertEqual(a.limiter.to_dict(), b.limiter.to_dict())

    def test_to_dict_uses_seconds_not_samples(self):
        config = Config()
        data = config.to_dict()
        # Snapshot reports the original seconds...
        self.assertEqual(data["max_piece_size"], 15)
        self.assertEqual(data["preview_size"], 30)
        self.assertEqual(data["preview_analysis_step"], 5)
        self.assertEqual(data["preview_fade_size"], 1)
        # ...while the object still stores sample counts internally.
        self.assertEqual(config.max_piece_size, 15 * 44100)
        self.assertEqual(config.preview_size, 30 * 44100)

    def test_dict_round_trip_default(self):
        original = Config()
        restored = Config.from_dict(original.to_dict())
        self.assert_same_state(original, restored)

    def test_dict_round_trip_custom_sample_rate(self):
        original = Config(
            internal_sample_rate=48000,
            max_piece_size=12.5,
            preview_size=20,
            preview_analysis_step=4,
            preview_fade_size=2,
            threshold=0.7079,
            allow_equality=True,
            temp_folder="/tmp",
        )
        restored = Config.from_dict(original.to_dict())
        self.assert_same_state(original, restored)
        # The seconds -> samples conversion is preserved under a non-default rate.
        self.assertEqual(restored.max_piece_size, 12.5 * 48000)
        self.assertEqual(restored.preview_size, 20 * 48000)

    def test_scaled_param_has_no_drift_for_tricky_float(self):
        # 0.7 * 44100 is not exactly representable, so recovering seconds via
        # division could drift by a ULP. Storing the original seconds keeps the
        # reconstructed sample count bit-for-bit identical.
        original = Config(max_piece_size=0.7)
        restored = Config.from_dict(original.to_dict())
        self.assertEqual(restored.max_piece_size, original.max_piece_size)
        self.assertEqual(restored.to_dict()["max_piece_size"], 0.7)

    def test_json_text_is_stable_and_sorted(self):
        config = Config(threshold=0.7079, allow_equality=True)
        first = config.to_json()
        # Reloading then re-serializing yields byte-identical text.
        second = Config.from_json(first).to_json()
        self.assertEqual(first, second)
        # Keys are sorted, so the format is deterministic / diff-friendly.
        keys = list(json.loads(first))
        self.assertEqual(keys, sorted(keys))

    def test_json_round_trip(self):
        original = Config(
            internal_sample_rate=96000,
            max_length=30 * 60,
            preview_size=15,
        )
        restored = Config.from_json(original.to_json())
        self.assert_same_state(original, restored)

    def test_file_round_trip(self):
        original = Config(threshold=0.5, limiter=LimiterConfig(attack=7))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.json")
            original.save(path)
            restored = Config.load(path)
        self.assert_same_state(original, restored)

    def test_nested_limiter_round_trip(self):
        limiter = LimiterConfig(attack=9, hold=3, release=2222, hold_filter_order=2)
        original = Config(limiter=limiter)
        restored = Config.from_json(original.to_json())
        self.assertIsInstance(restored.limiter, LimiterConfig)
        self.assertEqual(original.limiter.to_dict(), restored.limiter.to_dict())

    def test_from_dict_without_limiter_uses_default(self):
        data = Config().to_dict()
        del data["limiter"]
        restored = Config.from_dict(data)
        self.assertIsInstance(restored.limiter, LimiterConfig)


if __name__ == "__main__":
    unittest.main()
