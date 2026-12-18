"""Local interface for a user-authorized Codex session. Never sends anything."""

import argparse
import json
import sys
from contextlib import closing
from email.utils import parseaddr

import crm
import ego
import rehearsal


def handoff(db, aid, preflight):
    a = crm.application(db, aid)
    crm.decision(
        db, dict(op="claim", id=aid, updated=a["updated"], preflight=preflight)
    )
    m = a["material"]
    j = a["payload"]
    return dict(
        id=aid,
        action=m["action"],
        company=a["company"],
        title=a["title"],
        contact=j["contact"],
        source=j["url"],
        target=j.get("email") if m["action"] == "邮件投递" else j["url"],
        subject=m["subject"],
        body=m["body"],
        form=m["form"],
        attachment=str(crm.DATA / "resumes" / m["attachment"])
        if m["attachment"]
        else None,
        sha256=crm.check_file(m["attachment"]),
    )


def verify_mail(db, aid, message):
    a = crm.application(db, aid)
    m = a["material"]
    crm.check_mailbox(message.get("from_"))
    crm.require(a["status"] == "待核验" and m["action"] == "邮件投递", "非待核验邮件")
    crm.require(
        "SENT" in message["labels"] and "DRAFT" not in message["labels"], "未证实已发送"
    )
    crm.require(
        [parseaddr(t)[1].lower() for t in message["to"]]
        == [a["payload"]["email"].lower()]
        and not message.get("cc")
        and not message.get("bcc"),
        "收件人不符",
    )
    crm.require(message["subject"] == m["subject"], "主题不符")
    stamp = crm.datetime.fromisoformat(message["email_ts"].replace("Z", "+00:00"))
    crm.require(
        stamp.timestamp() >= crm.datetime.fromisoformat(a["updated"]).timestamp() - 1,
        "旧邮件",
    )
    filename = m["attachment"]
    digest = crm.check_file(filename)
    saved = db.execute(
        "select digest from approvals where aid=? order by rowid desc", (aid,)
    ).fetchone()
    crm.require(digest and saved["digest"] == crm.snapshot(a), "审批快照已变")
    size = (crm.DATA / "resumes" / filename).stat().st_size
    crm.require(
        [(f["filename"], f.get("size_bytes")) for f in message["attachments"]]
        == [(filename, size)],
        "附件名称、大小或数量不符",
    )
    crm.decision(
        db,
        dict(
            op="receipt",
            id=aid,
            updated=a["updated"],
            verified=True,
            proof=message["id"],
        ),
    )
    crm.sync(
        db,
        [
            dict(
                id=message["id"],
                thread_id=message["thread_id"],
                date=message["email_ts"],
                to=message["to"],
                subject=m["subject"],
                files=[[filename, size]],
            )
        ],
        [],
    )
    return message["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "preview",
            "inspect",
            "verify-site",
            "queue",
            "inbox",
            "add",
            "claim",
            "verify-mail",
            "sync",
        ],
    )
    parser.add_argument("id", nargs="?", type=int)
    parser.add_argument("--preflight")
    args = parser.parse_args()
    with closing(crm.connect()) as db, db:
        if args.command in ("preview", "inspect"):
            observation = (
                ego.inspect(crm.application(db, args.id)["payload"])
                if args.command == "inspect"
                else None
            )
            print(crm.dump(rehearsal.preview(db, args.id, observation)))
            return
        db.execute("begin immediate")
        if args.command == "verify-site":
            out = rehearsal.verify_site(db, args.id, json.load(sys.stdin))
        if args.command == "queue":
            out = crm.rows(db, "select id,status,updated from applications")
        if args.command == "inbox":
            out = crm.rows(db, "select * from inbox where aid is null")
        if args.command == "add":
            out = crm.add(db, json.load(sys.stdin))
            if args.id:
                db.execute("update inbox set aid=? where id=?", (out, args.id))
        if args.command == "claim":
            out = handoff(db, args.id, args.preflight or "")
        if args.command == "verify-mail":
            out = verify_mail(db, args.id, json.load(sys.stdin))
        if args.command == "sync":
            data = json.load(sys.stdin)
            crm.check_mailbox(data.get("account"))
            crm.sync(db, data.get("sent", []), data.get("replies", []))
            if data.get("complete") and data.get("since") and data.get("account"):
                db.execute(
                    "insert or replace into mail_checks values(?,?,?,?)",
                    (data["account"], crm.now(), data["since"], int(data["scanned"])),
                )
            out = "ok"
    print(crm.dump(out))


if __name__ == "__main__":
    main()
