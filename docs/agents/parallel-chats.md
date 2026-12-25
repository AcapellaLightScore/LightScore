# Several chats on one app

The owner works with one chat per area at the same time (scan, design, singing; asked for on 25 Dec 2026). Some run on the
owner's Mac, some in the cloud. Each works on **its own branch**; `gesang` is the **common state** that the owner's app starts from.
What reaches `gesang` is finished and checked.

| Area | Branch | Folder on the Mac | Area note | Mainly works in |
|---|---|---|---|---|
| Scan | `arbeit-scan` | `~/LightScore-scan` | `docs/areas/scan.md` | `eval/scan/`, `server/transcription*`, `src/transcription*.ts`, `src/scan*.ts` |
| Design | `arbeit-design` | none (cloud) | `docs/DESIGN-HANDOFF.md` | `src/pianoRoll.ts`, `staffView.ts`, `paper.ts`, `printMaterial.ts`, `theme.ts`, `artwork.ts`, `library.ts`, `exportPdf.ts` (look), `src/design-system/` |
| Singing | `arbeit-gesang` | none (cloud) | `docs/areas/singing.md` | `src/singing*.ts`, `src/audioEngine.ts`, and the branch `stimme-training` |

A cloud chat has a copy of its own already and needs no folder. `~/LightScore-gesang` is the owner's running app: nobody works there.

## Starting
1. `git fetch origin`, switch to your area's branch, `git merge origin/gesang`.
2. Read the other areas' notes as they stand on their branches, e.g. `git show origin/arbeit-scan:docs/areas/scan.md`.
3. Write in your own note, under "Working on", what you are about to do and which shared files it touches; push it to your branch.
   Only the area's own chat writes in its note, so notes never collide.

## Files where the areas meet
- `src/main.ts`, `src/i18n.ts`, `docs/PLAN.md`, `package.json`: small changes, in lines of your own; do not reorder or reformat.
- `src/design-system/` belongs to design. Another area may add tokens and recipes named after itself (`--ds-scan-…`,
  `scanPlayerRecipe`). A change to a shared token or a shared control goes to the design chat, by way of your note and the owner.
- `src/design-system/theme/roles.generated.ts` is generated: in a conflict never merge it by hand, run
  `node scripts/design-token-manifest.mjs`.
- Decisions (`docs/adr/0004-shared-design-system.md`): on your branch head them **D-new**. The number is given when you bring the work
  to `gesang`: the next free one there. (Before this, D66 was given out twice on one evening.)

## Bringing work to `gesang`
Whenever a piece is finished, and at least once a day while you work: small steps collide less than large ones.
1. `git fetch origin && git merge origin/gesang` on your branch; settle conflicts there, keeping what both sides meant.
2. `npx tsc --noEmit`, `npm test`, `npm run check:design-tokens`, `npm run check:design-utilities`, `npm run check:secrets`, and the journeys of
   what you touched. Did the merge bring in changes to something your area shows or tests? Then those journeys too.
3. `git push origin HEAD:<your branch>`, then `git push origin HEAD:gesang`. Refused, because someone was faster: again from step 1.
   Never force, never rewrite history.
4. Bring your note up to date.

## A new area
```
git fetch origin
git push origin origin/gesang:refs/heads/arbeit-<name>
```
Only for a chat that runs on the Mac, a folder of its own:
```
git worktree add -b arbeit-<name> ~/LightScore-<name> origin/arbeit-<name>
cd ~/LightScore-<name> && npm ci
```
Then a line in the table above and a note `docs/areas/<name>.md`. The owner tells the new chat: "Your area is <name>, read
docs/agents/parallel-chats.md."
