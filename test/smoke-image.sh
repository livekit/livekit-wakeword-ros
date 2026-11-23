#!/usr/bin/env bash
set -euo pipefail

if [[ -n "${WAKEWORD_ROS_DISTRO:-}" ]]; then
  test "$ROS_DISTRO" = "$WAKEWORD_ROS_DISTRO"
fi

test -f /models/hey_livekit.onnx
target="$(readlink /models/hey_livekit.onnx)"
[[ "$target" == hey_livekit_*.onnx ]]
if [[ -n "${WAKEWORD_MODEL_VERSION:-}" ]]; then
  test "$target" = "hey_livekit_${WAKEWORD_MODEL_VERSION}.onnx"
fi

ros2 pkg executables livekit_wakeword_ros | grep -Fx 'livekit_wakeword_ros wakeword_node'
ros2 launch livekit_wakeword_ros wakeword.launch.py --show-args
python - <<'PY'
import onnxruntime
import pyaudio
import rclpy
from livekit.wakeword import WakeWordListener, WakeWordModel
from livekit_wakeword_msgs.msg import Detection

Detection.__class__.__import_type_support__()
assert Detection.__class__._TYPE_SUPPORT is not None
assert set(Detection.get_fields_and_field_types()) == {"stamp", "model_name", "confidence"}
PY
