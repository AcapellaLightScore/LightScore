"""Lyrics to phones. English: CMUdict (General American). German: the Montreal Forced Aligner's German
dictionary (CC BY 4.0; uvular R, vocalised R as ɐ), compounds split into dictionary words, and
espeak-ng as the last resort for both. Each word reports where its phones came from, so unknown
words can be checked.
"""
import os, re, subprocess, sys, unicodedata
import cmudict
from phones import ARPA, GERMAN, GERMAN_VOWELS, arpa_tokens, german_tokens, is_vowel

MFA_REPO = 'https://github.com/MontrealCorpusTools/mfa-models.git'
MFA_PATH = 'dictionary/german/mfa/german_mfa.dict'


def fetch_german_dict(cache: str) -> str:
    """The MFA German dictionary, fetched once into `cache` (a sparse git checkout, about 5 MB)."""
    path = os.path.join(cache, 'mfa-models', MFA_PATH)
    if not os.path.exists(path):
        os.makedirs(cache, exist_ok=True)
        repo = os.path.join(cache, 'mfa-models')
        subprocess.run(['git', 'clone', '-q', '--depth', '1', '--filter=blob:none', '--sparse', MFA_REPO, repo], check=True)
        subprocess.run(['git', '-C', repo, 'sparse-checkout', 'set', 'dictionary/german/mfa'], check=True)
    return path


# Slips of the MFA German dictionary, found by ear (word: phones).
GERMAN_FIXES = {
    'zoo': ['ts', 'oː'],
    # 'ner, 'nen, 'nem (einer, einen, einem): sung with a schwa ("zu 'ner Taube": na, not "neer").
    'ner': ['n', 'ɐ'],
    'nen': ['n', 'ə', 'n'],
    'nem': ['n', 'ə', 'm'],
}

# German words written over more notes than the dictionary gives them syllables: (word, notes): phones.
GERMAN_BY_NOTES = {('fiesta', 3): ['f', 'iː', 'ɛ', 's', 't', 'a']}          # the dictionary: fiːsta

# English words read two ways: the one songs mean (the wind blows, tears are cried). The dictionary
# lists the verb first; to wind, to tear are rare in lyrics.
ENGLISH_SUNG = {
    'wind': ['w', 'ih1', 'n', 'd'],
    'winds': ['w', 'ih1', 'n', 'd', 'z'],
    'tears': ['t', 'ih1', 'r', 'z'],
}

# English words often misspelt in scores: read as meant (pheonix came out as fe-o-nix).
ENGLISH_MISSPELT = {'pheonix': 'phoenix'}

# Aspiration and the palatal allophones of k/g are not separate sounds for a singer.
ASPIRATED = {'pʰ': 'p', 'tʰ': 't', 'kʰ': 'k', 'cʰ': 'k', 'c': 'k', 'ɟ': 'ɡ'}
SYLLABIC = {'n̩': ['ə', 'n'], 'm̩': ['ə', 'm'], 'l̩': ['ə', 'l']}

# espeak-ng's German and English IPA, as the phones used here.
ESPEAK_DE = {'ɑː': ['aː'], 'ɾ': ['ʁ'], 'r': ['ʁ'], 'ɜ': ['ɐ'], 'ɔø': ['ɔʏ'], 'aɪ': ['aj'], 'aʊ': ['aw'], 'ɑ': ['a'], 'ɐ': ['ɐ'], 'ʔ': [],
             # espeak-ng writes its phoneme UR (durch, kurz, wurde) as two question marks: the syllable was lost.
             '??': ['ʊ', 'ʁ'],
             # English words in German text, read by its English voice.
             'ɹ': ['ʁ'], 'ɛɪ': ['ɛ', 'j'], 'eɪ': ['ɛ', 'j'], 'ɒ': ['ɔ'], 'ʌ': ['a'], 'əʊ': ['oː'], 'oʊ': ['oː'], 'eə': ['ɛː'], 'ɔː': ['ɔ'],
             'ɜː': ['œ'], 'əl': ['ə', 'l'], 'ɑ̃': ['a', 'ŋ'], 'aɪə': ['aj', 'ə'], 'ɔɪ': ['ɔʏ'], 'θ': ['s'], 'ð': ['z'], 'iə': ['iː', 'ə'],
             'ʊə': ['uː', 'ə'], 'æ': ['ɛ']}
