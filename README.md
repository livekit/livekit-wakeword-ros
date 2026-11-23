# LiveKit WakeWord for ROS 2

The detector listens to the default microphone, runs a LiveKit streaming ONNX model locally,
and publishes a `livekit_wakeword_msgs/msg/Detection` on `wakeword/detected`. It uses
reliable, volatile delivery with a queue depth of 10. Each message contains a ROS timestamp,
the model name, and a confidence score. Use `namespace:=robot` to publish on
`/robot/wakeword/detected`.

Detection requires a microphone and a [standard ONNX model](https://github.com/livekit/livekit-wakeword#models).
It runs without a GPU, ROS Portal, or LiveKit credentials.

If you used the original ROS Portal wake-word branch, update your subscribers to import
`Detection` from `livekit_wakeword_msgs` and install that package in each subscribing
environment.

## Supported ROS 2 Distros

| ROS 2 distro | Ubuntu | System Python | Architectures |
| --- | --- | --- | --- |
| Jazzy Jalisco | 24.04 | 3.12 | `amd64`, `arm64` |
| Lyrical Luth | 26.04 | 3.14 | `amd64`, `arm64` |

WakeWord requires Python 3.11 or newer. The prebuilt ROS Python bindings require the
distro's system Python. [ROS 2 Python compatibility](https://github.com/ros2/ros2_documentation/blob/rolling/source/Developer-Tools/Build/Using-Python-Packages.rst)

__NOTE:__: At the time of writing there is no plan to support Humble since it ships with Python 3.10.

## Build from source

With the matching ROS 2 apt repository configured and [uv](https://docs.astral.sh/uv/)
installed, run these commands from the root of this repository.

```bash
ROS_DISTRO=jazzy  # Use lyrical on Ubuntu 26.04.
sudo apt-get install build-essential portaudio19-dev python3-colcon-common-extensions \
  python3-dev python3-venv "ros-${ROS_DISTRO}-ros-base" "ros-${ROS_DISTRO}-rosidl-default-generators"

mkdir -p "build/ros-${ROS_DISTRO}"
cd "build/ros-${ROS_DISTRO}"
../../install-dependencies.sh .venv
source "/opt/ros/${ROS_DISTRO}/setup.bash"
source .venv/bin/activate
python /usr/bin/colcon build --base-paths ../../livekit_wakeword_msgs ../../livekit_wakeword_ros --merge-install \
  --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3
source install/local_setup.bash
```

The installer uses the system Python with access to its `rclpy` and installs the pinned
`livekit-wakeword[listener]` runtime. Run colcon through the virtual environment's Python so the
installed `wakeword_node` uses that same interpreter. In a new shell, return to the same build
directory and source the same three setup files before launching or subscribing.

```bash
ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:="$PWD/../../models/hey_livekit.onnx" namespace:=robot
```

In a second sourced shell, run `ros2 topic echo /robot/wakeword/detected` and say “hey livekit”
into the microphone. Stop the launch with Ctrl+C.

## Run in Docker

For a live microphone test, run these commands from the root of the checkout on Linux.
You can also use the release image `ghcr.io/<owner>/<repository>:<distro>-<git-tag>`.
Use `jazzy` or `lyrical` for the distro and include the tag's leading `v`.
Docker builds default to Jazzy. Set `ROS_DISTRO=lyrical` in your shell to build for Lyrical.

```bash
docker build --build-arg "ROS_DISTRO=${ROS_DISTRO:-jazzy}" -t wakeword-ros .
docker run --rm -it --network host --device /dev/snd wakeword-ros
```

This example uses a Linux host with an ALSA microphone available under `/dev/snd`. Set its
default input before launching. Host networking lets the detector participate in ROS discovery
on the host. Use the same `ROS_DOMAIN_ID` for the detector and subscribers if you change it.
The image includes the default model at `/models/hey_livekit_<VERSION>.onnx`. The filename uses
the upstream model version. The ROS release tag can use its own version. The default command
loads it through `/models/hey_livekit.onnx` so detections keep the model name `hey_livekit`.

To use a different model, mount it and pass its path to the launch command.

```bash
docker run --rm -it --network host --device /dev/snd \
  -v "$PWD/your_model.onnx:/models/your_model.onnx:ro" wakeword-ros \
  ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:=/models/your_model.onnx namespace:=robot
```

## Test on macOS with built in microphone

Start Docker Desktop and install FFmpeg before you begin. Set the Mac's default audio input to
its built-in microphone. Run all commands from Mac terminals. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/) · [FFmpeg downloads](https://ffmpeg.org/download.html)

### 1. Start the container

If an earlier test container named `wakeword` is running, stop it first. From the root of the
checkout, build the image and start the container. Create a named pipe inside the container.
The pipe carries the audio bytes from FFmpeg to ALSA, the Linux audio system.

```bash
docker build --build-arg "ROS_DISTRO=${ROS_DISTRO:-jazzy}" -t wakeword-ros .
docker run --rm -d --name wakeword wakeword-ros sleep infinity

docker exec -i wakeword sh -e <<'SETUP'
mkdir -p /tmp/wakeword-mic
mkfifo -m 600 /tmp/wakeword-mic/audio.pcm
cat >/tmp/wakeword-mic/alsa.conf <<'CONF'
</usr/share/alsa/alsa.conf>
pcm.!default {
  type file
  slave.pcm "null"
  file "/dev/null"
  infile "/tmp/wakeword-mic/audio.pcm"
  format "raw"
}
CONF
SETUP
```

### 2. Feed microphone audio

In the first terminal, run FFmpeg and leave it open. If macOS asks for microphone access,
allow it. FFmpeg sends 80 ms blocks of 16 kHz mono audio to the container. [FFmpeg macOS audio input](https://ffmpeg.org/ffmpeg-devices.html#avfoundation)

```bash
ffmpeg -nostdin -hide_banner -f avfoundation -i ':default' \
  -af 'aresample=16000,asetnsamples=n=1280' -ac 1 -f s16le - |
  docker exec -i wakeword sh -ec 'exec cat 1<>/tmp/wakeword-mic/audio.pcm'
```

### 3. Launch the detector

In a second terminal, start the detector. Wait for the `Listening for wake word` log message.

```bash
docker exec -it -e ALSA_CONFIG_PATH=/tmp/wakeword-mic/alsa.conf wakeword \
  /usr/local/bin/wakeword-entrypoint \
  ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:=/models/hey_livekit.onnx
```

### 4. Watch for detections

In a third terminal, subscribe to the topic. Say “Hey LiveKit” into the microphone.
A detection includes `model_name: hey_livekit` and a confidence score.

```bash
docker exec -it wakeword /usr/local/bin/wakeword-entrypoint \
  ros2 topic echo /wakeword/detected
```

To finish, stop FFmpeg with Ctrl+C first. Then stop the detector and the subscriber with Ctrl+C.
Run `docker stop wakeword` to remove the test container.

## Test with recorded audio on macOS or Linux

On macOS, start [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/).
Run these commands from the root of the checkout.
The test uses bundled recordings in place of a microphone and runs without network access.

```bash
docker build --build-arg "ROS_DISTRO=${ROS_DISTRO:-jazzy}" --target test -t wakeword-ros:test .
docker run --rm --network none -v "$PWD/test:/test:ro" wakeword-ros:test \
  python -m pytest -p no:cacheprovider -q /test
```

Expect four passing tests. The tests use the bundled model and cover invalid model paths,
negative and positive audio, and clean shutdown. Docker Desktop defaults to `linux/arm64` on
Apple silicon and `linux/amd64` on Intel Macs. To test `amd64` on Apple silicon, add
`--platform linux/amd64` to the build and run commands.

## CI and releases

The GitHub Actions workflow tests each distro and architecture with the pinned PyPI runtime
and a wheel built from the upstream `livekit/livekit-wakeword` main branch.
It also smoke-tests the runtime image.

Pushing a `v*` tag publishes one multi-architecture image tag per distro to
`ghcr.io/<owner>/<repository>` after the tests pass. The workflow then pulls and smoke-tests
each published image on both architectures. Set the GHCR package visibility to public if
users should be able to pull it without signing in.
