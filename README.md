# LiveKit WakeWord for ROS 2

The detector listens to the default microphone, runs a LiveKit streaming ONNX model locally,
and publishes a `livekit_wakeword_msgs/msg/Detection` on `/wakeword/detected`. It uses
reliable, volatile delivery with a queue depth of 10. Each message contains a ROS timestamp,
the model name, and a confidence score. Use `namespace:=robot` to publish on
`/robot/wakeword/detected`.

The detector can also listen to a ROS 2 audio topic in place of the microphone. See
[Listen to an audio topic](#listen-to-an-audio-topic).

Detection requires a microphone or an audio topic, and a [standard ONNX model](https://github.com/livekit/livekit-wakeword#models).
It runs without a GPU, ROS Portal, or LiveKit credentials.

## Supported ROS 2 Distros

| ROS 2 distro | Ubuntu | System Python | Architectures |
| --- | --- | --- | --- |
| Jazzy Jalisco | 24.04 | 3.12 | `amd64`, `arm64` |
| Lyrical Luth | 26.04 | 3.14 | `amd64`, `arm64` |

WakeWord requires Python 3.11 or newer. The prebuilt ROS Python bindings require the
distro's system Python. [ROS 2 Python compatibility](https://github.com/ros2/ros2_documentation/blob/rolling/source/Developer-Tools/Build/Using-Python-Packages.rst)

__NOTE:__: At the time of writing there is no plan to support Humble since it ships with Python 3.10.

## Build from source

### Prerequisites

Configure the matching ROS 2 apt repository and install [uv](https://docs.astral.sh/uv/).
Then install the system packages.

```bash
ROS_DISTRO=jazzy  # Use lyrical on Ubuntu 26.04.
sudo apt-get install build-essential libopus0 portaudio19-dev python3-colcon-common-extensions \
  python3-dev python3-venv "ros-${ROS_DISTRO}-foxglove-msgs" "ros-${ROS_DISTRO}-ros-base" \
  "ros-${ROS_DISTRO}-rosidl-default-generators"

curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Clone

```bash
mkdir -p ~/ros2_ws/src
cd ~/ros2_ws/src
git clone https://github.com/livekit/livekit-wakeword-ros.git
```

### Install dependencies

The installer creates a virtual environment that uses the system Python with access to its
`rclpy`. It installs the pinned `livekit-wakeword[listener]` runtime.

```bash
cd ~/ros2_ws
src/livekit-wakeword-ros/install-dependencies.sh .venv
```

### Build

Run colcon through the virtual environment's Python so the installed `wakeword_node` uses that
same interpreter.

```bash
source "/opt/ros/${ROS_DISTRO}/setup.bash"
source .venv/bin/activate
python /usr/bin/colcon build --merge-install --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3
source install/local_setup.bash
```

### Run

In a new shell, go to `~/ros2_ws` and source the same three setup files before you launch or
subscribe.

```bash
ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:="$PWD/src/livekit-wakeword-ros/models/hey_livekit.onnx" namespace:=robot
```

In a second sourced shell, run `ros2 topic echo /robot/wakeword/detected` and say “hey livekit”
into the microphone. Stop the launch with Ctrl+C.

### Listen to an audio topic

Set `audio_topic` to read audio from a topic in place of the microphone. A relative name
resolves in the node namespace. The node waits for a publisher on the topic and reads the
message type from the ROS graph. The node supports these types:

| Message | Supported `format` |
| --- | --- |
| `foxglove_msgs/msg/RawAudio` | `pcm-s16`, any sample rate, any channel count |
| `foxglove_msgs/msg/CompressedAudio` | `opus`, mono or stereo |

```bash
ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:="$PWD/src/livekit-wakeword-ros/models/hey_livekit.onnx" namespace:=robot \
  audio_topic:=/audio/microphone
```

The node subscribes with the sensor data QoS (best effort, depth 5). It mixes multichannel
audio to mono. If the sample rate changes, the node reloads the model at the new rate. The node
drops messages with an unsupported `format` and logs a warning. If the topic has a different
type or more than one type, the node stops with an error.

## More documentation

- [Run in Docker](docs/docker.md)
- [Test on macOS with built in microphone](docs/macos-microphone-test.md)
- [Test with recorded audio on macOS or Linux](docs/recorded-audio-test.md)
- [Train a wake word](https://github.com/livekit/livekit-wakeword#train-a-wake-word)