ESPEAK_EN = {
    'ɑː': ['aa1'], 'ɑ': ['aa1'], 'æ': ['ae1'], 'ʌ': ['ah1'], 'ə': ['ah0'], 'ɐ': ['ah0'], 'ɔː': ['ao1'], 'ɔ': ['ao1'], 'aʊ': ['aw1'],
    'aɪ': ['ay1'], 'ɛ': ['eh1'], 'ɜː': ['er1'], 'ɚ': ['er0'], 'eɪ': ['ey1'], 'ɪ': ['ih1'], 'ᵻ': ['ih0'], 'i': ['iy0'], 'iː': ['iy1'],
    'oʊ': ['ow1'], 'ɔɪ': ['oy1'], 'ʊ': ['uh1'], 'uː': ['uw1'], 'u': ['uw1'], 'ɾ': ['dx'], 'əl': ['ah0', 'l'], 'ɑːɹ': ['aa1', 'r'],
    'ɔːɹ': ['ao1', 'r'], 'oːɹ': ['ao1', 'r'], 'ɛɹ': ['eh1', 'r'], 'ɪɹ': ['ih1', 'r'], 'ʊɹ': ['uh1', 'r'], 'aɪɚ': ['ay1', 'er0'],
    'aɪə': ['ay1', 'ah0'], 'b': ['b'], 'd': ['d'], 'f': ['f'], 'ɡ': ['g'], 'h': ['hh'], 'dʒ': ['jh'], 'k': ['k'], 'l': ['l'], 'm': ['m'],
    'n': ['n'], 'ŋ': ['ng'], 'p': ['p'], 'ɹ': ['r'], 's': ['s'], 'ʃ': ['sh'], 't': ['t'], 'tʃ': ['ch'], 'θ': ['th'], 'ð': ['dh'],
    'v': ['v'], 'w': ['w'], 'j': ['y'], 'z': ['z'], 'ʒ': ['zh'], 'ʔ': ['q'], 'n̩': ['ah0', 'n'], 'iə': ['iy0', 'ah0'], 'oː': ['ao1'], 'x': ['k'], 'r': ['r'], 'ɬ': ['l'],
}


def espeak(word: str, voice: str) -> list[str]:
    out = subprocess.run(['espeak-ng', '-v', voice, '-q', '--ipa', '--sep=_', word], capture_output=True, text=True).stdout
    out = re.sub(r'\([a-z-]+\)', '_', out)            # "(en)": another language's voice reads what follows
    return [p.strip('ˈˌ') for p in out.replace('\n', '_').replace(' ', '_').split('_') if p.strip('ˈˌ')]


def from_espeak(phones: list[str], names: dict[str, list[str]], known=()) -> list[str]:
    """espeak's phones by our names. One we have no name for is taken apart sign by sign, and what is left over
    is reported: dropped in silence, it took a syllable with it (durchzudreh'n)."""
    out = []
    for p in phones:
        if p in names or p in known:
            out += names.get(p, [p])
            continue
        parts = [q for c in p for q in names.get(c, [c] if c in known else [])]
        if not parts:
            print(f'espeak: no name for {p!r} in {phones}', file=sys.stderr)
        out += parts
    return out


