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

"""Supply recorded microphone frames to the real listener during the test."""

import os
import time
import wave
from pathlib import Path

paInt16 = 8


class PyAudio:
    # The upstream listener opens the device with this method.
    def open(self, *, channels, rate, **device):  # noqa: A003
        assert device["format"] == paInt16 and device["input"]
        assert channels == 1 and rate == 16000
        self.rate = rate
        self.request = Path(os.environ["WAKEWORD_MIC_REQUEST"])
        self.clip = None
        return self

    def read(self, frames, *, exception_on_overflow):
        time.sleep(frames / self.rate)
        if self.clip is None and self.request.is_file():
            self.clip = wave.open(self.request.read_text().strip(), "rb")
            audio_format = (
                self.clip.getnchannels(),
                self.clip.getsampwidth(),
                self.clip.getframerate(),
            )
            assert audio_format == (1, 2, self.rate)
        frame = self.clip.readframes(frames) if self.clip else b""
        if self.clip and not frame:
            self.close()
            self.request.unlink()
        return frame.ljust(frames * 2, b"\0")

    def stop_stream(self):
        pass

    def close(self):
        if self.clip:
            self.clip.close()
            self.clip = None

    def terminate(self):
        pass
