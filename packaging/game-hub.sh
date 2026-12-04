#!/bin/sh
export PYTHONPATH="@SHARE@/game-hub${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m gamehub "$@"