class G2P:
    def __init__(self, german_dict: str):
        self.cmu = cmudict.dict()
        self.de: dict[str, list[list[str]]] = {}
        for line in open(german_dict, encoding='utf-8'):
            parts = line.rstrip('\n').split('\t')
            if len(parts) >= 2:
                self.de.setdefault(parts[0], []).append(parts[-1].split())

    def known(self, word: str, lang: str) -> bool:
        return word in (self.cmu if lang == 'en' else self.de)

    def language(self, words: list[str], hint: str = 'de') -> str:
        """The language of a line: by which dictionary knows more of its words (umlauts count for German)."""
        words = [w for w in words if not (VOCABLE.match(w) or HUM.match(w))]     # scat and hums belong to no language
        de = sum(1 for w in words if w in self.de) + 2 * sum(1 for w in words if re.search('[äöüß]', w))
        en = sum(1 for w in words if w in self.cmu)
        return 'de' if de > en else 'en' if en > de else hint

    def german(self, word: str) -> tuple[list[str], str]:
        if word in GERMAN_FIXES:
            return list(GERMAN_FIXES[word]), 'fixed'
        hum = hum_phones(word, 'de')
        if hum:
            return hum, 'hum'
        # Scat without a vowel (dm, bn, db): a hummed attack, never a word (the dictionary reads "dm"
        # as D-Mark, espeak spells "bm" out letter by letter). Sung as "dum": without a vowel the voice
        # hummed fast "dm dm" through, the d lost; a short u came closest (owner's listening test).
        bare = re.fullmatch(r'([bdtgkh])([mn]|[bdtgk])', word)
        if bare:
            c1, c2 = (VOCABLE_CONS.get(c, c) for c in bare.groups())
            return ([c1, 'ʊ', c2] if c2 in ('m', 'n') else [c1, 'ə', c2]), 'vocable'
        vocable = VOCABLE.match(word)
        # Not a dictionary word, or one the dictionary reads as a letter name or abbreviation with a
        # short open vowel ("di", "ba"): a sung syllable.
        if vocable and (word not in self.de or (not vocable.group(3) and self.de[word][0][-1] in VOCABLE_SHORT.values())
                        or (vocable.group(1) and self.de[word][0][0] in GERMAN_VOWELS)):   # "mi" spelt out as ɛm-iː
            return vocable_phones(vocable), 'vocable'
        # The MFA dictionary spells ß as ss throughout (weiss, gross, strasse).
        if 'ß' in word and word not in self.de and word.replace('ß', 'ss') in self.de:
            word = word.replace('ß', 'ss')
        if word in self.de:
            # Sung German keeps the schwa of "-en", "-el", "-em": prefer the variant without syllabic consonants.
            variants = [self._german_clean(v) for v in self.de[word]]
            # Several pronunciations (some casual, "wir" as "mɐ"): the one closest to espeak's careful
            # reading. Far from it even so, the word is marked for a look (the dictionary has slips).
            ref = self._german_clean(from_espeak(espeak(word, 'de'), ESPEAK_DE, set(GERMAN) | set(SYLLABIC) | set(ASPIRATED)))
            pick = min(variants, key=lambda v: edit(v, ref))
            # Spelt ä, read ɛː by espeak, but eː in the dictionary (später): sung open, as written.
            if 'ä' in word and 'ɛː' in ref and 'ɛː' not in pick and 'eː' in pick:
                pick = list(pick)
                pick[pick.index('eː')] = 'ɛː'
            far = edit(pick, ref) > max(2, 0.34 * len(ref))
            return pick, 'dictionary (check)' if far else 'dictionary'
        parts = self._compound(word)
        if parts:
            return [p for part in parts for p in self.german(part)[0]], 'compound ' + '+'.join(parts)
        phones = from_espeak(espeak(word, 'de'), ESPEAK_DE, set(GERMAN) | set(SYLLABIC) | set(ASPIRATED))
        return self._german_clean(phones), 'espeak'

    def _german_clean(self, phones: list[str]) -> list[str]:
        out = []
        for p in phones:
            p = ASPIRATED.get(p, p)
            out += SYLLABIC.get(p, [p])
        return [p for p in out if p in GERMAN]

    def _compound(self, word: str) -> list[str] | None:
        """Splits a compound into dictionary words, allowing the linking s/es/n/en/e. Of all splits the
        one with the fewest parts, then the longest shortest part, then the longest last part wins
        ("abend+stille", not "abends+tille")."""
        best = None
        for parts in self._splits(word, 0):
            key = (len(parts), -min(len(p) for p in parts), -len(parts[-1]))
            if best is None or key < best[0]:
                best = (key, parts)
        return best[1] if best else None

    def _splits(self, word: str, depth: int):
        if depth > 3:
            return
        for i in range(3, len(word) - 2):
            head, rest = word[:i], word[i:]
            if head not in self.de:
                continue
            for link in ('', 's', 'es', 'n', 'en', 'e'):
                if not rest.startswith(link):
                    continue
                tail = rest[len(link):]
                if len(tail) < 3:
                    continue
                first = head + link if link and head + link in self.de else head
                if tail in self.de:
                    yield [first, tail]
                for deeper in self._splits(tail, depth + 1):
                    yield [first] + deeper

    def english(self, word: str, syllables: int | None = None) -> tuple[list[str], str]:
        hum = hum_phones(word, 'en')
        if hum:
            return hum, 'hum'
        # Scat without a vowel (dm, bn): as in German a hummed attack, "dum" (espeak spelt "dee-em").
        bare = re.fullmatch(r'([bdtgk])([mn])', word)
        if bare:
            return [bare.group(1), 'ah1', bare.group(2)], 'vocable'
        word = ENGLISH_MISSPELT.get(word, word)
        if word in self.cmu:
            variants = [[p.lower() for p in v] for v in self.cmu[word]]
            if word in ENGLISH_SUNG:
                variants.insert(0, list(ENGLISH_SUNG[word]))
            # Written over as many notes as one reading has syllables (be-lov-ed: three, not "belovd"):
            # that reading.
            if syllables:
                fits = [v for v in variants if sum(p[-1].isdigit() for p in v) == syllables]
                if fits:
                    return fits[0], 'dictionary'
            return variants[0], 'dictionary'
        return from_espeak(espeak(word, 'en-us'), ESPEAK_EN), 'espeak'

    def word(self, word: str, lang: str, syllables: int | None = None) -> tuple[list[str], list[list[str]], str]:
        """(phones, recogniser tokens per phone, source) for one word; syllables: the notes it is written
        over, to choose between readings (English)."""
        if lang == 'en':
            phones, src = self.english(word, syllables)
            phones = one_vowel(phones, 'en')
            return phones, [arpa_tokens(p) for p in phones], src
        if (word, syllables) in GERMAN_BY_NOTES:
            phones, src = list(GERMAN_BY_NOTES[word, syllables]), 'fixed'
        else:
            phones, src = self.german(word)
        phones = one_vowel(phones, 'de')
        return phones, [german_tokens(p) for p in phones], src


