"""Layered configuration deep-merge with UNSET, Replace, immutability, and provenance."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass
from typing import Any


class _UnsetType:
    """Sentinel indicating that a key should be removed from the merged config."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _UnsetType()


@dataclass(frozen=True)
class Replace:
    """Wrapper indicating a value should replace, not deep-merge with, prior values."""

    value: Any


def _validate_layer(layer: Any) -> Mapping[str, Any]:
    if not isinstance(layer, Mapping):
        raise TypeError(f"config layer must be a mapping, got {type(layer).__name__}")
    return layer


def _sanitize_value(value: Any) -> Any:
    """Deep-copy a value while unwrapping Replace and stripping any nested UNSET keys."""
    if isinstance(value, Replace):
        return _sanitize_value(value.value)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if v is UNSET or (isinstance(v, Replace) and v.value is UNSET):
                continue
            out[k] = _sanitize_value(v)
        return out
    return copy.deepcopy(value)


def _record_leaf_provenance(
    value: Any,
    prefix: str,
    layer_name: str,
    provenance: dict[str, str],
) -> None:
    if isinstance(value, dict) and value:
        for k, v in value.items():
            _record_leaf_provenance(v, f"{prefix}.{k}", layer_name, provenance)
    else:
        provenance[prefix] = layer_name


def _drop_provenance_prefix(provenance: dict[str, str], prefix: str) -> None:
    dot_prefix = f"{prefix}."
    for key in [k for k in provenance if k == prefix or k.startswith(dot_prefix)]:
        del provenance[key]


def _merge_mapping(
    target: dict[str, Any],
    overlay: Mapping[str, Any],
    *,
    layer_name: str | None = None,
    provenance: dict[str, str] | None = None,
    prefix: str = "",
) -> None:
    for key, raw_val in overlay.items():
        path = f"{prefix}.{key}" if prefix else str(key)

        if raw_val is UNSET or (isinstance(raw_val, Replace) and raw_val.value is UNSET):
            target.pop(key, None)
            if provenance is not None:
                _drop_provenance_prefix(provenance, path)
            continue

        if isinstance(raw_val, Replace):
            sanitized = _sanitize_value(raw_val.value)
            target[key] = sanitized
            if provenance is not None and layer_name is not None:
                _drop_provenance_prefix(provenance, path)
                _record_leaf_provenance(sanitized, path, layer_name, provenance)
            continue

        if isinstance(raw_val, Mapping):
            existing = target.get(key)
            if isinstance(existing, dict):
                if provenance is not None:
                    # If existing was an empty dict leaf recorded at `path`, remove that leaf entry
                    # once child keys are added.
                    if raw_val and path in provenance:
                        del provenance[path]
                _merge_mapping(
                    existing,
                    raw_val,
                    layer_name=layer_name,
                    provenance=provenance,
                    prefix=path,
                )
                if provenance is not None and layer_name is not None and not existing:
                    _drop_provenance_prefix(provenance, path)
                    provenance[path] = layer_name
            else:
                sanitized = _sanitize_value(raw_val)
                target[key] = sanitized
                if provenance is not None and layer_name is not None:
                    _drop_provenance_prefix(provenance, path)
                    _record_leaf_provenance(sanitized, path, layer_name, provenance)
            continue

        copied = copy.deepcopy(raw_val)
        target[key] = copied
        if provenance is not None and layer_name is not None:
            _drop_provenance_prefix(provenance, path)
            provenance[path] = layer_name


def merge_configs(*layers: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-merge configuration layers in order (later layers win)."""
    result: dict[str, Any] = {}
    for layer in layers:
        _merge_mapping(result, _validate_layer(layer))
    return result


def merge_with_provenance(
    *named_layers: tuple[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Deep-merge `(layer_name, mapping)` pairs and return `(config, leaf_provenance)`."""
    result: dict[str, Any] = {}
    provenance: dict[str, str] = {}
    for entry in named_layers:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise TypeError("each named layer must be a (name, mapping) tuple")
        name, layer = entry
        if not isinstance(name, str) or not name:
            raise ValueError("layer name must be a non-empty string")
        _merge_mapping(
            result,
            _validate_layer(layer),
            layer_name=name,
            provenance=provenance,
        )
    return result, provenance
