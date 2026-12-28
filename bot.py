"""The fishing logic: cast, wait for the landing, wait for the bite, reel in."""
import random


class Fisher:
    """Decides when to click. No audio or Windows code here, so it can be tested anywhere."""

    def __init__(self, timing, limits, log=print):
        """`timing` and `limits` are the sections of config.toml."""
        self.timing, self.limits, self.log = timing, limits, log
        self.catches = 0
        self.reset(0.0)

    def reset(self, now):
        self.fails = self.dry = 0
        self.go("cast", now + 0.5)

    def go(self, state, until):
        self.state, self.until = state, until

    def status(self, now):
        """What the bot is doing right now, in a few words."""
        if self.state == "waiting":
            return f"waiting for a bite, {int(now - self.landed)} s"
        return {"cast": "casting", "landing": "waiting for the bobber to land",
                "reel": "bite!", "reel_empty": "recasting", "stopped": "stopped"}[self.state]

    def step(self, now, plop):
        """Return True when it is time to click. Sets state to 'stopped' on giving up."""
        due = now >= self.until
        if self.state == "cast" and due:
            self.go("landing", now + self.timing.land_timeout)
            return True
        if self.state == "landing":
            if plop:
                self.fails = 0
                self.landed = now
                self.log("bobber in water, waiting for a bite")
                self.go("waiting", now + self.timing.bite_timeout)
            elif due:
                self.fails += 1
                self.log("did not hear the bobber land, clicking again")
                self.go("cast", now)
                if self.fails >= self.limits.failed_casts:
                    self.log("stopping: cannot hear the bobber (sound on? aimed at water?)")
                    self.go("stopped", now)
        elif self.state == "waiting":
            if plop and now - self.landed > self.timing.settle:
                self.dry = 0
                self.go("reel", now + random.uniform(*self.timing.reaction))
            elif due:
                self.dry += 1
                self.log("no bite for a long time, recasting")
                self.go("reel_empty", now)
        elif self.state in ("reel", "reel_empty") and due:
            if self.state == "reel":
                self.catches += 1
                self.log(f"bite #{self.catches}, reeling in")
            self.go("cast", now + random.uniform(*self.timing.recast))
            if self.dry >= self.limits.casts_without_bite:
                self.log("stopping: no bites at all (out of bait?)")
                self.go("stopped", now)
            return True
        return False
