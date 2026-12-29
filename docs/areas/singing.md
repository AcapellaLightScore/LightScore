# Singing: what this chat is working on

Only the singing chat writes here. Rules for all: `docs/agents/parallel-chats.md`. Log: `docs/PLAN.md`; the render service and
the training of the voices: branch `stimme-training`.

## Working on
- Nothing under way. Last: the switch piano | singing by the voices (D69), on `gesang` since 25 Dec 2026; the owner is trying it out.

- 29 Dec: the space bar is play and pause after any click in the player (D-new). On `stimme-training`: held vowels no longer fall silent.

## Next, on the owner's word
- The owner's suggestions on the switch.
- Names of the voices as parts, not persons; one basic setting per voice, or tags per piece.
- More voices, eventually eight.

## For other areas
- **All:** a change of tempo or key must never start singing by itself (it costs computing time). Check: `npm run test:browser:sound-switch`.
- **Design:** in the voices sheet M and S stand under the name on touch devices; with eight voices the sheet gets very long.
