"""Starter configuration merger (shallow dict update only)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class _UnsetType:
    """Sentinel indicating that a key should be removed from the merged config."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _UnsetType()


@dataclass(frozen=True)
class Replace:
    """Wrapper indicating a mapping should replace, not deep-merge with, prior values."""

    value: Any


def merge_configs(*layers: Mapping[str, Any]) -> dict[str, Any]:
    """Merge configuration layers in order (later layers take precedence)."""
    result: dict[str, Any] = {}
    for layer in layers:
        result.update(layer)
    return result


def merge_with_provenance(
    *named_layers: tuple[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Merge named layers and return `(merged_config, dotted_leaf_provenance)`."""
    merged: dict[str, Any] = {}
    provenance: dict[str, str] = {}
    for name, layer in named_layers:
        for k, v in layer.items():
            merged[k] = v
            provenance[k] = name
    return merged, provenance
