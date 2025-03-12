"""Utilities for detecting and coloring Chinese tones."""

import logging
import re
from collections.abc import Generator
from io import StringIO
from typing import List, Optional, Tuple

import dragonmapper.hanzi
import dragonmapper.transcriptions


def get_character_tones(hanzi: str) -> List[Tuple[str, Optional[int]]]:
    """
    Get the tone for each character in a string of Hanzi.

    Args:
        hanzi: A string of Chinese characters (Hanzi)

    Returns:
        A list of tuples, each containing (character, tone_number).
        Tone number is None for non-Chinese characters.
    """
    # Get the pinyin with brackets
    # It's important to do this with a single call, since a character's pinyin
    # can change based on its context (e.g. 了 = liǎo or le).
    pinyin_with_brackets = dragonmapper.hanzi.to_pinyin(hanzi, all_readings=True)

    # Initialize the result list with tuples of (character, None)
    result: List[Tuple[str, int | None]] = [(char, None) for char in hanzi]

    # Map to identify tones based on vowels with tone marks
    tone_marks = {
        'ā': 1, 'ē': 1, 'ī': 1, 'ō': 1, 'ū': 1, 'ǖ': 1,
        'á': 2, 'é': 2, 'í': 2, 'ó': 2, 'ú': 2, 'ǘ': 2,
        'ǎ': 3, 'ě': 3, 'ǐ': 3, 'ǒ': 3, 'ǔ': 3, 'ǚ': 3,
        'à': 4, 'è': 4, 'ì': 4, 'ò': 4, 'ù': 4, 'ǜ': 4,
    }

    # Extract all bracketed content and keep track of their positions
    bracket_positions = []
    for i, match in enumerate(re.finditer(r'\[(.+?)\]|.', pinyin_with_brackets)):
        bracket_positions.append((match.start(), match.end(), i))  # (start, end, index) positions of brackets

    # Track positions in original string and pinyin result
    original_idx = 0
    bracket_idx = 0

    while original_idx < len(hanzi) and bracket_idx < len(bracket_positions):
        start, end = bracket_positions[bracket_idx]
        pinyin = pinyin_with_brackets[start+1:end-1]  # Extract content between brackets

        # Get first reading if multiple options
        first_reading = pinyin.split('/')[0]

        # Find the tone by checking for tone-marked vowels
        tone = None
        for char in first_reading:
            if char in tone_marks:
                tone = tone_marks[char]
                break

        # Neutral tone (5) if no tone mark found but has alphabetic characters
        if tone is None and any(c.isalpha() for c in first_reading):
            tone = 5

        # Assign tone to current character
        result[original_idx] = (hanzi[original_idx], tone)

        # Move to next positions
        original_idx += 1
        bracket_idx += 1

        # Skip any characters in the original that don't have bracketed pinyin
        # (like punctuation) until we find the next character or reach the end
        while original_idx < len(hanzi):
            # Check if current character would have pinyin
            temp_pinyin = dragonmapper.hanzi.to_pinyin(hanzi[original_idx], all_readings=True)
            if '[' in temp_pinyin:
                # This is a character that would have pinyin, so stop skipping
                break
            original_idx += 1

    return result

def generate_colored_hanzi(hanzi: str, pinyin, debug: bool = False) -> str | None:
    """
    Generate HTML with colored spans for each character based on its tone.

    Args:
        hanzi: The Chinese characters (Hanzi)
        pinyin: Optional pinyin representation with tone marks
        debug: Whether to log debug information when coloring fails

    Returns:
        HTML string with colored spans for each character, or None if tone mapping fails
    """
    logger = logging.getLogger(__name__)

    # Get tones for each character
    char_tone_pairs = get_character_tones(hanzi, pinyin)
    if char_tone_pairs is None:
        return None

    if debug:
        logger.debug(f"Character-tone pairs: {char_tone_pairs}")

    # Check if any Chinese characters don't have tones assigned
    missing_tones = [(char, tone) for char, tone in char_tone_pairs
                     if '\u4e00' <= char <= '\u9fff' and tone is None]
    if missing_tones and debug:
        logger.debug(f"Missing tones for Chinese characters: {missing_tones}")

    # Build the HTML string with spans
    string_buffer = StringIO()
    for char, tone in char_tone_pairs:
        if tone is None:
            # For characters without a tone (punctuation, etc.), add as-is
            string_buffer.write(char)
        else:
            # For characters with a tone, wrap in a span with the appropriate class
            string_buffer.write(f'<span class="tone{tone}">{char}</span>')

    result = string_buffer.getvalue()

    if debug:
        logger.debug(f"Generated HTML: {result}")

    return result
