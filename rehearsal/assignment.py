from collections import deque

from evidence.eligibility import eligible_beats


def find_assignment(rules, beats, card_ids):
    cards = tuple(dict.fromkeys(card_ids))
    ordered_beats = sorted(beats, key=lambda beat: (beat.beat_number, beat.beat_id))
    edges = {card: eligible_beats(rules, ordered_beats, card) for card in cards}
    owner_by_beat = {}
    beat_by_card = {}
    for root in cards:
        queue = deque([root])
        parents = {}
        free = None
        while queue and free is None:
            card = queue.popleft()
            for beat in edges[card]:
                if beat in parents:
                    continue
                parents[beat] = card
                owner = owner_by_beat.get(beat)
                if owner is None:
                    free = beat
                    break
                queue.append(owner)
        if free is None:
            return None
        # Walk the augmenting path backwards, replacing tentative assignments.
        while free is not None:
            card = parents[free]
            owner_by_beat[free] = card
            free, beat_by_card[card] = beat_by_card.get(card), free
    return beat_by_card
