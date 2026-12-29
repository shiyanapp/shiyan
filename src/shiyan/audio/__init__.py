"""Audio subsystem: capture, artifacts, and session control (no STT dependency)."""

from shiyan.audio.artifact import AudioArtifact, AudioArtifactState, verify_artifact
from shiyan.audio.session import AudioRecordingSession, RecordingSessionError
from shiyan.audio.source import (
    AudioDeviceError,
    AudioFormat,
    AudioSource,
    MockAudioSource,
    NativeAudioSource,
)

__all__ = [
    "AudioArtifact",
    "AudioArtifactState",
    "AudioDeviceError",
    "AudioFormat",
    "AudioRecordingSession",
    "AudioSource",
    "MockAudioSource",
    "NativeAudioSource",
    "RecordingSessionError",
    "verify_artifact",
]
