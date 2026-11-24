from __future__ import annotations

import copy
import ctypes
import json
import os
import plistlib
import shutil
import struct
import subprocess
from contextlib import nullcontext
from pathlib import Path

from .toolkit import read_json

SUFFIXES = (".png", ".png.meta", ".plist", ".plist.meta", ".json", ".json.meta", ".ktx", ".ktx.meta")


def asset_file(base: Path, suffix: str) -> Path:
    return Path(str(base) + suffix)


def frame_prefix(base: Path, client: Path) -> str:
    """Use the logical MUI path, including when preparing an isolated assets tree."""
    base = Path(base).absolute()
    try:
        relative = base.relative_to((client / "mui").absolute())
    except ValueError:
        root = next((p for p in base.parents if p.name.casefold() == "assets"), None)
        if root:
            relative = base.relative_to(root)
        else:
            atlas = next((p for p in base.parents if p.name.casefold() == "uiatlas2"), None)
            relative = Path("UIAtlas2") / base.relative_to(atlas) if atlas else Path("UIAtlas2/dx") / base.name
    return relative.as_posix().replace("/", "_") + "_"


def rename_frames(packed: dict, prefix: str) -> dict:
    packed = copy.deepcopy(packed)
    frames = {}
    for original, value in packed["frames"].items():
        name = original.replace("\\", "/").rsplit("/", 1)[-1]
        if not name.startswith(prefix):
            name = prefix + name
        if name in frames:
            raise ValueError(f"Duplicate atlas frame: {name}")
        frames[name] = value
    packed["frames"] = frames
    return packed


def frame_catalog(source: Path, *, merge_tga: Path | None = None) -> list[dict]:
    """Read original CLI indices; only zero dimensions denote intentional empty slots."""
    from .toolkit import tool
    # Older bundled CLIs can allocate from malformed signed dimensions before
    # returning frame metadata. Reject these before invoking the native reader.
    raw = source.read_bytes()
    if len(raw) < 88:
        raise ValueError(f"Truncated UITex header: {source}")
    count = struct.unpack_from('<I', raw, 12)[0]
    if count > (len(raw) - 88) // 20:
        raise ValueError(f"Truncated UITex frame table: {source}")
    for index in range(count):
        width, height = struct.unpack_from('<2i', raw, 88 + index * 20 + 12)
        if width < 0 or height < 0:
            raise ValueError(f"Invalid UITex frame metadata: {source}, index {index}: {width}x{height}")
    proc = subprocess.run([str(merge_tga or tool("MergeTgaCli")), "--json", "list-frames", str(source)],
                          capture_output=True, check=True, timeout=30)
    data = json.loads(proc.stdout.decode("utf-8"))
    if data.get("status") != "ok" or not isinstance(data.get("frames"), list):
        raise ValueError(f"Cannot read UITex frames: {source}: {data}")
    frames = data["frames"]
    if not frames or len(frames) != count:
        raise ValueError(f"No frames in {source}")
    for index, frame in enumerate(frames):
        if (frame.get("index") != index or
                any(type(frame.get(key)) is not int or frame[key] < 0 for key in ("width", "height"))):
            raise ValueError(f"Invalid UITex frame metadata: {source}, index {index}: {frame}")
    return frames


def extract_frames(source: Path, directory: Path, *, merge_tga: Path | None = None,
                   catalog: list[dict] | None = None) -> list[Path]:
    """Export CLI frame indices unchanged and normalize their pixels to lossless PNG."""
    from PIL import Image
    from .toolkit import tool
    directory.mkdir(parents=True, exist_ok=True)
    if source.suffix.casefold() != ".uitex":
        target = directory / "frame_0000.png"
        with Image.open(source) as image:
            image.convert("RGBA").save(target)
        return [target]
    merge_tga = merge_tga or tool("MergeTgaCli")
    catalog = frame_catalog(source, merge_tga=merge_tga) if catalog is None else catalog
    frames = []
    for frame in catalog:
        if frame["width"] == 0 or frame["height"] == 0:
            continue
        index = frame["index"]
        exported = subprocess.run([str(merge_tga), "--json", "extract", str(source), str(directory), "--frame", str(index)],
                                  capture_output=True, check=True, timeout=120)
        result = json.loads(exported.stdout.decode('utf-8'))
        if result.get('status') != 'ok':
            raise RuntimeError(f'UITex frame export failed: {source}, index {index}: {result}')
        tga = directory / f"frame_{index}.tga"
        target = directory / f"frame_{index:04d}.png"
        with Image.open(tga) as image:
            image.convert("RGBA").save(target)
        tga.unlink()
        frames.append(target)
    return frames


