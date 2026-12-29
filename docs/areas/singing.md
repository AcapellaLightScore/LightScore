# Singing: what this chat is working on

Only the singing chat writes here. Rules for all: `docs/agents/parallel-chats.md`. Log: `docs/PLAN.md`; the render service and
the training of the voices: branch `stimme-training`.

## Working on
- The owner is trying out singing with expression in the app (D85, 29 Dec 2026): does the melody stand out right, is the colour heard at all? If not:
  a comparison of one and the same take, plain, as now and exaggerated, one voice alone first.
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
