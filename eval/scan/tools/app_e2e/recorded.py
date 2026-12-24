"""`scaneval recognize` with a stored run's model answers: python recorded.py <work folder> <args of scaneval ...>; --direct: recognize() in this process"""
import json, sys
from pathlib import Path
from scaneval import api, cli, llm
from scaneval.runners import harness as H
W, *args = sys.argv[1:]
L = json.loads((Path(W) / "log.json").read_text()); text = {u["unit"]: u["first_text"] or u["text"] for u in L["units"]}
where = iter(L["located"])
def complete(provider, model, system, images, user, **k):
    return _res()
def _res():
    import inspect
    names = inspect.signature(llm.LLMResult).parameters
    base = dict(text="{}", model="stub", input_tokens=1, output_tokens=1, cost_usd=0.001, latency_s=0.0, meta={})
    return llm.LLMResult(**{k: v for k, v in base.items() if k in names})
llm.complete = complete
R = H.HarnessRunner
R._overview = lambda self, pages: (L["overview"], self._call("", [], "o"))
R._locate = lambda self, page: (next(where), self._call("", [], "l"))
R._transcribe = lambda self, u, user: (u.calls.append(self._call("", [], "t")), setattr(u, "text", "\n".join(H._measure_lines(text[u.label]))))
if args[0] == "--direct":
    res = api.recognize(**{args[1]: args[3:]}, workdir=args[2]); print(res.ok, res.error, res.second_reading)
else:
    cli.main(args)
