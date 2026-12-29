# Singing: what this chat is working on

Only the singing chat writes here. Rules for all: `docs/agents/parallel-chats.md`. Log: `docs/PLAN.md`; the render service and
the training of the voices: branch `stimme-training`.

## Working on
- Last (29 Dec 2026): the balance stays, the colour is out (D85, revised after listening); voices that divide are sung by two (D87). To be heard by the owner:
  the second singers (most of them in the hymn among their pieces).
- Offered, not wanted for now: repeated phrases sung once (6 % less on average, up to 21 % in single pieces, if they have the same balance).
- Before that: the full grand piano played by rules, printed swing (D83), 29 Dec 2026; the owner is trying it out. The rules were
  tuned on nine of the owner's own arrangements, which are not in the repository (not ours to publish).

- 29 Dec: the space bar is play and pause after any click in the player (D82). On `stimme-training`: held vowels no longer fall silent.

## Next, on the owner's word
- The owner's suggestions on the switch.
- Names of the voices as parts, not persons; one basic setting per voice, or tags per piece.
- More voices, eventually eight.

## For other areas
- **All:** a change of tempo or key must never start singing by itself (it costs computing time). Check: `npm run test:browser:sound-switch`.
- **Design:** in the voices sheet M and S stand under the name on touch devices; with eight voices the sheet gets very long.
