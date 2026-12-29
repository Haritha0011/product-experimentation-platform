#!/usr/bin/env bash
# Execute the readout and save it as a notebook with outputs.
set -euo pipefail
cd "$(dirname "$0")"
jupytext --to ipynb --output experiment_readout.ipynb experiment_readout.py
jupyter nbconvert --to notebook --execute --inplace experiment_readout.ipynb
