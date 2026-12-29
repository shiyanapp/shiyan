"""Tests for deterministic text cleaning pipeline (PIPE-001)."""

import pytest

from shiyan.pipeline.cleaner import clean, stage1_clean, stage3_postprocess


class TestStage1Clean:
    def test_empty_returns_empty(self) -> None:
        assert stage1_clean("") == ""
        assert stage1_clean("   ") == ""

    def test_whitespace_normalization(self) -> None:
        assert stage1_clean("hello  world") == "hello world"
        assert stage1_clean("  hello \t world  ") == "hello world"

    def test_unicode_whitespace(self) -> None:
        # En quad, em quad, etc.
        assert stage1_clean("hello\u2002world") == "hello world"

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Okay. Hello", "Hello"),
            ("Okay, hello", "hello"),
            ("Okay hello", "hello"),
            ("ok. Hello", "Hello"),
            ("嗯，你好", "你好"),
            ("嗯", ""),
            ("啊，测试", "测试"),
        ],
    )
    def test_hallucination_prefixes(self, raw: str, expected: str) -> None:
        assert stage1_clean(raw) == expected

    def test_no_false_positive_on_normal_text(self) -> None:
        assert stage1_clean("Okayama is a city") == "Okayama is a city"


class TestStage3Postprocess:
    def test_collapse_repeated_punctuation(self) -> None:
        assert stage3_postprocess("你好。。。") == "你好。"
        assert stage3_postprocess("hello,,,world") == "hello,world"
        assert stage3_postprocess("hello!!!") == "hello!"

    def test_collapse_multiple_spaces(self) -> None:
        assert stage3_postprocess("a   b") == "a b"

    def test_terminal_mode_forces_single_line(self) -> None:
        assert stage3_postprocess("line1\nline2", terminal_mode=True) == "line1 line2"
        assert stage3_postprocess("line1\r\nline2", terminal_mode=True) == "line1 line2"

    def test_terminal_mode_collapses_result_spaces(self) -> None:
        assert stage3_postprocess("a  \n  b", terminal_mode=True) == "a b"


class TestFullPipeline:
    def test_clean_full_pipeline(self) -> None:
        raw = "Okay.  你好。。。\n\nworld  "
        result = clean(raw)
        # Stage1 strips Okay. and normalizes h-space; Stage3 collapses repeated punctuation.
        # Paragraph breaks are preserved in non-terminal mode.
        assert result == "你好。\n\nworld"

    def test_clean_terminal_mode(self) -> None:
        raw = "Okay.  你好。。。\n\nworld  "
        result = clean(raw, terminal_mode=True)
        assert result == "你好。 world"

    def test_clean_preserves_normal_text(self) -> None:
        raw = "This is a normal sentence with spaces."
        assert clean(raw) == raw
