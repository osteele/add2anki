"""Type stubs for the dragonmapper.hanzi module."""

from typing import List, Literal, Union, overload

# Constants for identify() return values
UNKNOWN: Literal[0] = 0
TRAD: Literal[1] = 1
TRADITIONAL: Literal[1] = 1
SIMP: Literal[2] = 2
SIMPLIFIED: Literal[2] = 2
BOTH: Literal[3] = 3
MIXED: Literal[4] = 4

@overload
def to_pinyin(s: str, delimiter: str = " ", all_readings: bool = False, container: str = "[]", accented: bool = True) -> str: ...

@overload
def to_pinyin(s: List[str], delimiter: str = " ", all_readings: bool = False, container: str = "[]", accented: bool = True) -> List[str]: ...

def identify(s: str) -> Literal[0, 1, 2, 3, 4]:
    """
    Identify what kind of Chinese characters a string contains.

    Returns:
        UNKNOWN, TRADITIONAL, SIMPLIFIED, BOTH, or MIXED
    """
    ...

def has_chinese(s: str) -> bool:
    """Check if a string has Chinese characters."""
    ...

def is_traditional(s: str) -> bool:
    """Check if a string's Chinese characters are Traditional."""
    ...

def is_simplified(s: str) -> bool:
    """Check if a string's Chinese characters are Simplified."""
    ...

def to_zhuyin(s: Union[str, List[str]], delimiter: str = " ", all_readings: bool = False, container: str = "[]") -> Union[str, List[str]]:
    """Convert Chinese characters to Zhuyin (Bopomofo)."""
    ...

def to_ipa(s: Union[str, List[str]], delimiter: str = " ", all_readings: bool = False, container: str = "[]") -> Union[str, List[str]]:
    """Convert Chinese characters to IPA."""
    ...

def to_jyutping(s: Union[str, List[str]], delimiter: str = " ", all_readings: bool = False, container: str = "[]") -> Union[str, List[str]]:
    """Convert Chinese characters to Jyutping."""
    ...

def to_wadegiles(s: Union[str, List[str]], delimiter: str = " ", all_readings: bool = False, container: str = "[]") -> Union[str, List[str]]:
    """Convert Chinese characters to Wade-Giles."""
    ...

def simplified_to_traditional(s: Union[str, List[str]]) -> Union[str, List[str]]:
    """Convert Simplified Chinese characters to Traditional Chinese."""
    ...

def traditional_to_simplified(s: Union[str, List[str]]) -> Union[str, List[str]]:
    """Convert Traditional Chinese characters to Simplified Chinese."""
    ...
