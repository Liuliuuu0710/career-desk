import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import crm
import discovery
import first_run
from greetings import greeting


class Discovery(unittest.TestCase):
    def setUp(self):
        directory = [
            dict(
                name="Site" + str(i),
                url="https://" + host + ".example.org/campus/position",
                layout=kind,
            )
            for i, (host, kind) in enumerate(
                [
                    ("one", "post"),
                    ("two", "campus"),
                    ("three", "union"),
                    ("four", "ats"),
                    ("five", "ats"),
                    ("six", "ats"),
                ]
            )
        ]
        original = crm.read
        mock = patch.object(
            crm,
            "read",
            side_effect=lambda key: directory if key == "companies" else original(key),
        )
        mock.start()
        self.addCleanup(mock.stop)

    def test_only_exact_public_job_routes(self):
        url = "https://one.example.org/post_detail.html?postid=123"
        self.assertEqual(discovery.employer(url), "Site0")
        for invalid in (
            url + "&token=x",
            url + "#abc",
            url.replace("https", "http"),
            url.replace("one.example.org", "other.example.org"),
            url.replace("123", "NaN"),
        ):
            self.assertFalse(discovery.employer(invalid))

    def test_six_employers(self):
        jd = "访谈用户，使用原型验证需求，跟进产品上线。" * 5
        for host, path, page in [
            (
                "one.example.org",
                "post_detail.html?postid=12",
                "AI产品经理\n产品\n日常实习\n岗位描述\n" + jd + "\n投递简历",
            ),
            (
                "two.example.org",
                "campus/position/12",
                "AI产品经理\n更新于今天\n杭州\n分享职位\n投递简历\n基础信息\n日常实习\n职位描述\n"
                + jd,
            ),
            (
                "three.example.org",
                "web/position/detail?highlightType=campus&jobUnionId=12",
                "AI产品经理\n实习-日常实习\n工作地点：上海市\n立即申请\n岗位职责\n"
                + jd,
            ),
            (
                "four.example.org",
                "campus/position/12/detail",
                "登录\nAI产品经理\n上海实习\n职位描述\n" + jd + "\n投递",
            ),
            (
                "five.example.org",
                "campus/position/12/detail",
                "登录\nAI产品经理\n北京\n实习\n职位描述\n" + jd + "\n投递\n推荐职位",
            ),
            (
                "six.example.org",
                "campus/position/12/detail",
                "AI产品经理\nHangzhouInternship\nResponsibilities\n" + jd + "\nApply",
            ),
        ]:
            url = "https://" + host + "/" + path
            with self.subTest(host=host):
                j = discovery.parse(url, page)
                self.assertEqual(j["title"], "AI产品经理")
                self.assertNotIn("推荐职位", j["jd"])
                for stop in ["当前职位无法投递", "已下线", "已投递", "请先登录"]:
                    with self.assertRaises(ValueError):
                        discovery.parse(url, page + "\n" + stop)

    def test_no_duplicates_or_automatic_approval(self):
        with TemporaryDirectory() as tmp, patch.object(crm, "DATA", Path(tmp)):
            first_run.initialize()
            p = crm.read("candidate")
            p.update(name="Tester", graduation="2028-05", days=5, months=6)
            crm.write("candidate", p)
            with closing(crm.connect()) as db, db:
                crm.init(db)
                j = dict(
                    company="Example",
                    title="AI产品经理实习生",
                    jd="AI 产品用户调研，交互原型设计",
                    city="上海",
                    url="https://example.org/123",
                    channel="企业官网",
                )
                self.assertEqual(
                    len(
                        discovery.discover(
                            db,
                            [
                                j,
                                dict(j, jd="变动"),
                                dict(j, url="https://example.org/repost"),
                            ],
                        )
                    ),
                    1,
                )
                self.assertFalse(
                    discovery.discover(
                        db,
                        [
                            dict(
                                j,
                                url="https://example.org/3",
                                jd="毕业起止时间要求\n2026-10-01 - 2027-09-30",
                            )
                        ],
                    )
                )
                self.assertFalse(crm.state(db)["approvals"])

    def test_hardware_before_video(self):
        p = dict(
            name="Test",
            school="Example",
            graduation="2028",
            degree="硕士",
            projects=[dict(tags=["硬件"], summary="做过硬件原型。")],
        )
        body = greeting(
            dict(title="智能硬件产品实习", jd="多模态视频理解和自动跟拍"),
            p,
            dict(stories=["无关的项目。"]),
        )
        self.assertIn("硬件原型", body)
        self.assertNotIn("无关", body)
        self.assertNotIn("立即到岗", body)
