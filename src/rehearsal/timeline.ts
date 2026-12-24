import { metronomeBpm, perMinuteOf, type Score } from '../score';
export const TIMING_DERIVATION_VERSION = 4;
/** Quarter-note units, matching Score, AudioEngine and getBeatMarkers. */
export interface PieceTiming {
    derivationVersion?: number;
    totalBeats: number;
    baseBpm: number;
    tempos: {
        beat: number;
        bpm: number;
    }[];
    measures: {
        startBeat: number;
        beats: number;
        beatType: number;
    }[];
}
const clampBpm = (bpm: number) => Math.min(1000, Math.max(1, bpm));
/** "Tempo I", "Tempo 1°", "Tempo primo": back to the tempo the piece starts with. */
const FIRST_TEMPO = /^\W*tempo\s*(I|1|primo)(?![\p{L}\d])/iu;
/** The tempo the piece starts with and every change of it, by beat. */
export function temposFromScore(score: Pick<Score, 'tempo' | 'marks' | 'tempoChanges'>): Pick<PieceTiming, 'baseBpm' | 'tempos'> {
    const start = Number.isFinite(score.tempo) && score.tempo! > 0 ? clampBpm(score.tempo!) : 100;
    const tempos = new Map<number, number>([[0, start]]);
    for (const { beat, bpm } of score.tempoChanges ?? [])
        if (Number.isFinite(bpm) && bpm > 0 && beat >= 0) tempos.set(beat, clampBpm(bpm));
    const back: number[] = [];
    for (const mark of score.marks ?? []) {
        const m = mark.metronome;
        if (mark.kind !== 'tempo' || !(mark.beat >= 0))
            continue;
        const bpm = mark.tempoBpm ?? (m ? metronomeBpm(perMinuteOf(m.perMinute), m.unit, m.dots) : NaN);
        if (Number.isFinite(bpm) && bpm > 0)
            tempos.set(mark.beat, clampBpm(bpm));
        else if (FIRST_TEMPO.test(mark.text ?? '') && !tempos.has(mark.beat))
            back.push(mark.beat);
    }
    for (const beat of back) if (!tempos.has(beat)) tempos.set(beat, tempos.get(0)!);
    const sorted = [...tempos].sort((a, b) => a[0] - b[0]).map(([beat, bpm]) => ({ beat, bpm }));
    return { baseBpm: sorted[0].bpm, tempos: sorted };
}
export function timingFromScore(score: Score): PieceTiming {
    return { derivationVersion:TIMING_DERIVATION_VERSION, totalBeats: score.totalBeats, ...temposFromScore(score), measures: score.measures.map(({ startBeat, beats, beatType }) => ({ startBeat, beats, beatType })) };
}
export function secondsAt(beat: number, t: PieceTiming): number {
    let seconds = 0;
    for (let i = 0; i < t.tempos.length; i++) {
        const p = t.tempos[i];
        if (beat <= p.beat)
            break;
        seconds += (Math.min(beat, t.tempos[i + 1]?.beat ?? beat) - p.beat) * 60 / p.bpm;
    }
    return seconds;
}
export function beatAt(seconds: number, t: PieceTiming): number {
    let remaining = Math.max(0, seconds);
    for (let i = 0; i < t.tempos.length; i++) {
        const p = t.tempos[i], span = ((t.tempos[i + 1]?.beat ?? Infinity) - p.beat) * 60 / p.bpm;
        if (remaining <= span)
            return p.beat + remaining * p.bpm / 60;
        remaining -= span;
    }
    return 0;
}
/** Compare musical timing independently of JSON/JSONB object-key ordering. */
export function timingMatches(a: PieceTiming, b: PieceTiming) {
    const key=(t:PieceTiming)=>JSON.stringify([t.derivationVersion,t.totalBeats,t.baseBpm,t.tempos.map(p=>[p.beat,p.bpm]),t.measures.map(m=>[m.startBeat,m.beats,m.beatType])]);
    return key(a)===key(b);
}
