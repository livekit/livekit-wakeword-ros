# Test with recorded audio on macOS or Linux

On macOS, start [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/).
Run these commands from the root of the checkout.
The test uses bundled recordings in place of a microphone and runs without network access.

```bash
docker build --build-arg "ROS_DISTRO=${ROS_DISTRO:-jazzy}" --target test -t wakeword-ros:test .
docker run --rm --network none -v "$PWD/test:/test:ro" wakeword-ros:test \
  python -m pytest -p no:cacheprovider -q /test
```

Expect seven passing tests. The tests use the bundled model and cover invalid model paths,
negative and positive audio from the microphone and from `RawAudio` and `CompressedAudio`
topics, a topic with an unsupported type, and clean shutdown. Docker Desktop defaults to `linux/arm64` on
Apple silicon and `linux/amd64` on Intel Macs. To test `amd64` on Apple silicon, add
`--platform linux/amd64` to the build and run commands.
