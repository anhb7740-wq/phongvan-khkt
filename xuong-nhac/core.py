"""Phần lõi của Xưởng Nhạc: đọc, chuyển đổi, gắn thẻ và ghi lịch sử. Không phụ thuộc giao diện."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from mutagen import File as MutagenFile
from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.wave import WAVE
from PIL import Image

APP_NAME = "Xưởng Nhạc"
AUDIO_EXTS = {".mp3", ".wav", ".m4a"}
FORMATS = ("mp3", "wav", "m4a")
CODEC_ARGS = {
    "mp3": ["-c:a", "libmp3lame", "-b:a", "320k"],
    "wav": ["-c:a", "pcm_s16le"],
    "m4a": ["-c:a", "aac", "-b:a", "256k"],
}

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_LINK_RE = re.compile(
    rf"suno\.com/(?P<kind>song|playlist)/(?P<id>{_UUID})"
    rf"|suno\.com/s/(?P<short>[A-Za-z0-9]+)"
    rf"|(?<![0-9A-Za-z/-])(?P<bare>{_UUID})(?![0-9A-Za-z-])",
    re.I,
)


class Cancelled(Exception):
    pass


# ---------- Tiện ích ----------
def data_dir() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "XuongNhac"


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def default_output_dir() -> Path:
    return downloads_dir() / "XuongNhac"


def find_ffmpeg() -> Optional[str]:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def safe_name(name: str, fallback: str = "Bai hat") -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name)[:150].strip(" .")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", name.split(".")[0], re.I):
        name = "_" + name
    return name or fallback


def unique_path(folder: Path, stem: str, ext: str) -> Path:
    path, n = folder / f"{stem}.{ext}", 1
    while path.exists():
        path, n = folder / f"{stem} ({n}).{ext}", n + 1
    return path


def parse_links(text: str) -> list[str]:
    """Tìm link bài hát / playlist Suno (hoặc UUID trần), trả về địa chỉ trang, bỏ trùng."""
    urls: list[str] = []
    for m in _LINK_RE.finditer(text):
        if m["short"]:
            url = f"https://suno.com/s/{m['short']}"
        elif m["bare"]:
            url = f"https://suno.com/song/{m['bare'].lower()}"
        else:
            url = f"https://suno.com/{m['kind'].lower()}/{m['id'].lower()}"
        if url not in urls:
            urls.append(url)
    return urls


# ---------- Bài hát ----------
@dataclass
class Track:
    path: Path
    id: str  # mã băm nội dung, nên đổi tên file vẫn nhận ra
    title: str
    artist: str = ""
    album: str = ""
    duration: Optional[float] = None
    cover: Optional[bytes] = None


def _hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def read_track(path: Path) -> Track:
    if path.suffix.lower() not in AUDIO_EXTS:
        raise ValueError("Chỉ hỗ trợ MP3, WAV, M4A.")
    audio = MutagenFile(path)
    if audio is None:
        raise ValueError("File không phải nhạc hoặc đã hỏng.")
    track = Track(path, _hash(path), path.stem, duration=audio.info.length or None)
    tags = audio.tags
    if isinstance(tags, ID3):
        get = lambda key: str(tags[key].text[0]) if key in tags and tags[key].text else ""
        names = get("TIT2"), get("TPE1"), get("TALB")
        pics = tags.getall("APIC")
        track.cover = pics[0].data if pics else None
    elif tags:
        get = lambda key: str(tags[key][0]) if tags.get(key) else ""
        names = get("\xa9nam"), get("\xa9ART"), get("\xa9alb")
        track.cover = bytes(tags["covr"][0]) if tags.get("covr") else None
    else:
        names = "", "", ""
    track.title, track.artist, track.album = names[0] or path.stem, names[1], names[2]
    return track


def normalize_cover(data: bytes) -> bytes:
    """Đưa ảnh bìa về JPEG để máy nghe nhạc nào cũng đọc được."""
    img = Image.open(io.BytesIO(data))
    if img.format == "JPEG":
        return data
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue()


def write_tags(path: Path, title: str, artist: str, album: str, cover: Optional[bytes]) -> None:
    ext = path.suffix.lower()
    if ext == ".m4a":
        m4a = MP4(path)
        m4a.delete()
        m4a = MP4(path)
        for key, value in (("\xa9nam", title), ("\xa9ART", artist), ("\xa9alb", album)):
            if value:
                m4a[key] = [value]
        if cover:
            m4a["covr"] = [MP4Cover(cover, MP4Cover.FORMAT_JPEG)]
        m4a.save()
        return
    audio = (MP3 if ext == ".mp3" else WAVE)(path)
    if audio.tags is None:
        audio.add_tags()
    audio.tags.clear()
    for frame, value in ((TIT2, title), (TPE1, artist), (TALB, album)):
        if value:
            audio.tags.add(frame(encoding=1, text=value))
    if cover:
        audio.tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="", data=cover))
    audio.save(v2_version=3)


# ---------- Chuyển đổi ----------
def _convert(src: Path, dst: Path, fmt: str, duration: Optional[float],
             progress: Callable[[float], None], cancel: threading.Event) -> None:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy ffmpeg để chuyển đổi định dạng.")
    cmd = [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-progress", "pipe:1",
           "-i", str(src), "-map", "0:a:0", "-map_metadata", "-1", *CODEC_ARGS[fmt], str(dst)]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, creationflags=flags)
        try:
            for line in proc.stdout:
                if cancel.is_set():
                    raise Cancelled
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and duration and value.lstrip("-").isdigit():
                    progress(min(max(int(value) / 1e6 / duration, 0), 1))
            code = proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
        if cancel.is_set():
            raise Cancelled
        if code:
            err.seek(0)
            raise RuntimeError("FFmpeg lỗi: " + err.read().decode("utf-8", "ignore").strip()[-300:])


def process_track(track: Track, out_dir: Path, fmt: str, *, embed_cover: bool = True,
                  save_cover: bool = False, artist: str = "", album: str = "",
                  cover: Optional[bytes] = None,
                  progress: Callable[[float], None] = lambda p: None,
                  cancel: Optional[threading.Event] = None) -> Path:
    """Xuất một bài. File gốc không bao giờ bị sửa. artist/album/cover trống thì giữ của file gốc."""
    if fmt not in FORMATS:
        raise ValueError(f"Định dạng lạ: {fmt}")
    cancel = cancel or threading.Event()
    if cancel.is_set():
        raise Cancelled
    out_dir.mkdir(parents=True, exist_ok=True)
    image = cover or track.cover
    if image and (embed_cover or save_cover):
        try:
            image = normalize_cover(image)
        except Exception:
            image = None  # ảnh trong file gốc bị hỏng thì vẫn xuất nhạc
    # Ghi vào thư mục tạm trước, để hủy hay lỗi giữa chừng không để lại file dở.
    with tempfile.TemporaryDirectory(prefix=".xuongnhac_", dir=out_dir) as tmp:
        work = Path(tmp) / f"out.{fmt}"
        if track.path.suffix.lower() == f".{fmt}":
            shutil.copyfile(track.path, work)  # cùng định dạng: chép nguyên, không nén lại
        else:
            _convert(track.path, work, fmt, track.duration, lambda p: progress(p * 0.95), cancel)
        write_tags(work, track.title, artist or track.artist, album or track.album,
                   image if embed_cover else None)
        if cancel.is_set():
            raise Cancelled
        final = unique_path(out_dir, safe_name(track.title), fmt)
        os.replace(work, final)
    if save_cover and image:
        unique_path(out_dir, final.stem, "jpeg").write_bytes(image)
    progress(1.0)
    return final


# ---------- Theo dõi thư mục ----------
class FolderWatcher:
    """Mỗi lần gọi poll() trả về các file nhạc mới đã tải xong (dung lượng không đổi giữa 2 lần)."""

    def __init__(self, folder: Path):
        self.folder = folder
        self._seen = set(self._scan())
        self._pending: dict[Path, int] = {}

    def _scan(self) -> dict[Path, int]:
        found = {}
        try:
            for p in self.folder.iterdir():
                try:
                    if p.suffix.lower() in AUDIO_EXTS and p.is_file():
                        found[p] = p.stat().st_size
                except OSError:
                    continue
        except OSError:
            pass
        return found

    def poll(self) -> list[Path]:
        ready, now = [], self._scan()
        for path, size in now.items():
            if path in self._seen:
                continue
            if size and self._pending.get(path) == size:
                ready.append(path)
                self._seen.add(path)
                self._pending.pop(path)
            else:
                self._pending[path] = size
        self._seen &= now.keys()  # file bị xóa rồi tải lại vẫn được nhận
        self._pending = {p: s for p, s in self._pending.items() if p in now}
        return ready


# ---------- Lưu trữ ----------
class JsonStore:
    def __init__(self, path: Path, defaults: Optional[dict] = None):
        self.path = path
        self.data = dict(defaults or {})
        try:
            loaded = json.loads(path.read_text("utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, self.path)


class History(JsonStore):
    def __init__(self, path: Optional[Path] = None):
        super().__init__(path or data_dir() / "history.json")

    def __contains__(self, track_id: str) -> bool:
        return track_id in self.data

    def __len__(self) -> int:
        return len(self.data)

    def add(self, track: Track, fmt: str) -> None:
        self.data[track.id] = {"title": track.title, "format": fmt,
                               "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.save()

    def clear(self) -> None:
        self.data = {}
        self.save()
