# Run in Docker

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
on the host. If you change `ROS_DOMAIN_ID`, use the same value for the detector and subscribers.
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

On a Mac, see [Test on macOS with built in microphone](macos-microphone-test.md).
