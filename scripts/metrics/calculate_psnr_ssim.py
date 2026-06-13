import argparse
import cv2
import numpy as np
import posixpath
import sys
from os import path as osp

from basicsr.metrics import calculate_psnr, calculate_ssim
from basicsr.utils import bgr2ycbcr, scandir


def _compute_key(rel_path, suffix, match):
    """Compute the matching key for an image given its path relative to the scan root.

    The key is what a GT image and its restored counterpart must share in order to be
    paired. For restored images, a trailing ``suffix`` on the file name is stripped before
    forming the key, so e.g. ``0001_out.png`` (suffix ``_out``) pairs with GT ``0001.png``.

    Args:
        rel_path (str): Path of the image relative to its folder (may contain subfolders).
        suffix (str): Suffix to strip from the file name (restored images only). Use '' for GT.
        match (str): 'relpath' to key by the relative path, 'name' to key by file name only.

    Returns:
        str: The matching key (always using '/' as the path separator).
    """
    rel_path = rel_path.replace('\\', '/')
    dirname = posixpath.dirname(rel_path)
    base, ext = posixpath.splitext(posixpath.basename(rel_path))
    if suffix and base.endswith(suffix):
        base = base[:-len(suffix)]
    name = base + ext
    if match == 'name':
        return name
    return posixpath.join(dirname, name) if dirname else name


def _build_key_map(root, rel_paths, suffix, match):
    """Map matching keys to full image paths, recording any keys that collide.

    Args:
        root (str): The folder that ``rel_paths`` are relative to.
        rel_paths (list[str]): Image paths relative to ``root``.
        suffix (str): Suffix to strip from file names before keying (restored images only).
        match (str): 'relpath' or 'name'.

    Returns:
        tuple[dict, dict]: (key -> full path) and (key -> list of full paths) for duplicates.
    """
    key_map = {}
    dups = {}
    for rel in rel_paths:
        key = _compute_key(rel, suffix, match)
        full_path = osp.join(root, rel)
        if key in key_map:
            dups.setdefault(key, [key_map[key]]).append(full_path)
        else:
            key_map[key] = full_path
    return key_map, dups


def _format_duplicates(side, root, dups):
    lines = []
    for key, paths in sorted(dups.items()):
        rels = ', '.join(sorted(osp.relpath(p, root) for p in paths))
        lines.append(f'    - key "{key}" <- {rels}')
    return f'  Duplicate {side} images mapping to the same key ({len(dups)}):\n' + '\n'.join(lines)


def get_paired_paths(gt_dir, restored_dir, suffix='', match='relpath'):
    """Pair GT and restored images by relative path or by file name.

    Both folders are scanned recursively. Images are paired by a shared key (see
    :func:`_compute_key`). A clear, aggregated error is raised when the two sets do not line
    up exactly: GT images without a restored counterpart, restored images without a GT
    counterpart, or several images on the same side collapsing to one key.

    Args:
        gt_dir (str): Folder with the ground-truth images.
        restored_dir (str): Folder with the restored images.
        suffix (str): Suffix appended to restored file names (stripped before matching).
        match (str): 'relpath' (default) matches by path relative to each folder so that
            subfolder structure is respected; 'name' matches by file name only.

    Returns:
        list[tuple[str, str, str]]: Sorted ``(key, gt_path, restored_path)`` tuples.

    Raises:
        ValueError: If ``match`` is invalid, no GT images are found, or the GT and restored
            sets cannot be paired one-to-one.
    """
    if match not in ('relpath', 'name'):
        raise ValueError(f"Wrong match mode '{match}'. Supported modes are 'relpath' and 'name'.")

    gt_rel = sorted(scandir(gt_dir, recursive=True, full_path=False))
    restored_rel = sorted(scandir(restored_dir, recursive=True, full_path=False))

    gt_map, gt_dups = _build_key_map(gt_dir, gt_rel, suffix='', match=match)
    restored_map, restored_dups = _build_key_map(restored_dir, restored_rel, suffix=suffix, match=match)

    problems = []
    if gt_dups:
        problems.append(_format_duplicates('GT', gt_dir, gt_dups))
    if restored_dups:
        problems.append(_format_duplicates('restored', restored_dir, restored_dups))

    missing = sorted(set(gt_map) - set(restored_map))
    extra = sorted(set(restored_map) - set(gt_map))
    if missing:
        body = '\n'.join(f'    - {key}' for key in missing)
        problems.append(f'  Missing restored images for {len(missing)} GT image(s):\n{body}')
    if extra:
        body = '\n'.join(f'    - {key}' for key in extra)
        problems.append(f'  Extra restored images with no matching GT ({len(extra)}):\n{body}')

    if problems:
        header = (f'Failed to pair GT and restored images.\n'
                  f'  GT folder:       {gt_dir}\n'
                  f'  restored folder: {restored_dir}\n'
                  f"  match mode:      '{match}'" + (f", suffix '{suffix}'" if suffix else ''))
        hint = ("\nHint: use --match name to pair by file name only, or check the --suffix value "
                'and that both folders hold the same images.')
        raise ValueError(header + '\n' + '\n'.join(problems) + hint)

    if not gt_map:
        raise ValueError(f'No images found in GT folder: {gt_dir}')

    return [(key, gt_map[key], restored_map[key]) for key in sorted(gt_map)]


