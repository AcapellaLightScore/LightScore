# Voice care: places a voice still sings oddly

Its own chat since 31 Dec 2026 ("LightScore Stimmpflege"). The owner names a place and a voice, the chat finds the cause, changes one
small thing, and the owner listens. Only that chat writes in this file. The full history of what was tried is in `HANDOFF.md`.

## Who does what
- **Voice care:** pronunciation (`g2p.py`, `glossary.json`), durations, transitions, silences (`render.py`), cutting into phrases (`phrases.py`),
  a voice's fixed settings (`style`, `sound` in `VOICES`, `render_service.py`).
- **Singing chat:** the app's singing, recordings, training, casting, balance, new voices. What only more recordings or training can mend is
  collected below for the next run; voice care starts no training.
- Both push to `stimme-training`: fetch and merge before every push, small commits, never force.

## Where a fault can come from
1. **The score:** syllables without hyphens, words joined or split, a language guessed wrongly.
2. **The app** (branch `gesang`: `src/singing.ts`, `src/singers.ts`, `src/audioEngine.ts`): what it sends as words and notes, and its short break
   before a syllable that begins with a vowel.
3. **Pronunciation:** the phones are wrong. Print them before anything else.
4. **Rules in the renderer:** a phone too long or too short, a gap, a leap that slides.
5. **The voice itself:** the phones and times are right and it still sounds wrong. Other takes may differ (the model starts from noise).

Does it happen with every voice (1 to 4) or with one (5, or its settings)? Sing the same bars with another voice to find out.

## Rules learned
- Nobody here can hear. Measure (phone times, pitch, level), then send the owner a short before and after as files and let them decide.
- Keep changes to the spectrogram small: several that measured well sounded choppy and were taken out again.
- A change to what is sung for the same request raises `VERSION` in `render_service.py`: every piece is then sung anew on the owner's Mac. So
  collect a few fixes that the owner has approved and raise it once. A changed `style` or `sound` renews that voice only.
- One rule for all pieces, no patch for one title. Check the other voices, and a German and an English passage, before pushing.
- The repository is public: no recordings, renderings, scores, lyrics of protected songs or names of singers. Voices go by their ids.

## The voices today (model `voices-v3`)
| Speaker | Good | Known weak spots |
|---|---|---|
| `bass` | F2 to D4 | lighter from about F#4, fry below C2 |
| `matteo` | D3 to D4 | breathier and softer (evened out by `sound`), few recordings above F4 |
| `alt1` | A3 to G4 | fades below G3, hardly recorded above C#5; strong breath or tension turns strange there; kept steadier by `style` |

## Open
First list for `voices-v3` (owner, 31 Dec 2026; rebuilt from screenshots at a guessed 100 to 116 bpm; the owner: all ten better,
the tempo is 100). **Switched on 1 Jan 2027 with the owner's word: `CLEAR = True`, `VERSION` 2027.01.01.** Left open here until the owner has heard them in the app.
"Reads" = what the phone recogniser of `align.py` writes down for several takes; nobody listened here.
- [ ] Crowded short syllables lose a sound: s of "das" before f, r of "nervös", "uns" between two words (alt1): `crowded_syllables`. At 130 bpm the s
      is better, the r and "uns" still go: 0.115 s hold no more.
- [ ] "durch" before z: `word_gaps`, `clear_consonants`. Before other consonants: a little longer and 5 dB louder (`louder_ch`).
- [ ] "flattern" with a long a; b of "back" after k: `clear_consonants`.
- [ ] "mm" on high notes (alt1, A4) still more open than her recorded hums: needs recordings (short "mm mm mm" on changing notes; so far 39 s in
      five long single notes).
- [ ] Second list (1 Jan 2027, 164 bpm; the owner: much better): t inside a word sung as d (klimatisiert, Latein, Orientierung; alt1 most). Cause: in quick singing the
      variance model leaves the voicing on through the t (-20 dB, where a good t has -65). `voiceless_stops` lowers that curve for p, t, k and
      nothing else. Reads (alt1, 3 takes of 11 words): "heute" 0 -> 3 of 3, "Vater" 0 -> 3, "klimatisiert" 0 -> 3. It should help "T at the start
      of a word sounds like D" too. Over 42 lines, three voices: p and t lost 28 -> 17 times, all consonants 44 % -> 43 %, nothing worse.
- [ ] English words in a German piece read as English, single ones too, where German has no such word (owner, 1 Jan 2027): `mark_english` in `g2p.py`
      with `english_words.txt`, used by the service with `CLEAR`. Loanwords stay German unless the dictionary misreads them (cool, Job, Hit).
      Of 1,900 words of our German texts one is marked, rightly ("Groove"). Other languages (Latin, Italian, French) have no voice of
      their own: the voices only know German and English sounds.
- [x] "Fiesta" over three notes has three syllables (`g2p.py`, not behind the switch). "Flecken" with a long e: as "flattern", `clear_consonants`.
- [x] "pheonix" (misspelt in a score) is read as "phoenix" (`g2p.py`, not behind the switch).

Side effects looked for (own texts, three voices, 0.11 to 0.5 s a syllable, without and with):
- Found and taken out: the gap before t, k, p and after s ("Zelt" read "Welt", "Tal" "Dal"); longer d after t ("und der"); the long tt at high
  tempo ("flatsern"); all English in `crowded_syllables` (no gain); all syllables under 0.2 s there (more t lost than without).
- Left: of the syllables at 0.11 to 0.15 s, 3 to 4 % start early, 0.03 s on average, 0.046 at most; slower ones hardly ever.
- Lost consonants, alt1, fast German, 3 takes of 11 lines: 42 % without, 38 % with. From 0.25 s a syllable no difference. Single takes scatter
  by more than that (one run read 33 % against 41 % the other way round): judge a rule on three takes and more.

Heard by the owner earlier, on older models; hear again before working on them:
- [ ] Fast syllables slur into each other (all voices).
- [ ] T at the start of a word sounds like D (English above all).
- [ ] Weak R in German words such as "erste".
- [ ] "welcome" breaks in two between l and k.
- [ ] G sounds like K (cause: labels of the first bass recordings; the owner kept the spelling as it is).
- [ ] Fast "dm dm" is hummed through.

## Needs recordings or training
- G learned as K, T without breath, au/i/u held long, silences inside long vowels (see "Held vowels fell silent" in `HANDOFF.md`).

## Done
(date, place, voice, cause, change, what the owner said)
- 2027-01-01, "mm" in German pieces, all voices, alt1 clearest: sung "ah-m". `glossary.json` respelt m, mm, mmm, mmmm as "ämmm" (ticked in December
  with the first bass model); now "mm". Owner: take the plain mm (before/after heard with alt1 and bass). Ticks in the lab on his Mac win over the list.
