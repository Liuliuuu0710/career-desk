"""Initialize an empty local workspace. Never populate it with sample identities."""

import crm


def initialize():
    root = crm.DATA
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("resumes", "inbox"):
        (root / name).mkdir(mode=0o700, exist_ok=True)
    keys = ("candidate", "companies", "resumes", "settings")
    present = [(root / (key + ".json")).exists() for key in keys]
    if all(present):
        return
    if any(present) or (root / "career.sqlite").exists():
        raise ValueError("工作区文件不完整，请从备份恢复。现有资料未覆盖。")
    cfg = dict(
        market="CN",
        lang="zh",
        cities=["上海", "北京", "深圳", "杭州", "广州"],
        types=["实习", "intern"],
        keywords=["AI产品", "用户研究", "产品运营", "Agent", "AIGC", "硬件"],
        weights=[30, 35, 10, 10, 10, 5],
        aliases={},
        intent=dict(
            tracks=["AI 产品与运营", "硬件与具身产品", "AIGC 产品"],
            companies=[],
            exclude=[],
        ),
    )
    crm.write(
        "settings",
        dict(
            active="中国 AI 实习",
            profiles={"中国 AI 实习": cfg},
            browser="ego lite",
            email="Gmail MCP",
        ),
    )
    crm.write(
        "candidate",
        dict(
            name="",
            school="",
            degree="",
            graduation="",
            major="",
            email="",
            intro="",
            start="",
            days=0,
            months=0,
            skills=[],
            facts=[],
            assets=[],
            answers={},
            projects=[],
            work=[],
            education=[],
        ),
    )
    crm.write("resumes", [])
    crm.write("companies", [])


def setup(x):
    person = crm.read("candidate")
    crm.require(not person["name"], "已有档案，请在个人档案中修改")
    for key in (
        "name",
        "school",
        "major",
        "degree",
        "graduation",
        "start",
        "intro",
        "email",
    ):
        person[key] = x.get(key, "").strip()
        crm.require(person[key], "请完整填写档案")
    import re

    crm.require(re.fullmatch(crm.EMAIL, person["email"]), "请检查邮箱")
    crm.require(
        re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", person["graduation"]),
        "毕业时间请用 年-月 格式",
    )
    for key, limit in (("days", 7), ("months", 36)):
        value = str(x.get(key, ""))
        crm.require(
            value.isdigit() and 1 <= int(value) <= limit, "请核对出勤天数和实习月数"
        )
        person[key] = int(value)
    tags = [s.strip() for s in re.split("[，,、]", x.get("skills", "")) if s.strip()]
    summary = x.get("summary", "").strip()
    crm.require(tags and summary, "请补充技能和项目经历")
    person.update(
        skills=tags, projects=[dict(name="代表经历", summary=summary, tags=tags)]
    )
    crm.write("candidate", person)
