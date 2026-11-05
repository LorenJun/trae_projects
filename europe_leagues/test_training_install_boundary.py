"""研究训练不能经旧安装开关写入生产配置。"""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import train_joint_draw_models, validate_draw_market_model


class TrainingInstallBoundaryTest(unittest.TestCase):
    def test_joint_install_rejected_before_output_creation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output"
            argv = ["train", "--output", str(output), "--state-evidence", str(root),
                    "--install"]
            with patch.object(train_joint_draw_models, "ROOT", root), \
                    patch("sys.argv", argv), redirect_stderr(StringIO()) as errors:
                with self.assertRaises(SystemExit) as stopped:
                    train_joint_draw_models.main()
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn("ManifestRegistry", errors.getvalue())
            self.assertFalse(output.exists())
            self.assertFalse((root / "config").exists())

    def test_bootstrap_install_rejected_before_any_configuration_write(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            output = root / "output"
            argv = ["validate", "--evidence", str(root), "--output", str(output),
                    "--install-bootstrap"]
            with patch.object(validate_draw_market_model, "ROOT", root), \
                    patch("sys.argv", argv), \
                    patch.object(validate_draw_market_model, "build",
                                 return_value=([{"league": "premier_league"}], [])), \
                    patch.object(validate_draw_market_model, "validate",
                                 return_value=([], {})), redirect_stderr(StringIO()) as errors:
                with self.assertRaises(SystemExit) as stopped:
                    validate_draw_market_model.main()
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn("ManifestRegistry", errors.getvalue())
            self.assertEqual(list((root / "config").iterdir()), [])
            self.assertFalse(output.exists())
