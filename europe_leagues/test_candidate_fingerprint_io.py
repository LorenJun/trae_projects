"""标准库指纹并发读取保持旧集合、逐字节复查与错误阻断。"""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.candidate_execution import _stdlib_hashes


class CandidateFingerprintIOTest(unittest.TestCase):
    def test_file_selection_symlinks_and_order_equal_original_scan(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("b.py", "nested/a.py", "nested/b.so", "skip.txt",
                         "site-packages/not_hashed.py", "nested/site-packages/also_skipped.so"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            (root / "directory.py").mkdir()
            (root / "link.py").symlink_to(root / "b.py")
            (root / "dir_link").symlink_to(root / "nested", target_is_directory=True)
            old = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(root.rglob("*")) if p.is_file()
                   and p.suffix in (".py", ".so") and "site-packages" not in p.relative_to(root).parts}
            actual = _stdlib_hashes(root)
            self.assertEqual(actual, old)
            self.assertEqual(list(actual), list(old))
            self.assertEqual(set(actual), {"b.py", "link.py", "nested/a.py", "nested/b.so"})

    def test_same_size_same_timestamp_mutation_is_reread_and_detected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "module.py"
            path.write_bytes(b"value=1\n")
            original_stat = path.stat()
            old = _stdlib_hashes(root)
            path.write_bytes(b"value=2\n")
            os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
            actual = _stdlib_hashes(root)
            self.assertNotEqual(old["module.py"], actual["module.py"])
            self.assertEqual(actual["module.py"], hashlib.sha256(b"value=2\n").hexdigest())

    def test_unreadable_included_file_propagates_instead_of_partial_fingerprint(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_bytes(b"value=1\n")
            with patch.object(Path, "read_bytes", side_effect=PermissionError("denied")) as read:
                with self.assertRaisesRegex(PermissionError, "denied"):
                    _stdlib_hashes(root)
                read.assert_called_once()


if __name__ == "__main__":
    unittest.main()
