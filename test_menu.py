"""Test profile changes without touching systemd or /etc."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import menu


class Profiles(unittest.TestCase):
    def test_switch_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"config.json"
            original = dict(role="iran",host="127.0.0.1",tunnel=27001,ports={"443":2096},
                            mode="game",pool=8,token="1"*64,pin="2"*64)
            path.write_text(json.dumps(original))
            with patch.object(menu,"ROOT",path.parent), patch.object(menu,"CONFIG",path), \
                    patch("time.sleep"), patch("subprocess.run") as run:
                with patch("builtins.input",side_effect=["5","2","y"]):
                    menu.change_profile(original)
                new = json.loads(path.read_text())
                self.assertEqual(new, dict(original,mode="pulse",pool=2))
                run.side_effect = [subprocess.CalledProcessError(1,"restart"),None]
                with patch("builtins.input",side_effect=["2","4","y"]):
                    with self.assertRaises(subprocess.CalledProcessError):
                        menu.change_profile(new)
                self.assertEqual(json.loads(path.read_text()),new)


if __name__=="__main__":
    unittest.main()
