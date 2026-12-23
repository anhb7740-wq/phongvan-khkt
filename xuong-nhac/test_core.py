import io
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from PIL import Image

import core

ID = "0a1b2c3d-1111-2222-3333-444455556666"


def png():
    out = io.BytesIO()
    Image.new("RGBA", (40, 40), "red").save(out, "PNG")
    return out.getvalue()


class CoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "out"

    def tone(self, ext, sec=1):
        path = self.dir / f"nhạc thử.{ext}"
        subprocess.run([core.find_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=duration={sec}", str(path)], check=True)
        return path

    def test_links(self):
        text = f"[a](https://suno.com/song/{ID}) https://suno.com/song/{ID}?x=1 {ID}\n" \
               f"https://suno.com/playlist/{ID} suno.com/s/AbC12"
        self.assertEqual(core.parse_links(text), [
            f"https://suno.com/song/{ID}", f"https://suno.com/playlist/{ID}", "https://suno.com/s/AbC12"])
        self.assertEqual(core.parse_links("không có gì"), [])

    def test_names(self):
        self.assertEqual(core.safe_name(' a/b:c?. '), "a_b_c_")
        self.assertEqual(core.safe_name("..."), "Bai hat")
        self.assertEqual(core.safe_name("CON"), "_CON")

    def test_every_conversion(self):
        for src in core.FORMATS:
            original = self.tone(src)
            before = original.read_bytes()
            for dst in core.FORMATS:
                with self.subTest(src=src, dst=dst):
                    seen = []
                    path = core.process_track(core.read_track(original), self.out, dst, artist="Ca sĩ Ế",
                                              album="Tập 1", cover=png(), progress=seen.append)
                    got = core.read_track(path)
                    self.assertEqual((got.title, got.artist, got.album), ("nhạc thử", "Ca sĩ Ế", "Tập 1"))
                    self.assertTrue(got.cover.startswith(b"\xff\xd8"))
                    self.assertAlmostEqual(got.duration, 1, delta=0.15)
                    self.assertEqual(seen[-1], 1.0)
            self.assertEqual(original.read_bytes(), before)

    def test_keeps_source_tags_and_saves_cover(self):
        src = self.tone("mp3")
        core.write_tags(src, "Tên", "Gốc", "Al", core.normalize_cover(png()))
        path = core.process_track(core.read_track(src), self.out, "m4a", embed_cover=False, save_cover=True)
        got = core.read_track(path)
        self.assertEqual((got.title, got.artist, got.album, got.cover), ("Tên", "Gốc", "Al", None))
        self.assertTrue((self.out / "Tên.jpeg").exists())

    def test_cancel_leaves_nothing(self):
        track, cancel = core.read_track(self.tone("wav", 300)), threading.Event()
        with self.assertRaises(core.Cancelled):
            core.process_track(track, self.out, "mp3", cancel=cancel, progress=lambda p: cancel.set())
        self.assertEqual(list(self.out.iterdir()), [])

    def test_bad_file(self):
        bad = self.dir / "bad.mp3"
        bad.write_bytes(b"not audio" * 50)
        with self.assertRaises(Exception):
            core.read_track(bad)

    def test_watcher(self):
        (self.dir / "old.mp3").write_bytes(b"x")
        w, new = core.FolderWatcher(self.dir), self.dir / "new.mp3"
        new.write_bytes(b"1")
        self.assertEqual(w.poll(), [])
        new.write_bytes(b"12")
        self.assertEqual(w.poll(), [])
        self.assertEqual(w.poll(), [new])
        self.assertEqual(w.poll(), [])

    def test_history(self):
        path, track = self.dir / "h.json", core.Track(Path("a"), "id1", "Bài")
        core.History(path).add(track, "mp3")
        self.assertIn("id1", core.History(path))
        path.write_text("{hỏng", "utf-8")
        self.assertEqual(len(core.History(path)), 0)


if __name__ == "__main__":
    unittest.main()
