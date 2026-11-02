"""Bounded edits to one healthy Org property drawer; no task or UI policy."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .outline import OutlineEntry
from .syntax import PROPERTY_RE


@dataclass(frozen=True)
class PropertyValue:
    """A field occurrence; source is its original zero-based drawer position."""

    key: str
    value: str
    source: int | None = None


def validate_property(key: str, value: str) -> None:
    """Validate a single-line property without assigning meaning to its name."""
    if not key.isprintable() or not re.fullmatch(r"[^\s:]+", key) or key.casefold() in {"end", "properties"}:
        raise ValueError("Property names must be nonempty, contain no spaces or colons, and not be END or PROPERTIES")
    if any(char in value for char in "\r\n"):
        raise ValueError("Org property values must fit on one line; use the external editor for raw text")
    if any(ord(char) < 32 and char != "\t" or ord(char) == 127 for char in value):
        raise ValueError("Property values must not contain control characters")


def property_values(entry: OutlineEntry) -> tuple[PropertyValue, ...]:
    if entry.errors:
        raise ValueError("Repair the property drawer in the external editor first")
    return tuple(PropertyValue(key, value, i) for i, (key, value) in enumerate(entry.properties))


def replace_properties(
    text: str, entry: OutlineEntry, values: tuple[PropertyValue, ...]
) -> str:
    """Preserve untouched drawer lines and all source outside this drawer."""
    original_values = property_values(entry)  # Refuse unhealthy drawers.
    if values == original_values:
        return text
    for value in values:
        validate_property(value.key, value.value)
    used = [value.source for value in values if value.source is not None]
    if len(set(used)) != len(used) or any(i < 0 or i >= len(entry.properties) for i in used):
        raise ValueError("Invalid property source reference")
    lines = text.splitlines(keepends=True)
    drawer = entry.drawer_span
    ending = "\r\n" if lines[entry.heading_span.start_line].endswith("\r\n") else "\n"
    if drawer is None:
        if not values:
            return text
        position = (entry.planning_span or entry.heading_span).end
        prefix = "" if position == 0 or text[position - 1] in "\r\n" else ending
        block = prefix + ":PROPERTIES:" + ending
        block += "".join(f":{v.key}: {v.value}{ending}" for v in values)
        block += ":END:" + ending
        return text[:position] + block + text[position:]
    if not values:
        return text[:drawer.start] + text[drawer.end:]
    original = lines[drawer.start_line + 1:drawer.end_line - 1]
    output = [lines[drawer.start_line]]
    for value in values:
        if value.source is None:
            output.append(f":{value.key}: {value.value}{ending}")
            continue
        raw = original[value.source]
        old_key, old_value = entry.properties[value.source]
        if (value.key, value.value) == (old_key, old_value):
            output.append(raw)
            continue
        match = PROPERTY_RE.match(raw.rstrip("\r\n"))
        assert match is not None
        # Replace only the name and value; retain indentation, spacing, EOL.
        a, b = match.span("name")
        c, d = match.span("value")
        output.append(raw[:a] + value.key + raw[b:c] + value.value + raw[d:])
    output.append(lines[drawer.end_line - 1])
    return text[:drawer.start] + "".join(output) + text[drawer.end:]
