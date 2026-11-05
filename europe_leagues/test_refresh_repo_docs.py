import unittest

from scripts.refresh_repo_docs import _replace_markdown_section


class RefreshRepoDocsTest(unittest.TestCase):
    def test_replaces_full_template_section_despite_markdown_headings_in_fence(self):
        original = "\n".join(
            [
                "# Skill",
                "",
                "## 推荐文档结构",
                "",
                "```md",
                "## 旧模板标题",
                "```",
                "",
                "残留旧内容",
                "",
                "## 错因标签规范",
                "",
                "- keep",
            ]
        )

        updated = _replace_markdown_section(
            original,
            "## 推荐文档结构",
            "## 推荐文档结构\n\n```md\n## 新模板标题\n```",
        )

        self.assertNotIn("旧模板标题", updated)
        self.assertNotIn("残留旧内容", updated)
        self.assertEqual(updated.count("## 推荐文档结构"), 1)
        self.assertIn("## 错因标签规范", updated)


if __name__ == "__main__":
    unittest.main()
