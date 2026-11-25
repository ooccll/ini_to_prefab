"""Build a complete Cocos atlas bundle for standalone publication."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .atlas import asset_file, png_size, publish_atlas
from .batch_atlas_packing import pack_uitex
from .creator_atlas import IdentityStore, merge_metas
from .official_resources import validate_entries
from .resource_identity import preserve_atlas
from .workspace import scratch_directory


def build_atlas(source: Path, source_root: Path, work: Path, existing: Path, *,
                warn: Callable[[str], None] = print) -> tuple[Path, list[Path]] | None:
    """Stage the packed atlas and its frame PNGs under work."""
    result = pack_uitex(source, source_root, work, warn=warn)
    if result['empty']:
        return None

    packed, entries = result['packed'], result['entries']
    validate_entries(entries, packed)
    png = asset_file(result['base'], '.png')
    texture, atlas = merge_metas(packed, *png_size(png), {}, {})
    project = next((path for path in existing.parents if (path / 'project.json').is_file()
                    and (path / 'assets').is_dir()), existing.parent)
    identities = IdentityStore(work, project)
    packed, texture, atlas = preserve_atlas(existing, packed, texture, atlas, identity_store=identities,
                                             empty_frames=result['empty_frames'], entries=entries)

    candidate = scratch_directory(work, 'candidate_') / existing.name
    publish_atlas(png, packed, texture, atlas, candidate, None,
                  prepared_ktx=asset_file(result['base'], '.ktx'), work_root=work,
                  asset_metas={kind: identities.read(asset_file(existing, '.' + kind))
                               for kind in ('json', 'ktx')},
                  existing_json=asset_file(existing, '.json'), prepared_entries=entries)
    return candidate, result['cuts']
