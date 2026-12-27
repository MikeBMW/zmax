#!/bin/bash
# INTACT-Frenet 训练入口: 复用 lerobot-venv 的 torch (2.7.1+cu128, GPU 可用), 不新建环境
export PYTHONPATH=/home/ubuntu/_cleanup_20261221_pyenvs/lerobot-venv/lib/python3.12/site-packages
export DEVICE=${DEVICE:-cuda}
exec /usr/bin/python3.12 /home/ubuntu/zmax/tools/train_intact_frenet.py "$@"
