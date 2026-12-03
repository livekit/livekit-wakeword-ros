# Copyright 2026 LiveKit
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Exercise the installed ROS detector with a real ONNX model and recorded audio."""

import ctypes
import ctypes.util
import os
import signal
import subprocess
import time
import wave
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
import rclpy
from foxglove_msgs.msg import CompressedAudio, RawAudio
from livekit_wakeword_msgs.msg import Detection
from rclpy.node import Node
from std_msgs.msg import String

LAUNCH = ["ros2", "launch", "livekit_wakeword_ros", "wakeword.launch.py"]
TOPIC = "/robot/wakeword/detected"
MODEL = Path("/models/hey_livekit.onnx")
CHUNK = 320  # 20 ms at 16 kHz


def fixture_dir():
    default = Path(__file__).resolve().parent / "fixtures"
    fixtures = Path(os.environ.get("WAKEWORD_TEST_FIXTURES", default)).resolve()
    for filename in ("positive.wav", "negative.wav"):
        assert (
            fixtures / filename
        ).is_file(), f"Missing wake-word fixture {fixtures / filename}"
    return fixtures


def spin_until(node, proc, log, condition, description, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        assert proc.poll() is None, log.read_text()
        rclpy.spin_once(node, timeout_sec=0.05)
        if condition():
            return
    pytest.fail(f"Timed out waiting for {description}:\n{log.read_text()}")


def assert_one_detection(detections):
    (detection,) = detections
    assert isinstance(detection, Detection)
    assert detection.model_name == "hey_livekit"
    assert detection.stamp.sec > 0
    assert 0.5 <= detection.confidence <= 1.0


@contextmanager
def launch_detector(model, log, env, *args):
    with log.open("w") as output:
        proc = subprocess.Popen(
            [*LAUNCH, f"model_path:={model}", "namespace:=robot", *args],
            env=env,
            start_new_session=True,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
                pytest.fail(f"Detector launch did not shut down:\n{log.read_text()}")
            print(log.read_text())


@pytest.mark.parametrize(
    "model_path", ["relative.onnx", "/missing-model.onnx", "/model.tflite"]
)
def test_standalone_launch_rejects_invalid_model(model_path):
    result = subprocess.run(
        [*LAUNCH, f"model_path:={model_path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert "model_path must name an existing absolute .onnx file" in result.stdout


def test_recorded_audio_publishes_one_detection(tmp_path, monkeypatch):
    fixtures = fixture_dir()
    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", "61")
    request = tmp_path / "microphone-request"
    microphone = str(Path(__file__).resolve().parent / "microphone")
    env = {
        **os.environ,
        "WAKEWORD_MIC_REQUEST": str(request),
        "PYTHONPATH": os.pathsep.join(
            filter(None, [microphone, os.environ.get("PYTHONPATH")])
        ),
    }
    log = tmp_path / "detector.log"
    detections = []
    rclpy.init()
    observer = Node("wakeword_observer")
    try:
        subscription = observer.create_subscription(
            Detection, TOPIC, detections.append, 10
        )
        with launch_detector(MODEL, log, env) as proc:
            spin_until(
                observer,
                proc,
                log,
                lambda: (
                    subscription.get_publisher_count() == 1
                    and "Listening for wake word" in log.read_text()
                ),
                "the microphone and matched publisher",
            )

            for clip, expected_count in (("negative", 0), ("positive", 1)):
                next_request = request.with_suffix(".next")
                next_request.write_text(str(fixtures / f"{clip}.wav"))
                next_request.replace(request)
                spin_until(
                    observer,
                    proc,
                    log,
                    lambda: not request.exists(),
                    f"playback of {clip}.wav",
                )
                deadline = time.monotonic() + 2.2
                spin_until(
                    observer,
                    proc,
                    log,
                    lambda: time.monotonic() >= deadline,
                    "the listener cooldown",
                )
                assert len(detections) == expected_count

            assert_one_detection(detections)

        assert proc.returncode == 0, log.read_text()
        assert "process has finished cleanly" in log.read_text()
    finally:
        observer.destroy_node()
        rclpy.try_shutdown()


class OpusEncoder:
    """Encode 16 kHz mono int16 PCM to raw Opus packets with the system libopus."""

    def __init__(self):
        self._lib = lib = ctypes.CDLL(ctypes.util.find_library("opus"))
        lib.opus_encoder_create.restype = ctypes.c_void_p
        lib.opus_encoder_create.argtypes = [
            ctypes.c_int32,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.opus_encode.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int32,
        ]
        error = ctypes.c_int()
        opus_application_audio = 2049
        self._encoder = lib.opus_encoder_create(
            16000, 1, opus_application_audio, ctypes.byref(error)
        )
        assert self._encoder, error.value
        self._packet = ctypes.create_string_buffer(4000)

    def encode(self, pcm):
        size = self._lib.opus_encode(
            self._encoder, pcm.ctypes.data, len(pcm), self._packet, len(self._packet)
        )
        assert size > 0, size
        return self._packet.raw[:size]


def audio_messages(path, audio_type, encoder):
    """20 ms foxglove_msgs audio messages for a clip and one second of silence."""
    with wave.open(str(path), "rb") as clip:
        pcm = np.frombuffer(clip.readframes(clip.getnframes()), "<i2")
    pcm = np.concatenate([pcm, np.zeros(16000 + -len(pcm) % CHUNK, np.int16)])
    for chunk in pcm.reshape(-1, CHUNK):
        if audio_type == "compressed":
            yield CompressedAudio(format="opus", data=encoder.encode(chunk))
        else:
            # Stereo exercises the downmix.
            stereo = np.repeat(chunk, 2).astype("<i2").tobytes()
            yield RawAudio(
                format="pcm-s16", sample_rate=16000, number_of_channels=2, data=stereo
            )


@pytest.mark.parametrize("audio_type", ["raw", "compressed"])
def test_audio_topic_publishes_one_detection(tmp_path, monkeypatch, audio_type):
    fixtures = fixture_dir()
    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", "62")
    encoder = OpusEncoder() if audio_type == "compressed" else None
    log = tmp_path / "detector.log"
    detections = []
    rclpy.init()
    source = Node("wakeword_audio_source")
    try:
        message_type = CompressedAudio if audio_type == "compressed" else RawAudio
        audio = source.create_publisher(message_type, "/robot/audio", 10)
        subscription = source.create_subscription(
            Detection, TOPIC, detections.append, 10
        )
        with launch_detector(MODEL, log, dict(os.environ), "audio_topic:=audio") as proc:
            spin_until(
                source,
                proc,
                log,
                lambda: (
                    subscription.get_publisher_count() == 1
                    and audio.get_subscription_count() == 1
                    and "Listening for wake word" in log.read_text()
                ),
                "the audio subscription and matched publisher",
            )
            for clip, expected_count in (("negative", 0), ("positive", 1)):
                next_send = time.monotonic()
                for message in audio_messages(
                    fixtures / f"{clip}.wav", audio_type, encoder
                ):
                    audio.publish(message)
                    # Real-time pacing keeps the best-effort subscriber from dropping chunks.
                    next_send += CHUNK / 16000
                    rclpy.spin_once(
                        source, timeout_sec=max(0.0, next_send - time.monotonic())
                    )
                deadline = time.monotonic() + 0.5
                spin_until(
                    source,
                    proc,
                    log,
                    lambda: time.monotonic() >= deadline,
                    "late detections",
                )
                assert len(detections) == expected_count, log.read_text()

            assert_one_detection(detections)
            assert "Dropping invalid audio" not in log.read_text()

        assert proc.returncode == 0, log.read_text()
        assert "process has finished cleanly" in log.read_text()
    finally:
        source.destroy_node()
        rclpy.try_shutdown()


def test_audio_topic_rejects_other_types(tmp_path, monkeypatch):
    monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", "63")
    rclpy.init()
    source = Node("wakeword_text_source")
    try:
        source.create_publisher(String, "/robot/audio", 10)
        result = subprocess.run(
            [*LAUNCH, f"model_path:={MODEL}", "namespace:=robot", "audio_topic:=audio"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=15,
        )
        assert "/robot/audio must have one type from" in result.stdout
        assert "std_msgs/msg/String" in result.stdout
    finally:
        source.destroy_node()
        rclpy.try_shutdown()