def pack_images(images: list[Path], base: Path, client: Path, *, texture_packer: Path | None = None,
                frame_prefix: str | None = None) -> dict:
    """The ordinary prefab_preview atlas.pack recipe, shared by both input kinds."""
    from PIL import Image
    from .workspace import ascii_path
    from .creator_atlas import plist_text, validate_geometry
    if not images:
        raise ValueError("No atlas input images")
    packer = texture_packer or client.parent / "tools/CocosCreator/project/Tools/TexturePacker/bin/TexturePacker.exe"
    if not packer.is_file():
        raise FileNotFoundError(f"TexturePacker not found: {packer}")
    base.parent.mkdir(parents=True, exist_ok=True)
    folder = base.parent / "images"
    folder.mkdir(exist_ok=False)
    opaque, same_pot, first = True, True, None
    names = set()
    # The reference sorts Windows native filenames, not their locale display forms.
    for source in sorted(images, key=lambda p: p.name.encode("utf-16-be")):
        if source.name.casefold() in names:
            raise ValueError(f"Duplicate atlas input: {source.name}")
        names.add(source.name.casefold())
        snapshot = folder / source.name
        shutil.copy2(source, snapshot)
        with Image.open(snapshot) as image:
            image = image.convert("RGBA")
            size = image.size
            first = first or size
            if size != first or any(v & (v - 1) for v in size):
                same_pot = False
            if image.getchannel("A").getextrema()[0] < 255:
                opaque = False
    extrude = 0 if len(images) == 1 or same_pot else 1
    with ascii_path(base.parent) as mapped:
        args = [str(packer), "--format", "cocos2d", "--texture-format", "png", "--max-size", "2048",
                "--size-constraints", "NPOT", "--disable-rotation", "--shape-padding", "2", "--border-padding", "2",
                "--padding", "0", "--inner-padding", "0", "--trim-mode", "None", "--opt",
                "RGB888" if opaque else "RGBA8888", "--extrude", str(extrude), "--force-publish",
                "--data", base.name + ".plist", "--sheet", base.name + ".png", "images"]
        subprocess.run(args, cwd=mapped, capture_output=True, check=True, timeout=600)
    packed = plistlib.loads(asset_file(base, ".plist").read_bytes())
    if len(packed["frames"]) != len(images):
        raise ValueError("Packed frame count differs from the input image count")
    if frame_prefix is not None:
        packed = rename_frames(packed, frame_prefix)
    width, height = png_size(asset_file(base, ".png"))
    if width > 2048 or height > 2048:
        raise ValueError("Atlas exceeds the 2048 size limit")
    validate_geometry(packed, width, height)
    asset_file(base, ".plist").write_text(plist_text(packed), encoding="utf-8", newline="")
    return packed


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Invalid PNG: {path}")
    size = struct.unpack(">II", header[16:24])
    if not all(size):
        raise ValueError(f"Empty PNG: {path}")
    return size


