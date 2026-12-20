"""
L5 · Score it.

Matches each played note to a chart note and grades it. Shapes are fixed in
docs/ARCHITECTURE.md:

  NoteResult:   note_id, grade, timing_error_ms (negative = early), played_midi
  SessionScore: hit_pct, perfect_pct, mean_abs_timing_ms, extra_notes, results

How a chart note is graded:
  - Look at every played note within TIMING_WINDOW_MS of it that hasn't
    already been used for another chart note.
  - If one has the right pitch, take the closest one in time:
        within PERFECT_WINDOW_MS  -> perfect
        within GOOD_WINDOW_MS     -> good
        otherwise                 -> early or late
  - If none has the right pitch but something was played -> wrong_pitch
  - If nothing was played near it -> miss
Played notes that never get matched are "extra". They don't cost points.

Chords: a single-pitch detector can't hear every note of a strum, so playing
any one note of a chord on time counts for the whole chord (v1 rule).

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from apollo.onsets import PlayedEvent

PERFECT_WINDOW_MS = 50.0
GOOD_WINDOW_MS = 100.0
TIMING_WINDOW_MS = 150.0

HIT_GRADES = ("perfect", "good", "early", "late")


@dataclass
class NoteResult:
    """The grade for one chart note."""

    note_id: int
    grade: str
    timing_error_ms: float | None
    played_midi: int | None


@dataclass
class SessionScore:
    """The grades for a whole run plus the summary numbers."""

    hit_pct: float
    perfect_pct: float
    mean_abs_timing_ms: float
    extra_notes: int
    results: list[NoteResult]

    def to_dict(self) -> dict:
        """Plain dict for saving as JSON."""
        return {"schema_version": 1, **asdict(self)}


@dataclass
class _Target:
    """One thing the player should play: a single note, or a whole chord."""

    note_ids: list[int]
    start_s: float
    midis: set[int]


def score_session(chart_notes: list[dict], played: list[PlayedEvent]) -> SessionScore:
    """Grade every chart note against what was played. Both lists use song time."""
    targets = _group_into_targets(chart_notes)
    matches: dict[
        int, tuple[int, float]
    ] = {}  # target index -> (played index, error ms)
    used: set[int] = set()

    # Pass 1: right pitch. Pass 2: whatever is left, as wrong pitch.
    _match_closest_first(targets, played, matches, used, want_right_pitch=True)
    _match_closest_first(targets, played, matches, used, want_right_pitch=False)

    results: list[NoteResult] = []
    for target_index, target in enumerate(targets):
        grade, timing_error_ms, played_midi = _grade(
            target, played, matches.get(target_index)
        )
        for note_id in target.note_ids:
            results.append(NoteResult(note_id, grade, timing_error_ms, played_midi))

    extra_notes = len(played) - len(used)
    return _summarize(results, extra_notes)


def _group_into_targets(chart_notes: list[dict]) -> list[_Target]:
    """Turn chart notes into targets. Notes sharing a chord number become one target."""
    targets: list[_Target] = []
    chords: dict[int, _Target] = {}

    for note in sorted(chart_notes, key=lambda n: n["start_s"]):
        chord = note.get("chord")
        if chord is not None and chord in chords:
            chords[chord].note_ids.append(note["id"])
            chords[chord].midis.add(note["midi"])
            continue
        target = _Target(
            note_ids=[note["id"]], start_s=note["start_s"], midis={note["midi"]}
        )
        targets.append(target)
        if chord is not None:
            chords[chord] = target

    return targets


def _match_closest_first(
    targets: list[_Target],
    played: list[PlayedEvent],
    matches: dict[int, tuple[int, float]],
    used: set[int],
    want_right_pitch: bool,
) -> None:
    """Pair targets with played notes, closest-in-time pairs first.

    Doing the closest pairs first means one played note can't be "stolen" by a
    neighboring chart note it was only near by accident.
    """
    pairs = []
    for target_index, target in enumerate(targets):
        if target_index in matches:
            continue
        for played_index, event in enumerate(played):
            if played_index in used:
                continue
            right_pitch = event.midi in target.midis
            if right_pitch != want_right_pitch:
                continue
            error_ms = _timing_error_ms(event, target)
            if abs(error_ms) <= TIMING_WINDOW_MS:
                pairs.append((abs(error_ms), target_index, played_index, error_ms))

    pairs.sort()
    for _, target_index, played_index, error_ms in pairs:
        if target_index in matches or played_index in used:
            continue
        matches[target_index] = (played_index, error_ms)
        used.add(played_index)


def _grade(
    target: _Target, played: list[PlayedEvent], match: tuple[int, float] | None
) -> tuple[str, float | None, int | None]:
    """Turn one target's match (or lack of one) into grade, timing, and played pitch."""
    if match is None:
        return "miss", None, None
    played_index, error_ms = match
    event = played[played_index]
    if event.midi in target.midis:
        grade = _timing_grade(error_ms)
    else:
        grade = "wrong_pitch"
    return grade, error_ms, event.midi


def _timing_error_ms(event: PlayedEvent, target: _Target) -> float:
    """How far off the played note was, in ms, rounded to 0.1 ms. Negative = early.

    Rounding stops tiny floating-point leftovers (like 50.0000001) from
    pushing a note just over a window edge.
    """
    return round((event.song_time_s - target.start_s) * 1000.0, 1)


def _timing_grade(error_ms: float) -> str:
    """Grade a right-pitch note by how far off its timing was."""
    if abs(error_ms) <= PERFECT_WINDOW_MS:
        return "perfect"
    if abs(error_ms) <= GOOD_WINDOW_MS:
        return "good"
    return "early" if error_ms < 0 else "late"


def _summarize(results: list[NoteResult], extra_notes: int) -> SessionScore:
    """Work out the percentages and average timing from the per-note grades."""
    total = len(results)
    hits = [r for r in results if r.grade in HIT_GRADES]
    perfects = [r for r in results if r.grade == "perfect"]

    hit_pct = _percent(len(hits), total)
    perfect_pct = _percent(len(perfects), total)

    if hits:
        mean_abs_timing_ms = sum(abs(r.timing_error_ms) for r in hits) / len(hits)
    else:
        mean_abs_timing_ms = 0.0

    return SessionScore(
        hit_pct=hit_pct,
        perfect_pct=perfect_pct,
        mean_abs_timing_ms=round(mean_abs_timing_ms, 1),
        extra_notes=extra_notes,
        results=results,
    )


def _percent(count: int, total: int) -> float:
    """count / total as a percentage with one decimal. 0 when total is 0."""
    if total == 0:
        return 0.0
    return round(100.0 * count / total, 1)
