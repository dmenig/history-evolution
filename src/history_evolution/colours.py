"""Colour as kinship: the more one event owes to another, the closer their colours.

Every event is a point in a colour space where distance matches what the eye sees (OKLab). Links
pull events together in proportion to their weight, sharing a distant cause pulls a little, and
unrelated events push each other apart. The positions where this settles are the colours.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np

GREY = "oklch(0.7 0 0)"
LIGHT = (0.68, 0.86)  # light enough for the dark names and icons drawn on top
YELLOW, YELLOW_LIGHT = 98, 0.80  # a dark yellow turns to olive, so yellows stay light
CHROMA = (0.07, 0.15)  # never so pale that it passes for the grey of unlinked events
REACH = 0.13  # distance at which two colours stop pushing each other away
PUSH = 3.0  # how much keeping strangers apart counts, against keeping relatives together
# Red against green counts less than light against dark or blue against yellow, so that the
# picture also works for colour-blind readers.
AXES = np.array([1.0, 0.6, 1.0])
TRIES, STEPS, SHAKY_STEPS = 24, 350, 150
CORE = 700  # the biggest events settle first, and the thousands of others find their place among them
LATE_STEPS = 120
FAINT = 0.02  # below this, a shared origin no longer counts

_LMS = np.linalg.inv(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)
_RGB = np.linalg.inv(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)


# What someone who cannot tell red from green sees (deuteranopia, Machado et al. 2009).
_COLOUR_BLIND = np.array(
    [
        [0.367322, 0.860646, -0.227968],
        [0.280085, 0.672501, 0.047413],
        [-0.011820, 0.042940, 0.968881],
    ]
)


def owed(weights: np.ndarray) -> np.ndarray:
    """How much each event (column) owes to each other one (row), near or far, from 0 to 1.

    `weights[a, b]` is how much b owes to a directly. Along a chain of causes the weights multiply,
    and the strongest chain counts.
    """
    down = np.maximum(weights, np.eye(len(weights), dtype=weights.dtype))
    # Only the rows and columns a cause really touches: most pairs of events have nothing in common.
    for k in range(len(down)):
        rows, cols = np.flatnonzero(down[:, k] > FAINT), np.flatnonzero(down[k] > FAINT)
        block = np.ix_(rows, cols)
        down[block] = np.maximum(down[block], np.outer(down[rows, k], down[k, cols]))
    return down


def kinship(weights: np.ndarray) -> np.ndarray:
    """0 to 1 for each pair: how much of a common origin they share."""
    down = owed(weights)
    shared = np.zeros_like(down)
    for origin in down:
        reached = np.flatnonzero(origin > FAINT)
        block = np.ix_(reached, reached)
        shared[block] = np.maximum(shared[block], np.outer(origin[reached], origin[reached]))
    np.fill_diagonal(shared, 0)
    return shared


def readability(points: np.ndarray, direct: np.ndarray, kin: np.ndarray) -> float:
    """The chance that a cause and its consequence look closer than two events without a link.

    Averaged over all such pairs and over complete strangers, for normal and colour-blind eyes.
    """
    rgb = np.clip(((points @ _LMS.T) ** 3) @ _RGB.T, 0, 1)
    blind = np.clip(rgb @ _COLOUR_BLIND.T, 0, 1)
    seen_blind = np.cbrt(blind @ np.linalg.inv(_RGB).T) @ np.linalg.inv(_LMS).T
    linked = np.triu(direct) > 0
    apart = np.triu(direct == 0, 1)
    chances = []
    for seen in (points, seen_blind):
        gap = np.sqrt(((seen[:, None] - seen[None]) ** 2).sum(-1))
        for others in (apart, apart & (kin < 0.1)):
            if others.any():
                closer = 1 - np.searchsorted(np.sort(gap[others]), gap[linked]) / others.sum()
                chances.append(np.average(closer, weights=direct[linked]))
    return float(np.mean(chances)) if chances else 1.0


def _fit(points: np.ndarray) -> np.ndarray:
    """Bring every point back to a colour that a screen can show and that fits the page."""
    points = points.copy()
    hue = np.arctan2(points[:, 2], points[:, 1])
    yellow = np.clip(np.cos(hue - np.radians(YELLOW)), 0, 1) ** 2
    darkest = LIGHT[0] + (YELLOW_LIGHT - LIGHT[0]) * yellow
    points[:, 0] = np.clip(points[:, 0], darkest, LIGHT[1])
    chroma = np.hypot(points[:, 1], points[:, 2]) + 1e-9
    points[:, 1:] *= (np.clip(chroma, *CHROMA) / chroma)[:, None]
    for _ in range(12):
        rgb = ((points @ _LMS.T) ** 3) @ _RGB.T
        outside = ((rgb < 0) | (rgb > 1)).any(axis=1)
        if not outside.any():
            break
        points[outside, 1:] *= 0.96
    return points


def _settle(pull: np.ndarray, push: np.ndarray, seed: int) -> np.ndarray:
    """The colours after letting the pulls and pushes play out from a random start."""
    rng, count = np.random.default_rng(seed), len(pull)
    hue = rng.uniform(0, 2 * np.pi, count)
    start = [rng.uniform(*LIGHT, count), 0.12 * np.cos(hue), 0.12 * np.sin(hue)]
    points, speed = _fit(np.stack(start, axis=1)), 0.0
    for step in range(STEPS):
        reach = (REACH * (1.6 if step < SHAKY_STEPS else 1)) ** 2
        gap = points[:, None] - points[None]
        near = np.exp(-(gap**2 @ AXES) / reach)
        force = np.einsum("ij,ijk->ik", pull - push * near, gap) * AXES
        speed = 0.85 * speed - 0.5 * count * force
        if step < SHAKY_STEPS:  # shaken at first, to get out of tight corners
            speed += rng.normal(0, 0.012 * (1 - step / SHAKY_STEPS), points.shape)
        points = _fit(points + speed)
    return points


def _join(points: np.ndarray, pull: np.ndarray, push: np.ndarray, late: np.ndarray) -> np.ndarray:
    """Let the `late` events find their colours among the others, which no longer move."""
    points, speed = points.copy(), 0.0
    pull = pull[late] / np.maximum(pull[late].sum(1, keepdims=True), 1e-9)
    push = PUSH * push[late] / np.maximum(push[late].sum(1, keepdims=True), 1e-9)
    for _ in range(LATE_STEPS):
        gap = points[late][:, None] - points[None]
        near = np.exp(-(gap**2 @ AXES.astype(gap.dtype)) / REACH**2)
        force = np.einsum("ij,ijk->ik", pull - push * near, gap) * AXES
        speed = 0.8 * speed - 0.2 * force
        points[late] = _fit(points[late] + speed)
    return points


def colours(
    ids: list[str], links: list[tuple[str, str, float]], value: dict[str, float] | None = None
) -> dict[str, str]:
    """{id: css colour}, for events in order of date. The biggest by `value` shape the picture."""
    place = {t: i for i, t in enumerate(ids)}
    weights = np.zeros((len(ids), len(ids)), dtype=np.float32)
    for parent, child, weight in links:
        weights[place[parent], place[child]] = weight
    linked = np.flatnonzero(weights.sum(0) + weights.sum(1))
    if not len(linked):
        return dict.fromkeys(ids, GREY)
    kin = kinship(weights)[np.ix_(linked, linked)]
    direct = np.maximum(weights, weights.T)[np.ix_(linked, linked)]
    # Much of modern history descends from the world wars. Kinship at a distance therefore counts
    # for little, or that whole family would share one colour.
    pull = direct**2 + 0.1 * kin**4
    # Two events are only compared when they are near each other on the page, and a few dozen
    # colours have to serve thousands of events: those far apart in time may share one.
    distance = np.abs(linked[:, None] - linked[None]) / len(ids)
    seen_together = 0.1 + 0.9 * np.exp(-distance / 0.1) if len(ids) > CORE else 1.0
    push = (1 - np.maximum(direct, 0.7 * kin)) * seen_together * (1 - np.eye(len(linked)))
    push = push.astype(np.float32)

    size = np.array([value[ids[i]] if value else 1.0 for i in linked])
    core = np.sort(np.argsort(-size, kind="stable")[:CORE])
    grid = np.ix_(core, core)
    few = pull[grid] / max(pull[grid].sum(), 1e-9), PUSH * push[grid] / max(push[grid].sum(), 1e-9)

    # Where it settles depends on the start, so it starts many times, and the picture in which
    # kinship is easiest to read wins.
    with ThreadPoolExecutor(8) as pool:
        tries = list(pool.map(lambda seed: _settle(*few, seed), range(TRIES)))
    best = max(tries, key=lambda t: readability(t, direct[grid], kin[grid]))

    late = np.setdiff1d(np.arange(len(linked)), core)
    points = np.zeros((len(linked), 3), dtype=np.float32)
    points[core] = best
    if len(late):
        # Each starts next to its strongest relative that already has a colour.
        rng = np.random.default_rng(0)
        tie = kin[np.ix_(late, core)] + 2 * direct[np.ix_(late, core)]
        start = np.where(tie.max(1) > 0, tie.argmax(1), rng.integers(0, len(core), len(late)))
        points[late] = _fit(best[start] + rng.normal(0, 0.01, (len(late), 3)))
        points = _join(points, pull, push, late)
        print(f"  colours: {readability(best, direct[grid], kin[grid]):.0%} readable among the "
              f"biggest, {readability(points, direct, kin):.0%} overall")  # fmt: skip

    out = dict.fromkeys(ids, GREY)
    for i, (light, a, b) in zip(linked, points):
        hue = np.degrees(np.arctan2(b, a)) % 360
        out[ids[i]] = f"oklch({light:.3f} {np.hypot(a, b):.3f} {hue:.1f})"
    return out
