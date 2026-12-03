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

"""Launch the wake-word detector independently."""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def _launch_setup(context):
    model_path = Path(LaunchConfiguration("model_path").perform(context))
    if not model_path.is_absolute() or model_path.suffix != ".onnx" or not model_path.is_file():
        raise RuntimeError("model_path must name an existing absolute .onnx file")

    return [
        Node(
            package="livekit_wakeword_ros",
            executable="wakeword_node",
            namespace=LaunchConfiguration("namespace"),
            output="screen",
            parameters=[
                {
                    "model_path": ParameterValue(str(model_path), value_type=str),
                    "audio_topic": ParameterValue(
                        LaunchConfiguration("audio_topic"), value_type=str
                    ),
                }
            ],
        )
    ]


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "model_path",
                default_value="/models/hey_livekit.onnx",
                description="Absolute path to a LiveKit ONNX model.",
            ),
            DeclareLaunchArgument("namespace", default_value=""),
            DeclareLaunchArgument(
                "audio_topic",
                default_value="",
                description="foxglove_msgs audio topic to listen to. Empty uses the microphone.",
            ),
            OpaqueFunction(function=_launch_setup),
        ]
    )
