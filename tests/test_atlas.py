import copy
import plistlib
import struct
from pathlib import Path

import pytest
from PIL import Image

from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links, publish_atlas, validate_ktx
from ini_to_prefab.core import _write_atlas_meta, AtlasResolver, ConversionOptions
from ini_to_prefab.toolkit import read_json, write_json


def make_source(tmp_path):
    base = tmp_path / "source" / "atlas"
    base.parent.mkdir()
    Image.new("RGBA", (12, 12), (50, 100, 150, 255)).save(asset_file(base, ".png"))
    packed = {"metadata": {"size": "{12,12}", "textureFileName": "atlas.png", "realTextureFileName": "atlas.png"},
        "frames": {"legacy_0000.tga": {"frame": "{{0,0},{12,12}}", "offset": "{-1,1}", "sourceSize": "{14,14}", "rotated": False}}}
    _write_atlas_meta(base, packed, "test")
    pm, meta = read_json(asset_file(base, ".png.meta")), read_json(asset_file(base, ".plist.meta"))
    # Reproduce the metadata left by Creator after importing a bad texture filename.
    del meta["rawTextureUuid"]
    del meta["subMetas"]["legacy_0000.tga"]["rawTextureUuid"]
    meta["subMetas"]["legacy_0000.tga"].update(borderLeft=2, borderRight=2, borderTop=3, borderBottom=3)
    ktx = tmp_path / "valid.ktx"
    ktx.write_bytes(b"\xabKTX 11\xbb\r\n\x1a\n" + struct.pack("<13I", 0x04030201,0,1,0,0x93B4,0x1908,12,12,0,0,1,1,0)
                   + struct.pack("<I",64) + bytes(64))
    return base, packed, pm, meta, ktx


def test_repair_bundle_preserves_identity_and_links_creator_texture(tmp_path):
    source, packed, pm, meta, ktx = make_source(tmp_path)
    original = copy.deepcopy((packed, pm, meta))
    dest = tmp_path / "中文工程" / "CharacterPanel.v2"
    files = publish_atlas(asset_file(source, ".png"), packed, pm, meta, dest, tmp_path, prepared_ktx=ktx)
    assert len(files) == 8 and all(p.is_file() for p in files)
    fixed = check_texture_links(dest)
    assert fixed["uuid"] == meta["uuid"]
    assert fixed["subMetas"]["legacy_0000.tga"]["uuid"] == meta["subMetas"]["legacy_0000.tga"]["uuid"]
    assert fixed["rawTextureUuid"] == pm["uuid"]
    assert (packed, pm, meta) == original
    document = plistlib.loads(asset_file(dest, ".plist").read_bytes())
    assert document["metadata"]["textureFileName"] == "CharacterPanel.v2.png"
    frame = read_json(asset_file(dest, ".json"))[0]
    assert frame["offset"] == {"x":-1,"y":1}
    assert frame["centerRect"] == {"x":2,"y":3,"w":8,"h":6}
    assert read_json(asset_file(dest, ".ktx.meta"))["importer"] == "asset"
    before = {p:p.read_bytes() for p in files}
    with pytest.raises(FileExistsError):
        publish_atlas(asset_file(source, ".png"), packed, pm, meta, dest, tmp_path, prepared_ktx=ktx)
    assert {p:p.read_bytes() for p in files} == before


def test_failed_encoding_does_not_publish_partial_bundle(tmp_path):
    source, packed, pm, meta, ktx = make_source(tmp_path)
    ktx.write_bytes(ktx.read_bytes()[:-1])
    dest = tmp_path / "output" / "Test"
    with pytest.raises(ValueError, match="Incomplete KTX"):
        publish_atlas(asset_file(source, ".png"), packed, pm, meta, dest, tmp_path, prepared_ktx=ktx)
    assert not any(asset_file(dest, suffix).exists() for suffix in SUFFIXES)


def test_resolver_rejects_static_preview_fallback_for_broken_plist(tmp_path):
    source, packed, pm, meta, ktx = make_source(tmp_path)
    dest = tmp_path / "output" / "Test"
    publish_atlas(asset_file(source, ".png"), packed, pm, meta, dest, tmp_path, prepared_ktx=ktx)
    # Creator cannot import this; the static renderer used to silently find Test.png.
    document = plistlib.loads(asset_file(dest, ".plist").read_bytes())
    document["metadata"]["textureFileName"] = "atlas.png"
    asset_file(dest, ".plist").write_bytes(plistlib.dumps(document))
    report = {"warnings":[]}
    # This test isolates target metadata validation from source discovery.
    raw = 'ui/Image/Test.UITex'
    options = ConversionOptions(tmp_path/'Test.ini', tmp_path/'Prefab', tmp_path, atlas_root=dest.parent,
        visual_assets={'images': {'test': {'rawPath': raw, 'emptyFrames': []}}})
    assert AtlasResolver(options, report).resolve(raw, 0) is None
    assert report['warnings'][0]['code'] == 'atlas_meta_invalid'


def test_ktx_validation_rejects_wrong_dimensions(tmp_path):
    *_, ktx = make_source(tmp_path)
    with pytest.raises(ValueError, match="ASTC 6x6"):
        validate_ktx(ktx,24,12)
