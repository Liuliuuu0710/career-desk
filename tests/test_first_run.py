import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import crm, server, first_run


class FirstRun(unittest.TestCase):
    def test_recruitment_directory_preserves_edits(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(crm, "DATA", Path(tmp)):
            first_run.initialize()
            entries = crm.read("companies")
            self.assertEqual(entries, [])
            crm.write("companies", [{"name": "Example"}])
            first_run.initialize()
            self.assertEqual(crm.read("companies"), [{"name": "Example"}])

    def test_clean_boot_and_upgrade(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(crm, "DATA", Path(tmp) / "workspace"),
        ):
            first_run.initialize()
            self.assertFalse(crm.read("candidate")["name"])
            with closing(crm.connect()) as db:
                db.executescript((crm.ROOT / "schema.sql").read_text())
                db.execute(
                    "insert into mail values('1','1','2026-01-01','hr@example.org','PM','[]','已发送')"
                )
                db.commit()
                crm.init(db)
                crm.init(db)
                self.assertEqual(len(list(crm.DATA.glob("pre-v2-*.sqlite"))), 1)
                self.assertEqual(len(crm.state(db)["mail"]), 1)
                x = dict(
                    name="Test",
                    email="test@example.org",
                    major="HCI",
                    school="Example",
                    degree="硕士",
                    graduation="2028-05",
                    start="可到岗",
                    days="4",
                    months="5",
                    intro="产品",
                    skills="Agent,产品",
                    summary="参与产品原型",
                )
                server.dispatch(db, dict(x, op="setup"))
                first_run.initialize()
                self.assertEqual(crm.read("candidate")["name"], "Test")
                with self.assertRaises(ValueError):
                    first_run.setup(x)
                i = crm.add(
                    db,
                    dict(
                        title="AI 产品实习",
                        company="Example",
                        channel="企业官网",
                        jd="负责 Agent 交互原型、需求调研与产品设计",
                    ),
                )
                self.assertTrue(crm.application(db, i)["analysis"]["match"]["review"])