def validate_ktx(path: Path, width: int, height: int) -> None:
    data = path.read_bytes()
    if len(data) < 68 or data[:12] != b"\xabKTX 11\xbb\r\n\x1a\n":
        raise ValueError(f"Invalid KTX: {path}")
    fields = struct.unpack_from("<13I", data, 12)
    endian, kind, type_size, fmt, internal, base, w, h, depth, arrays, faces, levels, extra = fields
    if (endian, kind, type_size, fmt, internal, base, w, h, depth, arrays, faces, levels) != (
        0x04030201, 0, 1, 0, 0x93B4, 0x1908, width, height, 0, 0, 1, 1
    ):
        raise ValueError(f"Expected linear ASTC 6x6 KTX ({width}x{height}): {path}")
    start = 64 + extra
    payload = ((width + 5) // 6) * ((height + 5) // 6) * 16
    if start + 4 > len(data) or struct.unpack_from("<I", data, start)[0] != payload or start + 4 + payload > len(data):
        raise ValueError(f"Incomplete KTX payload: {path}")


def encoder_for(client: Path) -> Path:
    root = client.parent / "tools/CocosCreator/project/Tools/Astcenc"
    encoder = root / "astcenc-sse2.exe"
    if os.name == "nt":
        # Match the reference's AVX2, F16C and FMA3 checks, including OS state.
        try:
            from numpy._core._multiarray_umath import __cpu_features__ as features
        except (ImportError, AttributeError):
            features = {}
        if ctypes.windll.kernel32.IsProcessorFeaturePresent(40) and all(features.get(key) for key in ('AVX2', 'F16C', 'FMA3')):
            candidate = root / "astcenc-avx2.exe"
            if candidate.is_file():
                encoder = candidate
    if not encoder.is_file():
        raise FileNotFoundError(f"ASTC encoder not found: {encoder}")
    return encoder


def game_frames(meta: dict) -> list[dict]:
    from .creator_atlas import game_frames as export
    return export(meta)


def check_texture_links(base: Path) -> dict:
    """Validate the dependency Creator actually imports, without a same-name fallback."""
    png = asset_file(base, ".png")
    width, height = png_size(png)
    packed = plistlib.loads(asset_file(base, ".plist").read_bytes())
    from .creator_atlas import validate_geometry, parse_numbers
    validate_geometry(packed, width, height)
    png_meta = read_json(asset_file(base, ".png.meta"))
    meta = read_json(asset_file(base, ".plist.meta"))
    for field in ("textureFileName", "realTextureFileName"):
        if packed.get("metadata", {}).get(field) != png.name:
            raise ValueError(f"{base}: {field} must reference {png.name}")
    texture = png_meta["uuid"]
    if not texture or meta.get("rawTextureUuid") != texture:
        raise ValueError(f"{base}: atlas rawTextureUuid does not reference PNG")
    if (png_meta.get("width"), png_meta.get("height")) != (width, height):
        raise ValueError(f"{base}: PNG dimensions differ from metadata")
    if set(meta["subMetas"]) != set(packed["frames"]):
        raise ValueError(f"{base}: PLIST and metadata frame names differ")
    for name, sub in meta["subMetas"].items():
        if sub.get("rawTextureUuid") != texture:
            raise ValueError(f"{base}: frame {name} has no valid texture reference")
        raw = packed["frames"][name]
        x, y, w, h = parse_numbers(raw["frame"], 4)
        sw, sh = parse_numbers(raw["sourceSize"], 2)
        ox, oy = parse_numbers(raw["offset"], 2)
        expected = dict(trimX=x, trimY=y, width=w, height=h, rawWidth=sw, rawHeight=sh,
                        offsetX=ox, offsetY=oy, rotated=bool(raw.get("rotated", False)))
        if any(sub.get(key) != value for key, value in expected.items()):
            raise ValueError(f"{base}: frame {name} geometry differs from PLIST")
    return meta


def publish_atlas(png: Path, packed: dict, png_meta: dict, meta: dict, dest: Path,
                  client: Path | None, *, prepared_ktx: Path | None = None, work_root: Path | None = None,
                  asset_metas: dict | None = None, existing_json: Path | None = None,
                  prepared_entries: list | None = None) -> list[Path]:
    """Stage and validate a complete bundle; never modify the source or overwrite targets."""
    if prepared_ktx is None and client is None:
        raise ValueError('需要已生成的 KTX 或客户端目录')
    targets = [asset_file(dest, suffix) for suffix in SUFFIXES]
    for target in targets:
        if target.exists():
            raise FileExistsError(target)
    packed, png_meta, meta = copy.deepcopy((packed, png_meta, meta))
    width, height = png_size(png)
    from .creator_atlas import merge_metas, write_meta, plist_text, game_json_text, asset_meta
    png_meta, meta = merge_metas(packed, width, height, png_meta, meta)
    for field in ("textureFileName", "realTextureFileName"):
        packed.setdefault("metadata", {})[field] = dest.name + ".png"
    from .workspace import scratch_directory, ascii_path
    scratch = scratch_directory(work_root, "atlas_")
    with (ascii_path(scratch) if prepared_ktx is None else nullcontext(scratch)) as folder:
        stage = Path(folder)
        base = stage / dest.name
        shutil.copy2(png, asset_file(base, ".png"))
        write_meta(asset_file(base, ".png.meta"), png_meta)
        asset_file(base, ".plist").write_text(plist_text(packed), encoding="utf-8", newline="")
        write_meta(asset_file(base, ".plist.meta"), meta)
        entries = game_frames(meta)
        if prepared_entries is not None:
            # Only official frame names/fields and the animation record survive.
            originals = {entry['name']: entry for entry in prepared_entries if entry.get('name') != 'animates'}
            # Geometry/animation/frame IDs remain official. The shared META owns
            # the center rectangle, including changes on a packed cache hit.
            entries = [dict(copy.deepcopy(originals[entry['name']]), centerRect=entry['centerRect'])
                       if 'centerRect' in entry else copy.deepcopy(originals[entry['name']]) for entry in entries]
            animations = [entry for entry in prepared_entries if entry.get('name') == 'animates']
            if len(animations) != 1:
                raise ValueError('Official atlas JSON must have one animates record')
            entries.extend(copy.deepcopy(animations))
        asset_file(base, ".json").write_text(game_json_text(entries, existing_json), encoding="utf-8", newline="")
        ktx = asset_file(base, ".ktx")
        if prepared_ktx is not None:
            shutil.copy2(prepared_ktx, ktx)
        else:
            # astcenc receives only ASCII filenames, including for Chinese output paths.
            work = stage / "encode"
            work.mkdir()
            shutil.copy2(png, work / "input.png")
            proc = subprocess.run([str(encoder_for(client)), "-cl", "input.png", "output.ktx", "6x6", "-exhaustive"],
                                  cwd=work, capture_output=True, timeout=600)
            if proc.returncode:
                raise RuntimeError(f"ASTC failed ({proc.returncode}): {proc.stderr.decode('utf-8', errors='replace')}")
            shutil.copy2(work / "output.ktx", ktx)
        validate_ktx(ktx, width, height)
        for kind in ("json", "ktx"):
            old_asset = (asset_metas or {}).get(kind, (asset_metas or {}).get("." + kind, {}))
            write_meta(asset_file(base, "." + kind + ".meta"), asset_meta(old_asset, kind))
        check_texture_links(base)
        dest.parent.mkdir(parents=True, exist_ok=True)
        created = []
        try:
            for suffix, target in zip(SUFFIXES, targets):
                with target.open("xb") as output:
                    created.append(target)
                    with asset_file(base, suffix).open("rb") as source:
                        shutil.copyfileobj(source, output)
        except BaseException:
            for target in created:
                target.unlink()
            raise
    return targets
