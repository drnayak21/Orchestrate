"""Offline optical character recognition on images and timestamped video frames."""
import functools
import os
import subprocess


@functools.lru_cache(maxsize=2048)
def inspect_asset(path, second=0):
    if not path.is_file():
        return {"status": "missing"}
    video = path.suffix.lower() in {".mp4", ".mov", ".webm"}
    seek = ["-ss", str(second)] if video else []
    try:
        frame = subprocess.run(["ffmpeg", "-loglevel", "error", "-threads", "1", *seek,
                                "-i", str(path), "-vf", "scale=640:-1", "-frames:v", "1",
                                "-threads", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                               capture_output=True, timeout=15, check=True)
        if not frame.stdout:
            return {"status": "no frame"}
        result = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"],
                                env={**os.environ, "OMP_THREAD_LIMIT": "1"}, input=frame.stdout,
                                capture_output=True, check=True, timeout=15)
        words = " ".join(result.stdout.decode().split())
        return {"status": "decoded", "ocr": words, "second": second if video else None}
    except (OSError, subprocess.SubprocessError) as error:
        return {"status": type(error).__name__}
