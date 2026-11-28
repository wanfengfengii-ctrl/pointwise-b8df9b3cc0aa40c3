def _retain_outcome(store, request, reply):
    if (reply is None or reply.get('status') not in {'shown', 'terminated'}
            or reply.get('round_id') != request.round_id
            or reply.get('request_id') != request.request_id
            or reply.get('card_id') != request.card_id):
        return request.pending()
    return store.save_outcome(request, reply)


def dispatch_cue(store, site, request):
    if request.outcome is not None:
        return request.outcome
    return _retain_outcome(store, request, site.show(request))


def refresh_cue(store, site, request):
    if request.outcome is not None:
        return request.outcome
    return _retain_outcome(store, request, site.lookup(request.round_id, request.request_id))


def resolve_cue(store, site, request):
    if request.outcome is not None:
        return request.outcome
    return _retain_outcome(store, request, site.resolve(request))
