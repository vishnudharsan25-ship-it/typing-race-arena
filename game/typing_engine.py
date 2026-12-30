import random

WORDS = """arcade beacon circuit drift engine finish galaxy helmet ignition junction kinetic lap launch momentum neon overtake pedal quickstart racer runway speed throttle velocity wheel apex turbo dashboard corner champion victory accelerate precision checkpoint horsepower gearbox pitlane sparkline starlight fastlane blueflame""".split()


def make_challenge(count=40, seed=None):
    rng = random.Random(seed)
    return [rng.choice(WORDS) for _ in range(max(1, int(count)))]


def normalize_submission(value):
    if not isinstance(value, str):
        return ""
    return value.strip()


def is_correct(submitted, expected):
    return normalize_submission(submitted) == expected
