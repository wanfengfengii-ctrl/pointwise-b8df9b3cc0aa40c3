from lesson.rules import ContractError


def read_closing(store, artifact_id):
    artifact = store.get_artifact(artifact_id)
    if artifact is None:
        raise ContractError('unknown_artifact', 'not_found')
    return artifact
