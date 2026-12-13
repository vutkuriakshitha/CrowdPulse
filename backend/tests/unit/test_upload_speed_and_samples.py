"""4K/60fps uploads are analysed as a 720p copy; bundled sample clips exist; stuck runs are released."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from app.ai.perception import video_processor as vp
from app.application.use_cases.run_pipeline import BUNDLED_SAMPLES_DIR


def test_proxy_size_keeps_aspect_and_even_dims():
    assert vp.proxy_size(3840, 2160) == (1280, 720)
    assert vp.proxy_size(2160, 3840) == (720, 1280)  # portrait phone clip
    assert vp.proxy_size(4096, 2160) == (1280, 674)
    assert vp.proxy_size(768, 576) == (768, 576)


def test_only_big_or_fast_clips_get_a_proxy():
    assert vp.needs_proxy(3840, 2160, 25)
    assert vp.needs_proxy(1280, 720, 60)
    assert not vp.needs_proxy(1280, 720, 30)
    assert not vp.needs_proxy(768, 576, 10)


def test_make_analysis_proxy_downscales_and_thins_frames(tmp_path: Path):
    if not vp._ffmpeg_exe():
        pytest.skip("imageio-ffmpeg not installed")
    src = tmp_path / "big.mp4"
    w = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"mp4v"), 60, (1920, 1080))
    for i in range(120):  # 2 s at 60 fps
        frame = np.full((1080, 1920, 3), 200, np.uint8)
        cv2.circle(frame, (100 + i * 10, 540), 60, (40, 40, 40), -1)
        w.write(frame)
    w.release()
    out, note = vp.make_analysis_proxy(src)
    assert out != src and out.exists()
    width, height, fps = vp._probe(out)
    assert (width, height) == (1280, 720)
    assert fps <= vp.PROXY_MAX_FPS + 0.01
    assert note and "1920x1080" in note
    # second call reuses the cached copy
    assert vp.make_analysis_proxy(src)[0] == out


def test_bundled_sample_buttons_have_clips():
    # every sample button on the Video Upload page must have a clip in the repo
    for name in ("real_world_crowd.mp4", "calm_corridor.mp4", "synthetic_crowd.mp4"):
        clip = BUNDLED_SAMPLES_DIR / name
        assert clip.exists() and clip.stat().st_size > 1000, name


def test_progress_reports_stage_frames_and_time_left():
    import time as _t

    from app.ai.perception import progress

    progress.start("clip.mp4")
    progress.stage("detecting people", 40)
    for i in range(1, 11):
        progress.step(i)
    _t.sleep(0.05)
    snap = progress.snapshot()
    assert snap["active"] and snap["stage"] == "detecting people"
    assert snap["done"] == 10 and snap["total"] == 40 and snap["percent"] == 25.0
    assert snap["eta_s"] is not None and snap["eta_s"] > 0
    progress.finish()
    assert progress.snapshot() == {"active": False}


def test_venue_test_clips_are_bundled_or_downloadable():
    from app.application.use_cases.run_pipeline import REMOTE_SAMPLES

    # MOT20 clips (CC BY-NC-SA 3.0) and the mall Pexels clip ship in the repo; any missing Pexels clip is fetched on first use
    for name in ("test_railway_mot20-02.mp4", "test_stadium_mot20-03.mp4", "test_mall_pexels14393753_720p.mp4"):
        clip = BUNDLED_SAMPLES_DIR / name
        assert clip.exists() and clip.stat().st_size > 1_000_000, name
    assert set(REMOTE_SAMPLES) == {
        "test_mall_pexels14393753_720p.mp4",
        "test_temple_pexels39477760_1080p.mp4",
        "test_kumbh_pexels33998875_1080p.mp4",
    }
    for url, size, page in REMOTE_SAMPLES.values():
        assert url.startswith("https://videos.pexels.com/") and size > 1_000_000
        assert page.startswith("https://www.pexels.com/video/")


def test_remote_sample_download_checks_size_and_explains_failure(tmp_path: Path, monkeypatch):
    import io
    import urllib.request

    from app.application.use_cases import run_pipeline as rp

    name = "test_mall_pexels14393753_720p.mp4"
    url, size, _ = rp.REMOTE_SAMPLES[name]

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    # right size -> saved under the final name, no .part left behind
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(b"x" * size))
    dest = tmp_path / name
    rp.download_remote_sample(name, dest)
    assert dest.stat().st_size == size and not list(tmp_path.glob("*.part"))

    # wrong size (Pexels changed the file / cut-off download) -> clear error, nothing kept
    dest.unlink()
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(b"x" * 10))
    with pytest.raises(FileNotFoundError, match="backend/sample_videos/"):
        rp.download_remote_sample(name, dest)
    assert not dest.exists() and not list(tmp_path.glob("*"))
