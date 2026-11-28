"""Ganon is always required, including the optional extended goal."""

from .core import IntegrationError, TRIAL_MEDALS


def complete(goal, *, ganon, medals):
    if goal not in ("ganon", "ganon_and_medals"):
        raise IntegrationError("Unknown victory goal")
    if ganon is not True:
        return False
    if goal == "ganon":
        return True
    return all(medals.get(trial) is True for trial in TRIAL_MEDALS)
