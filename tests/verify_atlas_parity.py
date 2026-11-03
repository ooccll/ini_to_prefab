"""Compare real atlas tools with prefab_preview_c++ in an isolated workspace.

This is an opt-in integration check, not part of the normal pytest run. It reads
the real tool installations and copies source images; all generated game assets,
source cuts, indexes, Creator databases and user data stay below --out.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT.parents[1] / "AI_FIGMA_PREFAB/tools/prefab_preview_c++"
GAME = Path("G:/HD/sword3-products")
TOOLS = GAME / "tools/CocosCreator/project/Tools"
CREATOR = Path("C:/ProgramData/cocos/editors/Creator/2.4.9/CocosCreator.exe")
EXTENSIONS = (".png", ".plist", ".json", ".ktx", ".png.meta", ".plist.meta", ".json.meta", ".ktx.meta")
SYNTHETIC = {
    "single": [(13, 9, False)],
    "same-pot": [(16, 16, True), (16, 16, True)],
    "same-npot": [(13, 9, True), (13, 9, True)],
    "opaque": [(13, 9, True), (7, 11, True)],
    "alpha": [(13, 9, False), (16, 16, True), (7, 11, False)],
}
PRODUCTION = {"revive": "RevivePanel", "achievement": "Achievement/Achievement"}

RENDER_MAIN = r"""'use strict';
const fs = require('fs'), path = require('path');
const {app} = require('electron');
module.exports = {
  load() {
    let attempts = 0;
    const project = Editor.Project.path;
    const requests = JSON.parse(fs.readFileSync(path.join(project, 'render-requests.json'), 'utf8'));
    function attempt() {
      ++attempts;
      Editor.Scene.callSceneScript('meta-parity', 'render-atlases', requests, (error, result) => {
        fs.writeFileSync(path.join(project, 'render-report.json'), JSON.stringify({attempts, error: String(error || ''), result}, null, 2));
        if (error && attempts < 15) setTimeout(attempt, 1000);
        else { Editor.log('ATLAS_RENDER_ORACLE_COMPLETE'); app.exit(error ? 2 : 0); }
      });
    }
    setTimeout(attempt, 3000);
  },
  unload() {},
};
"""

RENDER_SCENE = r"""'use strict';
const fs = require('fs');
function loadAsset(uuid) {
  return new Promise((resolve, reject) => cc.AssetLibrary.loadAsset(uuid, (error, asset) => error ? reject(error) : resolve(asset)));
}
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
function pixelsTopLeft(texture, width, height, output) {
  const pixels = texture.readPixels(new Uint8Array(width * height * 4));
  const result = Buffer.alloc(width * height * 4), row = width * 4;
  for (let y = 0; y < height; ++y)
    for (let x = 0; x < row; ++x) result[y * row + x] = pixels[(height - 1 - y) * row + x];
  fs.writeFileSync(output, result);
}
async function render(request) {
  const scene = cc.director.getScene();
  if (!scene || !cc.renderer || !cc.renderer.device || !cc.renderer.device._gl) throw Error('Creator scene/WebGL not ready');
  const frame = await loadAsset(request.uuid);
  if (!(frame instanceof cc.SpriteFrame) || !frame.textureLoaded()) throw Error('Imported SpriteFrame texture is unavailable');
  const host = new cc.Node('__AtlasParityHost');
  scene.addChild(host);
  const node = new cc.Node('ImportedSprite');
  host.addChild(node);
  const sprite = node.addComponent(cc.Sprite);
  if (request.mode === 'sliced') {
    if ([frame.insetLeft, frame.insetRight, frame.insetTop, frame.insetBottom].some(value => value !== 3))
      throw Error('Imported nine-slice META borders did not reach SpriteFrame');
    sprite.type = cc.Sprite.Type.SLICED;
  }
  sprite.spriteFrame = frame;
  sprite.sizeMode = cc.Sprite.SizeMode.CUSTOM;
  sprite.trim = false;
  node.setContentSize(request.width, request.height);
  if (request.mode !== 'composite') {
    // Copy blending isolates imported UV, channels and alpha from compositing.
    sprite.srcBlendFactor = cc.macro.BlendFactor.ONE;
    sprite.dstBlendFactor = cc.macro.BlendFactor.ZERO;
  }
  const cameraNode = new cc.Node('__AtlasParityCamera');
  cameraNode.is3DNode = true;
  host.addChild(cameraNode);
  cameraNode.setPosition(0, 0, 1000);
  const camera = cameraNode.addComponent(cc.Camera);
  camera.ortho = true;
  camera.orthoSize = request.height / 2;
  camera.zoomRatio = 1;
  camera.alignWithScreen = false;
  camera.nearClip = 1;
  camera.farClip = 4096;
  camera.renderStages = 3;
  camera.clearFlags = cc.Camera.ClearFlags.COLOR | cc.Camera.ClearFlags.DEPTH | cc.Camera.ClearFlags.STENCIL;
  camera.backgroundColor = request.mode === 'composite' ? cc.color(255, 255, 255, 255) : cc.color(0, 0, 0, 0);
  const texture = new cc.RenderTexture();
  texture.initWithSize(request.width, request.height, cc.RenderTexture.DepthStencilFormat.RB_FMT_D24S8);
  camera.targetTexture = texture;
  if (camera._init) camera._init();
  await delay(100);
  camera.render(host);
  pixelsTopLeft(texture, request.width, request.height, request.output);
  host.active = false;
  const gl = cc.renderer.device._gl;
  return {mode: request.mode, uuid: request.uuid, width: request.width, height: request.height,
          frameRect: frame.getRect(), originalSize: frame.getOriginalSize(), textureLoaded: frame.textureLoaded(),
          insets: [frame.insetLeft, frame.insetRight, frame.insetTop, frame.insetBottom],
          renderer: gl.getParameter(gl.RENDERER), output: request.output};
}
module.exports = {
  'render-atlases'(event, requests) {
    (async () => {
      const results = [];
      for (const request of requests) results.push(await render(request));
      event.reply(null, results);
    })().catch(error => event.reply(String(error.stack || error)));
  },
};
"""


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8", newline="")


def hashes(paths):
    return {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def file(base: Path, extension: str) -> Path:
    return Path(str(base) + extension)


def command(args, *, cwd=None, env=None, timeout=240):
    result = subprocess.run([str(value) for value in args], cwd=cwd, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args[0]}\n"
                           + result.stdout.decode("utf-8", errors="replace"))
    return result.stdout


def junction(link: Path, target: Path):
    if link.exists():
        if link.resolve() != target.resolve():
            raise ValueError(f"Wrong junction: {link}")
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(ATLAS_PARITY_LINK=str(link), ATLAS_PARITY_TARGET=str(target))
    command(["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "New-Item -ItemType Junction -Path $env:ATLAS_PARITY_LINK -Target $env:ATLAS_PARITY_TARGET | Out-Null"],
            env=env)


def fixture(out: Path, tools: Path):
    game = out / "中文工程"
    project = game / "tools/CocosCreator/project"
    tool_root = project / "Tools"
    for name in ("TexturePacker", "Astcenc", "TexUnpacker"):
        junction(tool_root / name, tools / name)
    index = tool_root / "SpriteNameToFile"
    index.mkdir(parents=True)
    shutil.copyfile(tools / "SpriteNameToFile/SpriteNameToFile.exe", index / "SpriteNameToFile.exe")
    (index / "SpriteNameToFile.ini").write_text(
        "../../../../../client/mui/Lua/Tab\n"
        "../../../../../client/mui/UIAtlas2\n"
        "../../../../../client/mui/Resource\n", encoding="utf-8", newline="")
    for path in (game / "client/mui/UIAtlas2", game / "client/mui/Resource", game / "client/mui/Lua/Tab",
                 project / "assets/Prefab", project / "UIAtlas2", project / "Resource"):
        path.mkdir(parents=True)
    return game, project


def inputs_for(case: str, out: Path, game: Path):
    target = out / "inputs" / case
    target.mkdir(parents=True)
    originals = []
    if case in PRODUCTION:
        source = game / "tools/CocosCreator/project/UIAtlas2" / PRODUCTION[case]
        originals = sorted(source.glob("*.png"))
        if not originals:
            raise FileNotFoundError(source)
        for path in originals:
            shutil.copy2(path, target / path.name)
        relative = Path(PRODUCTION[case])
    else:
        for index, (width, height, opaque) in enumerate(SYNTHETIC[case]):
            pixels = Image.new("RGBA", (width, height))
            for y in range(height):
                for x in range(width):
                    alpha = 255 if opaque else (0 if x in (0, width - 1) or y in (0, height - 1) else (x * 29 + y * 11) % 256)
                    pixels.putpixel((x, y), ((x * 19 + index * 71) % 256, (y * 31 + 17) % 256,
                                            (x * 7 + y * 13 + 63) % 256, alpha))
            pixels.save(target / f"frame_{index:04d}.png")
        relative = Path("测试") / case
    return sorted(target.glob("*.png")), relative, originals


def reference_pack(reference: Path, game: Path, project: Path, images: list[Path], relative: Path, out: Path,
                   seed_base: Path | None = None):
    base = game / "client/mui/UIAtlas2" / relative
    base.parent.mkdir(parents=True, exist_ok=True)
    if seed_base is not None:
        for extension in EXTENSIONS:
            if file(seed_base, extension).is_file():
                shutil.copy2(file(seed_base, extension), file(base, extension))
    script, report = out / "reference-actions.json", out / "reference-report.json"
    write(script, [{"frame": 2, "op": "atlas-setup", "pack": True, "rightClick": False,
                    "output": str(base.parent), "name": base.name, "inputs": list(map(str, images))},
                   {"frame": 4, "op": "atlas-start", "overwrite": True},
                   {"frame": 7, "op": "atlas-wait"}])
    env = os.environ.copy()
    env.update(PREFAB_PREVIEW_ATLAS_TOOLS=str(project / "Tools"),
               LOCALAPPDATA=str(out / "reference-user-data"))
    result = command([reference / "gui_imgui/build/vk_ui_editor_debug.exe",
                      "--prefab-root", project / "assets/Prefab", "--no-auto-index", "--no-state",
                      "--shot", out / "reference.png", "--shot-frames", "12",
                      "--edit-script", script, "--edit-report", report], cwd=reference, env=env)
    (out / "reference.log").write_bytes(result)
    data = read(report)
    errors = [event for event in data["events"] if event.get("error")]
    if errors or not data["atlas"]["result"].get("ok"):
        raise AssertionError(data)
    for extension in EXTENSIONS:
        if not file(base, extension).is_file():
            raise AssertionError(f"Missing reference output: {file(base, extension)}")
    return base


def identity_pairs(candidate, reference, mapping):
    if isinstance(candidate, dict) and isinstance(reference, dict):
        if isinstance(candidate.get("uuid"), str) and isinstance(reference.get("uuid"), str):
            if uuid.UUID(candidate["uuid"]).version != 4:
                raise AssertionError(f"New identity must be UUID v4: {candidate['uuid']}")
            mapping[candidate["uuid"]] = reference["uuid"]
        for key in candidate.keys() & reference.keys():
            identity_pairs(candidate[key], reference[key], mapping)


def candidate_pack(images: list[Path], relative: Path, reference_base: Path, game: Path, out: Path,
                   *, compare_new: bool):
    from ini_to_prefab.atlas import pack_images, publish_atlas, png_size
    from ini_to_prefab.creator_atlas import merge_metas
    destination = out / "candidate" / relative
    destination.parent.mkdir(parents=True)
    build = out / "candidate-build/atlas"
    build.parent.mkdir(parents=True)
    prefix = "UIAtlas2_" + relative.as_posix().replace("/", "_") + "_"
    packed = pack_images(images, build, game / "client", frame_prefix=prefix)
    width, height = png_size(file(build, ".png"))
    texture, atlas = merge_metas(packed, width, height,
                                 read(file(reference_base, ".png.meta")),
                                 read(file(reference_base, ".plist.meta")))
    outputs = publish_atlas(file(build, ".png"), packed, texture, atlas,
                            destination, game / "client", work_root=out / "scratch",
                            asset_metas={"json": read(file(reference_base, ".json.meta")),
                                         "ktx": read(file(reference_base, ".ktx.meta"))},
                            existing_json=file(reference_base, ".json"))
    if len(outputs) != len(EXTENSIONS):
        raise AssertionError(outputs)
    comparison = {extension: file(reference_base, extension).read_bytes() == file(destination, extension).read_bytes()
                  for extension in EXTENSIONS}
    if not all(comparison.values()):
        raise AssertionError({"case": relative.as_posix(), "different": [k for k, v in comparison.items() if not v]})
    print("PASS real packer eight-file parity:", relative.as_posix(), flush=True)
    new_comparison = None
    if compare_new:
        fresh = out / "candidate-new" / relative
        fresh.parent.mkdir(parents=True)
        new_texture, new_atlas = merge_metas(packed, width, height, {}, {})
        publish_atlas(file(build, ".png"), packed, new_texture, new_atlas, fresh, game / "client",
                      prepared_ktx=file(destination, ".ktx"), work_root=out / "new-scratch")
        mapping = {}
        for extension in EXTENSIONS:
            if extension.endswith(".meta"):
                identity_pairs(read(file(fresh, extension)), read(file(reference_base, extension)), mapping)
        new_comparison = {}
        for extension in EXTENSIONS:
            actual = file(fresh, extension).read_bytes()
            if extension.endswith(".meta"):
                for created, expected in mapping.items():
                    actual = actual.replace(created.encode(), expected.encode())
            new_comparison[extension] = actual == file(reference_base, extension).read_bytes()
        if not all(new_comparison.values()):
            raise AssertionError({"case": relative.as_posix(), "newIdentityDifferent":
                                  [k for k, v in new_comparison.items() if not v]})
        print("PASS new UUID v4 normalized parity:", relative.as_posix(), flush=True)
    return destination, comparison, new_comparison


def creator_import(reference: Path, creator: Path, candidates: list[tuple[Path, Path]], out: Path):
    from ini_to_prefab.creator_atlas import folder_meta, write_meta
    module_path = reference / "tests/cocos_meta_parity.py"
    spec = importlib.util.spec_from_file_location("atlas_creator_oracle", module_path)
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    oracle.CREATOR = creator
    project = out / "creator"
    oracle.create_project(project)
    expected = {}
    for base, relative in candidates:
        target = project / "assets/UIAtlas2" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        for extension in EXTENSIONS:
            path = file(target, extension)
            shutil.copy2(file(base, extension), path)
            if extension.endswith(".meta"):
                expected[str(path.relative_to(project / "assets"))] = path.read_bytes()
    directories = {path.parent for path in (project / "assets/UIAtlas2").rglob("*.png")}
    directories.add(project / "assets/UIAtlas2")
    for directory in sorted(directories):
        current = directory
        while current != project / "assets":
            meta_path = file(current, ".meta")
            if not meta_path.exists():
                write_meta(meta_path, folder_meta({}))
            expected[str(meta_path.relative_to(project / "assets"))] = meta_path.read_bytes()
            current = current.parent
    write(project / "oracle-actions.json", [])
    oracle.run_creator(project, "creator-import")
    changed = [relative for relative, before in expected.items()
               if (project / "assets" / relative).read_bytes() != before]
    if changed:
        raise AssertionError({"Creator rewrote META": changed})
    oracle.run_creator(project, "creator-restart")
    changed = [relative for relative, before in expected.items()
               if (project / "assets" / relative).read_bytes() != before]
    if changed:
        raise AssertionError({"Creator restart rewrote META": changed})
    print("PASS Creator 2.4.9 import/restart META bytes:", len(expected), flush=True)
    return {"project": str(project), "metadataFiles": len(expected), "importAndRestartBytesUnchanged": True}


def creator_render(creator: Path, candidates: list[tuple[Path, Path]], out: Path):
    """Read back actual Creator WebGL renders, independently of prefab_render."""
    import numpy as np
    import plistlib
    from ini_to_prefab.creator_atlas import game_frames, game_json_text, merge_metas, plist_text, write_meta
    from ini_to_prefab.atlas import png_size
    project = out / "creator"
    package = project / "packages/meta-parity"
    package_json = read(package / "package.json")
    package_json["scene-script"] = "scene-script.js"
    write(package / "package.json", package_json)
    (package / "main.js").write_text(RENDER_MAIN, encoding="utf-8", newline="")
    (package / "scene-script.js").write_text(RENDER_SCENE, encoding="utf-8", newline="")
    render_dir = out / "creator-renders"
    render_dir.mkdir()
    requests, sources = [], {}
    for base, relative in candidates:
        case = relative.name
        if case not in {"alpha", "single"}:
            continue
        target = project / "assets/UIAtlas2" / relative
        packed = plistlib.loads(file(target, ".plist").read_bytes())
        metadata = read(file(target, ".plist.meta"))
        name, frame = next((name, value) for name, value in metadata["subMetas"].items()
                           if name.endswith("frame_0000.png"))
        # A serialized alias uses the same supported mechanism as INI slice
        # variants, so the actual importer must carry its borders into the frame.
        alias = name[:-4] + "__slice10.png"
        sliced = copy.deepcopy(frame)
        sliced.update(uuid=str(uuid.uuid4()), borderLeft=3, borderRight=3, borderTop=3, borderBottom=3)
        packed["frames"][alias] = copy.deepcopy(packed["frames"][name])
        metadata["subMetas"][alias] = sliced
        _, metadata = merge_metas(packed, *png_size(file(target, ".png")), read(file(target, ".png.meta")), metadata)
        file(target, ".plist").write_text(plist_text(packed), encoding="utf-8", newline="")
        write_meta(file(target, ".plist.meta"), metadata)
        file(target, ".json").write_text(game_json_text(game_frames(metadata)), encoding="utf-8", newline="")
        source = out / "inputs" / case / "frame_0000.png"
        sources[case] = np.array(Image.open(source).convert("RGBA"), dtype=np.int16)
        width, height = frame["rawWidth"], frame["rawHeight"]
        for mode in ("copy", "composite", "sliced"):
            requests.append({"case": case, "uuid": sliced["uuid"] if mode == "sliced" else frame["uuid"], "mode": mode,
                             "width": width + (8 if mode == "sliced" else 0),
                             "height": height + (6 if mode == "sliced" else 0),
                             "output": str((render_dir / f"{case}-{mode}.rgba").resolve())})
    if not requests:
        raise ValueError("--creator-render requires --case alpha or --case single")
    write(project / "render-requests.json", requests)
    env = os.environ.copy()
    env.pop("ELECTRON_RUN_AS_NODE", None)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    log_path = out / "creator-render.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen([str(creator), "--path", str(project), "--force"],
                                   env=env, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup)
        try:
            code = process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(timeout=10)
            raise TimeoutError(f"Creator render did not finish: {log_path}")
    report = read(project / "render-report.json")
    if code or report.get("error"):
        raise AssertionError({"exitCode": code, "report": report, "log": str(log_path)})
    checks = []
    for request in requests:
        width, height = request["width"], request["height"]
        raw = Path(request["output"]).read_bytes()
        actual = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4)).astype(np.int16)
        Image.fromarray(actual.astype(np.uint8), "RGBA").save(Path(request["output"]).with_suffix(".png"))
        expected = sources[request["case"]]
        mode = request["mode"]
        if mode == "copy":
            visible = expected[:, :, 3] > 0
            delta = np.abs(actual[:, :, 3] - expected[:, :, 3]).max()
            delta = max(int(delta), int(np.abs(actual[:, :, :3][visible] - expected[:, :, :3][visible]).max()))
            assert delta <= 1, {"mode": mode, "maximumChannelDifference": delta}
        elif mode == "composite":
            alpha = expected[:, :, 3:4] / 255
            composited = np.rint(expected[:, :, :3] * alpha + 255 * (1 - alpha)).astype(np.int16)
            delta = int(np.abs(actual[:, :, :3] - composited).max())
            assert delta <= 1, {"mode": mode, "maximumChannelDifference": delta}
        else:
            corners = ((1, 1), (1, -2), (-2, 1), (-2, -2))
            delta = max(int(np.abs(actual[y, x] - expected[y, x]).max()) for y, x in corners)
            assert delta <= 1, {"mode": mode, "cornerChannelDifference": delta}
            assert np.count_nonzero(actual[:, :, 3]) > np.count_nonzero(expected[:, :, 3])
        assert np.count_nonzero(actual[:, :, 3]) > 0
        checks.append({"case": request["case"], "mode": mode,
                       "maximumCheckedChannelDifference": delta, "png": str(Path(request["output"]).with_suffix(".png"))})
    write(render_dir / "pixel-comparison.json", checks)
    print("PASS actual Creator Sprite/Camera WebGL render:", len(checks), "pixel checks", flush=True)
    return {"checks": checks, "engine": "Creator 2.4.9 Scene WebGL", "report": str(project / "render-report.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--game", type=Path, default=GAME)
    parser.add_argument("--tools", type=Path, default=TOOLS)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--case", action="append", choices=tuple(SYNTHETIC) + tuple(PRODUCTION))
    parser.add_argument("--creator", action="store_true", help="Run real Creator import and restart on copied outputs")
    parser.add_argument("--creator-render", action="store_true", help="Also verify actual Scene WebGL Sprite/Camera pixels for alpha/single")
    parser.add_argument("--creator-exe", type=Path, default=CREATOR)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    out = (args.out or ROOT / "temp/atlas-parity" / uuid.uuid4().hex[:12]).resolve()
    if out.exists():
        raise FileExistsError(f"Choose a new isolated output directory: {out}")
    out.mkdir(parents=True)
    originals = [args.tools / "TexturePacker/bin/TexturePacker.exe",
                 args.tools / "Astcenc/astcenc-avx2.exe", args.tools / "Astcenc/astcenc-sse2.exe",
                 args.tools / "SpriteNameToFile/SpriteNameToFile.exe", args.tools / "SpriteNameToFile/SpriteNameToFile.ini"]
    source_hashes = hashes(path for path in originals if path.exists())
    report = {"reference": str(args.reference.resolve()), "cases": [], "creator": None,
              "out": str(out), "sourceFilesUnchanged": False}
    candidates = []
    try:
        for case in args.case or list(SYNTHETIC) + list(PRODUCTION):
            case_out = out / case
            case_out.mkdir()
            images, relative, source_files = inputs_for(case, out, args.game)
            source_hashes.update(hashes(source_files))
            fixture_game, project = fixture(case_out, args.tools)
            seed_base = args.game / "client/mui/UIAtlas2" / relative if case in PRODUCTION else None
            if seed_base is not None:
                source_hashes.update(hashes(file(seed_base, ext) for ext in EXTENSIONS if file(seed_base, ext).exists()))
            reference_base = reference_pack(args.reference, fixture_game, project, images, relative, case_out, seed_base)
            candidate_base, comparison, new_comparison = candidate_pack(
                images, relative, reference_base, fixture_game, case_out, compare_new=case not in PRODUCTION)
            report["cases"].append({"case": case, "referenceBase": str(reference_base),
                                    "candidateBase": str(candidate_base), "files": comparison,
                                    "newIdentityNormalizedFiles": new_comparison,
                                    "existingProductionMetadata": seed_base is not None})
            candidates.append((candidate_base, relative))
            write(out / "comparison.json", report)
        if args.creator or args.creator_render:
            report["creator"] = creator_import(args.reference, args.creator_exe, candidates, out)
        if args.creator_render:
            report["creatorRender"] = creator_render(args.creator_exe, candidates, out)
    finally:
        actual = hashes(Path(name) for name in source_hashes)
        report["sourceFilesUnchanged"] = actual == source_hashes
        write(out / "comparison.json", report)
        if actual != source_hashes:
            raise AssertionError("Production inputs or tools changed during isolated verification")
    print("PASS atlas parity; report:", out / "comparison.json", flush=True)


if __name__ == "__main__":
    main()
