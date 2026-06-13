# Copyright (c) BasicSR contributors.
"""Tests for basicsr.utils.options — focused on _postprocess_yml_value and
_set_nested_value (the helpers behind ``--force_yml``).

Reproducible CLI examples that exercise the same code paths end-to-end::

    # Override an existing key (original behaviour)
    python basicsr/train.py -opt options.yml --force_yml train:ema_decay=0.999

    # Add a brand-new nested key (new capability)
    python basicsr/train.py -opt options.yml --force_yml train:scheduler:warmup_iter=500

    # Multiple overrides at once, mixing old and new keys
    python basicsr/train.py -opt options.yml \\
        --force_yml train:ema_decay=0.999 datasets:train:extra_aug=true
"""
import importlib
import os
import sys
import types
import pytest

# Stub out heavy dependencies (torch, basicsr.utils, basicsr.utils.dist_util)
# so we can import options.py in a lightweight environment.
for _mod_name in ('torch',):
    if _mod_name not in sys.modules:
        sys.modules[_mod_name] = types.ModuleType(_mod_name)
        sys.modules[_mod_name].cuda = types.SimpleNamespace(device_count=lambda: 0)

# Stub basicsr.utils and basicsr.utils.dist_util (only needed for
# set_random_seed, get_dist_info, init_dist, master_only — none used here).
_basicsr_utils = types.ModuleType('basicsr.utils')
_basicsr_utils.set_random_seed = lambda *a, **kw: None
_basicsr_dist = types.ModuleType('basicsr.utils.dist_util')
_basicsr_dist.get_dist_info = lambda: (0, 1)
_basicsr_dist.init_dist = lambda *a, **kw: None
_basicsr_dist.master_only = lambda fn: fn
sys.modules.setdefault('basicsr', types.ModuleType('basicsr'))
sys.modules.setdefault('basicsr.utils', _basicsr_utils)
sys.modules['basicsr.utils.dist_util'] = _basicsr_dist

# Now safe to import the module under test
_opt_path = os.path.join(
    os.path.dirname(__file__), os.pardir, os.pardir,
    'basicsr', 'utils', 'options.py')
_spec = importlib.util.spec_from_file_location('basicsr.utils.options', _opt_path)
_options = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_options)

_postprocess_yml_value = _options._postprocess_yml_value
_set_nested_value = _options._set_nested_value


# ---------------------------------------------------------------------------
# _postprocess_yml_value
# ---------------------------------------------------------------------------
class TestPostprocessYmlValue:
    """Type coercion rules for string values coming from --force_yml."""

    def test_none_tilde(self):
        assert _postprocess_yml_value('~') is None

    def test_none_keyword(self):
        assert _postprocess_yml_value('None') is None
        assert _postprocess_yml_value('none') is None
        assert _postprocess_yml_value('NONE') is None

    def test_bool_true(self):
        assert _postprocess_yml_value('true') is True
        assert _postprocess_yml_value('True') is True

    def test_bool_false(self):
        assert _postprocess_yml_value('false') is False
        assert _postprocess_yml_value('False') is False

    def test_float_tag(self):
        assert _postprocess_yml_value('!!float 3') == 3.0
        assert isinstance(_postprocess_yml_value('!!float 3'), float)

    def test_int(self):
        assert _postprocess_yml_value('42') == 42
        assert isinstance(_postprocess_yml_value('42'), int)

    def test_float(self):
        assert _postprocess_yml_value('3.14') == 3.14
        assert isinstance(_postprocess_yml_value('3.14'), float)

    def test_list(self):
        assert _postprocess_yml_value('[1, 2, 3]') == [1, 2, 3]

    def test_plain_string(self):
        assert _postprocess_yml_value('hello') == 'hello'

    def test_negative_float_is_string(self):
        # negative numbers fall through to str (same as original code)
        result = _postprocess_yml_value('-1.5')
        assert result == '-1.5'


