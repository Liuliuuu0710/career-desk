import unittest
import json
from pathlib import Path
from matching import company_for
from discovery import parse


class Directory(unittest.TestCase):
    def test_aliases_do_not_match_generic_terms(self):
        rows = [{"name": "Example", "aliases": ["AI", "DemoApp"]}]
        self.assertIsNone(company_for("Other AI", rows))
        self.assertEqual(company_for("DemoApp", rows), "Example")


class PlatformDirectory(unittest.TestCase):
    def setUp(self):
        self.company = [{"name": "Demo", "aliases": ["DemoApp"]}]
        self.url = "https://www.shixiseng.com/intern/inn_test"
        self.text = (
            "首页\nAI产品运营实习生\n2026-12-18 00:00:00 刷新\n薪资面议 上海 本科 5天／周 实习6个月\n寒假实习远程实习\n投个简历\n职位描述：\n"
            + "针对海外用户进行需求分析及产品设计。" * 6
            + "\n投递要求：\n截止日期：2099-01-01\n公司简介\nDemoApp\n其他职位已下线"
        )

    def parse(self, text):
        from discovery import parse_intern

        return parse_intern(self.url, text, "Demo", self.company)

    def test_region_is_not_assumed(self):
        j = self.parse(self.text)
        self.assertTrue(j["winter"])
        self.assertEqual(j["city"], "上海")
        self.assertEqual(j["remote_scope"], "远程 · 所在地待确认")
        self.assertNotIn("首页", j["jd"])
        self.assertFalse(
            self.parse(self.text.replace("远程实习", "不支持远程实习"))["remote_scope"]
        )

    def test_closed_expired_or_wrong_owner(self):
        for body in [
            self.text.replace("DemoApp", "NonDemoApp"),
            self.text.replace("投个简历", "投个简历\n当前职位已下线"),
            self.text.replace("2099-01-01", "2000-01-01"),
            self.text.replace("投个简历", ""),
            self.text.replace("公司简介", ""),
        ]:
            with self.assertRaises(ValueError):
                self.parse(body)

    def test_only_public_permalinks(self):
        from discovery import intern_url

        for url in (
            self.url + "?token=a",
            self.url.replace("www.", "evil."),
            self.url.replace("https", "http"),
            self.url + "/apply",
        ):
            self.assertFalse(intern_url(url))
