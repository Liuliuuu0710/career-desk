import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import adapters
import analysis
import bridge
import crm
import server


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = root / "data"
        for d in ("inbox", "resumes"):
            (data / d).mkdir(parents=True)
        for module, key, path in [
            (crm, "DATA", data),
            (server, "DATA", data),
            (server, "ROOT", root),
        ]:
            p = patch.object(module, key, path)
            p.start()
            self.addCleanup(p.stop)
        self.db = crm.connect()
        self.addCleanup(self.db.close)
        crm.init(self.db)
        self.person = dict(
            name="Test",
            school="Example",
            degree="硕士",
            graduation="2028-05",
            days=5,
            months=6,
            start="可到岗",
            intro="实习",
            answers={"Visa": "Never infer", "Why?": "Approved"},
            skills=["Python"],
            work=[{"company": "One"}, {"company": "Two"}],
            projects=[dict(tags=["Agent"], summary="Demo")],
        )
        crm.write("candidate", self.person)
        crm.write("companies", [])
        cfg = dict(
            cities=["上海"],
            keywords=["Agent"],
            market="CN",
            lang="zh",
            types=["实习"],
            weights=[30, 25, 20, 10, 10, 5],
            aliases={"Example": ["Ex"]},
        )
        crm.write(
            "settings",
            dict(
                active="cn",
                profiles=dict(
                    cn=cfg, us=dict(cfg, market="US", lang="en", types=["Intern"])
                ),
            ),
        )
        resumes = []
        for market, lang, tag in [
            ("CN", "zh", "Agent"),
            ("US", "en", "Engineer"),
            ("CN", "zh", "视频"),
        ]:
            name = tag + ".pdf"
            raw = b"%PDF-fixture"
            (data / "resumes" / name).write_bytes(raw)
            resumes.append(
                dict(
                    file=name,
                    sha=crm.sha(raw),
                    tags=[tag],
                    lang=lang,
                    market=market,
                    active=True,
                )
            )
        crm.write("resumes", resumes)
        self.job = dict(
            company="Example",
            title="Agent 实习",
            city="上海",
            channel="企业官网",
            url="https://example.org/123",
            jd="Agent 需求设计与评测，每周3天，至少6个月。" * 4,
        )

    def add(self, **kw):
        with self.db:
            return crm.add(self.db, dict(self.job, **kw))

    def act(self, i, op, **kw):
        with self.db:
            return server.dispatch(
                self.db,
                dict(op=op, id=i, updated=crm.application(self.db, i)["updated"], **kw),
            )

    def test_new_greeting_and_resume_refresh_protect_manual_text(self):
        resumes = crm.read("resumes")
        resumes[2]["content"] = "硬件项目 机械臂 场景设计"
        crm.write("resumes", resumes)
        crm.write(
            "greeting_examples",
            [
                dict(needs=["视频生成"], proof=["场景设计"], body="不要选这个。"),
                dict(
                    needs=["自动跟拍"],
                    proof=["机械臂", "场景设计"],
                    body="有硬件项目。",
                    detail="做过交互设计。",
                ),
            ],
        )
        i = self.add(
            channel="BOSS直聘",
            title="智能硬件实习",
            jd="岗位职责：自动跟拍。加分项：视频生成",
        )
        a = crm.application(self.db, i)
        self.assertIn("有硬件项目", a["material"]["body"])
        self.assertEqual(a["material"]["body"], a["analysis"]["greeting"]["body"])
        self.assertEqual(a["analysis"]["greeting"]["source"], "视频.pdf")
        self.assertNotIn("不要选", a["material"]["body"])
        self.assertNotIn("做过交互设计", self.act(i, "greeting")["short"])
        self.act(i, "edit", body="用户手写稿")
        resumes[2]["active"] = False
        crm.write("resumes", resumes)
        crm.refresh_matches(self.db)
        self.assertEqual(crm.application(self.db, i)["material"]["body"], "用户手写稿")
        self.assertNotIn("有硬件项目", self.act(i, "greeting")["body"])
        self.assertEqual(crm.application(self.db, i)["status"], "待审批")

    def test_greeting_selection_uses_duties_and_complete_evidence(self):
        from greetings import compose

        examples = [
            dict(needs=["Agent", "AI产品"], proof=["调研"], body="泛用"),
            dict(needs=["自动跟拍"], proof=["拍摄", "机器人"], body="有缺失证据"),
            dict(needs=["自动跟拍"], proof=["机器人", "调研"], body="匹配"),
        ]
        resumes = [dict(active=True, file="test", content="机器人调研")]
        for title in ["AI产品经理", "Agent产品实习"]:
            job = dict(
                title=title, jd="团队介绍：视频生成。岗位职责：自动跟拍功能规划。"
            )
            g = compose(job, self.person, {}, resumes, examples)
            self.assertIn("匹配", g["body"])
            self.assertNotIn("有缺失证据", g["body"])
            self.assertEqual(g["hits"], ["自动跟拍"])

    def test_expired_internship_cannot_be_approved_or_claimed(self):
        i = self.add(deadline="2000-01-01")
        for op in ("approve", "claim"):
            with self.assertRaisesRegex(ValueError, "截止日期"):
                self.act(i, op, confirmed=True)
        self.assertEqual(crm.application(self.db, i)["status"], "待审批")

    def test_channels(self):
        for channel in ["企业官网", "实习僧", "BOSS直聘", "小红书"]:
            i = self.add(channel=channel)
            a = crm.application(self.db, i)
            self.assertEqual(a["job"], 1)
            self.assertEqual(a["status"], "待审批")
            self.assertEqual(a["analysis"]["resume"], "Agent.pdf")
        self.assertEqual(len(crm.state(self.db)["apps"]), 4)

    def test_dedupe(self):
        i = self.add()
        self.assertEqual(i, self.add())
        b = self.add(company="Ex", channel="实习僧")
        self.assertEqual(crm.application(self.db, b)["job"], 1)
        c = self.add(team="different")
        self.assertNotEqual(crm.application(self.db, c)["job"], 1)
        self.assertIn("疑似重复", str(crm.application(self.db, c)["analysis"]))
        self.act(i, "approve", confirmed=True)
        with self.assertRaises(ValueError):
            self.act(b, "approve", confirmed=True)

    def test_browser(self):
        i = self.add(channel="BOSS直聘")
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="x")
        self.act(i, "approve", confirmed=True)
        self.act(i, "claim", preflight="站内无记录")
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="x")
        with self.assertRaises(ValueError):
            self.act(i, "receipt", proof="", verified=True)
        self.act(i, "receipt", proof="mock-chat-1", verified=True)
        self.assertIn("待发送简历", crm.application(self.db, i)["status"])
        self.act(i, "resume")
        self.assertEqual(crm.application(self.db, i)["status"], "待审批")

    def test_mock_us(self):
        adapters.register("Mock Jobs", ["example.org"], "网申提交", "编号")
        self.addCleanup(adapters.CHANNELS.pop, "Mock Jobs")
        s = crm.read("settings")
        s["active"] = "us"
        crm.write("settings", s)
        i = self.add(channel="Mock Jobs", title="Product Engineer Intern")
        a = crm.application(self.db, i)
        self.assertEqual(a["material"]["attachment"], "Engineer.pdf")
        self.assertIn("Hello", a["material"]["body"])
        self.act(i, "approve", confirmed=True)
        with self.db:
            self.assertTrue(bridge.handoff(self.db, i, "checked")["sha256"])
        self.act(i, "receipt", proof="mock-receipt", verified=True)
        self.assertEqual(crm.application(self.db, i)["status"], "网申已提交")

    def test_forms(self):
        fields = [
            "Full Name",
            "Visa",
            "Work authorization",
            "Why?",
            "Assessment",
            dict(label="Company", step=2, path="work.1.company"),
            "Resume",
        ]
        rows = analysis.map_fields(fields, self.person, "cv.pdf")
        self.assertEqual(
            [r["value"] for r in rows],
            ["Test", "", "", "Approved", "", "Two", "cv.pdf"],
        )
        self.assertTrue(all(r["confirm"] for r in rows))

    def test_batch_rollback(self):
        a = self.add()
        b = self.add(company="Another", blocked=True)
        items = [
            dict(id=i, updated=crm.application(self.db, i)["updated"]) for i in [a, b]
        ]
        with self.assertRaises(ValueError), self.db:
            server.dispatch(self.db, dict(op="batch", items=items, confirmed=True))
        self.assertEqual(crm.application(self.db, a)["status"], "待审批")

    def test_attachment(self):
        i = self.add()
        self.act(i, "approve", confirmed=True)
        (crm.DATA / "resumes/Agent.pdf").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="done")

    def test_revocation(self):
        i = self.add()
        self.act(i, "approve", confirmed=True)
        self.act(i, "edit", body="updated")
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="done")

    def test_restore(self):
        self.add()
        src = Path(server.backup(self.db))
        dest = crm.DATA.parent / "restored"
        server.restore(src, dest)
        self.assertEqual(
            (dest / "candidate.json").read_bytes(),
            (crm.DATA / "candidate.json").read_bytes(),
        )
        self.assertEqual((dest / "resumes/Agent.pdf").read_bytes(), b"%PDF-fixture")
        db = sqlite3.connect(dest / "career.sqlite")
        self.assertEqual(
            db.execute("select count(*) from applications").fetchone()[0], 1
        )
        db.close()
        (src / "candidate.json").write_text("invalid")
        with self.assertRaises(ValueError):
            server.restore(src, dest.parent / "bad")

    def test_mail(self):
        i = self.add(channel="小红书", email="jobs@example.org")
        self.act(i, "approve", confirmed=True)
        self.act(i, "claim", preflight="sent checked")
        m = dict(
            labels=["SENT"],
            to=["jobs@example.org"],
            subject=crm.application(self.db, i)["material"]["subject"],
            id="1234567890abcdef",
            thread_id="1",
            email_ts=crm.now(),
            attachments=[],
        )
        with self.assertRaises(ValueError):
            bridge.verify_mail(self.db, i, m)
        m["attachments"] = [dict(filename="Agent.pdf", size_bytes=12)]
        with self.db:
            bridge.verify_mail(self.db, i, m)
        self.assertEqual(len(crm.history(self.db, "jobs@example.org")), 1)

    def test_extract(self):
        r = adapters.extract(
            "公司：Example\n岗位：AI 产品实习生\n上海 https://xhslink.com/example\nhr@example.org",
            crm.config(),
        )
        self.assertEqual(
            (r["channel"], r["city"], r["company"], r["email"]),
            ("小红书", "上海", "Example", "hr@example.org"),
        )

    def test_constraints(self):
        a = crm.application(
            self.db,
            self.add(jd="仅限2027届 每周6天 视频创作 视频生成", title="视频实习"),
        )
        self.assertEqual(a["analysis"]["resume"], "视频.pdf")
        self.assertIn("冲突", str(a["analysis"]["risks"]))

    def test_preference_does_not_exclude_other_cohorts(self):
        a = crm.application(
            self.db, self.add(jd="统招在校生，27届优先，参与AI产品需求设计")
        )
        self.assertEqual(a["analysis"]["checks"]["毕业届别"], "待确认")
        self.assertIn("届别偏好", str(a["analysis"]["risks"]))

    def test_intent_evidence_and_refresh(self):
        cfg = crm.read("settings")
        c = cfg["profiles"]["cn"]
        c["intent"] = dict(
            tracks=["AI 产品与运营", "AIGC 产品", "硬件与具身产品"],
            companies=["Example"],
            exclude=["产品工程"],
        )
        crm.write("settings", cfg)
        resumes = crm.read("resumes")
        resumes[0]["content"] = "Agent 产品需求调研、团队原型验收和评测"
        crm.write("resumes", resumes)
        jd = "12 月 17 日发布。2028 或 2029 届。参与 Agent 需求调研、原型验收和评测。每周4天，至少3个月。"
        i = self.add(title="AI 产品经理实习", jd=jd)
        a = crm.application(self.db, i)
        r = a["analysis"]
        self.assertFalse(r["match"]["review"])
        self.assertEqual(r["checks"]["毕业届别"], "已满足")
        self.assertEqual(r["checks"]["周期（月）"], "已满足")
        self.assertTrue(
            all(e["resume"] in resumes[0]["content"] for e in r["match"]["evidence"])
        )
        k = self.add(title="AI 研究与产品工程实习生", jd=jd + "后训练实践")
        self.assertLess(crm.application(self.db, k)["analysis"]["score"], 50)
        c["intent"]["tracks"] = ["AIGC 产品"]
        server.dispatch(self.db, dict(op="save", name="settings", value=cfg))
        b = crm.application(self.db, i)
        self.assertIn("意向", b["analysis"]["match"]["review"])
        self.assertEqual(b["material"], a["material"])
        self.assertNotEqual(a["updated"], b["updated"])

    def test_restore_requires_new_approval(self):
        i = self.add()
        self.act(i, "reject")
        self.act(i, "restore")
        self.assertEqual(crm.application(self.db, i)["status"], "待审批")
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="test")
        j = self.add(title="需扫码", verify="核实二维码")
        with self.assertRaises(ValueError):
            self.act(j, "approve", confirmed=True)

    def test_bound_mail_account(self):
        cfg = crm.read("settings")
        cfg["gmail_account"] = "me@example.org"
        crm.write("settings", cfg)
        crm.check_mailbox("Name <me@example.org>")
        for mail in ["", "someone@example.org"]:
            with self.assertRaises(ValueError):
                crm.check_mailbox(mail)

    def test_sync(self):
        item = dict(
            id="a",
            thread_id="t",
            to=["test@example.org"],
            date="today",
            subject="实习",
            files=[],
        )
        for _ in range(2):
            crm.sync(
                self.db,
                [item],
                [
                    dict(
                        id="b",
                        thread_id="t",
                        date="today",
                        from_="x",
                        snippet="简历已收到",
                    )
                ],
            )
        self.assertEqual(len(crm.state(self.db)["mail"]), 1)
        self.assertEqual(crm.state(self.db)["messages"][0]["kind"], "收件回执")

    def test_refuse_hidden_assessment(self):
        i = self.add()
        self.act(i, "edit", form=[dict(label="Personality assessment", source="fake")])
        with self.assertRaises(ValueError):
            self.act(i, "approve", confirmed=True)

    def test_profile_change_invalidates(self):
        i = self.add()
        self.act(i, "approve", confirmed=True)
        crm.write("candidate", dict(self.person, name="Another"))
        with self.assertRaises(ValueError):
            self.act(i, "claim", preflight="checked")

    def test_closed(self):
        i = self.add(jd="此岗位已下线")
        self.assertEqual(crm.application(self.db, i)["status"], "岗位关闭")
        with self.assertRaises(ValueError):
            self.act(i, "approve", confirmed=True)

    def test_inbox(self):
        with self.db:
            i = server.dispatch(
                self.db, dict(op="inbox", text="岗位：Agent 实习生\n城市：上海")
            )
        with self.db:
            server.dispatch(self.db, dict(op="add", job=self.job, inbox=i))
        self.assertEqual(crm.state(self.db)["inbox"][0]["aid"], 1)

    def test_new_external_id(self):
        self.add(external_id="one")
        self.add(external_id="two")
        self.assertEqual(len(crm.state(self.db)["jobs"]), 2)

    def test_no_token(self):
        with self.assertRaises(ValueError):
            self.add(url="https://example.org/a?xsec_token=example")

    def test_resolve(self):
        self.add()
        b = self.add(jd="another JD", channel="实习僧")
        with self.assertRaises(ValueError):
            self.act(b, "approve", confirmed=True)
        self.act(b, "resolve", target=1)
        self.assertEqual(len(crm.state(self.db)["jobs"]), 1)
        self.assertEqual(crm.application(self.db, b)["job"], 1)

    def test_poster_heading(self):
        j = adapters.extract(
            "WE ARE HIRING•LONG-TERM INTERNSHIP\n05 AI 研究与产品工程实习生\n上海线下或远程",
            crm.config(),
        )
        self.assertEqual(j["title"], "AI 研究与产品工程实习生")

    def test_rehearsal_read_only_all_channels(self):
        for channel in ("BOSS直聘", "实习僧", "小红书", "企业官网"):
            i = self.add(
                channel=channel,
                email="hr@example.org" if channel in ("小红书", "企业官网") else "",
            )
            changes = self.db.total_changes
            report = server.dispatch(self.db, dict(op="preview", id=i))
            self.assertEqual(report["mode"], "仅演练")
            self.assertEqual(self.db.total_changes, changes)
            self.assertEqual(crm.application(self.db, i)["status"], "待审批")

    def test_ego_cli_output_streams(self):
        import ego
        import subprocess

        for streams in [("CAREER_READY", ""), ("", "CAREER_READY")]:
            with (
                patch.object(ego, "executable", return_value="ego-browser"),
                patch.object(
                    ego.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess([], 0, *streams),
                ),
            ):
                self.assertEqual(ego.doctor(), "已连接")

    def test_ats_sensitive_questions(self):
        labels = ["Are you Hispanic/Latino?", "Pronouns", "Full Legal Name*"]
        fields = analysis.map_fields(
            labels, {"answers": dict.fromkeys(labels, "x")}, ""
        )
        self.assertTrue(
            all(not f["value"] and f["source"] == "本人逐次确认" for f in fields)
        )

    def test_rednote_readonly(self):
        import ego

        path = "/explore/" + "a" * 24
        url = "https://www.xiaohongshu.com" + path
        i = self.add(channel="小红书", url=url, email="hr@example.org")
        obs = dict(origin="https://www.rednote.com", path=path)
        for text, expected in [
            ("", "未读到笔记正文"),
            ("查看配图", "岗位需看图核对"),
            ("Agent 实习 hr@other.example", "邮箱需看图核对"),
            ("Agent 实习 hr@example.org", "笔记正文含岗位和目标邮箱"),
            ("Agent 实习 已招满", "岗位关闭"),
        ]:
            with patch.object(
                ego,
                "run",
                side_effect=["CAREER_PAGE:" + crm.dump(dict(obs, text=text)), ""],
            ) as call:
                before = self.db.total_changes
                result = self.act(i, "inspect")
                self.assertIn(expected, str(result["checks"]))
                self.assertNotIn("hr@example.org", call.call_args_list[0].args[0])
                self.assertEqual(before, self.db.total_changes)
                self.assertTrue(any("逐图" in t for t in result["todo"]))

    def test_rednote_boundaries(self):
        import ego

        path = "/explore/" + "a" * 24
        url = "https://www.xiaohongshu.com" + path
        job = dict(channel="小红书", url=url)
        with patch.object(ego, "run") as call:
            for bad in [
                url + "?pcm=test",
                url + "?xsec_token=test",
                url + "#test",
                url + "/other",
                url.replace("www.", "evil."),
                url.replace("explore", "user"),
            ]:
                with self.assertRaises(ValueError):
                    ego.inspect(dict(job, url=bad))
            call.assert_not_called()
        for origin, final in [
            ("https://www.rednote.com", path[:-1] + "b"),
            ("https://www.rednote.com.invalid", path),
        ]:
            with patch.object(
                ego,
                "run",
                side_effect=[
                    "CAREER_PAGE:" + crm.dump(dict(origin=origin, path=final)),
                    "",
                ],
            ):
                with self.assertRaisesRegex(ValueError, "跳转"):
                    ego.inspect(job)

    def test_ego_page_handoff(self):
        import ego

        j = dict(channel="实习僧", url="https://www.shixiseng.com/intern/inn_example")
        with patch.object(
            ego, "run", return_value='CAREER_PAGE:{"manual":true}'
        ) as execute:
            with self.assertRaisesRegex(ValueError, "本人登录"):
                ego.inspect(j)
            self.assertEqual(execute.call_count, 1)
        with patch.object(ego, "run") as execute:
            for url in [
                "https://www.shixiseng.com/submit",
                "https://www.shixiseng.com/intern/inn_job?token=foo",
                "https://untrusted.invalid/intern/inn_job",
                "file:///tmp/intern/inn_job",
            ]:
                with self.assertRaises(ValueError):
                    ego.inspect(dict(j, url=url))
            execute.assert_not_called()

    def test_mail_and_followup_sort_by_event_time(self):
        i = self.add()
        for day, zone in [("03", "+08:00"), ("01", "+00:00"), ("02", "+00:00")]:
            stamp = "2026-12-" + day + "T11:00:00" + zone
            crm.sync(
                self.db,
                [
                    dict(
                        id=day,
                        thread_id=day,
                        to=["hr@example.org"],
                        date=stamp,
                        subject="学校+到岗",
                        role="产品实习",
                        files=[],
                    )
                ],
                [
                    dict(
                        id=day,
                        thread_id=day,
                        date=stamp,
                        from_="hr@example.org",
                        snippet="已收到",
                    )
                ],
            )
            self.db.execute(
                "insert into interviews(aid,at,detail) values(?,?,?)", (i, stamp, day)
            )
            self.db.execute(
                "insert into feedback(aid,at,kind,content) values(?,?,?,?)",
                (i, stamp, "反馈", day),
            )
        state = crm.state(self.db)
        for key in ("mail", "messages", "feedback", "interviews"):
            self.assertEqual([a["at"][8:10] for a in state[key]], ["03", "02", "01"])
        self.assertEqual(state["mail"][0]["role"], "产品实习")

    def test_xhs_not_found_is_not_a_login(self):
        import ego

        j = dict(
            channel="小红书", url="https://www.xiaohongshu.com/explore/" + "b" * 24
        )
        with patch.object(
            ego,
            "run",
            side_effect=[
                'CAREER_PAGE:{"origin":"https://www.rednote.com","unavailable":true}',
                "",
            ],
        ) as run:
            with self.assertRaisesRegex(ValueError, "二维码"):
                ego.inspect(j)
            self.assertIn("finish", run.call_args_list[1].args[0])

    def test_reuse_login_by_channel(self):
        import ego, re

        names = []
        for id in ("one", "two"):
            i = self.add(
                channel="实习僧", url="https://www.shixiseng.com/intern/inn_" + id
            )
            with (
                patch.object(
                    ego, "run", return_value='CAREER_PAGE:{"manual":true}'
                ) as call,
                patch.object(ego.subprocess, "run"),
            ):
                result = self.act(i, "inspect")
                self.assertTrue(result["manual"])
                names.append(
                    re.search("Career Desk [a-f0-9]+", call.call_args.args[0])[0]
                )
                self.assertNotIn("&& true", call.call_args.args[0])
        self.assertEqual(names[0], names[1])

    def test_ego_snapshot(self):
        import ego

        j = dict(channel="实习僧", url="https://www.shixiseng.com/intern/inn_example")
        i = self.add(**j)
        obs = dict(
            origin="https://www.shixiseng.com",
            path="/intern/inn_example",
            text=self.job["title"] + " 当前职位已下线 投个简历",
            fields=[{"label": "搜索职位"}],
        )
        with patch.object(
            ego, "run", side_effect=["CAREER_PAGE:" + crm.dump(obs), ""]
        ) as run:
            report = server.dispatch(
                self.db,
                dict(
                    op="inspect", id=i, updated=crm.application(self.db, i)["updated"]
                ),
            )
            self.assertIn("岗位关闭", str(report))
            self.assertEqual(report["form"], [])
            self.assertNotIn("Agent.pdf", run.call_args_list[0].args[0])
            self.assertIn("task.finish", run.call_args_list[1].args[0])

    def test_site_receipt(self):
        import rehearsal

        i = self.add(channel="BOSS直聘", contact="Example HR")
        self.act(i, "approve", confirmed=True)
        self.act(i, "claim", preflight="checked")
        r = dict(
            self.job,
            contact="Example HR",
            action="打招呼",
            result="消息已送达",
            at=crm.now(),
            proof="fixture-123",
            account_checked=True,
        )
        for bad in [
            dict(r, contact="another"),
            dict(r, result="已投递"),
            dict(r, account_checked=False),
            dict(r, at="2000-01-01T00:00:00Z"),
        ]:
            with self.assertRaises(ValueError):
                rehearsal.verify_site(self.db, i, bad)
        with self.db:
            rehearsal.verify_site(self.db, i, r)
        with self.assertRaises(ValueError):
            rehearsal.verify_site(self.db, i, r)
        self.assertIn("待发送简历", crm.application(self.db, i)["status"])

    def test_ats_required_and_sensitive(self):
        self.person["answers"]["Portfolio Password*"] = "do not reuse"
        rows = analysis.map_fields(
            [
                "Full Name*",
                "Resume/CV*",
                "Portfolio Password*",
                "Will you require sponsorship?*",
            ],
            self.person,
            "cv.pdf",
        )
        self.assertEqual([r["value"] for r in rows], ["Test", "cv.pdf", "", ""])
        self.assertTrue(all(r["required"] for r in rows))