# ---------------------------------------------------------------------------
# _set_nested_value
# ---------------------------------------------------------------------------
class TestSetNestedValue:
    """Dict traversal + auto-creation of intermediate dicts."""

    def test_override_existing_key(self):
        """Original behaviour: override a value that already exists."""
        d = {'train': {'ema_decay': 0.99}}
        _set_nested_value(d, ['train', 'ema_decay'], 0.999)
        assert d == {'train': {'ema_decay': 0.999}}

    def test_add_new_key_to_existing_dict(self):
        """Add a sibling key inside an existing sub-dict."""
        d = {'train': {'lr': 0.01}}
        _set_nested_value(d, ['train', 'weight_decay'], 1e-4)
        assert d == {'train': {'lr': 0.01, 'weight_decay': 1e-4}}

    def test_create_new_nested_key(self):
        """Create a completely new sub-dict path."""
        d = {'train': {'lr': 0.01}}
        _set_nested_value(d, ['train', 'scheduler', 'warmup_iter'], 500)
        assert d == {'train': {'lr': 0.01, 'scheduler': {'warmup_iter': 500}}}

    def test_create_deeply_nested_key_from_empty(self):
        """Build a full path from an empty root."""
        d = {}
        _set_nested_value(d, ['a', 'b', 'c'], 42)
        assert d == {'a': {'b': {'c': 42}}}

    def test_single_key(self):
        """A path with only one segment works like plain dict assignment."""
        d = {'name': 'old'}
        _set_nested_value(d, ['name'], 'new')
        assert d['name'] == 'new'

    def test_type_error_on_non_dict_intermediate(self):
        """Refuse to descend through a scalar value."""
        d = {'train': 'not_a_dict'}
        with pytest.raises(TypeError, match="not a dict"):
            _set_nested_value(d, ['train', 'lr'], 0.01)

    def test_preserves_other_keys(self):
        """Other branches of the dict must not be touched."""
        d = {
            'train': {'lr': 0.01, 'batch_size': 8},
            'val': {'val_freq': 100},
        }
        _set_nested_value(d, ['train', 'ema_decay'], 0.999)
        assert d['train']['lr'] == 0.01
        assert d['train']['batch_size'] == 8
        assert d['val'] == {'val_freq': 100}


# ---------------------------------------------------------------------------
# Integration: simulate what parse_options does with --force_yml entries
# ---------------------------------------------------------------------------
class TestForceYmlIntegration:
    """Reproduce the exact loop that ``parse_options`` runs, without needing
    torch or distributed setup."""

    @staticmethod
    def _apply_force_yml(opt, entries):
        """Mirror the logic in parse_options (lines 167-175)."""
        for entry in entries:
            keys, value = entry.split('=')
            keys, value = keys.strip(), value.strip()
            value = _postprocess_yml_value(value)
            _set_nested_value(opt, keys.split(':'), value)

    def test_mixed_override_and_new_keys(self):
        opt = {
            'train': {'lr': 0.01, 'ema_decay': 0.99},
            'datasets': {'train': {'batch_size': 8}},
        }
        self._apply_force_yml(opt, [
            'train:ema_decay=0.999',          # override existing
            'train:scheduler:warmup_iter=500', # create new nested
            'datasets:train:extra_aug=true',   # create new leaf
        ])
        assert opt['train']['ema_decay'] == 0.999
        assert opt['train']['scheduler']['warmup_iter'] == 500
        assert opt['datasets']['train']['extra_aug'] is True
        # untouched values survive
        assert opt['train']['lr'] == 0.01
        assert opt['datasets']['train']['batch_size'] == 8

    def test_top_level_new_key(self):
        opt = {'name': 'experiment_001'}
        self._apply_force_yml(opt, ['new_section:flag=true'])
        assert opt['new_section']['flag'] is True

    def test_list_value_in_new_key(self):
        opt = {'train': {}}
        self._apply_force_yml(opt, ['train:step_sizes=[200, 400]'])
        assert opt['train']['step_sizes'] == [200, 400]
