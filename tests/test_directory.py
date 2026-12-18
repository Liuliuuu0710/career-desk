import unittest
from matching import company_for
from discovery import remote_scope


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


class Geography(unittest.TestCase):
    def test_place_and_negative_evidence(self):
        self.assertEqual(remote_scope("海外社区运营，不支持远程实习"), "")
        self.assertEqual(remote_scope("海外留学优先，支持远程"), "")
        self.assertEqual(remote_scope("全球市场，远程协作"), "远程 · 所在地待确认")
        self.assertIn("美国境内", remote_scope("Remote US only, global users"))


class PrivateDirectory(unittest.TestCase):
    def test_match_only_configured_tenant_and_domain(self):
        from discovery import employer, scannable

        entry = dict(
            name="Demo", url="https://demo.jobs.feishu.cn/campus/position/list"
        )
        detail = "https://demo.jobs.feishu.cn/campus/position/123/detail"
        self.assertTrue(scannable(entry))
        self.assertFalse(scannable(dict(entry, url="https://localhost/position")))
        self.assertFalse(
            scannable(dict(entry, url=entry["url"] + "?access_token=private"))
        )
        self.assertFalse(employer(detail, []))
        self.assertEqual(employer(detail, [entry]), "Demo")
        for url in [
            detail.replace("demo.", "other."),
            detail.replace("/campus/", "/other/"),
            detail + "?token=private",
            detail + "#apply",
        ]:
            self.assertFalse(employer(url, [entry]))
        self.assertFalse(employer(detail, [entry, dict(entry, name="Other")]))

    def test_hash_details_only_for_local_internship_listing(self):
        from discovery import employer, parse
        from unittest.mock import patch

        companies = [
            dict(
                name="Demo",
                url="https://work.example.org/#/jobs?to=internship&type=internship",
            )
        ]
        url = "https://work.example.org/#/details?id=123"
        self.assertFalse(employer(url, []))
        self.assertFalse(employer(url + "&access_token=private", companies))
        text = (
            "登录\n技术产品经理\n分享\n工作地点\n上海\n工作内容\n"
            + "AI 需求调研与产品原型设计，提升安全验证的覆盖度。" * 5
            + "\n在校生\n投递简历"
        )
        with patch("crm.read", return_value=companies):
            self.assertEqual(parse(url, text)["title"], "技术产品经理")
            with self.assertRaises(ValueError):
                parse(url, text + "\n安全验证")
