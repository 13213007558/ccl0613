import os
import shutil
import sys
import tempfile

import pytest

from basicsr.utils import import_modules_from_strings
from basicsr.utils.registry import DATASET_REGISTRY


def test_import_modules_from_strings_single():
    module = import_modules_from_strings('os.path')
    assert module is os.path


def test_import_modules_from_strings_list():
    modules = import_modules_from_strings(['os', 'sys'])
    assert isinstance(modules, list)
    assert modules[0] is os
    assert modules[1] is sys


def test_import_modules_from_strings_empty():
    assert import_modules_from_strings(None) is None
    assert import_modules_from_strings([]) is None
    assert import_modules_from_strings('') is None


def test_import_modules_from_strings_failed_raises():
    with pytest.raises(ImportError):
        import_modules_from_strings('a_module_that_definitely_does_not_exist_xyz')


def test_import_modules_from_strings_allow_failed():
    with pytest.warns(UserWarning):
        result = import_modules_from_strings('a_module_that_definitely_does_not_exist_xyz', allow_failed_imports=True)
    assert result is None


def test_import_modules_from_strings_type_error():
    with pytest.raises(TypeError):
        import_modules_from_strings(123)
    with pytest.raises(TypeError):
        import_modules_from_strings([123])


def test_custom_module_registers_into_registry():
    """A module imported via the helper should register its class so the
    registry can resolve it by type -- mirroring how `custom_imports` enables
    user-defined datasets/metrics maintained outside the basicsr package."""
    module_name = 'basicsr_custom_imports_test_module'
    cls_name = '_CustomImportsTestDataset'
    tmp_dir = tempfile.mkdtemp()
    module_path = os.path.join(tmp_dir, f'{module_name}.py')
    with open(module_path, 'w') as f:
        f.write('from basicsr.utils.registry import DATASET_REGISTRY\n\n\n'
                '@DATASET_REGISTRY.register()\n'
                f'class {cls_name}:\n'
                '    pass\n')

    sys.path.insert(0, tmp_dir)
    try:
        assert cls_name not in DATASET_REGISTRY
        import_modules_from_strings(module_name)
        assert cls_name in DATASET_REGISTRY
    finally:
        DATASET_REGISTRY._obj_map.pop(cls_name, None)
        sys.modules.pop(module_name, None)
        if tmp_dir in sys.path:
            sys.path.remove(tmp_dir)
        shutil.rmtree(tmp_dir, ignore_errors=True)