def main(args):
    """Calculate PSNR and SSIM for images, pairing GT and restored folders reliably."""
    pairs = get_paired_paths(args.gt, args.restored, suffix=args.suffix, match=args.match)

    if args.test_y_channel:
        print('Testing Y channel.')
    else:
        print('Testing RGB channels.')

    psnr_all = []
    ssim_all = []
    for i, (key, img_path_gt, img_path_restored) in enumerate(pairs):
        img_gt = cv2.imread(img_path_gt, cv2.IMREAD_UNCHANGED).astype(np.float32) / 255.
        img_restored = cv2.imread(img_path_restored, cv2.IMREAD_UNCHANGED).astype(np.float32) / 255.

        if args.correct_mean_var:
            mean_l = []
            std_l = []
            for j in range(3):
                mean_l.append(np.mean(img_gt[:, :, j]))
                std_l.append(np.std(img_gt[:, :, j]))
            for j in range(3):
                # correct twice
                mean = np.mean(img_restored[:, :, j])
                img_restored[:, :, j] = img_restored[:, :, j] - mean + mean_l[j]
                std = np.std(img_restored[:, :, j])
                img_restored[:, :, j] = img_restored[:, :, j] / std * std_l[j]

                mean = np.mean(img_restored[:, :, j])
                img_restored[:, :, j] = img_restored[:, :, j] - mean + mean_l[j]
                std = np.std(img_restored[:, :, j])
                img_restored[:, :, j] = img_restored[:, :, j] / std * std_l[j]

        if args.test_y_channel and img_gt.ndim == 3 and img_gt.shape[2] == 3:
            img_gt = bgr2ycbcr(img_gt, y_only=True)
            img_restored = bgr2ycbcr(img_restored, y_only=True)

        # calculate PSNR and SSIM
        psnr = calculate_psnr(img_gt * 255, img_restored * 255, crop_border=args.crop_border, input_order='HWC')
        ssim = calculate_ssim(img_gt * 255, img_restored * 255, crop_border=args.crop_border, input_order='HWC')
        print(f'{i + 1:3d}: {key:25}. \tPSNR: {psnr:.6f} dB, \tSSIM: {ssim:.6f}')
        psnr_all.append(psnr)
        ssim_all.append(ssim)

    avg_psnr = sum(psnr_all) / len(psnr_all)
    avg_ssim = sum(ssim_all) / len(ssim_all)
    print(args.gt)
    print(args.restored)
    print(f'Average: PSNR: {avg_psnr:.6f} dB, SSIM: {avg_ssim:.6f}')
    return {'psnr': avg_psnr, 'ssim': avg_ssim, 'num_pairs': len(pairs)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gt', type=str, default='datasets/val_set14/Set14', help='Path to gt (Ground-Truth)')
    parser.add_argument('--restored', type=str, default='results/Set14', help='Path to restored images')
    parser.add_argument('--crop_border', type=int, default=0, help='Crop border for each side')
    parser.add_argument('--suffix', type=str, default='', help='Suffix for restored images')
    parser.add_argument(
        '--match',
        type=str,
        default='relpath',
        choices=['relpath', 'name'],
        help="How to pair GT and restored images: 'relpath' matches by the path relative to each "
        "folder (subfolders included), 'name' matches by file name only. Default: relpath.")
    parser.add_argument(
        '--test_y_channel',
        action='store_true',
        help='If True, test Y channel (In MatLab YCbCr format). If False, test RGB channels.')
    parser.add_argument('--correct_mean_var', action='store_true', help='Correct the mean and var of restored images.')
    args = parser.parse_args()
    try:
        main(args)
    except ValueError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
