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
