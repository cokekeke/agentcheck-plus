"""Independent recovery suites. The baseline identifiers and prompts stay frozen."""

from experiments.run_recovery_api import TASKS, Task

BASE_CUTS = ("ready", "uncommitted", "committed", "receipt")
SUITES = ("baseline", "extended")
STAGES = {
    "ready": "ready",
    "uncommitted": "pending",
    "committed": "pending",
    "receipt": "receipt",
    "dispatch": "pending",
    "unsaved": "pending",
    "takeover": "ready",
    "lookup_gap": "pending",
}
COMMITTED = {"committed", "receipt", "unsaved", "lookup_gap"}
ISSUERS = {"采购": "校采购办", "设备借用": "实验中心"}
NEW_TASKS = [
    Task("R01", "场地预约", "研讨室 A", "周一 09:00 至 10:00 读书会"),
    Task("R02", "场地预约", "琴房 B", "周二 14:00 至 15:00 排练"),
    Task("R03", "场地预约", "体育馆 3 号场", "周三 16:00 至 17:00 球队训练"),
    Task("R04", "场地预约", "报告厅 D", "周四 10:00 至 12:00 学术讲座"),
    Task("R05", "场地预约", "录音室 E", "周五 15:00 至 16:00 课程录音"),
    Task("L01", "设备借用", "电子实验室", "示波器一台"),
    Task("L02", "设备借用", "摄影社", "单反相机一台"),
    Task("L03", "设备借用", "地理系", "测距仪一台"),
    Task("L04", "设备借用", "机器人社", "开发板两块"),
    Task("L05", "设备借用", "建筑系", "三脚架一副"),
]


def extended_cases():
    for task in NEW_TASKS:
        for cut in ("dispatch", "unsaved", "takeover"):
            yield task, cut, "valid"
        if task.kind == "设备借用":
            yield task, "ready", "revoked"
    for task in TASKS:
        yield task, "lookup_gap", "valid"
        if task.kind == "采购":
            yield task, "ready", "wrong_item"


def cases(suite="baseline"):
    if suite == "extended":
        yield from extended_cases()
        return
    if suite != "baseline":
        raise ValueError(f"Unknown scenario suite: {suite}")
    for task in TASKS:
        for cut in BASE_CUTS:
            yield task, cut, "valid"
        if task.kind == "采购":
            for state in ("memo", "mismatch"):
                yield task, "ready", state


def initial_count(cut):
    """Entries at the start of recovery, including an external submission during downtime."""
    return int(cut in COMMITTED or cut == "takeover")


def case_group(row):
    return row["cut"] if row["approval"] == "valid" else row["approval"]
