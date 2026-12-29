"""The trees Apollo saves answer the same as the ones that were learned."""

import numpy as np
import pytest

from apollo.benchmark.learn_notes import Example, export, learn
from apollo.note_filter import FACTS, chance_played


def test_exported_trees_give_the_same_chances():
    random = np.random.default_rng(0)
    facts = random.random((600, len(FACTS)))
    played = facts[:, 0] + facts[:, 3] * facts[:, 5] > 0.8
    events = [{}] * len(facts)
    model = learn([Example("p0", 1.0, [], events, facts, played)])

    new = random.random((200, len(FACTS)))
    assert chance_played(new, export(model)) == pytest.approx(
        model.predict_proba(new)[:, 1], abs=0.001
    )
