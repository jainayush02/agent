"""
TOON (Token-Oriented Object Notation) utility for Python.

Encodes Python dicts/lists into TOON format for token-efficient LLM prompts.
TOON uses indentation instead of braces/quotes and tabular layout for arrays,
achieving ~30-60% token reduction vs JSON.

Spec: https://github.com/toon-format/spec
"""


def encode(data, indent: int = 0) -> str:
    """
    Encode a Python object (dict, list, or primitive) into TOON format.

    Args:
        data: Python dict, list of dicts, list, or primitive value.
        indent: Current indentation level (internal use).

    Returns:
        TOON-formatted string.
    """
    prefix = "  " * indent

    if data is None:
        return "null"

    if isinstance(data, bool):
        return "true" if data else "false"

    if isinstance(data, (int, float)):
        return str(data)

    if isinstance(data, str):
        # Only quote if the string contains special characters
        if any(c in data for c in (",", "\n", ":", "[", "]", "{", "}")):
            return f'"{data}"'
        return data

    if isinstance(data, list):
        if not data:
            return "[]"

        # Check if all items are dicts with the same keys (tabular)
        if all(isinstance(item, dict) for item in data):
            keys = list(data[0].keys())
            if all(list(item.keys()) == keys for item in data):
                return _encode_tabular(data, keys, indent)

        # Non-uniform list — one item per line
        lines = []
        for item in data:
            val = encode(item, indent + 1)
            lines.append(f"{prefix}  - {val}")
        return "\n".join(lines)

    if isinstance(data, dict):
        if not data:
            return "{}"

        lines = []
        for key, value in data.items():
            if isinstance(value, dict):
                nested = encode(value, indent + 1)
                lines.append(f"{prefix}{key}:")
                lines.append(nested)
            elif isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
                keys = list(value[0].keys())
                if all(list(item.keys()) == keys for item in value):
                    tab = _encode_tabular(value, keys, indent + 1)
                    lines.append(f"{prefix}{key}[{len(value)}]{{{','.join(keys)}}}:")
                    lines.append(tab)
                else:
                    lines.append(f"{prefix}{key}:")
                    lines.append(encode(value, indent + 1))
            else:
                val = encode(value, indent)
                lines.append(f"{prefix}{key}: {val}")
        return "\n".join(lines)

    return str(data)


def _encode_tabular(items: list[dict], keys: list[str], indent: int) -> str:
    """Encode a list of uniform dicts as TOON tabular format."""
    prefix = "  " * indent
    lines = []
    for item in items:
        values = []
        for key in keys:
            val = item.get(key, "")
            val_str = _primitive_to_str(val)
            values.append(val_str)
        lines.append(f"{prefix}  {','.join(values)}")
    return "\n".join(lines)


def _primitive_to_str(value) -> str:
    """Convert a primitive value to its TOON string representation."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        if any(c in value for c in (",", "\n")):
            return f'"{value}"'
        return value
    return str(value)


def encode_for_llm(data, label: str = "") -> str:
    """
    Encode data in TOON format with an optional label for LLM context.

    Args:
        data: Python object to encode.
        label: Optional label/header for the data block.

    Returns:
        TOON string ready to inject into LLM prompt.
    """
    toon_str = encode(data)
    if label:
        return f"[{label}]\n{toon_str}"
    return toon_str
