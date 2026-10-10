from __future__ import annotations

import copy
import ctypes
import os
import plistlib
import shutil
import struct
import subprocess
import uuid
from pathlib import Path

from .toolkit import EncodingDecision, read_json, write_json, write_text_file

SUFFIXES = (".png", ".png.meta", ".plist", ".plist.meta", ".json", ".json.meta", ".ktx", ".ktx.meta")


def asset_file(base: Path, suffix: str) -> Path:
    return Path(str(base) + suffix)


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
        # Windows accounts for CPU and OS AVX state support (PF_AVX2 = 40).
        if ctypes.windll.kernel32.IsProcessorFeaturePresent(40):
            candidate = root / "astcenc-avx2.exe"
            if candidate.is_file():
                encoder = candidate
    if not encoder.is_file():
        raise FileNotFoundError(f"ASTC encoder not found: {encoder}")
    return encoder


def game_frames(meta: dict) -> list[dict]:
    frames = []
    for name, sub in meta["subMetas"].items():
        left, right, top, bottom = (sub.get("border" + side, 0) for side in ("Left", "Right", "Top", "Bottom"))
        frames.append({"name": name,
            "rect": {"x": sub["trimX"], "y": sub["trimY"], "w": sub["width"], "h": sub["height"]},
            "offset": {"x": sub["offsetX"], "y": sub["offsetY"]}, "rotated": sub["rotated"],
            "originalSize": {"w": sub["rawWidth"], "h": sub["rawHeight"]},
            "centerRect": {"x": left, "y": top, "w": sub["width"] - left - right, "h": sub["height"] - top - bottom}})
    return frames


def check_texture_links(base: Path) -> dict:
    """Validate the dependency Creator actually imports, without a same-name fallback."""
    png = asset_file(base, ".png")
    width, height = png_size(png)
    packed = plistlib.loads(asset_file(base, ".plist").read_bytes())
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
    return meta


def publish_atlas(png: Path, packed: dict, png_meta: dict, meta: dict, dest: Path,
                  client: Path, *, prepared_ktx: Path | None = None, work_root: Path | None = None) -> list[Path]:
    """Stage and validate a complete bundle; never modify the source or overwrite targets."""
    targets = [asset_file(dest, suffix) for suffix in SUFFIXES]
    for target in targets:
        if target.exists():
            raise FileExistsError(target)
    packed, png_meta, meta = copy.deepcopy((packed, png_meta, meta))
    width, height = png_size(png)
    texture = png_meta["uuid"]
    png_meta.update(width=width, height=height)
    for field in ("textureFileName", "realTextureFileName"):
        packed.setdefault("metadata", {})[field] = dest.name + ".png"
    meta["rawTextureUuid"] = texture
    meta["size"] = {"width": width, "height": height}
    for sub in meta["subMetas"].values():
        sub["rawTextureUuid"] = texture
    from .workspace import scratch_directory, ascii_path
    scratch = scratch_directory(work_root, "atlas_")
    with ascii_path(scratch) as folder:
        stage = Path(folder)
        base = stage / dest.name
        shutil.copy2(png, asset_file(base, ".png"))
        write_json(asset_file(base, ".png.meta"), png_meta)
        write_text_file(asset_file(base, ".plist"), plistlib.dumps(packed, sort_keys=False).decode("utf-8"),
                        EncodingDecision("utf-8", False, "generated"))
        write_json(asset_file(base, ".plist.meta"), meta)
        write_json(asset_file(base, ".json"), game_frames(meta))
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
        for suffix, version in ((".json", "1.0.0"), (".ktx", "1.0.3")):
            write_json(asset_file(base, suffix + ".meta"), {"ver": version,
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, meta["uuid"] + suffix)), "importer": "asset", "subMetas": {}})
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