# English words that the German dictionary knows too (from song titles and names), but German lyrics do not mean.
ENGLISH_ONLY = set("""the i you your my me we he she they them her our this that these those what when where why who how which
is are am be been was were do does did have has had can could will would shall should may might must not don't
and or but if of to for from with at by on up down out into over about all every some no yes never always ever
love baby heart night day time life world home way girl boy man people god lord soul eye eyes hand hands sky sun moon star
stars light dream dreams fire rain sea river road call know see say tell come go get let make take give want need feel
think look like keep hold run walk sing song dance play live believe remember wait stay leave good bad little big new old
more just only now then show rock here there again away tonight forever together one two three four""".split())
# Of these the ones that are German words as well say nothing by themselves (am, was, man, die Hand, so, in).
BOTH = {'am', 'was', 'man', 'hand', 'her', 'he', 'do', 'may', 'an', 'all', 'war', 'will', 'bad', 'here', 'star', 'stars', 'song', 'baby',
        'light', 'so', 'in', 'on', 'no', 'not', 'hold', 'live', 'just', 'sing'}
# Alone they may be German after all: dialect and shortened verbs (i hob, des is, ich find, red net), voice exercises (be, go).
NOT_ALONE = {'i', 'is', 'us', 'at', 'find', 'red', 'net', 'ham', 'send', 'sink', 'wart', 'wander', 'mid', 'men', 'let', 'may', 'mum',
             'be', 'we', 'me', 'he', 'she', 'go', 'do', 'to', 'my', 'no', 'or', 'up', 'of', 'by', 'if', 'ma', 'rock', 'show', 'did', 'then',
             'see', 'end', 'kiss'}
