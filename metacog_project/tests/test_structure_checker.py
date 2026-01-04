from __future__ import annotations

import unittest

from metacog.quality.structure import OutputStructureChecker, OutputStructurePolicy


class TestStructureChecker(unittest.TestCase):
    def test_balanced_fences(self) -> None:
        chk = OutputStructureChecker()
        good = "text\n```python\nprint('x')\n```\nmore"
        bad = "text\n```python\nprint('x')\nmore"
        f1 = chk.check(good, policy=OutputStructurePolicy(require_code_fences_balanced=True))
        f2 = chk.check(bad, policy=OutputStructurePolicy(require_code_fences_balanced=True))
        self.assertTrue(f1.ok)
        self.assertFalse(f2.ok)

    def test_required_sections(self) -> None:
        chk = OutputStructureChecker()
        policy = OutputStructurePolicy(require_sections=("使用方法", "安全", "测试"), require_actionability=True)
        text = "## 使用方法\npython -m x\n## 安全\nok\n## 测试\npython -m unittest"
        f = chk.check(text, policy=policy)
        self.assertEqual(f.required_missing, [])
        self.assertTrue(f.ok)

    def test_missing_sections(self) -> None:
        chk = OutputStructureChecker()
        policy = OutputStructurePolicy(require_sections=("使用方法", "安全"), require_actionability=False)
        text = "只写了安全\n安全：ok"
        f = chk.check(text, policy=policy)
        self.assertIn("使用方法", f.required_missing)

    def test_actionability_hint(self) -> None:
        chk = OutputStructureChecker()
        policy = OutputStructurePolicy(require_actionability=True)
        text = "这是一个很长的说明。" * 50
        f = chk.check(text, policy=policy)
        self.assertTrue(any("可操作性" in w for w in f.warnings))


if __name__ == "__main__":
    unittest.main()

