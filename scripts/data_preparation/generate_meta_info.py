import argparse
import os
from os import path as osp

from PIL import Image

from basicsr.utils import scandir

# Default scenario: DIV2K HR sub images.
DIV2K_GT_FOLDER = 'datasets/DIV2K/DIV2K_train_HR_sub/'
DIV2K_META_INFO = 'basicsr/data/meta_info/meta_info_DIV2K800sub_GT.txt'


def generate_meta_info(gt_folder, meta_info_path, suffix=None, recursive=False):
    """Generate a meta info file for a folder of images.

    Each line of the meta info file describes one image as::

        relative/path.png (height,width,n_channel)

    Args:
        gt_folder (str): Folder that contains the images.
        meta_info_path (str): Output path of the meta info txt file. Parent
            directories are created automatically.
        suffix (str | tuple[str], optional): Only include files ending with this
            suffix, e.g. ``'png'`` or ``('png', 'jpg')``. Default: None (all files).
        recursive (bool, optional): Whether to scan sub folders. Default: False.
    """
    img_list = sorted(scandir(gt_folder, suffix=suffix, recursive=recursive))
    if not img_list:
        hint = f' with suffix {suffix}' if suffix else ''
        raise ValueError(f'No images found in {gt_folder}{hint}.')

    out_dir = osp.dirname(meta_info_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(meta_info_path, 'w') as f:
        for idx, img_path in enumerate(img_list):
            img = Image.open(osp.join(gt_folder, img_path))  # lazy load
            width, height = img.size
            mode = img.mode
            if mode == 'RGB':
                n_channel = 3
            elif mode == 'L':
                n_channel = 1
            else:
                raise ValueError(f'Unsupported mode {mode}.')

            info = f'{img_path} ({height},{width},{n_channel})'
            print(idx + 1, info)
            f.write(f'{info}\n')


def generate_meta_info_div2k():
    """Generate meta info for the DIV2K dataset (the default scenario)."""
    generate_meta_info(DIV2K_GT_FOLDER, DIV2K_META_INFO)


def parse_args():
    parser = argparse.ArgumentParser(
        description='Generate a meta info file for a folder of images. '
        'Run without arguments to reproduce the DIV2K default scenario.')
    parser.add_argument(
        '--input',
        type=str,
        default=DIV2K_GT_FOLDER,
        help='Folder containing the images. Default: the DIV2K HR sub folder.')
    parser.add_argument(
        '--meta_info', type=str, default=DIV2K_META_INFO, help='Output path of the meta info txt file.')
    parser.add_argument(
        '--suffix', type=str, default=None, help="Only include files with this suffix, e.g. 'png'. Default: all files.")
    parser.add_argument('--recursive', action='store_true', help='Recursively scan sub folders.')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    generate_meta_info(args.input, args.meta_info, suffix=args.suffix, recursive=args.recursive)
