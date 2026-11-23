# Test on macOS with built in microphone

Start Docker Desktop and install FFmpeg before you begin. Set the Mac's default audio input to
its built-in microphone. Run all commands from Mac terminals. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/) · [FFmpeg downloads](https://ffmpeg.org/download.html)

## 1. Start the container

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

## 2. Feed microphone audio

In the first terminal, run FFmpeg and leave it open. If macOS asks for microphone access,
allow it. FFmpeg sends 80 ms blocks of 16 kHz mono audio to the container. [FFmpeg macOS audio input](https://ffmpeg.org/ffmpeg-devices.html#avfoundation)

```bash
ffmpeg -nostdin -hide_banner -f avfoundation -i ':default' \
  -af 'aresample=16000,asetnsamples=n=1280' -ac 1 -f s16le - |
  docker exec -i wakeword sh -ec 'exec cat 1<>/tmp/wakeword-mic/audio.pcm'
```

## 3. Launch the detector

In a second terminal, start the detector. Wait for the `Listening for wake word` log message.

```bash
docker exec -it -e ALSA_CONFIG_PATH=/tmp/wakeword-mic/alsa.conf wakeword \
  /usr/local/bin/wakeword-entrypoint \
  ros2 launch livekit_wakeword_ros wakeword.launch.py \
  model_path:=/models/hey_livekit.onnx
```

## 4. Watch for detections

In a third terminal, subscribe to the topic. Say “Hey LiveKit” into the microphone.
A detection includes `model_name: hey_livekit` and a confidence score.

```bash
docker exec -it wakeword /usr/local/bin/wakeword-entrypoint \
  ros2 topic echo /wakeword/detected
```

To finish, stop FFmpeg with Ctrl+C first. Then stop the detector and the subscriber with Ctrl+C.
Run `docker stop wakeword` to remove the test container.
