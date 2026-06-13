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


def extract_frames_from_video(video_path):
    """Extract frames from a video file into a temporary directory.

    Returns the path to the temporary directory containing extracted frames.
    The caller is responsible for cleaning up the returned directory.
    """
    if not os.path.isfile(video_path):
        raise FileNotFoundError(f'Video file not found: {video_path}')

    tmp_dir = tempfile.mkdtemp(prefix='basicvsr_')
    cmd = [
        'ffmpeg', '-i', video_path,
        '-qscale:v', '1', '-qmin', '1', '-qmax', '1',
        '-vsync', '0',
        os.path.join(tmp_dir, 'frame%08d.png')
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(
                f'ffmpeg failed with code {result.returncode}:\n'
                f'{result.stderr.strip()}')

        frames = sorted(glob.glob(os.path.join(tmp_dir, '*.png')))
        if not frames:
            raise RuntimeError(
                f'ffmpeg produced no frames from: {video_path}')
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    return tmp_dir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model_path', type=str, default='experiments/pretrained_models/BasicVSR_REDS4.pth')
    parser.add_argument(
        '--input_path', type=str, default='datasets/REDS4/sharp_bicubic/000', help='input test image folder or video file')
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
    if not os.path.isdir(input_path):
        tmp_dir = extract_frames_from_video(input_path)
        input_path = tmp_dir

    try:
        # load data and inference
        imgs_list = sorted(glob.glob(os.path.join(input_path, '*')))
        if not imgs_list:
            raise FileNotFoundError(f'No images found in: {input_path}')
        num_imgs = len(imgs_list)
        if num_imgs <= args.interval:  # too many images may cause CUDA out of memory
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
        # clean up temporary directory
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
