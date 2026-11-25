"""Source identity and display names in the conversion graph."""
from collections.abc import Iterable


def source_section(node: dict) -> str | None:
    origin = node.get('_migrationOrigin', {})
    return origin['section'] if origin.get('kind') == 'source' else None


def source_node_ids(objects: list[dict]) -> dict[str, int]:
    return {section: index for index, node in enumerate(objects)
            if node.get('__type__') == 'cc.Node' and (section := source_section(node)) is not None}


def available_child_name(preferred: str, siblings: Iterable[str], *, ignore_case=False) -> str:
    occupied = {name.casefold() for name in siblings} if ignore_case else set(siblings)
    name = preferred
    while (name.casefold() if ignore_case else name) in occupied:
        name += '_'
    return name
