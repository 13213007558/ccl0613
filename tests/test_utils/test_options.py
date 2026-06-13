from collections import OrderedDict

import pytest

from basicsr.utils.options import _force_yml_options, _postprocess_yml_value


def _demo_opt():
    """A small option dict mirroring a loaded yml (OrderedDict, like the real one)."""
    return OrderedDict(
        name='demo',
        train=OrderedDict(ema_decay=0.999, optim_g=OrderedDict(lr=0.0002)),
    )


def test_force_yml_overrides_existing_value_with_type_conversion():
    """Existing usage: override an existing (nested) key, keeping type conversion."""
    opt = _demo_opt()
    _force_yml_options(opt, ['train:ema_decay=0.5', 'train:optim_g:lr=!!float 1e-3'])
    assert opt['train']['ema_decay'] == 0.5
    assert opt['train']['optim_g']['lr'] == 0.001
    assert isinstance(opt['train']['optim_g']['lr'], float)


def test_force_yml_rejects_new_keys_by_default():
    """By default a missing (nested) key raises KeyError, so typos are caught."""
    opt = _demo_opt()
    with pytest.raises(KeyError):
        _force_yml_options(opt, ['train:new_block:lr=0.01'])
    # the missing path must NOT be silently created
    assert 'new_block' not in opt['train']


def test_force_yml_creates_nested_keys_when_allowed():
    """With allow_new_keys=True, new nested options are added without touching others."""
    opt = _demo_opt()
    _force_yml_options(
        opt, ['train:new_block:lr=0.01', 'train:new_block:enabled=true', 'extra=~'], allow_new_keys=True)
    assert opt['train']['new_block']['lr'] == 0.01
    assert opt['train']['new_block']['enabled'] is True
    assert opt['extra'] is None
    # existing values stay intact
    assert opt['train']['ema_decay'] == 0.999


def test_force_yml_none_is_noop():
    """Passing force_yml=None leaves opt unchanged."""
    opt = _demo_opt()
    assert _force_yml_options(opt, None) is opt
    assert opt['train']['ema_decay'] == 0.999


def test_postprocess_yml_value_type_conversion():
    """Type conversion helper covers None/bool/int/float/list/str."""
    assert _postprocess_yml_value('~') is None
    assert _postprocess_yml_value('none') is None
    assert _postprocess_yml_value('true') is True
    assert _postprocess_yml_value('false') is False
    assert _postprocess_yml_value('10') == 10
    assert _postprocess_yml_value('0.5') == 0.5
    assert _postprocess_yml_value('!!float 1e-3') == 0.001
    assert _postprocess_yml_value('[1, 2, 3]') == [1, 2, 3]
    assert _postprocess_yml_value('foo') == 'foo'
