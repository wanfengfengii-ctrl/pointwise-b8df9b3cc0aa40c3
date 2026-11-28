from rehearsal.dispatch import refresh_cue


def reconcile_round(round_id, requests, site):
    for request in requests.list_unresolved(round_id):
        outcome = refresh_cue(requests, site, request)
        if outcome['status'] == 'pending':
            return None
    return site.read_appearances(round_id)
