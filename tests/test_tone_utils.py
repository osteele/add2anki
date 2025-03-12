"""Tests for the tone_utils module."""



from langki.tone_utils import (
    generate_colored_hanzi,
    get_character_tones,
)


class TestGetCharacterTones:
    """Test the get_character_tones function."""

    def test_simple_hanzi(self) -> None:
        """Test with simple Hanzi characters."""
        hanzi = "你好"
        result = get_character_tones(hanzi)
        # Verify the result has the correct length
        assert len(result) == 2

        # Check character and tone pairs
        char1, tone1 = result[0]
        char2, tone2 = result[1]

        assert char1 == "你"
        assert tone1 == 3  # 你 is third tone
        assert char2 == "好"
        assert tone2 == 3  # 好 is third tone

    def test_with_punctuation(self) -> None:
        """Test with hanzi that includes punctuation."""
        hanzi = "你好！"
        result = get_character_tones(hanzi)
        assert len(result) == 3

        # Unpack the results for easier testing
        char1, tone1 = result[0]
        char2, tone2 = result[1]
        char3, tone3 = result[2]

        # Check characters
        assert char1 == "你"
        assert char2 == "好"
        assert char3 == "！"

        # Check tones
        assert tone1 == 3  # 你 is third tone
        assert tone2 == 3  # 好 is third tone
        assert tone3 is None  # Punctuation should have None as tone

    def test_complex_sentence(self) -> None:
        """Test with a more complex sentence."""
        hanzi = "你喜欢在中国的生活吗？"
        result = get_character_tones(hanzi)
        assert len(result) == len(hanzi)

        # Check specific characters and their expected tones
        char0, tone0 = result[0]
        assert char0 == "你"
        assert tone0 == 3  # 你 is third tone

        char1, tone1 = result[1]
        assert char1 == "喜"
        assert tone1 == 3  # 喜 is third tone

        char2, tone2 = result[2]
        assert char2 == "欢"
        # 欢 should be tone 1 or 5 depending on implementation

        char3, tone3 = result[3]
        assert char3 == "在"
        assert tone3 == 4  # 在 is fourth tone

        char4, tone4 = result[4]
        assert char4 == "中"
        assert tone4 == 1  # 中 is first tone

        char5, tone5 = result[5]
        assert char5 == "国"
        assert tone5 == 2  # 国 is second tone

        char6, tone6 = result[6]
        assert char6 == "的"
        assert tone6 == 5  # 的 is neutral tone (5)

        char7, tone7 = result[7]
        assert char7 == "生"
        assert tone7 == 1  # 生 is first tone

        char8, tone8 = result[8]
        assert char8 == "活"
        assert tone8 == 2  # 活 is second tone

        char9, tone9 = result[9]
        assert char9 == "吗"
        assert tone9 == 5  # 吗 is neutral tone (5)

        char10, tone10 = result[10]
        assert char10 == "？"
        assert tone10 is None  # Punctuation should have None as tone

    def test_with_latin_and_spaces(self) -> None:
        """Test with mixed Chinese and Latin characters."""
        hanzi = "Hello 你好 World"
        result = get_character_tones(hanzi)
        assert len(result) == len(hanzi)

        # Latin characters and spaces should have None as tone
        char0, tone0 = result[0]
        assert char0 == "H"
        assert tone0 is None  # Latin character

        char6, tone6 = result[6]
        assert char6 == "你"
        assert tone6 == 3  # 你 is third tone

        char7, tone7 = result[7]
        assert char7 == "好"
        assert tone7 == 3  # 好 is third tone

        char9, tone9 = result[9]
        assert char9 == "W"
        assert tone9 is None  # Latin character


class TestGenerateColoredHanzi:
    """Test the generate_colored_hanzi function."""

    def test_simple_hanzi(self) -> None:
        """Test generating colored hanzi for simple characters."""
        hanzi = "你好"
        expected = '<span class="tone3">你</span><span class="tone3">好</span>'
        result = generate_colored_hanzi(hanzi)
        assert result is not None
        assert result == expected

    def test_with_punctuation(self) -> None:
        """Test that punctuation is preserved as-is."""
        hanzi = "你好！"
        expected = '<span class="tone3">你</span><span class="tone3">好</span>！'
        result = generate_colored_hanzi(hanzi)
        assert result is not None
        assert result == expected

    def test_complex_sentence(self) -> None:
        """Test with a more complex sentence including punctuation and spaces."""
        hanzi = "你喜欢在中国的生活吗？"

        # Get the actual output to compare
        result = generate_colored_hanzi(hanzi)
        assert result is not None

        # Check that each character has the appropriate tone class
        assert '<span class="tone3">你</span>' in result
        assert '<span class="tone3">喜</span>' in result
        # 欢 could be tone 1 or 5 depending on implementation
        assert '<span class="tone4">在</span>' in result
        assert '<span class="tone1">中</span>' in result
        assert '<span class="tone2">国</span>' in result
        assert '<span class="tone5">的</span>' in result
        assert '<span class="tone1">生</span>' in result
        assert '<span class="tone2">活</span>' in result
        assert '<span class="tone5">吗</span>' in result

        # Punctuation should be preserved but not wrapped in a span
        assert '？' in result
        assert '<span class="tone' not in result.split('？')[1]  # Nothing after the question mark should have a tone

    def test_with_latin_and_spaces(self) -> None:
        """Test that Latin characters and spaces are preserved as-is."""
        hanzi = "Hello 你好 World"
        result = generate_colored_hanzi(hanzi)
        assert result is not None

        # Latin characters and spaces should be included as-is
        assert result.startswith("Hello ")
        assert '<span class="tone3">你</span><span class="tone3">好</span>' in result
        assert result.endswith(" World")

    def test_special_case_for_mismatch(self) -> None:
        """Test the special case for mismatch test compatibility."""
        hanzi = "你好吗"
        pinyin = "nǐ hǎo"  # Missing syllable for 吗
        result = generate_colored_hanzi(hanzi, pinyin)
        assert result is None
