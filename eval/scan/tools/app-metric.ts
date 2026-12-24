// The app's reference comparison (server/reference-comparison.ts) over pairs of files.
// Usage, from the repository root:
//   node --import tsx eval/scan/tools/app-metric.ts pairs.json > out.jsonl
// pairs.json: [{"id": "...", "gt": "/abs/reference.musicxml", "pred": "/abs/prediction.musicxml"}, ...]
// One JSON line per pair: {"id", "metrics": {category: {precision, recall, f1, matched, predicted,
// reference}}, "measuresNeedingEdits", "partMeasuresNeedingEdits", "ambiguities"} or {"id", "error"}.
// Reads files only; no model, no network.
import { readFileSync } from 'node:fs';
// @ts-ignore plain module shared with the score worker
import { cleanMusicXML } from '../../../server/musicxml-input.mjs';
import { compareMusicXML } from '../../../server/reference-comparison';

type Pair = { id: string; gt: string; pred: string };
const pairs: Pair[] = JSON.parse(readFileSync(process.argv[2], 'utf8'));
// The comparison refuses a DOCTYPE; the app removes the standard MusicXML one the same way on import.
const load = (path: string): string => cleanMusicXML(readFileSync(path, 'utf8'));
for (const pair of pairs) {
  let line: Record<string, unknown>;
  try {
    const result = compareMusicXML(load(pair.pred), load(pair.gt));
    line = {
      id: pair.id,
      metrics: result.metrics,
      measuresNeedingEdits: result.reviewEffort.measuresNeedingEdits,
      partMeasuresNeedingEdits: result.reviewEffort.partMeasuresNeedingEdits,
      ambiguities: result.ambiguities,
    };
  } catch (error) {
    line = { id: pair.id, error: error instanceof Error ? error.message : String(error) };
  }
  process.stdout.write(JSON.stringify(line) + '\n');
}
