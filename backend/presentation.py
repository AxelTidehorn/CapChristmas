"""Serverlagrat showtillstånd (i minnet). /show läser bara detta; ranking och vinnare lämnar servern först när fasen nått dem."""
import hashlib
import time

# Uppbyggnaden (composite → narrowing) går på timer; från och med reveal styr arrangören varje steg själv.
# profile (fördelningen bakom Genomsnittstomten) är manuell: arrangören berättar och går vidare själv.
PHASES = ["standby", "composite", "profile", "identify", "narrowing", "reveal", "top5", "deviant", "gallery"]
PROFILE_FIELDS = ["body_extent", "hat_direction", "hat_size", "nose_shape", "beard_length", "expression", "has_sack", "glasses", "skill_level", "fill_neatness"]
P = {n: i for i, n in enumerate(PHASES)}


def durations(n: int) -> dict:
    return {"composite": 7, "identify": min(28, max(6, n * 0.35)), "narrowing": 5}


class Presentation:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.reset()

    def reset(self):
        self.i, self.base, self.since = 0, 0.0, None

    def elapsed(self) -> float:
        return self.base + (self.clock() - self.since if self.since is not None else 0.0)

    def tick(self, n: int):
        """Automatisk framflyttning (lazy, vid varje läsning). Pausad show flyttas aldrig."""
        d = durations(n)
        while self.since is not None and PHASES[self.i] in d and self.elapsed() >= d[PHASES[self.i]]:
            over = self.elapsed() - d[PHASES[self.i]]
            self.i, self.base, self.since = self.i + 1, 0.0, self.clock() - over

    def act(self, action: str, n: int):
        self.tick(n)
        now = self.clock()
        if action == "start" and self.i == 0:
            self.i, self.base, self.since = 1, 0.0, now
        elif action == "pause" and self.since is not None:
            self.base, self.since = self.elapsed(), None
        elif action == "resume" and self.i > 0 and self.since is None:
            self.since = now
        elif action in ("advance", "back"):
            running = self.since is not None or self.i == 0
            self.i, self.base = max(0, min(self.i + (1 if action == "advance" else -1), len(PHASES) - 1)), 0.0
            self.since = now if running and self.i > 0 else None
        elif action == "replay":
            self.reset()
            self.act("start", n)
        elif action == "reset":
            self.reset()
        elif action not in ("start", "pause", "resume"):
            raise ValueError(action)


def view(p: Presentation, result: dict | None) -> dict:
    """Det projektorn får se. Inget som avslöjar vinnaren före reveal."""
    if result is None:
        return {"ready": False, "phase": "standby", "running": False, "elapsed": 0}
    rk = result["ranking"]
    n = len(rk)
    p.tick(n)
    order = sorted((r["id"] for r in rk), key=lambda i: hashlib.sha256(f"show-{i}".encode()).hexdigest())  # fast, deterministisk ordning
    phase = PHASES[p.i]
    out = {"ready": True, "phase": phase, "running": p.since is not None, "elapsed": p.elapsed(),
           "duration": durations(n).get(phase), "n": n, "order": order if p.i >= 1 else []}
    if p.i >= P["profile"]:  # fördelningen bakom medeltomten; innehåller ingen information om enskilda bidrag eller vinnare
        out["distribution"] = {k: result["distribution"][k] for k in PROFILE_FIELDS if k in result.get("distribution", {})}
    if p.i >= P["narrowing"]:  # kandidater i showordning, inte rankingordning
        top = {r["id"] for r in sorted(rk, key=lambda r: (r["rank"], r["id"]))[:5]}
        out["candidates"] = [i for i in order if i in top]
    slim = lambda r: {k: r[k] for k in ("id", "rank", "distance", "tied")}
    if p.i >= P["reveal"]:
        out["winners"] = [{"id": r["id"], "distance": r["distance"]} for r in rk if r["rank"] == 1]
    if p.i >= P["top5"]:
        out["top5"] = [slim(r) for r in sorted(rk, key=lambda r: (r["rank"], r["id"]))[:5]]
    if p.i >= P["deviant"]:
        out["deviant"] = slim(max(rk, key=lambda r: (r["distance"], r["id"])))
    if p.i >= P["gallery"]:
        out["ranking"] = [slim(r) for r in rk]
    return out
