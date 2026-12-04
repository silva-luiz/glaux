"""System-audio capture and speech segmentation.

Capture backends:
  * Windows: WASAPI loopback (pyaudiowpatch) - records whatever is playing on an output device.
  * macOS:   macOS has no built-in loopback, so we read from a virtual audio device
             (BlackHole) through sounddevice. See README for the one-time setup.

Every backend delivers mono float32 chunks at 16 kHz into `capture.out` (a queue).
"""
import logging
import queue
import sys
import threading

import numpy as np

log = logging.getLogger("glaux.audio")

SR = 16000            # sample rate expected by Whisper
FRAME = 480           # 30 ms at 16 kHz
IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
MAC_VIRTUAL_DEVICE = "BlackHole"


def _resample(a: np.ndarray, rate: int) -> np.ndarray:
    """Resample mono audio to 16 kHz (cheap but good enough for speech)."""
    if rate == SR:
        return a.astype(np.float32)
    if rate % SR == 0:  # e.g. 48 kHz -> average every 3 samples (acts as a simple low-pass filter)
        f = rate // SR
        n = len(a) // f * f
        return a[:n].reshape(-1, f).mean(axis=1).astype(np.float32)
    n_out = int(len(a) * SR / rate)
    return np.interp(np.linspace(0, len(a), n_out, endpoint=False), np.arange(len(a)), a).astype(np.float32)


# --------------------------------------------------------------------------- Windows
class _WasapiLoopbackCapture:
    def __init__(self, device_index: int | None = None):
        import pyaudiowpatch as pyaudio
        self._pa_mod = pyaudio
        self.p = pyaudio.PyAudio()
        self.device = self._pick_device(device_index)
        self.rate = int(self.device["defaultSampleRate"])
        self.channels = self.device["maxInputChannels"]
        self.name = self.device["name"]
        self.out: queue.Queue[np.ndarray] = queue.Queue()
        self.stream = None

    def _pick_device(self, index):
        if index is not None:
            return self.p.get_device_info_by_index(index)
        wasapi = self.p.get_host_api_info_by_type(self._pa_mod.paWASAPI)
        speakers = self.p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if speakers.get("isLoopbackDevice"):
            return speakers
        for lb in self.p.get_loopback_device_info_generator():
            if speakers["name"] in lb["name"]:
                return lb
        raise RuntimeError("Could not find the loopback device for the default audio output.")

    def _callback(self, data, frame_count, time_info, status):
        a = np.frombuffer(data, dtype=np.float32).reshape(-1, self.channels).mean(axis=1)
        self.out.put(_resample(a, self.rate))
        return (None, self._pa_mod.paContinue)

    def start(self):
        self.stream = self.p.open(
            format=self._pa_mod.paFloat32, channels=self.channels, rate=self.rate, input=True,
            input_device_index=self.device["index"], frames_per_buffer=int(self.rate * 0.05),
            stream_callback=self._callback,
        )
        self.stream.start_stream()

    def stop(self):
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
        self.p.terminate()

    @staticmethod
    def list_devices():
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        try:
            return [(d["index"], d["name"]) for d in p.get_loopback_device_info_generator()]
        finally:
            p.terminate()


# --------------------------------------------------------------------------- macOS (and others)
class _InputDeviceCapture:
    """Reads an input device with sounddevice. On macOS the default is the BlackHole
    virtual device, which receives a copy of the system audio via a Multi-Output Device."""

    def __init__(self, device_index: int | None = None):
        import sounddevice as sd
        self.sd = sd
        if device_index is None:
            device_index = self._find_virtual_device()
        info = sd.query_devices(device_index)
        self.device_index = device_index
        self.name = info["name"]
        self.rate = int(info["default_samplerate"])
        self.channels = max(1, min(2, int(info["max_input_channels"])))
        self.out: queue.Queue[np.ndarray] = queue.Queue()
        self.stream = None

    def _find_virtual_device(self) -> int:
        for i, d in enumerate(self.sd.query_devices()):
            if MAC_VIRTUAL_DEVICE.lower() in d["name"].lower() and d["max_input_channels"] > 0:
                return i
        raise RuntimeError(
            f"No '{MAC_VIRTUAL_DEVICE}' input device found. Install BlackHole 2ch and create a "
            "Multi-Output Device (see README), or pick a device with --device.")

    def _callback(self, indata, frames, time_info, status):
        self.out.put(_resample(indata.mean(axis=1), self.rate))

    def start(self):
        self.stream = self.sd.InputStream(
            device=self.device_index, channels=self.channels, samplerate=self.rate, dtype="float32",
            blocksize=int(self.rate * 0.05), callback=self._callback)
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()

    @staticmethod
    def list_devices():
        import sounddevice as sd
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]


