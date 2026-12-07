import json
import tempfile
import unittest
from pathlib import Path

import runtime.paths  # noqa: F401  规避 storage 包循环导入的初始化顺序
from storage._jsonio import atomic_write_json, safe_read_json


class JsonIoTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.path = self.dir / 'x.json'

    def test_atomic_write_then_read(self):
        atomic_write_json(self.path, {'a': 1, '中文': '值'})
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), {'a': 1, '中文': '值'})

    def test_atomic_write_leaves_no_tmp(self):
        atomic_write_json(self.path, {'a': 1})
        leftovers = list(self.dir.glob('*.tmp.*'))
        self.assertEqual(leftovers, [])

    def test_missing_file_returns_default(self):
        self.assertEqual(safe_read_json(self.path, {}), {})

    def test_corrupt_file_is_backed_up_not_silently_dropped(self):
        self.path.write_text('{not valid json', encoding='utf-8')
        out = safe_read_json(self.path, {})
        self.assertEqual(out, {})
        # 损坏文件应被备份为 .corrupt，而非静默丢弃
        self.assertTrue((self.dir / 'x.json.corrupt').exists())
        self.assertFalse(self.path.exists())

    def test_corrupt_reader_cannot_move_concurrent_fresh_write(self):
        from threading import Event, Thread
        from unittest.mock import patch
        import storage._jsonio as io
        self.path.write_text("{broken")
        entered, release, attempted, completed = Event(), Event(), Event(), Event()
        original = io.read_text
        def delayed_read(path, **kwargs):
            content = original(path, **kwargs)
            entered.set()
            self.assertTrue(release.wait(5))
            return content
        def write():
            attempted.set()
            atomic_write_json(self.path, {"fresh": True})
            completed.set()
        with patch.object(io, "read_text", side_effect=delayed_read):
            reader = Thread(target=safe_read_json, args=(self.path, {}))
            reader.start()
            self.assertTrue(entered.wait(5))
            writer = Thread(target=write)
            writer.start()
            self.assertTrue(attempted.wait(5))
            try:
                self.assertFalse(completed.wait(.05))
            finally:
                release.set()
                reader.join(5)
                writer.join(5)
            self.assertFalse(reader.is_alive())
            self.assertFalse(writer.is_alive())
        self.assertEqual(json.loads(self.path.read_text()), {"fresh": True})
        self.assertEqual(self.path.with_suffix(".json.corrupt").read_text(), "{broken")


if __name__ == '__main__':
    unittest.main()
