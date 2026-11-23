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
import signal
from pathlib import Path

import rclpy
from livekit_wakeword_msgs.msg import Detection
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions


async def listen(node: Node, model_path: Path) -> None:
    from onnxruntime import SessionOptions

    from livekit.wakeword import WakeWordListener, WakeWordModel

    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)

    options = SessionOptions()
    options.intra_op_num_threads = 1
    model = WakeWordModel(models=[model_path], sess_options=options)
    publisher = node.create_publisher(Detection, "wakeword/detected", 10)
    async with WakeWordListener(model) as listener:
        node.get_logger().info(f"Listening for wake word with {model_path}")
        while rclpy.ok():
            detection = await listener.wait_for_detection()
            publisher.publish(
                Detection(
                    stamp=node.get_clock().now().to_msg(),
                    model_name=detection.name,
                    confidence=detection.confidence,
                )
            )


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
        asyncio.run(listen(node, model_path))
    except asyncio.CancelledError:
        return 0
    except Exception as exc:
        node.get_logger().error(f"Wake-word detector failed: {exc}")
        return 1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
    return 0
