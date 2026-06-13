import argparse
import cv2
import glob
import os
import shutil
import subprocess
import tempfile
import torch

from basicsr.archs.basicvsr_arch import BasicVSR
from basicsr.data.data_util import read_img_seq
from basicsr.utils.img_util import tensor2img


def inference(imgs, imgnames, model, save_path):
    with torch.no_grad():
        outputs = model(imgs)
    # save imgs
    outputs = outputs.squeeze()
    outputs = list(outputs)
    for output, imgname in zip(outputs, imgnames):
        output = tensor2img(output)
        cv2.imwrite(os.path.join(save_path, f'{imgname}_BasicVSR.png'), output)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model_path', type=str, default='experiments/pretrained_models/BasicVSR_REDS4.pth')
    parser.add_argument(
        '--input_path', type=str, default='datasets/REDS4/sharp_bicubic/000', help='input test image folder')
    parser.add_argument('--save_path', type=str, default='results/BasicVSR', help='save image path')
    parser.add_argument('--interval', type=int, default=15, help='interval size')
    args = parser.parse_args()

    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    # set up model
    model = BasicVSR(num_feat=64, num_block=30)
    model.load_state_dict(torch.load(args.model_path)['params'], strict=True)
    model.eval()
    model = model.to(device)

    os.makedirs(args.save_path, exist_ok=True)

    # extract images from video format files
    input_path = args.input_path
    tmp_dir = None
    if not os.path.isdir(input_path) and not os.path.isfile(input_path):
        raise FileNotFoundError(f'Input path does not exist: {input_path!r}')

    try:
        if not os.path.isdir(input_path):
            # input is a video file: extract its frames into a unique temp dir so that
            # concurrent runs and same-named videos do not collide, and the location is
            # well-defined regardless of the current working directory
            video_name = os.path.splitext(os.path.basename(input_path))[0]
            os.makedirs('./BasicVSR_tmp', exist_ok=True)
            tmp_dir = tempfile.mkdtemp(prefix=f'{video_name}_', dir='./BasicVSR_tmp')
            input_path = tmp_dir

            # pass arguments as a list (no shell) so that paths with spaces or other
            # special characters are handled safely and there is no injection risk
            cmd = [
                'ffmpeg', '-i', args.input_path, '-qscale:v', '1', '-qmin', '1', '-qmax', '1', '-vsync', '0',
                os.path.join(tmp_dir, 'frame%08d.png')
            ]
            try:
                result = subprocess.run(cmd, capture_output=True, text=True)
            except FileNotFoundError as exc:
                raise RuntimeError(
                    'ffmpeg was not found. Please install ffmpeg and make sure it is on your PATH.') from exc

            if result.returncode != 0:
                raise RuntimeError(
                    f'ffmpeg failed to extract frames from {args.input_path!r} (exit code {result.returncode}).\n'
                    f'ffmpeg stderr:\n{result.stderr}')

            if not glob.glob(os.path.join(tmp_dir, '*.png')):
                raise RuntimeError(
                    f'No frames were extracted from {args.input_path!r}. '
                    'The file may be empty, corrupted, or in an unsupported format.')

        # load data and inference
        imgs_list = sorted(glob.glob(os.path.join(input_path, '*')))
        num_imgs = len(imgs_list)
        if len(imgs_list) <= args.interval:  # too many images may cause CUDA out of memory
            imgs, imgnames = read_img_seq(imgs_list, return_imgname=True)
            imgs = imgs.unsqueeze(0).to(device)
            inference(imgs, imgnames, model, args.save_path)
        else:
            for idx in range(0, num_imgs, args.interval):
                interval = min(args.interval, num_imgs - idx)
                imgs, imgnames = read_img_seq(imgs_list[idx:idx + interval], return_imgname=True)
                imgs = imgs.unsqueeze(0).to(device)
                inference(imgs, imgnames, model, args.save_path)
    finally:
        # always clean up extracted frames, even if inference fails partway through
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
