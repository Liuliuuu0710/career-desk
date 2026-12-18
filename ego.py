"""Read-only ego lite adapter. Only the job URL crosses the runtime boundary."""

import json
import re
import shutil
import subprocess
import hashlib
import threading
import sys
from pathlib import Path
from urllib.parse import urlsplit


def executable():
    path = Path.home() / ".local/bin/ego-browser"
    return str(path) if path.is_file() else shutil.which("ego-browser")


def run(source, *, timeout=55):
    if not executable():
        raise ValueError("未检测到 ego-browser")
    try:
        result = subprocess.run(
            [executable(), "nodejs"],
            input=source,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("ego 响应超时，未确认页面状态，请在当前窗口核对") from None
    output = result.stdout + "\n" + result.stderr
    if "complete the onboarding" in output.lower():
        raise ValueError("请本人完成 ego lite 首次设置")
    if (
        result.returncode
        and re.search(r"timed out|timeout", output, re.I)
        and "EGO_USER_TAKEOVER" not in output
    ):
        raise ValueError("招聘页正文未在时限内加载，请稍后复核。没有更改投递状态。")
    if result.returncode or "EGO_USER_TAKEOVER" in output:
        raise ValueError("ego 未完成操作，请检查浏览器控制权与登录状态")
    return output


def doctor():
    if not executable():
        return "未安装"
    try:
        return (
            "已连接"
            if "CAREER_READY" in run('console.log("CAREER_READY")')
            else "未连接"
        )
    except ValueError as exc:
        return str(exc)
    except (OSError, subprocess.TimeoutExpired):
        return "连接超时或 CLI 不可用"


XHS_HOSTS = ("www.xiaohongshu.com", "www.rednote.com")


class LoginRequired(ValueError):
    pass


_busy = threading.Lock()


def inspect(job, resume=False):
    if not _busy.acquire(blocking=False):
        raise ValueError("另一个岗位正在核对，请稍后再试")
    try:
        return _inspect(job, resume)
    finally:
        _busy.release()


def _inspect(job, resume):
    if job.get("blocked") or job.get("closed"):
        raise ValueError("来源受限或已关闭，仅支持本地演练")
    url = job["url"]
    u = urlsplit(url)
    if job["channel"] == "小红书":
        if u.hostname not in XHS_HOSTS or u.query:
            raise ValueError("请使用小红书或 rednote 的无参数笔记详情链接")
    allowed = {
        "小红书": XHS_HOSTS,
        "BOSS直聘": ["www.zhipin.com", "m.zhipin.com", "zhipin.com"],
        "实习僧": ["www.shixiseng.com", "shixiseng.com"],
        "企业官网": [
            "job-boards.greenhouse.io",
            "jobs.lever.co",
            "jobs.ashbyhq.com",
        ],
    }
    patterns = {
        "xiaohongshu.com": r"/explore/[0-9a-f]{24}/?",
        "rednote.com": r"/explore/[0-9a-f]{24}/?",
        "zhipin.com": r"/job_detail/[\w~-]+\.html",
        "shixiseng.com": r"/intern/inn_[\w-]+",
        "job-boards.greenhouse.io": r"/[\w-]+/jobs/\d+",
        "jobs.lever.co": r"/[\w-]+/[a-f0-9-]{36}(/apply)?",
        "jobs.ashbyhq.com": r"/[\w-]+/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}/?",
    }
    from discovery import employer

    official = job["channel"] == "企业官网" and employer(url)
    if official:
        allowed["企业官网"].append(u.hostname)
    path_ok = any(
        (u.hostname == domain or (u.hostname or "").endswith("." + domain))
        and re.fullmatch(pattern, u.path)
        for domain, pattern in patterns.items()
    )
    if not official and (
        not path_ok
        or not re.fullmatch(r"(?:pcm=[\w-]+|gh_jid=\d+|postId=\d+)?", u.query)
    ):
        raise ValueError("仅允许已核实的职位详情路径和公开参数")
    if (
        u.scheme != "https"
        or u.hostname not in allowed.get(job["channel"], [])
        or u.username
        or u.password
        or u.port
        or (u.fragment and not official)
    ):
        raise ValueError("该来源请通过授权会话核读，浏览器仅打开支持的 HTTPS 职位页")
    name = json.dumps(
        "Career Desk "
        + hashlib.sha256(
            (job["channel"] if job["channel"] != "企业官网" else u.hostname).encode()
        ).hexdigest()[:16]
    )
    script = (
        Path(__file__)
        .with_name("inspect.js")
        .read_text()
        .replace("TASK_NAME", name)
        .replace("RESUME_LOGIN", json.dumps(resume))
        .replace("JOB_URL", json.dumps(url))
    )
    raw = run(script)
    line = next((s for s in raw.splitlines() if s.startswith("CAREER_PAGE:")), None)
    if not line:
        raise ValueError("未收到可核验页面，请检查 ego 窗口")
    obs = json.loads(line.split(":", 1)[1])
    if obs.get("manual"):
        if sys.platform == "darwin" and Path("/Applications/ego lite.app").exists():
            subprocess.run(
                ["/usr/bin/open", "-a", "ego lite"], capture_output=True, timeout=6
            )
        raise LoginRequired("请本人登录或完成验证，再回到这里继续核对")
    run("const task=await useTaskSpace(" + name + "); await task.finish({keep:[]})")
    origins = {"https://" + u.netloc}
    if job["channel"] == "小红书":
        origins.add("https://www.rednote.com")
    if (
        job["channel"] == "小红书"
        and obs.get("origin") in origins
        and obs.get("unavailable")
    ):
        raise ValueError(
            "网页版暂时看不到这篇笔记。请用小红书 App 扫描原页二维码，或把截图放入收件箱。岗位状态未确认。"
        )
    if obs.get("origin") not in origins or obs.get("path", "").rstrip(
        "/"
    ) != u.path.rstrip("/"):
        raise ValueError("页面跳转，需人工核验最终地址")
    return obs


if __name__ == "__main__":
    print(doctor())
