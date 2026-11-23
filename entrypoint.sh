#!/usr/bin/env bash
set -e

source "/opt/ros/${ROS_DISTRO}/setup.bash"
source /opt/livekit/wakeword/bin/activate
source /opt/livekit/ros/install/local_setup.bash
exec "$@"
