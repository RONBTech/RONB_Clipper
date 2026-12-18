"""The clip-picking measuring script: its scoring, its case files and a whole run with a pretend AI.

Nothing here reaches an AI service. Run with: python tests/test_eval.py"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

DATA = tempfile.mkdtemp(prefix="pc-eval-")
os.environ["RONBCLIPS_DATA"] = DATA
os.environ.update(DATABASE_URL="", RONBCLIPS_FETCH_MODEL="0", RONBCLIPS_UPDATE_CHECK="0")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_clips  # noqa: E402

from studio import brain  # noqa: E402

fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}, wanted {want!r}"))
    ok or fails.append(name)


# ---- overlap and scoring
check("identical spans overlap fully", eval_clips.overlap((10, 20), (10, 20)), 1.0)
check("spans that only touch share nothing", eval_clips.overlap((10, 20), (20, 30)), 0.0)
check("a short moment inside a long pick counts fully", eval_clips.overlap((0, 100), (40, 50)), 1.0)
check("a zero-length span does not divide by zero", eval_clips.overlap((5, 5), (0, 10)), 0.0)

r = eval_clips.score_picks([(10, 30), (100, 120)], [(12, 28), (200, 220)])
check("one right pick of two, one found of two", (r["picks"], r["right"], r["found"]), (2, 1, 1))
check("precision and recall are shares", (r["precision"], r["recall"]), (0.5, 0.5))
check("no picks and nothing good is a clean result", eval_clips.score_picks([], [])["precision"], 1.0)
check("no picks when moments exist finds nothing", eval_clips.score_picks([], [(0, 10)])["recall"], 0.0)
check("picks when nothing was good are all wrong", eval_clips.score_picks([(0, 10)], [])["precision"], 0.0)

# ---- case files
folder = Path(DATA)
words = [{"w": f"w{i}", "s": i * 0.5, "e": i * 0.5 + 0.4} for i in range(40)]
(folder / "w.json").write_text(json.dumps(words), encoding="utf-8")
(folder / "a.json").write_text(json.dumps({"title": "T", "words_file": "w.json", "good": [[1, 9]]}), encoding="utf-8")
(folder / "b.json").write_text(json.dumps({"title": "T"}), encoding="utf-8")
case = eval_clips.load_case(folder / "a.json")
check("a case reads its words from the file beside it", len(case["words"]), 40)
check("a case keeps its good moments as numbers", case["good"], [(1.0, 9.0)])
try:
    eval_clips.load_case(folder / "b.json")
    check("a case with no words is refused", False)
except ValueError as e:
    check("a case with no words is refused", "no words" in str(e))
shipped = eval_clips.load_case(ROOT / "evals" / "clips" / "example.json")
check("the shipped example is a usable case", len(shipped["words"]) > 100 and len(shipped["good"]) == 1)

job = folder / "job"
job.mkdir()
(job / "words.json").write_text(json.dumps(words), encoding="utf-8")
(job / "job.json").write_text(json.dumps({"title": "Mine", "clips": [{"start": 1, "end": 9, "score": 77}]}), encoding="utf-8")
sk = eval_clips.skeleton(job)
check(
    "a skeleton from a job has its title, words and the app's picks",
    (sk["title"], len(sk["words"]), sk["picked_by_the_app_for_reference"]),
    ("Mine", 40, [[1, 9, 77]]),
)

# ---- a whole run, with a pretend AI: one good pick (score 80) and one weak one (score 30)
good, weak = (shipped["good"][0], (80.0, 90.0))
answer = [
    {"start": good[0], "end": good[1], "score": 80, "hook": "A", "title": "T", "description": "D", "hashtags": [], "reason": "R"},
    {"start": weak[0], "end": weak[1], "score": 30, "hook": "B", "title": "T", "description": "D", "hashtags": [], "reason": "R"},
]
with patch.object(brain, "ask_ai", return_value=(answer, "pretend", 11)):
    out = eval_clips.run_case(shipped, [0, 50])
check("the run reports the model and tokens", (out["model"], out["tokens"]), ("pretend", 11))
check("with no minimum, both picks count and one is right", (out["rows"][0]["picks"], out["rows"][0]["right"]), (2, 1))
check("a minimum of 50 drops the weak pick", (out["rows"][50]["picks"], out["rows"][50]["precision"]), (1, 1.0))
check("...and still finds the good moment", out["rows"][50]["recall"], 1.0)

print("ALL PASSED" if not fails else f"{len(fails)} failed")
shutil.rmtree(DATA, ignore_errors=True)
sys.exit(1 if fails else 0)
