# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import os
import numpy as np
import soundfile as sf
import subprocess

from .log import Code, warning, info, debug, ModuleError
from .utils import random_file
from .defaults import FFmpegConfig


def load(
    file: str,
    file_type: str,
    temp_folder: str,
    ffmpeg_config: FFmpegConfig = None,
) -> (np.ndarray, int):
    file_type = file_type.upper()
    sound, sample_rate = None, None
    debug(f"Loading the {file_type} file: '{file}'...")
    try:
        sound, sample_rate = sf.read(file, always_2d=True)
    except RuntimeError as e:
        debug(e)
        e = str(e)
        if "unknown format" in e or "Format not recognised" in e:
            sound, sample_rate = __load_with_ffmpeg(
                file, file_type, temp_folder, ffmpeg_config
            )
    if sound is None or sample_rate is None:
        if file_type == "TARGET":
            raise ModuleError(Code.ERROR_TARGET_LOADING)
        else:
            raise ModuleError(Code.ERROR_REFERENCE_LOADING)
    debug(f"The {file_type} file is loaded")
    return sound, sample_rate


def _ffmpeg_command(
    ffmpeg_config: FFmpegConfig, input_file: str, output_file: str
) -> list:
    """Build the FFmpeg decoding command from the configurable strategy.

    With a default ``FFmpegConfig`` this reproduces the historical command
    exactly: ``["ffmpeg", "-i", <input>, <output>]``.
    """
    command = [ffmpeg_config.executable, "-i", input_file]
    if ffmpeg_config.output_codec:
        command += ["-c:a", ffmpeg_config.output_codec]
    if ffmpeg_config.additional_arguments:
        command += list(ffmpeg_config.additional_arguments)
    command.append(output_file)
    return command


def __load_with_ffmpeg(
    file: str,
    file_type: str,
    temp_folder: str,
    ffmpeg_config: FFmpegConfig = None,
) -> (np.ndarray, int):
    ffmpeg_config = ffmpeg_config or FFmpegConfig()
    sound, sample_rate = None, None
    debug(f"Trying to load '{file}' with ffmpeg...")
    temp_file = os.path.join(
        temp_folder,
        random_file(prefix="temp", extension=ffmpeg_config.output_extension),
    )
    command = _ffmpeg_command(ffmpeg_config, file, temp_file)
    with open(os.devnull, "w") as devnull:
        try:
            subprocess.check_call(command, stdout=devnull, stderr=devnull)
            sound, sample_rate = sf.read(temp_file, always_2d=True)
            if file_type == "TARGET":
                warning(Code.WARNING_TARGET_IS_LOSSY)
            else:
                info(Code.INFO_REFERENCE_IS_LOSSY)
            os.remove(temp_file)
        except FileNotFoundError:
            debug(
                f"{ffmpeg_config.executable} is not found in the system! "
                "Download, install and add it to PATH: https://www.ffmpeg.org/download.html"
            )
        except subprocess.CalledProcessError:
            debug(
                f"ffmpeg cannot convert '{file}' to .{ffmpeg_config.output_extension}!"
            )
    return sound, sample_rate
