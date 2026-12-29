"""Pure tests for SenseVoice output normalization."""

from shiyan.stt.sensevoice import SenseVoiceTranscriber


def test_engine_metadata_tags_are_removed() -> None:
    raw = "<|zh|><|HAPPY|><|Speech|>你好<|_ Speech|> world"

    assert SenseVoiceTranscriber._clean_engine_tags(raw) == "你好 world"


def test_text_without_tags_is_unchanged() -> None:
    assert SenseVoiceTranscriber._clean_engine_tags("你好 English") == "你好 English"
