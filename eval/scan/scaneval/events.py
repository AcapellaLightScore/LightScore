"""Turn a MusicXML score into a representation-agnostic list of events.

Events are grouped per staff (music21 Part) and per written measure (repeats are
not expanded). Voice assignment and chord-vs-voices notation are deliberately
ignored: a two-voice staff (T1/T2) and the same notes written as chords produce
identical events. That is what matters for rehearsal playback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import music21 as m21

m21.environment.UserSettings  # noqa: B018  (ensure env loads quietly)


@dataclass(frozen=True)
class NoteEv:
    offset: Fraction  # quarter lengths from measure start
    midi: int | None  # None for rests
    spelling: str  # e.g. "F#4" ("" for rests)
    duration: Fraction  # quarter lengths (0 for grace notes)
    tie: str  # "", "start", "stop", "continue"
    lyric: str  # normalized first-verse syllable, "" if none
    grace: bool = False
    other_lyrics: tuple[str, ...] = ()  # normalized syllables of the other lines (later verses), not compared here

    @property
    def is_rest(self) -> bool:
        return self.midi is None

    def key(self) -> tuple:
        """Identity used for exact matching (onset, pitch, duration)."""
        return (self.offset, self.midi, self.duration)


@dataclass
class MeasureEv:
    number: str
    time_sig: str | None  # set only where a time signature appears
    key_sig: int | None  # sharps (+) / flats (-), set only where it appears
    notes: list[NoteEv] = field(default_factory=list)
    dynamics: list[tuple[Fraction, str]] = field(default_factory=list)

    def pitched(self) -> list[NoteEv]:
        return [n for n in self.notes if not n.is_rest]


@dataclass
class PartEv:
    name: str
    measures: list[MeasureEv]


@dataclass
class ScoreEv:
    title: str
    software: str
    parts: list[PartEv]

    @property
    def n_notes(self) -> int:
        return sum(len(m.pitched()) for p in self.parts for m in p.measures)


_LYRIC_STRIP = re.compile(r"[\s\-_.,;:!?\"'„“”‚‘’´`ʼ()\[\]–—…«»]+")  # ´ ` ʼ: apostrophes as some editions type them (If Music)


# a verse number printed in front of the first syllable ("2. Our") and music symbols printed in
# the text line (a rest sign where a verse has no syllable, In the Bleak) are not lyrics
_VERSE_NO = re.compile(r"^\s*\d+\.\s*")
_MUSIC_SYMBOLS = re.compile("[\U0001D100-\U0001D1FF]")


def norm_lyric(text: str | None) -> str:
    if not text:
        return ""
    text = _MUSIC_SYMBOLS.sub("", _VERSE_NO.sub("", text))
    return _LYRIC_STRIP.sub("", text).casefold()


def _q(x) -> Fraction:
    return Fraction(x).limit_denominator(960)


def _tie(n) -> str:
    return n.tie.type if n.tie is not None else ""


def _other_lyrics(n) -> tuple[str, ...]:
    if len(n.lyrics) < 2:
        return ()
    first = min(n.lyrics, key=lambda ly: ly.number or 1)
    return tuple(t for t in (norm_lyric(ly.text) for ly in n.lyrics if ly is not first) if t)


def _lyric(n) -> str:
    if not n.lyrics:
        return ""
    first = min(n.lyrics, key=lambda ly: ly.number or 1)
    return norm_lyric(first.text)


def _unprinted(n) -> bool:
    """A note the page does not show: notehead "none" or print-object="no". Daft Punk's GT (the only
    one, 84 notes) carries such notes for playback: the written-out falls under a printed note with a
    fall sign, octave doublings in the bass (m9-m12) and a lower alto line under the printed one
    (m13-m14). A reading of the page cannot see them, so they are not compared (2026-12-18)."""
    return getattr(n, "notehead", "normal") is None or bool(n.style.hideObjectOnPrint)


def drop_unprinted(s: m21.stream.Stream) -> int:
    """Removes the notes the page does not show (_unprinted), also single pitches of a chord, before
    anything reads the score (events, divisi lines, piano). Returns how many were removed."""
    n_removed = 0
    for el in list(s.recurse().notes):
        if isinstance(el, m21.chord.Chord) and not _unprinted(el):
            for p in [p for p in el.notes if _unprinted(p)]:
                el.remove(p)
                n_removed += 1
            if len(el.notes):
                continue
        elif not _unprinted(el):
            continue
        else:
            n_removed += len(el.notes) if isinstance(el, m21.chord.Chord) else 1
        site = el.activeSite
        if site is not None:
            site.remove(el)
    return n_removed


def parse(path: str | Path) -> m21.stream.Score:
    s = m21.converter.parse(str(path), forceSource=True)
    if isinstance(s, m21.stream.Opus):
        s = s.scores[0]
    drop_unprinted(s)
    return s


def extract(score: m21.stream.Score | str | Path) -> ScoreEv:
    if not isinstance(score, m21.stream.Score):
        score = parse(score)
    md = score.metadata
    title = (md.title or md.movementName or "") if md else ""
    software = ""
    try:
        software = "; ".join(str(s) for s in (md.software or [])) if md else ""
    except Exception:
        pass

    parts: list[PartEv] = []
    for part in score.parts:
        name = part.partName or part.id or ""
        measures: list[MeasureEv] = []
        for meas in part.getElementsByClass(m21.stream.Measure):
            ts = meas.timeSignature
            ks = meas.keySignature
            mev = MeasureEv(
                number=str(meas.measureNumberWithSuffix() if hasattr(meas, "measureNumberWithSuffix") else meas.number),
                time_sig=ts.ratioString if ts is not None else None,
                key_sig=ks.sharps if ks is not None else None,
            )
            for el in meas.recurse().notesAndRests:
                if isinstance(el, m21.harmony.Harmony):  # chord symbols are not sung notes
                    continue
                off = _q(el.getOffsetInHierarchy(meas))
                grace = el.duration.isGrace
                dur = Fraction(0) if grace else _q(el.quarterLength)
                if isinstance(el, m21.note.Rest):
                    if el.style.hideObjectOnPrint:  # invisible padding rests
                        continue
                    mev.notes.append(NoteEv(off, None, "", dur, "", "", grace))
                elif isinstance(el, m21.chord.Chord):
                    lyr = _lyric(el)
                    for p in el.notes:
                        tie = _tie(p) or _tie(el)
                        mev.notes.append(NoteEv(off, p.pitch.midi, p.pitch.nameWithOctave, dur, tie, lyr, grace,
                                                _other_lyrics(el)))
                elif isinstance(el, m21.note.Note):
                    mev.notes.append(
                        NoteEv(off, el.pitch.midi, el.pitch.nameWithOctave, dur, _tie(el), _lyric(el), grace,
                               _other_lyrics(el))
                    )
            for d in meas.recurse().getElementsByClass(m21.dynamics.Dynamic):
                mev.dynamics.append((_q(d.getOffsetInHierarchy(meas)), d.value))
            mev.notes.sort(key=lambda n: (n.offset, n.midi if n.midi is not None else -1))
            measures.append(mev)
        parts.append(PartEv(name, measures))
    return ScoreEv(title, software, parts)