# Scat and sounds, however English.
SOUNDS = {'dub', 'duh', 'dui', 'ding', 'dong', 'bang', 'tack', 'dang', 'ting'}
# Never inside an English passage, though the English dictionary lists them (names, loans).
GERMAN_ONLY = set('und ich du der das ist ein mein dein sein nicht mit von zu auf im am um er es wir ihr sie dich mich dir mir sich wie wo ja'.split())
# Loanwords Germans say the English way and the German dictionary misreads (cool: uːl, Job: joːp, Hit: çɪt).
ENGLISH_LOANS = set('cool job jobs boy boys cowboy cowboys jeans jazz hit hits weekend lady'.split())
ENGLISH_MARK = '@en'


def english_words() -> set[str]:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'english_words.txt'), encoding='utf-8') as f:
        return {l.strip() for l in f if l.strip() and not l.startswith('#')}


def mark_english(lines: list[str], g2p: G2P) -> list[str]:
    """The lines of a German render.py score (word, notes, beats) with English words marked (how@en), to be read as
    English: read as German "that's how I feel" comes out as "tats hoff ie fehl".

    A word is English where German has none of its own (owner, 2027-01-01): english_words.txt and a few loanwords.
    Others that German knows (Baby, Song, Team) stay as Germans say them, and scat stays scat. Words of both languages
    (so, in, all, hand) are English only within a passage: three words in a row or more, rests between them or not, all
    in the English dictionary and two of them surely English; at its ends they are left to the German around it."""
    listed = english_words()
    out = list(lines)
    words = [(k, words_of(l.split()[0])) for k, l in enumerate(lines) if k and l.split() and l.split()[0] not in ('rest', 'breath', 'dyn')]

    def sure(w):
        if w in BOTH or w in SOUNDS or w not in g2p.cmu:
            return False
        return w in ENGLISH_ONLY or ((w in listed or w.removesuffix("'s") in listed) and not (VOCABLE.match(w) or HUM.match(w)))

    marked = {k for k, ws in words if len(ws) == 1 and ((sure(ws[0]) and ws[0] not in NOT_ALONE) or ws[0] in ENGLISH_LOANS)}
    run: list = []

    def close():
        while run and not sure(run[0][1]):
            run.pop(0)
        while run and not sure(run[-1][1]):
            run.pop()
        if len(run) >= 3 and sum(sure(w) for _, w in run) >= 2:
            marked.update(k for k, _ in run)
        run.clear()

    for k, ws in words:
        w = ws[0] if len(ws) == 1 else ''
        if w in g2p.cmu and w not in GERMAN_ONLY and (sure(w) or not VOCABLE.match(w)):
            run.append((k, w))
        else:
            close()
    close()
    for k in marked:
        first, rest = out[k].split(None, 1)
        out[k] = f'{first}{ENGLISH_MARK} {rest}'
    return out


def one_vowel(phones: list[str], lang: str) -> list[str]:
    """The same vowel twice in a row is one held vowel: the dictionary's letter names ("de" as d eː eː)
    and espeak's stretched spellings (duub, uu) would otherwise give one sung syllable two vowels, and
    the voice two notes' worth of word groups for one note."""
    out: list[str] = []
    for p in phones:
        if out and p == out[-1] and is_vowel(lang, p):
            continue
        out.append(p)
    return out


