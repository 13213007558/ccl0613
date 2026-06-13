import argparse
import cv2
import numpy as np
from collections import defaultdict
from os import path as osp

from basicsr.metrics import calculate_psnr, calculate_ssim
from basicsr.utils import bgr2ycbcr, scandir


def strip_suffix(filename, suffix):
    """Strip a suffix from a filename stem.

    Args:
        filename (str): Filename (with extension), e.g. 'img001_x4.png'.
        suffix (str): Suffix to strip, e.g. '_x4'.

    Returns:
        str | None: Filename with suffix removed ('img001.png'), or None if
            the stem does not end with *suffix*.
    """
    if not suffix:
        return None
    stem, ext = osp.splitext(filename)
    if stem.endswith(suffix):
        return stem[:-len(suffix)] + ext
    return None


def match_images(gt_dir, restored_dir, suffix=''):
    """Match GT images to restored images by relative path.

    When *suffix* is empty the relative path in both directories must be
    identical.  When *suffix* is given (e.g. ``_x4``), the suffix is stripped
    from the restored filename to derive the expected GT relative path
    (``sub/img001_x4.png`` → ``sub/img001.png``).

    Args:
        gt_dir (str): Path to the GT image directory.
        restored_dir (str): Path to the restored image directory.
        suffix (str): Optional suffix present on restored filenames.

    Returns:
        list[tuple[str, str]]: Sorted list of ``(gt_path, restored_path)``
            pairs (full paths).

    Raises:
        ValueError: On empty directories, missing counterparts, extra files,
            or duplicate matches.
    """
    gt_rel = sorted(scandir(gt_dir, recursive=True, full_path=False))
    restored_rel = sorted(scandir(restored_dir, recursive=True, full_path=False))

    if not gt_rel:
        raise ValueError(f'No images found in GT directory: {gt_dir}')
    if not restored_rel:
        raise ValueError(f'No images found in restored directory: {restored_dir}')

    gt_set = set(gt_rel)

    if not suffix:
        # ---- exact relative-path matching ----
        restored_set = set(restored_rel)
        missing = sorted(gt_set - restored_set)
        extra = sorted(restored_set - gt_set)
        if missing:
            raise ValueError(
                f'The following GT images have no counterpart in restored dir:\n' + '\n'.join(missing))
        if extra:
            raise ValueError(
                f'The following restored images have no GT counterpart:\n' + '\n'.join(extra))
        pairs = [(osp.join(gt_dir, rel), osp.join(restored_dir, rel)) for rel in sorted(gt_set)]
    else:
        # ---- suffix-based matching ----
        # Build mapping: gt_rel_path -> list of restored_rel_paths
        mapping = defaultdict(list)
        unmatched = []
        for rel in restored_rel:
            stripped = strip_suffix(osp.basename(rel), suffix)
            if stripped is None:
                unmatched.append(rel)
                continue
            gt_key = osp.join(osp.dirname(rel), stripped)
            mapping[gt_key].append(rel)

        # Check for restored files whose suffix couldn't be stripped
        if unmatched:
            raise ValueError(
                f'The following restored filenames do not contain suffix "{suffix}":\n'
                + '\n'.join(unmatched))

        # Check for duplicate matches (two restored files → same GT)
        duplicates = {k: v for k, v in mapping.items() if len(v) > 1}
        if duplicates:
            lines = [f'  {k} -> {v}' for k, v in sorted(duplicates.items())]
            raise ValueError('Duplicate matches (multiple restored images for one GT):\n' + '\n'.join(lines))

        # Flatten to 1-to-1 mapping
        matched_restored = {}
        for gt_key, rest_list in mapping.items():
            matched_restored[gt_key] = rest_list[0]

        missing_gt = sorted(set(matched_restored.keys()) - gt_set)
        extra_restored = sorted(gt_set - set(matched_restored.keys()))
        # "extra_restored" here means GT files that were NOT matched by any restored file
        unmatched_restored = sorted(set(matched_restored.keys()) - gt_set)

        # More precise: restored files that don't map to any GT
        mapped_gt_keys = set(matched_restored.keys())
        missing_in_restored = sorted(gt_set - mapped_gt_keys)
        extra_in_restored = sorted(mapped_gt_keys - gt_set)

        if missing_in_restored:
            raise ValueError(
                f'The following GT images have no counterpart in restored dir:\n'
                + '\n'.join(missing_in_restored))
        if extra_in_restored:
            raise ValueError(
                f'The following restored images map to GT files that do not exist:\n'
                + '\n'.join(extra_in_restored))

        pairs = [(osp.join(gt_dir, gt_key), osp.join(restored_dir, matched_restored[gt_key]))
                 for gt_key in sorted(matched_restored.keys())]

    return pairs


