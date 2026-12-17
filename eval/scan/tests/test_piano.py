"""Piano parts: out of the note scoring, scored softly (scaneval.piano). Synthetic scores only."""
import music21 as m21

from scaneval import evaluate, piano


def _part(name, measures, inst=None):
    p = m21.stream.Part()
    p.partName = name
    if inst is not None:
        p.insert(0, inst)
    for i, notes in enumerate(measures, 1):
        m = m21.stream.Measure(number=i)
        if i == 1:
            m.insert(0, m21.meter.TimeSignature("4/4"))
        for x in notes:
            m.append(m21.chord.Chord(x.split("+"), quarterLength=1) if "+" in x else
                     m21.note.Rest(quarterLength=1) if x == "r" else m21.note.Note(x, quarterLength=1))
        p.append(m)
    return p


def _write(tmp_path, name, parts):
    s = m21.stream.Score()
    for p in parts:
        s.insert(0, p)
    out = tmp_path / f"{name}.musicxml"
    s.write("musicxml", out)
    return out


SOP = [["C5", "D5", "E5", "F5"], ["G5", "F5", "E5", "D5"]]
PNO = [["C3+E3+G3", "C3+E3+G3", "G2+B2+D3", "G2+B2+D3"], ["C3+E3+G3", "F3+A3+C4", "G2+B2+D3", "C3+E3+G3"]]


def test_piano_is_found_by_part_name_not_by_a_default_instrument():
    assert piano.is_piano(_part("Piano", [["C4"]]))
    assert piano.is_piano(_part("Pno.", [["C4"]]))
    assert piano.is_piano(_part("Klavier", [["C4"]]))
    assert not piano.is_piano(_part("Tenor 1", [["C4"]], m21.instrument.Piano()))  # MuseScore default instrument
    assert not piano.is_piano(_part("Soprano", [["C4"]]))


def test_piano_stays_out_of_the_note_scoring_and_is_scored_softly(tmp_path):
    gt = _write(tmp_path, "gt", [_part("Soprano", SOP), _part("Piano", PNO)])
    # voices perfect, no piano read: note accuracy untouched, piano coverage 0
    only_voices = _write(tmp_path, "v", [_part("Soprano", SOP)])
    r = evaluate.evaluate_files(gt, only_voices)
    assert r.summary()["note_accuracy"] == 1.0 and r.counts.gt_notes == 8
    assert r.piano["piano_read"] is False and r.piano["coverage"] == 0.0
    # piano read an octave lower and one chord a step off: still plausible, voices still perfect
    rough = [["C2+E2+G2", "C2+E2+G2", "G1+B1+D2", "G1+B1+D2"], ["C2+E2+G2", "F2+A2+C3", "A1+C2+E2", "C2+E2+G2"]]
    r = evaluate.evaluate_files(gt, _write(tmp_path, "p", [_part("Soprano", SOP), _part("Piano", rough)]))
    assert r.summary()["note_accuracy"] == 1.0
    assert r.piano["coverage"] == 1.0 and r.piano["plausible"] == 1.0
    assert 0.8 < r.piano["note_f1"] < 1.0
    # a piano part in the reading that the GT does not have is not counted as extra notes
    r = evaluate.evaluate_files(only_voices, _write(tmp_path, "q", [_part("Soprano", SOP), _part("Piano", PNO)]))
    assert r.summary()["note_accuracy"] == 1.0 and r.piano is None


def test_a_wrong_piano_measure_is_not_plausible(tmp_path):
    gt = _write(tmp_path, "gt", [_part("Soprano", SOP), _part("Piano", PNO)])
    off = [PNO[0], ["D3+F#3+A3", "D3+F#3+A3", "E3+G#3+B3", "E3+G#3+B3"]]
    r = evaluate.evaluate_files(gt, _write(tmp_path, "p", [_part("Soprano", SOP), _part("Piano", off)]))
    assert r.piano["plausible"] == 0.5
