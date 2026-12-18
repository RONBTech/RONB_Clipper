"""Judging moments: the jumps in loudness and chat, the words "clip that", and the two AI judges."""

import re
import time

import numpy as np

from . import brain, config, usage
from .livebase import SR
from .liverender import Renderer


class Judge(Renderer):
    JUMP = 0.6  # 60% louder or busier than the last three minutes

    AUTO_BEFORE, AUTO_AFTER, AUTO_GAP = 30, 20, 60  # seconds of stream sent around a jump; least time between jumps

    def _watch_spikes(self):
        """Always on. Keep a running average of loudness and chat over the last three minutes (leaving out the
        last few seconds), and mark a moment when the last five seconds jump a set percentage above it. Nothing is
        sent yet: the AI gets that moment once its transcript is ready, with the half minute before it."""
        with self.lock:
            n = len(self.db)
            if n < 60:
                self.base = {"warming": True}
                return
            db = np.array(self.db[max(0, n - 190) :], dtype=np.float32)
            people = self.chat_people()
            if people:
                chat = [len(people.get(t, ())) for t in range(max(0, n - 190), n)]
            else:
                chat = [self.chat.get(t, 0) for t in range(max(0, n - 190), n)] if (self.chat_on or self.chat_total) else None
        amp = 10 ** (db / 20)  # loudness as plain level, so a percentage means something
        base, cur = float(amp[:-10].mean()), float(amp[-5:].mean())
        loud_jump = cur / max(base, 1e-6) - 1
        pct = self.JUMP
        why = []
        if loud_jump >= pct:
            why.append(f"loudness +{round(loud_jump * 100)}%")
        chat_base = chat_now = None
        if chat is not None:
            chat_base = sum(chat[:-10]) / max(1, len(chat) - 10)
            chat_now = sum(chat[-8:]) / 8  # chat is bursty, so look at a slightly longer stretch
            if chat_now >= max(1.5, chat_base * (1 + pct)):
                why.append(f"chat +{round((chat_now / max(chat_base, 0.01) - 1) * 100)}%")
        self.base = {
            "loud_db": round(20 * np.log10(max(base, 1e-6)), 1),
            "loud_now": round(loud_jump * 100),
            "chat": round(chat_base, 2) if chat_base is not None else None,
            "chat_now": round(chat_now, 2) if chat_now is not None else None,
            "pct": round(pct * 100),
        }
        if why and not self.spike and n - self.last_spike >= self.AUTO_GAP:
            self.spike = {"t": float(n - 3), "why": ", ".join(why)}
            self.last_spike = n
            self.spikes += 1

    ANCHOR_BEFORE = 12  # seconds kept before a jump that triggered the check: the thing that caused it comes first

    def _ai_check(self, window=None, why=None, anchor=None):
        """Judge 1 reads the words, plus where the stream got loud or chat burst. If it finds a moment, judge 2
        reads only the loudness and chat activity for the same stretch, without seeing the words. A clip is made
        when both say yes (or as set in Setup).

        `anchor` is the second the jump was noticed at. The clip is pulled back to start before it, because the
        reaction always comes after the thing worth watching: a silent landing leaves a gap in the words, and a
        clip that starts where the words resume shows only the shout."""
        st = self.settings
        every = int(st.get("ai_every_min", 3)) or 3
        if window:  # just the stretch around a jump, or around someone saying "clip"
            ws, now = max(0.0, window[0]), window[1]
        else:
            now = self.t_done
            ws = max(0.0, now - max(every, 3) * 60 - 90)  # each check overlaps the last by 90 s, so nothing falls between
        self.last_check = self.t_done
        win = [w for w in self.words if ws <= w["s"] <= now]
        recent = [c for c in self.job["clips"] if c.get("score", 0) > 0 and time.time() - c.get("made_at", 0) < 3600]
        last_clip = max((c.get("made_at", 0) for c in self.job["clips"]), default=self.started_at)
        must = st["must_clip_min"] > 0 and time.time() - last_clip >= st["must_clip_min"] * 60
        verdict = {"t": round(now), "transcript": None, "reaction": None, "trigger": why}
        if len(win) < 8:
            self.skipped += 1
            return self._verdict(verdict, "Skipped: nobody talking")
        if len(recent) >= st["live_per_hour"] and not must:
            self.skipped += 1
            return self._verdict(verdict, f"Skipped: {st['live_per_hour']} clips this hour already")
        usage.set_context(self.job["creator"], self.job["title"] or "Live stream")
        title, up = self.job["title"], self.job["uploader"]
        with self.lock:
            db = np.array(self.db, dtype=np.float32)
            marks = dict(self.chat) if (self.chat_on or self.chat_total) else None
        z = brain.loud_zscore(db) if len(db) else np.zeros(0, dtype=np.float32)

        def chat_hot(s, e):
            if not marks:
                return False
            vals = [marks.get(t, 0) for t in range(int(s), int(e) + 1)]
            return bool(vals) and sum(vals) / len(vals) >= 3  # a burst, not the usual trickle

        try:
            cands, tok = brain.judge_transcript(
                win,
                ws,
                now,
                title,
                up,
                st["min_len"],
                st["max_len"],
                self.job["clips"],
                n=1 if every <= 2 else 2,
                must=must,
                game=self._game(),
                timeout=config.LIVE_AI_TIMEOUT,  # Auto (0) asks for one
                loud=z,
                chat=chat_hot,
            )
        except Exception as e:  # noqa: BLE001
            self.job["ai"]["last_error"] = str(e)[-200:]
            return self._verdict(verdict, "AI error: " + str(e)[-80:])
        self.checks += 1
        self.tokens += tok
        keep = [c for c in cands if c["score"] >= (40 if must else st["min_score"])]
        verdict["transcript"] = max((c["score"] for c in cands), default=0)
        if not keep:
            return self._verdict(verdict, "Words judge: nothing clip-worthy")
        if anchor is not None:
            # The moment began before the jump was noticed. Keep the run-up: without it the clip opens on the
            # reaction and the play itself is left out.
            for c in keep:
                c["start"] = max(ws, min(c["start"], float(anchor) - self.ANCHOR_BEFORE))
                c["start"] = max(0.0, min(c["start"], c["end"] - min(st["min_len"], st["max_len"])))
                if c["end"] - c["start"] > st["max_len"]:
                    c["end"] = c["start"] + st["max_len"]
        lo, hi = int(ws), int(now) + 1
        people = self.chat_people()
        if people:
            chat = [len(people.get(t, ())) for t in range(lo, hi)]
            unit = "people"
        else:
            chat = [self.chat.get(t, 0) for t in range(lo, hi)] if (self.chat_on or self.chat_total) else None
            unit = "messages"
        try:
            sig, tok2 = brain.judge_signals(z[lo:hi], chat, lo, now, unit=unit, timeout=config.LIVE_AI_TIMEOUT)
            self.checks += 1
            self.tokens += tok2
        except Exception as e:  # noqa: BLE001
            sig = []
            self.job["ai"]["last_error"] = str(e)[-200:]
        added = 0
        for c in keep:
            match = [m for m in sig if m["end"] >= c["start"] - 10 and m["start"] <= c["end"] + 10 and m["score"] >= 50]
            rs = max((m["score"] for m in match), default=0)
            verdict["reaction"] = rs
            both = bool(match)
            ok = both or (st["decide_mode"] == "either" and c["score"] >= 90) or (must and added == 0)
            if not ok:
                self.rejected += 1
                self._verdict(verdict, "Reaction judge said no, not clipped")
                continue
            if any(abs(c["start"] - k["start"]) < st["min_gap_min"] * 60 for k in self.job["clips"]):
                self._verdict(verdict, "Too close to the last clip")
                continue
            why = (
                "Both judges agreed"
                if both
                else ("Words judge was very sure" if c["score"] >= 90 and st["decide_mode"] == "either" else "Forced: no clip for a while")
            )
            c["judges"] = {"words": c["score"], "reaction": rs or None, "why": why}
            c["reason"] = f"{c['reason']} ({why.lower()}.)"
            self._add_clip(c)
            self._verdict(verdict, "Clipped: " + why.lower())
            added += 1
            must = False
            if added >= (1 if every <= 2 else 2):
                break

    def _verdict(self, v, result):
        self.verdicts.append(dict(v, result=result))
        del self.verdicts[:-6]

    CLIP_WORDS = re.compile(r"\bclip(\s+(it|that|this))?\b", re.I)

    SAID_BEFORE, SAID_AFTER, SAID_GAP = 60, 15, 45

    def _triggers(self, new_words):
        """Built in: when someone says "clip" ("clip it", "clip that"), the AI looks at that moment as soon as its
        transcript is ready; people say it right after something worth clipping. Then the creator's own trigger
        phrases from Setup, which clip straight away with no AI check."""
        for w in new_words or []:
            if (
                self.CLIP_WORDS.search(re.sub(r"[^a-z' ]", "", w["w"].lower()))
                and w["s"] - self.last_said > self.SAID_GAP
                and not self.said
            ):
                self.said = {"t": w["s"], "why": 'Someone said "clip"'}
                self.last_said = w["s"]
        phrases = [p.strip().lower() for p in self.settings.get("trigger_words", "").split(",") if p.strip()]
        if not phrases or not new_words:
            return
        key = [re.sub(r"[^a-z0-9']", "", w["w"].lower()) for w in new_words]
        for p in phrases:
            parts = [re.sub(r"[^a-z0-9']", "", x) for x in p.split()]
            for i in range(len(key) - len(parts) + 1):
                if key[i : i + len(parts)] == parts:
                    t = new_words[i]["s"]
                    if t - self.last_trigger > 45:
                        self.last_trigger = t
                        self.manual.append({"start": max(0.0, t - 30), "end": t + 2, "why": f'Someone said "{p}"'})

    def _manual_step(self):
        for req in [m for m in self.manual if m["end"] <= self.t_done or self.ended]:
            text = " ".join(w["w"] for w in self.words if req["start"] <= w["s"] <= req["end"])
            usage.set_context(self.job["creator"], self.job["title"] or "Live stream")
            try:
                c = brain.describe(text, self.job["title"], self.job["uploader"], game=self._game(), timeout=config.LIVE_AI_TIMEOUT)
            except Exception as e:  # noqa: BLE001
                # Someone asked for this clip by hand. A slow or broken AI costs it its hook, not the clip.
                self.job["ai"]["last_error"] = str(e)[-200:]
                c = {
                    "score": 0,
                    "category": "other",
                    "hook": "",
                    "title": self.job["title"],
                    "description": "",
                    "hashtags": [],
                    "highlight_words": [],
                }
            self.manual.remove(req)
            c.update(start=round(req["start"], 2), end=round(min(req["end"], self.samples / SR), 2), score=0)
            if req.get("why"):
                c["reason"] = req["why"]
            self._add_clip(c)
