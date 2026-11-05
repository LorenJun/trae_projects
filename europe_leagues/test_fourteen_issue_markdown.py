import unittest

from domain.fourteen_issue_prediction import _organize_issue_markdown


def _block(issue: str, generated_at: str, match_date: str, success: int = 14) -> str:
    return f"""<!-- ctzc14:start:{issue} -->
## 第{issue}期

- 生成时间: `{generated_at}`
- 预测场次: `14`
- 成功: `{success}`
- 失败: `0`
- 阻断: `0`

| 场次 | 联赛 | 对阵 | 日期 |
| --- | --- | --- | --- |
| 1 | 欧罗巴 | 主队 vs 客队 | {match_date} |
<!-- ctzc14:end:{issue} -->"""


class FourteenIssueMarkdownTest(unittest.TestCase):
    def test_organizes_issue_blocks_with_latest_first_index(self):
        content = "\n\n".join(
            [
                "# 14场赛事预测",
                _block("26082", "2026-05-29 16:10:20", "2026-05-30"),
                "<!-- ctzc14:start: -->\n## 第期\n<!-- ctzc14:end: -->",
                _block("26141", "2026-10-14 20:00:00", "2026-10-15"),
            ]
        )

        organized = _organize_issue_markdown(
            content,
            "26142",
            _block("26142", "2026-10-15 20:03:29", "2026-10-16"),
        )

        self.assertIn("## 期号索引", organized)
        self.assertIn("[第26142期](#issue-26142)", organized)
        self.assertIn('<a id="issue-26142"></a>', organized)
        self.assertIn('<a id="issue-index"></a>', organized)
        self.assertEqual(organized.count("[返回期号索引](#issue-index)"), 3)
        self.assertLess(organized.index("<!-- ctzc14:start:26142 -->"), organized.index("<!-- ctzc14:start:26141 -->"))
        self.assertLess(organized.index("<!-- ctzc14:start:26141 -->"), organized.index("<!-- ctzc14:start:26082 -->"))
        self.assertNotIn("ctzc14:start: -->", organized)

    def test_replaces_existing_issue_without_duplicate_block(self):
        content = _block("26142", "2026-10-15 17:24:14", "2026-10-16")
        updated = _organize_issue_markdown(
            content,
            "26142",
            _block("26142", "2026-10-15 20:03:29", "2026-10-16"),
        )

        self.assertEqual(updated.count("<!-- ctzc14:start:26142 -->"), 1)
        self.assertIn("2026-10-15 20:03:29", updated)
        self.assertNotIn("2026-10-15 17:24:14", updated)


if __name__ == "__main__":
    unittest.main()
