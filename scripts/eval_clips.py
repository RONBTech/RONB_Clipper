"""Measure how good the clip picking is, so a change to a prompt or a setting can be judged by numbers.

You write down, for a few videos, which moments really were worth clipping. This script runs the real AI over each
video's transcript, compares what it picked with your list, and prints how many of its picks were right (precision)
and how many of your moments it found (recall), for several minimum scores at once.

It uses the AI settings from your .env (and costs the same AI calls as clipping the video would). Nothing in your
data folder is read or changed.

    python scripts/eval_clips.py                      run every case in evals/clips
    python scripts/eval_clips.py path/to/case.json    run one case
    python scripts/eval_clips.py --scores 0,50,70     try these minimum scores
    python scripts/eval_clips.py --from-job DATA/users/.../jobs/JOB_FOLDER > evals/clips/mine.json
                                                       start a case from a video you already clipped

A case is a JSON file: title, uploader, game (optional), words (as in a job's words.json: w, s, e) or words_file
(a path next to the case), and good: a list of [start, end] seconds that you would clip. See evals/clips/example.json.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CASES = ROOT / "evals" / "clips"
HIT = 0.5  # a pick finds a moment when they overlap by at least this share of the shorter of the two


def overlap(a, b) -> float:
    """How much two (start, end) spans share, as a part of the shorter one."""
    shared = min(a[1], b[1]) - max(a[0], b[0])
    shorter = min(a[1] - a[0], b[1] - b[0])
    return max(0.0, shared) / shorter if shorter > 0 else 0.0


def score_picks(picks, good):
    """Precision and recall of picks (a list of (start, end)) against the moments you marked good."""
    right = sum(1 for p in picks if any(overlap(p, g) >= HIT for g in good))
    found = sum(1 for g in good if any(overlap(p, g) >= HIT for p in picks))
    precision = right / len(picks) if picks else (1.0 if not good else 0.0)
    recall = found / len(good) if good else 1.0
    return {"picks": len(picks), "right": right, "found": found, "precision": precision, "recall": recall}


def load_case(path: Path) -> dict:
    case = json.loads(path.read_text(encoding="utf-8"))
    if "words" not in case and case.get("words_file"):
        case["words"] = json.loads((path.parent / case["words_file"]).read_text(encoding="utf-8"))
    if not case.get("words"):
        raise ValueError(f"{path.name}: no words")
    case["good"] = [tuple(float(x) for x in g) for g in case.get("good", [])]
    case["name"] = path.stem
    return case


def run_case(case: dict, scores) -> dict:
    """Ask the AI once, then see what each minimum score would have kept."""
    import numpy as np

    from studio import brain, config

    words = case["words"]
    duration = float(case.get("duration") or words[-1]["e"] + 1)
    config.MIN_SCORE = 0  # the AI is asked once; the minimum scores are tried below on its answer
    clips, info = brain.find_clips(
        words,
        np.zeros(int(duration) + 1),
        duration,
        case.get("title", ""),
        case.get("uploader", ""),
        int(case.get("max_clips", 6)),
        int(case.get("min_len", 15)),
        int(case.get("max_len", 60)),
        game=case.get("game"),
    )
    rows = {}
    for floor in scores:
        kept = [(c["start"], c["end"]) for c in clips if c["score"] >= floor]
        rows[floor] = score_picks(kept, case["good"])
    return {"model": info.get("model"), "tokens": info.get("tokens", 0), "clips": clips, "rows": rows}


def skeleton(job_dir: Path) -> dict:
    """A case to fill in from a video already clipped: its transcript, and what was picked (to mark good or not)."""
    words = json.loads((job_dir / "words.json").read_text(encoding="utf-8"))
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8")) if (job_dir / "job.json").is_file() else {}
    return {
        "title": job.get("title", ""),
        "uploader": job.get("uploader", ""),
        "game": job.get("game", ""),
        "good": [],
        "picked_by_the_app_for_reference": [[c.get("start"), c.get("end"), c.get("score")] for c in job.get("clips", [])],
        "words": words,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cases", nargs="*", help="case files; default: every .json in evals/clips")
    ap.add_argument("--scores", default="0,40,50,60,70", help="minimum scores to compare, e.g. 0,50,70")
    ap.add_argument("--from-job", help="write a case skeleton for this job folder to the screen")
    args = ap.parse_args()

    if args.from_job:
        print(json.dumps(skeleton(Path(args.from_job)), indent=1))
        return 0

    scores = [int(x) for x in args.scores.split(",") if x.strip()]
    paths = [Path(p) for p in args.cases] or sorted(CASES.glob("*.json"))
    if not paths:
        print("No cases found. Add a .json file to evals/clips (see example.json).")
        return 1

    from studio import config

    if not config.ai_ready():
        print("The AI is not set up (see .env). Nothing to measure.")
        return 1

    totals = {s: {"right": 0, "picks": 0, "found": 0, "good": 0} for s in scores}
    for path in paths:
        case = load_case(path)
        out = run_case(case, scores)
        print(
            f"\n{case['name']}: {len(case['good'])} good moments, the AI offered {len(out['clips'])} ({out['model']}, {out['tokens']} tokens)"
        )
        print("  min score   picks   right   found   precision   recall")
        for s, r in out["rows"].items():
            print(f"  {s:>9}   {r['picks']:>5}   {r['right']:>5}   {r['found']:>5}   {r['precision']:>9.0%}   {r['recall']:>6.0%}")
            t = totals[s]
            t["right"] += r["right"]
            t["picks"] += r["picks"]
            t["found"] += r["found"]
            t["good"] += len(case["good"])
    print("\nAll cases together")
    print("  min score   precision   recall")
    for s, t in totals.items():
        p = t["right"] / t["picks"] if t["picks"] else 0.0
        r = t["found"] / t["good"] if t["good"] else 1.0
        print(f"  {s:>9}   {p:>9.0%}   {r:>6.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
