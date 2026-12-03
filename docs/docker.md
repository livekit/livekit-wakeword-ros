# Run in Docker

Releases produce images `livekit/wakeword-ros:$ROS_DISTRO-v<semver>` on Docker Hub.

## Run

By default the image runs the "Hey LiveKit" model.

Simply docker run the latest Jazzy release on a machine with a microphone, passing in the device:
```bash
docker run --rm -it --network host --device /dev/snd \
  --name wakeword livekit/wakeword-ros:jazzy-v<semver> \
  ros2 launch livekit_wakeword_ros wakeword.launch.py
```
and say "Hey LiveKit" to trigger a detection. For reference, we test against `test/fixtures/positive.wav`.

### Run a different model
To use a different model, mount it and pass its path to the launch command.
```bash
docker run --rm -it --network host --device /dev/snd \
  --name wakeword -v "$PWD/your_model.onnx:/models/your_model.onnx:ro" \
  livekit/wakeword-ros:jazzy-v<semver> \
  ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:=/models/your_model.onnx namespace:=robot
```

## Build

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


## Image tags

The `Docker` GitHub Actions workflow builds `livekit-wakeword-ros:<ros_distro>-<version>` for
`jazzy` and `lyrical`. The `<version>` value comes from `livekit_wakeword_ros/package.xml`, for
example `livekit-wakeword-ros:jazzy-0.1.0`. A Docker tag has only one colon, so a hyphen
separates the distro and the version. On a `v*` tag push, the `CI` workflow publishes the image as
`livekit/wakeword-ros:<ros_distro>-<tag>` on Docker Hub, for example
`livekit/wakeword-ros:jazzy-v0.1.0`. While consumers migrate it also publishes the same tag to
`ghcr.io/livekit/livekit-wakeword-ros`.

To build the same tag on your machine, run these commands from the root of the checkout.

```bash
ROS_DISTRO=jazzy
VERSION=$(sed -n 's|.*<version>\(.*\)</version>.*|\1|p' livekit_wakeword_ros/package.xml | head -n1)
docker build --target runtime --build-arg "ROS_DISTRO=${ROS_DISTRO}" \
  -t "livekit-wakeword-ros:${ROS_DISTRO}-${VERSION}" .
```

On a Mac, see [Test on macOS with built in microphone](macos-microphone-test.md).
