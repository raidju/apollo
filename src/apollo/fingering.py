"""Chooses a string and fret for every note, the way a player would.

Most notes can be played in several places on the neck. Picking the best place
for one note at a time makes the hand jump around and gives chords no hand can
reach. So this looks at the whole song: it gives every way of playing a strum a
cost, adds a cost for moving the hand between strums, and keeps the cheapest
path from the first strum to the last.

The costs were chosen by comparing with recordings of real guitarists whose
strings and frets are known.
"""

from __future__ import annotations

from typing import NamedTuple

STRUM_WINDOW_S = 0.04  # notes that start this close together are one strum
_FRET_MAX = 24

# The hand covers four frets, one for each finger. Its position is the lowest.
_HAND_FRETS = 4
_POSITIONS = range(1, _FRET_MAX - _HAND_FRETS + 2)
_WIDEST_REACH = 4  # frets between the lowest and highest finger

# What each hard thing costs. Only their sizes next to each other matter.
_FINGER = 0.1  # pressing a string down, which an open string doesn't need
_STRETCH = 0.6  # reaching one fret past the four the hand covers
_SKIPPED_STRING = 0.3  # a string left out in the middle of a strum
_OPEN_STRING_PER_FRET = 0.1  # an open string sounds out of place high on the neck
_CHANGE_POSITION = 0.6  # moving the hand at all
_MOVE_PER_FRET = 0.4
_CUT_RINGING_NOTE = 0.3  # using a string that should still be ringing
_LEFT_OUT = 30.0  # not playing a note, only when no hand could play it
# Players stay near this position when nothing else decides.
_USUAL_POSITION = 3
_AWAY_FROM_USUAL = 0.01

_SHAPES_PER_POSITION = 3
_MOST_EXTRA_COST = 12.0  # shapes this much worse than the best are never useful
_PATHS_KEPT = 24

_Place = tuple[int, int]  # (string, fret)


class _Shape(NamedTuple):
    """One way to play a strum. places has None for a note that is left out."""

    cost: float
    position: int
    places: tuple[_Place | None, ...]


class _Path(NamedTuple):
    """The cheapest way found to play the song up to some strum."""

    cost: float
    position: int | None  # None before the first strum, when the hand can go anywhere
    last_on_string: tuple[dict | None, ...]
    shape: _Shape | None
    before: _Path | None


def place_notes(notes: list[dict], tuning: list[int]) -> list[dict]:
    """Return the notes with "string" and "fret" added. String 0 is the lowest.

    notes must be sorted by start_s. A note that no hand could play together with
    the rest of its strum is left out. A note stops when its string is played
    again, so its end_s can get earlier.
    """
    strums = _group_strums(notes)
    shapes_of: dict[tuple[int, ...], list[_Shape]] = {}
    paths = [_Path(0.0, None, (None,) * len(tuning), None, None)]
    for strum in strums:
        pitches = tuple(note["midi"] for note in strum)
        if pitches not in shapes_of:
            shapes_of[pitches] = _find_shapes(pitches, tuning)
        paths = _extend(paths, strum, shapes_of[pitches])

    shapes = []
    path = paths[0]
    while path.before is not None:
        shapes.append(path.shape)
        path = path.before
    return _write_places(strums, shapes[::-1])


def _group_strums(notes: list[dict]) -> list[list[dict]]:
    strums: list[list[dict]] = []
    for note in notes:
        if strums and note["start_s"] - strums[-1][0]["start_s"] <= STRUM_WINDOW_S:
            strums[-1].append(note)
        else:
            strums.append([note])
    return strums


def _find_shapes(pitches: tuple[int, ...], tuning: list[int]) -> list[_Shape]:
    """The best few ways to play these pitches together, cheapest first."""
    shapes = []
    for position in _POSITIONS:
        shapes += _shapes_at(position, pitches, tuning)
    shapes.sort(key=lambda shape: shape.cost)
    return [s for s in shapes if s.cost <= shapes[0].cost + _MOST_EXTRA_COST]


