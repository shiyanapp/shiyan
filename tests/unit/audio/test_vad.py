"""Pure VAD padding and STT chunking tests."""

from shiyan.audio.vad import SpeechSegment, apply_padding, chunk_segments


def test_padding_preserves_words_and_merges_overlap() -> None:
    segments = (SpeechSegment(3200, 6400), SpeechSegment(6800, 8000))

    padded = apply_padding(segments, total_samples=16_000, padding_ms=200)

    # 200ms at 16kHz is 3200 samples; the two padded regions merge.
    assert padded == (SpeechSegment(0, 11_200),)


def test_padding_clamps_to_audio_bounds() -> None:
    padded = apply_padding((SpeechSegment(100, 15_900),), 16_000, padding_ms=200)
    assert padded == (SpeechSegment(0, 16_000),)


def test_stt_chunks_follow_vad_boundaries_and_have_overlap() -> None:
    segments = (
        SpeechSegment(16_000, 32_000),
        SpeechSegment(48_000, 64_000),
        SpeechSegment(160_000, 176_000),
    )

    chunks = chunk_segments(segments, max_duration_seconds=5, overlap_ms=200)

    assert len(chunks) == 2
    assert chunks[0].start_sample == 12_800
    assert chunks[0].end_sample == 67_200
    assert chunks[1].start_sample == 156_800
    assert all(chunk.end_sample > chunk.start_sample for chunk in chunks)


def test_empty_segments_produce_no_chunks() -> None:
    assert chunk_segments(()) == ()