def correct_mean_var(img_gt, img_restored):
    """Correct the mean and variance of *img_restored* to match *img_gt*.

    Performs the correction twice (as in the original BasicSR script).

    Args:
        img_gt (ndarray): GT image, float, range [0, 1], shape ``(H, W, 3)``.
        img_restored (ndarray): Restored image (will be copied).

    Returns:
        ndarray: Corrected restored image.

    Raises:
        ValueError: If either image is grayscale (ndim < 3 or channels < 3).
    """
    if img_gt.ndim < 3 or img_gt.shape[2] < 3:
        raise ValueError('correct_mean_var requires 3-channel images, '
                         f'but GT has shape {img_gt.shape}')
    if img_restored.ndim < 3 or img_restored.shape[2] < 3:
        raise ValueError('correct_mean_var requires 3-channel images, '
                         f'but restored has shape {img_restored.shape}')

    img_restored = img_restored.copy()
    mean_l = [np.mean(img_gt[:, :, j]) for j in range(3)]
    std_l = [np.std(img_gt[:, :, j]) for j in range(3)]

    for _ in range(2):  # correct twice
        for j in range(3):
            mean = np.mean(img_restored[:, :, j])
            img_restored[:, :, j] = img_restored[:, :, j] - mean + mean_l[j]
            std = np.std(img_restored[:, :, j])
            if std > 0 and std_l[j] > 0:
                img_restored[:, :, j] = img_restored[:, :, j] / std * std_l[j]

    return img_restored


def calculate_metrics_for_pair(gt_path, restored_path, crop_border=0,
                               test_y_channel=False, do_correct_mean_var=False):
    """Read an image pair and compute PSNR / SSIM.

    Args:
        gt_path (str): Full path to the GT image.
        restored_path (str): Full path to the restored image.
        crop_border (int): Pixels to crop from each side before computing metrics.
        test_y_channel (bool): If True, convert to YCbCr and evaluate Y only.
        do_correct_mean_var (bool): If True, apply mean/var correction.

    Returns:
        tuple[float, float]: ``(psnr, ssim)``.

    Raises:
        ValueError: If an image cannot be read or shapes are incompatible.
    """
    img_gt = cv2.imread(gt_path, cv2.IMREAD_UNCHANGED)
    if img_gt is None:
        raise ValueError(f'Cannot read GT image: {gt_path}')
    img_restored = cv2.imread(restored_path, cv2.IMREAD_UNCHANGED)
    if img_restored is None:
        raise ValueError(f'Cannot read restored image: {restored_path}')

    img_gt = img_gt.astype(np.float32) / 255.
    img_restored = img_restored.astype(np.float32) / 255.

    if img_gt.shape != img_restored.shape:
        raise ValueError(
            f'Shape mismatch between GT {img_gt.shape} and restored {img_restored.shape} '
            f'for pair:\n  GT:       {gt_path}\n  Restored: {restored_path}')

    if do_correct_mean_var:
        img_restored = correct_mean_var(img_gt, img_restored)

    if test_y_channel and img_gt.ndim == 3 and img_gt.shape[2] == 3:
        img_gt = bgr2ycbcr(img_gt, y_only=True)
        img_restored = bgr2ycbcr(img_restored, y_only=True)

    psnr = calculate_psnr(img_gt * 255, img_restored * 255,
                          crop_border=crop_border, input_order='HWC')
    ssim = calculate_ssim(img_gt * 255, img_restored * 255,
                          crop_border=crop_border, input_order='HWC')
    return psnr, ssim


def main(args):
    """Calculate PSNR and SSIM for all matched image pairs."""
    pairs = match_images(args.gt, args.restored, args.suffix)

    if args.test_y_channel:
        print('Testing Y channel.')
    else:
        print('Testing RGB channels.')

    psnr_all = []
    ssim_all = []
    for i, (gt_path, restored_path) in enumerate(pairs):
        basename = osp.splitext(osp.basename(gt_path))[0]
        psnr, ssim = calculate_metrics_for_pair(
            gt_path, restored_path,
            crop_border=args.crop_border,
            test_y_channel=args.test_y_channel,
            do_correct_mean_var=args.correct_mean_var)
        print(f'{i + 1:3d}: {basename:25}. \tPSNR: {psnr:.6f} dB, \tSSIM: {ssim:.6f}')
        psnr_all.append(psnr)
        ssim_all.append(ssim)

    print(args.gt)
    print(args.restored)
    print(f'Average: PSNR: {sum(psnr_all) / len(psnr_all):.6f} dB, '
          f'SSIM: {sum(ssim_all) / len(ssim_all):.6f}')
    return psnr_all, ssim_all


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gt', type=str, default='datasets/val_set14/Set14', help='Path to gt (Ground-Truth)')
    parser.add_argument('--restored', type=str, default='results/Set14', help='Path to restored images')
    parser.add_argument('--crop_border', type=int, default=0, help='Crop border for each side')
    parser.add_argument('--suffix', type=str, default='', help='Suffix for restored images')
    parser.add_argument(
        '--test_y_channel',
        action='store_true',
        help='If True, test Y channel (In MatLab YCbCr format). If False, test RGB channels.')
    parser.add_argument('--correct_mean_var', action='store_true', help='Correct the mean and var of restored images.')
    args = parser.parse_args()
    main(args)
