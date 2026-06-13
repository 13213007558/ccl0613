import argparse
import os
import os.path as osp
from typing import Optional

from PIL import Image

from basicsr.utils import scandir


def generate_meta_info(folder: str, output: str, suffix: Optional[str] = None,
                       recursive: bool = False) -> None:
    """Generate meta info file for a directory of images.

    Each line of the output file has the format:
        ``<filename> (<height>,<width>,<channels>)``

    Args:
        folder (str): Path to the image directory.
        output (str): Path to the output meta info text file.
        suffix (Optional[str]): Only include files with this suffix
            (e.g. ``'.png'``). Default: ``None`` (all files).
        recursive (bool): Whether to scan the directory recursively.
            Default: ``False``.
    """
    img_list = sorted(list(scandir(folder, suffix=suffix, recursive=recursive)))

    if len(img_list) == 0:
        print(f'No images found in {folder!r}. Writing an empty meta info '
              f'file to {output!r}.')

    # Ensure parent directory exists
    parent = osp.dirname(output)
    if parent:
        os.makedirs(parent, exist_ok=True)

    with open(output, 'w') as f:
        for idx, img_path in enumerate(img_list):
            img = Image.open(osp.join(folder, img_path))  # lazy load
            width, height = img.size
            mode = img.mode
            if mode == 'RGB':
                n_channel = 3
            elif mode == 'L':
                n_channel = 1
            else:
                raise ValueError(f'Unsupported image mode: {mode!r} '
                                 f'(file: {img_path}).')

            info = f'{img_path} ({height},{width},{n_channel})'
            print(idx + 1, info)
            f.write(f'{info}\n')


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Generate meta info file for a directory of images.')
    parser.add_argument(
        '--folder', type=str, default='datasets/DIV2K/DIV2K_train_HR_sub/',
        help='Path to the image directory. '
             "Default: 'datasets/DIV2K/DIV2K_train_HR_sub/'")
    parser.add_argument(
        '--output', type=str,
        default='basicsr/data/meta_info/meta_info_DIV2K800sub_GT.txt',
        help='Path to the output meta info text file. '
             "Default: 'basicsr/data/meta_info/meta_info_DIV2K800sub_GT.txt'")
    parser.add_argument(
        '--suffix', type=str, default=None,
        help='Only include files with this suffix (e.g. ".png"). '
             'Default: None (all files).')
    parser.add_argument(
        '--recursive', action='store_true',
        help='Scan the directory recursively.')
    args = parser.parse_args()

    generate_meta_info(args.folder, args.output, args.suffix, args.recursive)


if __name__ == '__main__':
    main()