def _shapes_at(
    position: int, pitches: tuple[int, ...], tuning: list[int]
) -> list[_Shape]:
    """The best few ways to play these pitches with the hand at one position."""
    choices = [_choices(midi, position, tuning) for midi in pitches]
    away = _AWAY_FROM_USUAL * abs(position - _USUAL_POSITION)
    best: list[_Shape] = []

    def add_note(cost: float, places: tuple[_Place | None, ...]) -> None:
        if len(best) == _SHAPES_PER_POSITION and cost >= best[-1].cost:
            return
        if len(places) == len(choices):
            best.append(
                _Shape(cost + _skipped_strings(places) + away, position, places)
            )
            best.sort(key=lambda shape: shape.cost)
            del best[_SHAPES_PER_POSITION:]
            return
        for extra, place in choices[len(places)]:
            if place is None or _fits(place, places):
                add_note(cost + extra, (*places, place))

    add_note(0.0, ())
    return best


def _choices(
    midi: int, position: int, tuning: list[int]
) -> list[tuple[float, _Place | None]]:
    """Every place to play one pitch from this position, with its cost."""
    choices: list[tuple[float, _Place | None]] = []
    for string, open_note in enumerate(tuning):
        fret = midi - open_note
        if fret == 0:
            choices.append((_OPEN_STRING_PER_FRET * (position - 1), (string, fret)))
        elif 0 < fret <= _FRET_MAX and position <= fret < position + _HAND_FRETS:
            choices.append((_FINGER, (string, fret)))
        elif 0 < fret <= _FRET_MAX and fret in (position - 1, position + _HAND_FRETS):
            choices.append((_FINGER + _STRETCH, (string, fret)))
    choices.sort()
    return [*choices, (_LEFT_OUT, None)]


def _fits(place: _Place, others: tuple[_Place | None, ...]) -> bool:
    """True if one hand can hold this place together with the others."""
    string, fret = place
    for other in others:
        if other is None:
            continue
        if other[0] == string:
            return False
        if fret and other[1] and abs(fret - other[1]) > _WIDEST_REACH:
            return False
    return True


def _skipped_strings(places: tuple[_Place | None, ...]) -> float:
    strings = [place[0] for place in places if place is not None]
    if not strings:
        return 0.0
    return _SKIPPED_STRING * (max(strings) - min(strings) + 1 - len(strings))


def _extend(paths: list[_Path], strum: list[dict], shapes: list[_Shape]) -> list[_Path]:
    """Add one strum to the paths and keep the cheapest ones, cheapest first."""
    longer = []
    for shape in shapes:
        cost, before = min(
            ((_cost_after(path, strum, shape), path) for path in paths),
            key=lambda option: option[0],
        )
        last_on_string = list(before.last_on_string)
        for note, place in zip(strum, shape.places):
            if place is not None:
                last_on_string[place[0]] = note
        longer.append(_Path(cost, shape.position, tuple(last_on_string), shape, before))
    return sorted(longer, key=lambda path: path.cost)[:_PATHS_KEPT]


def _cost_after(path: _Path, strum: list[dict], shape: _Shape) -> float:
    """What the song costs up to this strum if this shape comes after this path."""
    cost = path.cost + shape.cost
    if path.position is not None and shape.position != path.position:
        cost += _CHANGE_POSITION + _MOVE_PER_FRET * abs(shape.position - path.position)
    for note, place in zip(strum, shape.places):
        last = path.last_on_string[place[0]] if place is not None else None
        if last is not None and last["midi"] != note["midi"]:
            # Cutting off half a second or more is as bad as it gets.
            still_ringing_s = min(0.5, max(0.0, last["end_s"] - note["start_s"]))
            cost += _CUT_RINGING_NOTE * still_ringing_s / 0.5
    return cost


def _write_places(strums: list[list[dict]], shapes: list[_Shape]) -> list[dict]:
    placed = []
    last_on_string: dict[int, dict] = {}
    for strum, shape in zip(strums, shapes):
        for note, place in zip(strum, shape.places):
            if place is None:
                continue
            string, fret = place
            note = {**note, "string": string, "fret": fret}
            last = last_on_string.get(string)
            if last is not None:
                last["end_s"] = min(last["end_s"], note["start_s"])
            last_on_string[string] = note
            placed.append(note)
    return placed
