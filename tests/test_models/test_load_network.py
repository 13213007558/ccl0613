import pytest
import tempfile
import torch
import torch.nn as nn
from os import path as osp

from basicsr.models.base_model import KNOWN_PARAM_KEYS, BaseModel


class _TinyNet(nn.Module):
    """Minimal network whose state_dict has tensor values."""

    def __init__(self):
        super().__init__()
        self.conv = nn.Conv2d(2, 2, 1)

    def forward(self, x):
        return self.conv(x)


def _base_model():
    return BaseModel({'num_gpu': 0, 'is_train': False, 'dist': False})


def _tensor_state_dict(fill):
    return {'conv.weight': torch.full((2, 2, 1, 1), float(fill)), 'conv.bias': torch.full((2, ), float(fill))}


def _zero(net):
    with torch.no_grad():
        for p in net.parameters():
            p.zero_()


def _params_equal(net_a, net_b):
    sa, sb = net_a.state_dict(), net_b.state_dict()
    return sa.keys() == sb.keys() and all(torch.equal(sa[k], sb[k]) for k in sa)


# --------------------------------------------------------------------------- #
# _resolve_state_dict: pure branch logic, no disk I/O
# --------------------------------------------------------------------------- #
def test_known_param_keys_priority():
    # auto-match priority order: params_ema is preferred over params
    assert KNOWN_PARAM_KEYS == ('params_ema', 'params')


def test_resolve_explicit_present():
    sd = _tensor_state_dict(1)
    out, label = BaseModel._resolve_state_dict({'params': sd}, 'params', 'fake.pth')
    assert out is sd and label == 'params'

    sd_e = _tensor_state_dict(2)
    out, label = BaseModel._resolve_state_dict({'params_ema': sd_e}, 'params_ema', 'fake.pth')
    assert out is sd_e and label == 'params_ema'


def test_resolve_none_is_bare():
    bare = _tensor_state_dict(3)
    out, label = BaseModel._resolve_state_dict(bare, None, 'fake.pth')
    assert out is bare and 'bare' in label


def test_resolve_auto_prefers_ema_when_both():
    sd_p, sd_e = _tensor_state_dict(1), _tensor_state_dict(2)
    out, label = BaseModel._resolve_state_dict({'params': sd_p, 'params_ema': sd_e}, 'auto', 'fake.pth')
    assert out is sd_e and label == 'params_ema'


def test_resolve_auto_uses_params_when_only_params():
    sd_p = _tensor_state_dict(1)
    out, label = BaseModel._resolve_state_dict({'params': sd_p}, 'auto', 'fake.pth')
    assert out is sd_p and label == 'params'


def test_resolve_auto_falls_back_to_bare():
    bare = _tensor_state_dict(4)
    out, label = BaseModel._resolve_state_dict(bare, 'auto', 'fake.pth')
    assert out is bare and 'bare' in label


def test_resolve_soft_fallback_missing_explicit_key():
    # requested params_ema is absent, but params exists -> soft fallback to params
    sd_p = _tensor_state_dict(5)
    out, label = BaseModel._resolve_state_dict({'params': sd_p}, 'params_ema', 'fake.pth')
    assert out is sd_p and label == 'params'


def test_resolve_missing_explicit_key_on_bare_file():
    # requested params is absent and the file is a bare state_dict -> use it directly
    bare = _tensor_state_dict(6)
    out, label = BaseModel._resolve_state_dict(bare, 'params', 'fake.pth')
    assert out is bare and 'bare' in label


def test_resolve_unresolvable_raises_clear_summary():
    # unknown wrapper: no known key, values are not tensors -> clear KeyError summary
    bad = {'model_state': {'foo': 1}, 'epoch': 10}
    with pytest.raises(KeyError) as exc:
        BaseModel._resolve_state_dict(bad, 'params', 'weights/bad.pth')
    msg = str(exc.value)
    assert 'weights/bad.pth' in msg
    assert 'params' in msg
    assert 'Available top-level keys' in msg
    assert 'epoch' in msg and 'model_state' in msg
    # remedy hint mentions the auto option
    assert 'auto' in msg


# --------------------------------------------------------------------------- #
# load_network: full path incl. torch.load, module. stripping, load_state_dict
# --------------------------------------------------------------------------- #
def test_load_network_explicit_params():
    model = _base_model()
    src = _TinyNet()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save({'params': src.state_dict()}, path)
        dst = _TinyNet()
        _zero(dst)
        model.load_network(dst, path, strict=True, param_key='params')
    assert _params_equal(dst, src)


def test_load_network_bare_with_none():
    model = _base_model()
    src = _TinyNet()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save(src.state_dict(), path)  # bare state_dict, no wrapper key
        dst = _TinyNet()
        _zero(dst)
        model.load_network(dst, path, strict=True, param_key=None)
    assert _params_equal(dst, src)


def test_load_network_auto_picks_ema_when_both():
    model = _base_model()
    net_p, net_e = _TinyNet(), _TinyNet()
    _zero(net_p)  # params == all zeros; ema == random -> distinguishable
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save({'params': net_p.state_dict(), 'params_ema': net_e.state_dict()}, path)
        dst = _TinyNet()
        model.load_network(dst, path, strict=True, param_key='auto')
    assert _params_equal(dst, net_e)
    assert not _params_equal(dst, net_p)


def test_load_network_auto_bare_file():
    model = _base_model()
    src = _TinyNet()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save(src.state_dict(), path)
        dst = _TinyNet()
        _zero(dst)
        model.load_network(dst, path, strict=True, param_key='auto')
    assert _params_equal(dst, src)


def test_load_network_soft_fallback_end_to_end():
    # config asks for params_ema, file only has params -> loads params, no crash
    model = _base_model()
    src = _TinyNet()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save({'params': src.state_dict()}, path)
        dst = _TinyNet()
        _zero(dst)
        model.load_network(dst, path, strict=True, param_key='params_ema')
    assert _params_equal(dst, src)


def test_load_network_unresolvable_raises():
    model = _base_model()
    with tempfile.TemporaryDirectory() as tmpdir:
        path = osp.join(tmpdir, 'net.pth')
        torch.save({'model_state': {'foo': 1}, 'epoch': 3}, path)
        dst = _TinyNet()
        with pytest.raises(KeyError) as exc:
            model.load_network(dst, path, strict=True, param_key='params')
    assert 'Available top-level keys' in str(exc.value)
