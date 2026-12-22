"""Option +structure: the reading asks for repeat signs, endings, jumps and verses, and the whole
pipeline carries them to prediction.musicxml and unfolds them in prediction.sung.musicxml. Model
answers are faked at the scaneval.llm boundary; nothing is paid."""

import re
import xml.etree.ElementTree as ET

from PIL import Image

from scaneval import llm, structure
from scaneval.runners import harness as H

METHOD = "harness:openai:gpt-6.1-terra:none+aux=low+norepair"

SYSTEMS = {
    1: '''```scoretext
m1 key=0 time=4/4 | S: C5/1"Hm" | A: A4/1"Hm"
m2 repeat-start | S: C5/2"Sing""Hum" D5/2"on""and" | A: A4/2"Sing""Hum" B4/2"on""and"
m3 ending=1 | S: E5/1"now" | A: C5/1"now"
```''',
    4: '''```scoretext
m4 ending=1 repeat-end | S: E5/1 | A: C5/1
m5 ending=2 | S: C5/1"end" | A: A4/1"end"
m6 | S: C5/1"done" | A: A4/1"done"
```''',
}


def _res(text="upright"):
    return llm.LLMResult(text=text, model="fake", input_tokens=10, output_tokens=5, cost_usd=0.01)


def _pipeline(monkeypatch, r, prompts):
    photo = Image.new("L", (1000, 1000), 255)
    monkeypatch.setattr(r, "prepare_pages", lambda piece, kind: ([photo], [[]], []))
    monkeypatch.setattr(r, "_overview", lambda pages: (
        {"parts": [{"id": "S", "name": "Soprano"}, {"id": "A", "name": "Alto"}], "time": "4/4"}, _res()))
    monkeypatch.setattr(r, "_locate", lambda page: ([{"left": 0.0, "right": 1.0, "systems": [
        {"top": 0.1, "bottom": 0.4, "first": 1, "staves": 2}, {"top": 0.5, "bottom": 0.8, "first": 4, "staves": 2}]}],
        _res()))

    def complete(provider, model, system, images, prompt, **kw):
        prompts.append(system)
        first = int(re.search(r"starts at measure (\d+)", prompt).group(1))
        return _res(SYSTEMS[first])
    monkeypatch.setattr(llm, "complete", complete)


def test_structure_option_asks_for_it_and_carries_it_through(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+structure")
    prompts: list = []
    _pipeline(monkeypatch, r, prompts)
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.error is None
    assert prompts and all("ending=<n>" in p and "verse 1 (more verses" in p for p in prompts)
    assert r.config()["format"] == "scoretext-v2-written"

    pred = ET.parse(out.musicxml).getroot()
    assert structure.bars_xml(pred) == [
        structure.Bar(), structure.Bar(repeat_start=True), structure.Bar(ending=(1,)),
        structure.Bar(repeat_end=2, ending=(1,)), structure.Bar(ending=(2,)), structure.Bar()]
    assert {ly.get("number") for ly in pred.iter("lyric")} == {"1", "2"}

    sung = ET.parse(tmp_path / "prediction.sung.musicxml").getroot()
    sop = sung.find("part")
    texts = [[n.findtext("lyric/text") for n in m.findall("note")] for m in sop.findall("measure")]
    assert len(texts) == 7  # 1 2 3 4 | 2 5 6
    assert texts[1] == ["Sing", "on"] and texts[4] == ["Hum", "and"] and texts[5] == ["end"]
    assert out.extra["sung"]["unfolded"]["order"] == ["1", "2", "3", "4", "2", "5", "6"]


def test_without_the_option_the_prompt_is_the_old_one(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD)
    prompts: list = []
    _pipeline(monkeypatch, r, prompts)
    r.run({"id": "x"}, "photo", tmp_path)
    assert prompts and all(p == H.SYSTEM for p in prompts)
    assert "ending=" not in H.SYSTEM and "first verse only" in H.SYSTEM
    assert r.config()["format"] == "scoretext-v1-written"


def test_structure_survives_the_divisi_split(tmp_path, monkeypatch):
    r = H.HarnessRunner.from_method(METHOD + "+structure")
    _pipeline(monkeypatch, r, [])
    monkeypatch.setitem(SYSTEMS, 4, SYSTEMS[4].replace('m6 | S: C5/1"done"', 'm6 | S: C5/2"done" D5/2 & A4/1"done"'))
    out = r.run({"id": "x"}, "photo", tmp_path)
    assert out.error is None and (tmp_path / "prediction.split.musicxml").exists()
    split = ET.parse(tmp_path / "prediction.split.musicxml").getroot()
    assert [b.head() for b in structure.bars_xml(split)][1:5] == ["repeat-start", "ending=1", "ending=1 repeat-end", "ending=2"]
    sung = ET.parse(tmp_path / "prediction.sung.musicxml").getroot()
    assert out.extra["sung"]["unfolded"]["sung"] == 7
    texts = [[n.findtext("lyric/text") for n in m.findall("note")] for m in sung.find("part").findall("measure")]
    assert texts[4] == ["Hum", "and"]


def test_brackets_survive_when_every_part_is_divided(tmp_path, monkeypatch):
    # Misty, 13 Dec: every part had a divided spot, so every part went through divisi._line_of,
    # which dropped all spanners, the ending brackets with them; the sung file then sang ending 1 twice
    r = H.HarnessRunner.from_method(METHOD + "+structure")
    _pipeline(monkeypatch, r, [])
    monkeypatch.setitem(SYSTEMS, 4, SYSTEMS[4].replace(
        'm6 | S: C5/1"done" | A: A4/1"done"', 'm6 | S: C5/2"done" D5/2 & A4/1"done" | A: A4/2"done" B4/2 & F4/1"done"'))
    out = r.run({"id": "x"}, "photo", tmp_path)
    split = ET.parse(tmp_path / "prediction.split.musicxml").getroot()
    assert len(split.findall("part")) == 4
    for p in split.findall("part"):
        assert [e.get("number") for e in p.iter("ending") if e.get("type") == "start"] == ["1", "2"]
    assert out.extra["sung"]["unfolded"]["order"] == ["1", "2", "3", "4", "2", "5", "6"]


def test_recognize_reads_structure():
    # the owner's decision of 13 Dec: the app's call reads repeats, endings, jumps and verses
    from scaneval import api
    for provider, model in api.MODELS.items():
        r = H.HarnessRunner.from_method(api.METHOD.format(provider=provider, model=model))
        assert r.structure and r.system == H.SYSTEM_STRUCTURE
