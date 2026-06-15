#!/bin/bash -e

set -e

export PYTHONPATH=$PWD:$PYTHONPATH

flake8 yolox exps tools || flake8_ret=$?
if [ "$flake8_ret" ]; then
    exit $flake8_ret
fi
echo "All flake check passed!"
isort --check-only -rc yolox exps || isort_ret=$?
if [ "$isort_ret" ]; then
    exit $isort_ret
fi
echo "All isort check passed!"

# Model Zoo table consistency check
python3 tools/check_model_zoo.py || mz_ret=$?
if [ "$mz_ret" ]; then
    exit $mz_ret
fi
echo "Model Zoo consistency check passed!"