_Backend = _WasapiLoopbackCapture if IS_WINDOWS else _InputDeviceCapture


def AudioCapture(device_index: int | None = None):
    """Returns the capture backend for the current OS (start(), stop(), .out queue, .name)."""
    return _Backend(device_index)


def list_capture_devices() -> list[tuple[int, str]]:
    return _Backend.list_devices()


# --------------------------------------------------------------------------- segmentation
class Segmenter(threading.Thread):
    """Groups audio into utterances using a simple energy-based voice detector.

    Emits ('partial', id, audio) every `partial_every` seconds while someone is speaking,
    and ('final', id, audio) once they pause for `silence_end` seconds (or the utterance
    reaches `max_len` seconds, in which case it is split)."""

    def __init__(self, source: queue.Queue, on_segment, silence_end=0.5, max_len=12.0,
                 partial_every=0.7, min_speech=0.35):
        super().__init__(daemon=True)
        self.source, self.on_segment = source, on_segment
        self.silence_end, self.max_len = silence_end, max_len
        self.partial_every, self.min_speech = partial_every, min_speech
        self.paused = False
        self.level = 0.0  # current loudness, for the UI level meter
        self._halt = threading.Event()  # (not "_stop": threading.Thread already uses that name)

    def stop(self):
        self._halt.set()

    def run(self):
        buf = np.zeros(0, dtype=np.float32)
        noise = 0.002
        preroll: list[np.ndarray] = []
        seg: list[np.ndarray] = []
        seg_id, speech_frames, silent_frames, since_partial = 0, 0, 0, 0
        in_speech = False

        frames_seen = 0
        while not self._halt.is_set():
            if frames_seen >= 5 * SR // FRAME:  # heartbeat every ~5 s of audio, for diagnosis
                frames_seen = 0
                log.info("heartbeat: in_speech=%s seg=%.1fs speech=%d silent=%d noise=%.4f "
                         "threshold=%.4f level=%.4f queued_chunks=%d paused=%s",
                         in_speech, len(seg) * FRAME / SR, speech_frames, silent_frames, noise,
                         max(0.006, noise * 3.0), self.level, self.source.qsize(), self.paused)
            try:
                chunk = self.source.get(timeout=0.1)
            except queue.Empty:
                # WASAPI delivers nothing while no audio is playing: treat that as silence.
                chunk = np.zeros(int(SR * 0.1), dtype=np.float32)
            if self.paused:
                buf, seg, preroll, in_speech = np.zeros(0, np.float32), [], [], False
                continue
            buf = np.concatenate([buf, chunk])

            while len(buf) >= FRAME:
                frames_seen += 1
                frame, buf = buf[:FRAME], buf[FRAME:]
                rms = float(np.sqrt(np.mean(frame ** 2)))
                self.level = rms
                is_speech = rms > max(0.006, noise * 3.0)
                if not is_speech:
                    noise = 0.95 * noise + 0.05 * rms  # track the background noise level

                if not in_speech:
                    preroll = (preroll + [frame])[-10:]  # keep 300 ms before speech starts
                    if is_speech:
                        in_speech, seg = True, list(preroll)
                        speech_frames, silent_frames, since_partial = 1, 0, 0
                        seg_id += 1
                    continue

                seg.append(frame)
                since_partial += 1
                if is_speech:
                    speech_frames, silent_frames = speech_frames + 1, 0
                else:
                    silent_frames += 1

                seg_sec = len(seg) * FRAME / SR
                ended = silent_frames * FRAME / SR >= self.silence_end
                if ended or seg_sec >= self.max_len:
                    if speech_frames * FRAME / SR >= self.min_speech:
                        # drop most of the trailing silence, keep ~240 ms
                        audio = np.concatenate(seg[: len(seg) - max(0, silent_frames - 8)])
                        log.info("final %d: %.1fs (%s, noise=%.4f)", seg_id, len(audio) / SR,
                                 "pause" if ended else "max length", noise)
                        self.on_segment("final", seg_id, audio)
                    in_speech, seg, preroll = False, [], []
                    if not ended:  # cut in the middle of speech: continue in a new segment
                        in_speech, seg_id, seg = True, seg_id + 1, []
                        speech_frames, silent_frames, since_partial = 0, 0, 0
                elif (since_partial * FRAME / SR >= self.partial_every and silent_frames == 0
                      and speech_frames * FRAME / SR >= self.min_speech):
                    # Only while the person is actually talking: a preview started during a pause
                    # would keep the worker busy right when the final sentence arrives.
                    since_partial = 0
                    self.on_segment("partial", seg_id, np.concatenate(seg))
