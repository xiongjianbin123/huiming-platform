"""Validate stored material identity before displaying or choosing a lot."""
import json


def source_snapshot(raw):
    source = json.loads(raw)
    if not isinstance(source, dict) or any(not isinstance(source.get(k), str) for k in ('code', 'name', 'unit')):
        raise ValueError('invalid material source snapshot')
    return source
