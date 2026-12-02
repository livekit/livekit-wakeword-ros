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

"""Publish local wake-word detections to ROS 2."""

import asyncio
import ctypes
import ctypes.util
import signal
import time
from pathlib import Path

import numpy as np
import rclpy
from livekit_wakeword_msgs.msg import Detection
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions

MODEL_RATE = 16000
# The WakeWordListener defaults, so topic audio behaves like the microphone.
THRESHOLD = 0.5
DEBOUNCE = 2.0


def load_model(model_path: Path, sample_rate: int = MODEL_RATE):
    from onnxruntime import SessionOptions

    from livekit.wakeword import WakeWordModel

    options = SessionOptions()
    options.intra_op_num_threads = 1
    return WakeWordModel(
        models=[model_path], sess_options=options, sample_rate=sample_rate
    )


def publish_detection(node: Node, publisher, name: str, confidence: float) -> None:
    publisher.publish(
        Detection(
            stamp=node.get_clock().now().to_msg(),
            model_name=name,
            confidence=confidence,
        )
    )


async def listen(node: Node, model_path: Path, publisher) -> None:
    from livekit.wakeword import WakeWordListener

    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)

    async with WakeWordListener(load_model(model_path)) as listener:
        node.get_logger().info(f"Listening for wake word with {model_path}")
        while rclpy.ok():
            detection = await listener.wait_for_detection()
            publish_detection(node, publisher, detection.name, detection.confidence)


class OpusDecoder:
    """Decode raw Opus packets to 16 kHz mono int16 PCM with the system libopus."""

    def __init__(self) -> None:
        path = ctypes.util.find_library("opus")
        if path is None:
            raise RuntimeError("compressed audio needs libopus (apt install libopus0)")
        self._lib = lib = ctypes.CDLL(path)
        lib.opus_decoder_create.restype = ctypes.c_void_p
        lib.opus_decoder_create.argtypes = [
            ctypes.c_int32,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.opus_decode.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
        ]
        error = ctypes.c_int()
        # Opus downmixes stereo packets to the one decoded channel.
        self._decoder = lib.opus_decoder_create(MODEL_RATE, 1, ctypes.byref(error))
        if not self._decoder:
            raise RuntimeError(f"cannot create the Opus decoder (error {error.value})")
        self._pcm = np.empty(MODEL_RATE * 120 // 1000, np.int16)  # longest packet

    def decode(self, packet: bytes):
        count = self._lib.opus_decode(
            self._decoder, packet, len(packet), self._pcm.ctypes.data, len(self._pcm), 0
        )
        return self._pcm[:count] if count > 0 else None


def raw_pcm(message):
    """Mono PCM from a foxglove_msgs/RawAudio message, or None if the message is invalid."""
    channels = message.number_of_channels
    if (
        message.format != "pcm-s16"
        or channels == 0
        or message.sample_rate == 0
        or len(message.data) % (2 * channels)
    ):
        return None
    samples = np.frombuffer(message.data, "<i2")
    if channels == 1:
        return samples
    return samples.reshape(-1, channels).mean(axis=1) / 32768.0


AUDIO_TYPES = ("foxglove_msgs/msg/RawAudio", "foxglove_msgs/msg/CompressedAudio")


def wait_for_audio_type(node: Node, topic: str) -> str:
    """Wait for a publisher on the topic and return its foxglove_msgs audio type."""
    logged = False
    while rclpy.ok():
        types = dict(node.get_topic_names_and_types()).get(topic, [])
        if types:
            if len(types) != 1 or types[0] not in AUDIO_TYPES:
                raise ValueError(
                    f"{topic} must have one type from {', '.join(AUDIO_TYPES)}, found {types}"
                )
            return types[0]
        if not logged:
            node.get_logger().info(f"Waiting for a publisher on {topic}")
            logged = True
        rclpy.spin_once(node, timeout_sec=0.1)
    raise KeyboardInterrupt


def subscribe(node: Node, model_path: Path, publisher, topic: str):
    from foxglove_msgs.msg import CompressedAudio, RawAudio

    # SIGTERM then stops the node like SIGINT.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    topic = node.resolve_topic_name(topic)
    audio_type = wait_for_audio_type(node, topic)
    decoder = OpusDecoder() if audio_type.endswith("CompressedAudio") else None
    model = None
    last_detection = {}

    def on_audio(message) -> None:
        nonlocal model
        if decoder is None:
            audio, rate = raw_pcm(message), message.sample_rate
        elif message.format == "opus" and message.data:
            audio, rate = decoder.decode(bytes(message.data)), MODEL_RATE
        else:
            audio = None
        if audio is None:
            node.get_logger().warn(
                f"Dropping invalid audio on {sub.topic_name}", throttle_duration_sec=5.0
            )
            return
        if model is None or model.sample_rate != rate:
            node.get_logger().info(f"Audio on {sub.topic_name} is {rate} Hz")
            model = load_model(model_path, rate)
        now = time.monotonic()
        for name, score in model.predict(audio).items():
            if score >= THRESHOLD and now - last_detection.get(name, -DEBOUNCE) >= DEBOUNCE:
                last_detection[name] = now
                model.reset()
                publish_detection(node, publisher, name, score)
                break

    message_type = RawAudio if decoder is None else CompressedAudio
    sub = node.create_subscription(message_type, topic, on_audio, qos_profile_sensor_data)
    node.get_logger().info(
        f"Listening for wake word with {model_path} on {sub.topic_name}"
    )
    # The timeout lets Python run the signal handlers between waits.
    while rclpy.ok():
        rclpy.spin_once(node, timeout_sec=0.1)


def main(args=None) -> int:
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    node = Node("livekit_wakeword")
    try:
        model_path = Path(node.declare_parameter("model_path", "").value)
        if (
            not model_path.is_absolute()
            or model_path.suffix != ".onnx"
            or not model_path.is_file()
        ):
            raise ValueError(
                f"model_path must name an existing absolute .onnx file: {model_path}"
            )
        audio_topic = node.declare_parameter("audio_topic", "").value
        publisher = node.create_publisher(Detection, "wakeword/detected", 10)
        if audio_topic:
            subscribe(node, model_path, publisher, audio_topic)
        else:
            asyncio.run(listen(node, model_path, publisher))
    except (asyncio.CancelledError, KeyboardInterrupt):
        return 0
    except Exception as exc:
        node.get_logger().error(f"Wake-word detector failed: {exc}")
        return 1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
    return 0