# Scat syllables (bam, dum, di, tung, mm): read by rule, not by a dictionary or espeak (which spells
# out "mm" letter by letter). An open syllable has a long vowel, one closed by a nasal a short one.
# "nga" starts on the velar nasal, "ngga" on ŋ then g: a g the voice hums into, voiced from the start
# (the plain g came out as k: the training scat wrote every k it heard as g).
VOCABLE = re.compile(r'^(?:(ngg|ng|b|d|t|g|k|l|m|n|h|j|w)?(au|ai|eu|[aeiouäöü])(m|n|ng|l)?|(mm|nn))$')
VOCABLE_LONG = {'a': 'aː', 'e': 'eː', 'i': 'iː', 'o': 'oː', 'u': 'uː', 'ä': 'ɛː', 'ö': 'øː', 'ü': 'yː', 'au': 'aw', 'ai': 'aj', 'eu': 'ɔʏ'}
VOCABLE_SHORT = {'a': 'a', 'e': 'ɛ', 'i': 'ɪ', 'o': 'ɔ', 'u': 'ʊ', 'ä': 'ɛ', 'ö': 'œ', 'ü': 'ʏ', 'au': 'aw', 'ai': 'aj', 'eu': 'ɔʏ'}
VOCABLE_CONS = {'b': 'b', 'd': 'd', 't': 't', 'g': 'ɡ', 'k': 'k', 'l': 'l', 'm': 'm', 'n': 'n', 'h': 'h', 'j': 'j', 'w': 'v', 'ng': 'ŋ'}

# A hum, however it is written (m, mmmm, hmm, nnn, ng, nng): one held nasal, with the h if written.
# Without this rule the dictionaries read "m" as the letter (ɛm) and espeak spells "mmmm" out
# ("em em em em"); in training every hum was one long m.
HUM = re.compile(r'^(h?)(m+|n+g*)h?$')


def hum_phones(word: str, lang: str) -> list[str] | None:
    m = HUM.match(word)
    if not m:
        return None
    nasal = 'm' if m.group(2)[0] == 'm' else 'ŋ' if m.group(2).endswith('g') else 'n'
    if lang == 'en':
        return (['hh'] if m.group(1) else []) + [{'ŋ': 'ng'}.get(nasal, nasal)]
    return (['h'] if m.group(1) else []) + [nasal]


def vocable_phones(m: re.Match) -> list[str]:
    onset, vowel, coda, hum = m.groups()
    if hum:
        return [hum[0]]
    out = ['ŋ', 'ɡ'] if onset == 'ngg' else [VOCABLE_CONS[onset]] if onset else []
    out.append((VOCABLE_SHORT if coda else VOCABLE_LONG)[vowel])
    if coda:
        out.append(VOCABLE_CONS[coda])
    return out


def edit(a: list[str], b: list[str]) -> int:
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (x != y))
    return d[-1]


def plain_letters(text: str) -> str:
    """Accents taken off but for the umlauts (José, cælis -> Jose, celis): the readings know a-z and äöüß.
    Umlauts written as two signs (a file from a Mac) become one."""
    out = []
    for c in unicodedata.normalize('NFC', text):
        if c.lower() not in 'äöüß':
            c = {'æ': 'e', 'œ': 'e', 'ø': 'ö', 'ł': 'l'}.get(c.lower()) or ''.join(
                x for x in unicodedata.normalize('NFD', c) if not unicodedata.combining(x))
        out.append(c)
    return ''.join(out)


def words_of(line: str) -> list[str]:
    """A lyric line as lower-case words (apostrophes kept for English contractions)."""
    # Every apostrophe-like sign as one (scores write sah´n, geht`s, we’ll).
    line = re.sub('[’‘ʼ´`]', "'", plain_letters(line).lower()).replace('-', ' ')
    return [w.strip("'") for w in re.findall(r"[a-zäöüß']+", line) if w.strip("'")]
