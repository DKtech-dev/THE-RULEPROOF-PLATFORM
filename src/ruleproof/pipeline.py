"""Validated field-name mapping subset of the pySigma processing pipeline format."""
from __future__ import annotations

import copy
from hashlib import sha256
from pathlib import Path

import yaml

from .sigma import MAX_RULE_BYTES, compile_rule, load_yaml_docs


def load(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_RULE_BYTES + 1)
    if len(data) > MAX_RULE_BYTES:
        raise ValueError("pipeline exceeds the input limit")
    try:
        docs = load_yaml_docs(data.decode("utf-8"))
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("invalid pipeline YAML") from exc
    if len(docs) != 1 or not isinstance(docs[0], dict):
        raise ValueError("expected one pipeline mapping")
    pipeline = docs[0]
    if pipeline.keys() - {"name", "priority", "transformations"}:
        raise ValueError("pipeline supports unconditional field_name_mapping only")
    if (not isinstance(pipeline.get("name", ""), str)
            or type(pipeline.get("priority", 0)) is not int):
        raise ValueError("invalid pipeline metadata")
    transforms = pipeline.get("transformations")
    if not isinstance(transforms, list) or not 1 <= len(transforms) <= 64:
        raise ValueError("pipeline requires one to 64 field maps")
    ids = set()
    for step in transforms:
        if (not isinstance(step, dict) or step.keys() - {"id", "type", "mapping"}
                or step.get("type") != "field_name_mapping"):
            raise ValueError("pipeline supports unconditional field_name_mapping only")
        identifier = step.get("id")
        if "id" in step:
            if not isinstance(identifier, str) or not identifier or identifier in ids:
                raise ValueError("pipeline IDs must be distinct nonempty strings")
            ids.add(identifier)
        mapping = step.get("mapping")
        if not isinstance(mapping, dict) or not mapping or any(
                not isinstance(name, str) or not name or "|" in name
                for pair in mapping.items() for name in pair):
            raise ValueError("pipeline requires single-target field name entries")
    return pipeline, sha256(data).hexdigest()


def _map_search(search, mapping):
    if isinstance(search, list):
        return [_map_search(item, mapping) for item in search]
    if not isinstance(search, dict):
        return search
    updated = {}
    for key, value in search.items():
        if not isinstance(key, str):
            raise ValueError("pipeline requires string field names")
        field, separator, modifiers = key.partition("|")
        target = mapping.get(field, field) + separator + modifiers
        if target in updated:
            raise ValueError(f"pipeline maps multiple items to one key {target!r}")
        updated[target] = value
    return updated


def apply(rule, pipeline):
    """Map source fields independently of the deployment converter."""
    document = copy.deepcopy(rule.doc)
    detection = document["detection"]
    for transform in pipeline["transformations"]:
        for name, search in detection.items():
            if name != "condition":
                detection[name] = _map_search(search, transform["mapping"])
    compiled = compile_rule(document, rule.path)
    if not compiled.ok:
        raise ValueError(compiled.error)
    return compiled
