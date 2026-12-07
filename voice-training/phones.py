"""Phone sets: English (General American, ARPAbet as CMUdict writes it) and German (MFA's German
dictionary, uvular R), each mapped to the alignment model's espeak IPA tokens (align.py) and to the
training symbols ("en/…", "de/…", as DiffSinger names language-specific phones).
"""

# ARPAbet (no stress digits) -> recogniser tokens. AH and ER differ by stress (see arpa_tokens).
ARPA = {
    'aa': ['ɑː'], 'ae': ['æ'], 'ah': ['ʌ'], 'ao': ['ɔː'], 'aw': ['aʊ'], 'ax': ['ə'], 'ay': ['aɪ'],
    'b': ['b'], 'ch': ['tʃ'], 'd': ['d'], 'dh': ['ð'], 'dx': ['ɾ'], 'eh': ['ɛ'], 'er': ['ɜː'],
    'ey': ['eɪ'], 'f': ['f'], 'g': ['ɡ'], 'hh': ['h'], 'ih': ['ɪ'], 'iy': ['iː'], 'jh': ['dʒ'],
    'k': ['k'], 'l': ['l'], 'm': ['m'], 'n': ['n'], 'ng': ['ŋ'], 'ow': ['oʊ'], 'oy': ['ɔɪ'],
    'p': ['p'], 'q': ['ʔ'], 'r': ['ɹ'], 's': ['s'], 'sh': ['ʃ'], 't': ['t'], 'th': ['θ'],
    'uh': ['ʊ'], 'uw': ['uː'], 'v': ['v'], 'w': ['w'], 'y': ['j'], 'z': ['z'], 'zh': ['ʒ'],
}
ARPA_VOWELS = {'aa', 'ae', 'ah', 'ao', 'aw', 'ax', 'ay', 'eh', 'er', 'ey', 'ih', 'iy', 'ow', 'oy', 'uh', 'uw'}


def arpa_tokens(phone: str) -> list[str]:
    """A CMUdict phone (stress digit allowed) as recogniser tokens: unstressed AH is a schwa, ER a hooked one."""
    base = phone.rstrip('012').lower()
    if base == 'ah' and phone.endswith('0'):
        return ['ə']
    if base == 'er' and phone.endswith('0'):
        return ['ɚ']
    return ARPA[base]


# MFA German phones -> recogniser tokens. Aspiration and syllabic marks have no token of their own.
GERMAN = {
    'a': ['a'], 'aː': ['aː'], 'ɐ': ['ɐ'], 'b': ['b'], 'ç': ['ç'], 'd': ['d'], 'e': ['e'], 'eː': ['eː'],
    'ɛ': ['ɛ'], 'ɛː': ['ɛː'], 'ə': ['ə'], 'f': ['f'], 'ɡ': ['ɡ'], 'h': ['h'], 'i': ['i'], 'iː': ['iː'],
    'ɪ': ['ɪ'], 'j': ['j'], 'k': ['k'], 'kʰ': ['k'], 'l': ['l'], 'm': ['m'], 'n': ['n'], 'ŋ': ['ŋ'],
    'o': ['o'], 'oː': ['oː'], 'ɔ': ['ɔ'], 'ø': ['ø'], 'øː': ['øː'], 'œ': ['œ'], 'p': ['p'], 'pʰ': ['p'],
    'pf': ['pf'], 'ʁ': ['ʁ'], 's': ['s'], 'ʃ': ['ʃ'], 't': ['t'], 'tʰ': ['t'], 'ts': ['ts'], 'tʃ': ['tʃ'],
    'u': ['u'], 'uː': ['uː'], 'ʊ': ['ʊ'], 'v': ['v'], 'x': ['x'], 'y': ['y'], 'yː': ['yː'], 'ʏ': ['y'],
    'z': ['z'], 'ʒ': ['ʒ'], 'dʒ': ['dʒ'], 'aj': ['aɪ'], 'aw': ['aʊ'], 'ɔʏ': ['ɔø'], 'ʔ': ['ʔ'],
    'n̩': ['n'], 'm̩': ['m'], 'l̩': ['l'], 'ɲ': ['ɲ'], 'c': ['c'], 'ɟ': ['ɟ'], 'ʎ': ['ʎ'], 'cʰ': ['c'],
    'ɾ': ['ɾ'], 'r': ['r'], 'w': ['w'], 'ɫ': ['l'], 'ɱ': ['m'],
}
GERMAN_VOWELS = {'a', 'aː', 'ɐ', 'e', 'eː', 'ɛ', 'ɛː', 'ə', 'i', 'iː', 'ɪ', 'o', 'oː', 'ɔ', 'ø', 'øː', 'œ',
                 'u', 'uː', 'ʊ', 'y', 'yː', 'ʏ', 'aj', 'aw', 'ɔʏ', 'n̩', 'm̩', 'l̩'}


def german_tokens(phone: str) -> list[str]:
    return GERMAN[phone]


def is_vowel(lang: str, phone: str) -> bool:
    if lang == 'en':
        return phone.rstrip('012').lower() in ARPA_VOWELS
    return phone in GERMAN_VOWELS
