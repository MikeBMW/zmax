#!/bin/bash
# aibox VEH.5.437 chain/frenet train entry -> overnight INTACT-Frenet v2 round
export ZMAX_ROOT=/home/aibox/zmax
export PYTHONPATH=/home/aibox/zmax/src:/home/aibox/zmax/tools
. /etc/profile.d/musa-sdk.sh 2>/dev/null || true
export OVN_DEVICE=${OVN_DEVICE:-musa}
export OVN_EPOCHS=${OVN_EPOCHS:-80}
exec /usr/local/miniforge3/envs/vllm/bin/python -u "$ZMAX_ROOT/tools/frenet_overnight_once.py" "$@"
