from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ini_to_prefab.toolkit import write_json


def _load(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert('RGBA'))


def _bbox(image: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.where(image[:, :, 3] > 0)
    return (int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)) if len(xs) else None


def compare_images(reference: Path, candidate: Path, diff_path: Path | None = None,
                   *, mode='canvas', reference_origin=(0, 0), candidate_origin=(0, 0)) -> dict:
    if mode not in {'canvas', 'content'}: raise ValueError('mode must be canvas or content')
    ref, cand = _load(reference), _load(candidate)
    original_ref_size = [ref.shape[1], ref.shape[0]]
    original_cand_size = [cand.shape[1], cand.shape[0]]
    ref_box, cand_box = _bbox(ref), _bbox(cand)
    if mode == 'content':
        if reference_origin != (0, 0) or candidate_origin != (0, 0):
            raise ValueError('content mode does not accept canvas origins')
        if ref_box: ref = ref[ref_box[1]:ref_box[3], ref_box[0]:ref_box[2]]
        if cand_box: cand = cand[cand_box[1]:cand_box[3], cand_box[0]:cand_box[2]]
    left = min(reference_origin[0], candidate_origin[0])
    top = min(reference_origin[1], candidate_origin[1])
    right = max(reference_origin[0] + ref.shape[1], candidate_origin[0] + cand.shape[1])
    bottom = max(reference_origin[1] + ref.shape[0], candidate_origin[1] + cand.shape[0])
    w, h = right - left, bottom - top
    if w * h > 100_000_000: raise ValueError('comparison canvas is too large')
    def place(array, origin):
        out = np.zeros((h, w, 4), dtype=np.uint8)
        x, y = origin[0] - left, origin[1] - top
        out[y:y + array.shape[0], x:x + array.shape[1]] = array
        return out
    ref, cand = place(ref, reference_origin), place(cand, candidate_origin)
    delta = np.abs(ref.astype(np.int16) - cand.astype(np.int16))
    ref_mask, cand_mask = ref[:, :, 3] > 32, cand[:, :, 3] > 32
    intersection = int(np.logical_and(ref_mask, cand_mask).sum())
    union_mask = np.logical_or(ref_mask, cand_mask)
    union = int(union_mask.sum())
    if diff_path:
        diff_path.parent.mkdir(parents=True, exist_ok=True)
        rgb = np.maximum(delta[:, :, :3], delta[:, :, 3:4])
        alpha = np.any(delta > 0, axis=2).astype(np.uint8) * 255
        rgba = np.dstack([np.uint8(np.clip(rgb * 4, 0, 255)), alpha])
        Image.fromarray(rgba).save(diff_path)
    blank = 'both_empty' if ref_box is None and cand_box is None else ('reference_empty' if ref_box is None else ('candidate_empty' if cand_box is None else 'nonempty'))
    return {'reference': str(reference), 'candidate': str(candidate), 'mode': mode,
        'reference_size': list(map(int, original_ref_size)), 'candidate_size': list(map(int, original_cand_size)),
        'reference_alpha_bbox': list(ref_box) if ref_box else None,
        'candidate_alpha_bbox': list(cand_box) if cand_box else None,
        'reference_origin': list(reference_origin), 'candidate_origin': list(candidate_origin),
        'compared_size': [int(w), int(h)], 'empty_status': blank,
        'mae': float(delta.mean()), 'rmse': float(np.sqrt(np.mean(delta.astype(np.float64) ** 2))),
        'exact_pixel_ratio': float(np.mean(np.all(ref == cand, axis=2))),
        'alpha_mae': float(delta[:, :, 3].mean()), 'alpha_iou': intersection / union if union else None,
        'visible_union_pixels': union, 'visible_union_mae': float(delta[union_mask].mean()) if union else None,
        'position_assessed': mode == 'canvas', 'acceptance': 'not_evaluated'}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description='Compare explicit canvas coordinates or separately aligned visible content')
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--mode', choices=['canvas', 'content'], default='canvas')
    parser.add_argument('--reference-origin', nargs=2, type=int, default=(0, 0), metavar=('X', 'Y'))
    parser.add_argument('--candidate-origin', nargs=2, type=int, default=(0, 0), metavar=('X', 'Y'))
    parser.add_argument('--diff', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    result = compare_images(args.reference, args.candidate, args.diff, mode=args.mode,
        reference_origin=tuple(args.reference_origin), candidate_origin=tuple(args.candidate_origin))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out: write_json(args.out, result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
