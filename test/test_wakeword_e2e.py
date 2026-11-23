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

import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import rclpy
from livekit_wakeword_msgs.msg import Detection
from rclpy.node import Node

LAUNCH = ["ros2", "launch", "livekit_wakeword_ros", "wakeword.launch.py"]
TOPIC = "/robot/wakeword/detected"


@contextmanager
def launch_detector(model, log, env):
    with log.open("w") as output:
        proc = subprocess.Popen(
            [*LAUNCH, f"model_path:={model}", "namespace:=robot"],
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
    fixture_dir = Path(__file__).resolve().parent / "fixtures"
    fixtures = Path(os.environ.get("WAKEWORD_TEST_FIXTURES", fixture_dir)).resolve()
    for filename in ("positive.wav", "negative.wav"):
        assert (
            fixtures / filename
        ).is_file(), f"Missing wake-word fixture {fixtures / filename}"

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
        with launch_detector(Path("/models/hey_livekit.onnx"), log, env) as proc:

            def spin_until(condition, description, timeout=20.0):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    assert proc.poll() is None, log.read_text()
                    rclpy.spin_once(observer, timeout_sec=0.05)
                    if condition():
                        return
                pytest.fail(f"Timed out waiting for {description}:\n{log.read_text()}")

            spin_until(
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
                spin_until(lambda: not request.exists(), f"playback of {clip}.wav")
                deadline = time.monotonic() + 2.2
                spin_until(
                    lambda: time.monotonic() >= deadline, "the listener cooldown"
                )
                assert len(detections) == expected_count

            (detection,) = detections
            assert isinstance(detection, Detection)
            assert detection.model_name == "hey_livekit"
            assert detection.stamp.sec > 0
            assert 0.5 <= detection.confidence <= 1.0

        assert proc.returncode == 0, log.read_text()
        assert "process has finished cleanly" in log.read_text()
    finally:
        observer.destroy_node()
        rclpy.try_shutdown()
