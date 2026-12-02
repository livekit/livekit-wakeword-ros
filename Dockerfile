ARG ROS_DISTRO=jazzy
FROM ros:${ROS_DISTRO}-ros-base AS base
RUN apt-get update && apt-get install -y --no-install-recommends libopus0 libportaudio2 \
    "ros-${ROS_DISTRO}-foxglove-msgs" \
    && rm -rf /var/lib/apt/lists/*

FROM base AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential portaudio19-dev python3-colcon-common-extensions python3-dev python3-venv \
    "ros-${ROS_DISTRO}-rosidl-default-generators" \
    && rm -rf /var/lib/apt/lists/*
COPY install-dependencies.sh requirements.txt /tmp/wakeword/
RUN /tmp/wakeword/install-dependencies.sh /opt/livekit/wakeword

SHELL ["/bin/bash", "-c"]
WORKDIR /opt/livekit/ros
COPY livekit_wakeword_msgs/ src/livekit_wakeword_msgs/
COPY livekit_wakeword_ros/ src/livekit_wakeword_ros/
RUN source "/opt/ros/${ROS_DISTRO}/setup.bash" \
    && source /opt/livekit/wakeword/bin/activate \
    && python /usr/bin/colcon build --merge-install --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3

FROM base AS detector
LABEL org.opencontainers.image.source="https://github.com/livekit/livekit-wakeword-ros"
COPY --from=build /opt/livekit/wakeword /opt/livekit/wakeword
COPY --from=build /opt/livekit/ros/install /opt/livekit/ros/install
ARG MODEL_VERSION=2.1.3
# The versioned file is copied under the stable name, so the symlink is not needed.
COPY models/hey_livekit_${MODEL_VERSION}.onnx /models/hey_livekit.onnx
COPY LICENSE NOTICE /usr/share/doc/livekit-wakeword/
COPY entrypoint.sh /usr/local/bin/wakeword-entrypoint
ENTRYPOINT ["/usr/local/bin/wakeword-entrypoint"]
# The alias keeps the published model_name stable across releases.
CMD ["ros2", "launch", "livekit_wakeword_ros", "wakeword.launch.py", "model_path:=/models/hey_livekit.onnx"]

FROM detector AS test
COPY --from=build /usr/local/bin/uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends python3-pytest \
    && rm -rf /var/lib/apt/lists/*

FROM detector AS runtime
