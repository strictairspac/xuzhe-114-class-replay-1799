PROFILE = {
    "title": "枫脉网课·答疑回放复习片单",
    "summary": "枫脉网课三位助教每天把答疑录屏切成可回看的小节。按观看量推荐会重复覆盖同一难点，且有人还未完成前置单元，已更正的讲解也容易留在片单里。服务在学员可用时长内安排不重叠且覆盖不同难点的回放。",
    "direction": "回放精排重排、前置课程和时长多样性",
    "object": "答疑录屏中带前置章节和修订号的教学切片",
    "outcome": "学员时间预算内含主题覆盖、回放时码与更正出处的复习片单",
    "workflow": [
        "08:30 助教把第 11 场答疑拆成三个时码段并先进草稿。",
        "09:10 学员按 pivot filter 检索，选择 6 分钟和已完成单元。",
        "09:12 查看片单，总时长不超所剩时间，同讲题拆出的重叠段只保留一个。",
        "10:05 助教发现 RV-310 的屏幕演示少选一列，登记讲义页码并暂停推荐。",
        "10:15 发布更正录屏后补入新时码与修订，避免恢复旧链接。",
        "10:30 学员按当前片单完成回看，后续推荐避开同版已看段。",
    ],
}

RECORDS = [
    {"id": "RV-310", "kind": "segment", "title": "Filter a sparse pivot", "keywords": ["pivot", "filter", "missing rows"],
     "video": "W11", "start": 20, "end": 125, "topic": "filter", "requires": ["sheets-basics"],
     "revision": 1, "day": 22, "state": "approved", "quality": 9},
    {"id": "RV-312", "kind": "segment", "title": "Filter the pivot with blanks", "keywords": ["pivot", "filter", "blanks"],
     "video": "W11", "start": 80, "end": 165, "topic": "filter", "requires": ["sheets-basics"],
     "revision": 1, "day": 21, "state": "approved", "quality": 7},
    {"id": "RV-327", "kind": "segment", "title": "Name the pivot totals range", "keywords": ["pivot", "totals"],
     "video": "W11", "start": 190, "end": 270, "topic": "total", "requires": ["sheets-basics"],
     "revision": 1, "day": 21, "state": "approved", "quality": 8},
    {"id": "RV-341", "kind": "segment", "title": "Dashboard filter controls", "keywords": ["pivot", "filter", "linked controls"],
     "video": "W12", "start": 0, "end": 145, "topic": "dashboard", "requires": ["dashboards"],
     "revision": 2, "day": 24, "state": "approved", "quality": 10},
    {"id": "RV-346", "kind": "segment", "title": "Audit a pivot membership formula", "keywords": ["pivot", "membership"],
     "video": "W12", "start": 160, "end": 220, "topic": "audit", "requires": ["sheets-basics"],
     "revision": 1, "day": 18, "state": "approved", "quality": 6},
    {"id": "RV-353", "kind": "segment", "title": "Sort import headings", "keywords": ["headings", "sort"],
     "video": "W13", "start": 80, "end": 148, "topic": "import", "requires": [],
     "revision": 1, "day": 26, "state": "approved", "quality": 8},
]
POLICY = {"as_of": 30, "topic_max": 1, "topic_bonus": 5, "fresh_days": 12, "candidate_cap": 16,
          "modules": ["sheets-basics", "dashboards", "formulas"]}
OTHER_POLICY = {**POLICY, "topic_bonus": 8, "topic_max": 2}
SLATE = {"text": "pivot filter", "budget_seconds": 360, "completed_modules": ["sheets-basics"], "day": 30}
DEMOS = [
    (SLATE, "RV-310"),
    ({**SLATE, "budget_seconds": 100}, "RV-312"),
    ({**SLATE, "completed_modules": []}, None),
    ({**SLATE, "text": "headings", "completed_modules": []}, "RV-353"),
    ({**SLATE, "text": "membership"}, "RV-346"),
]
COMMANDS = {
    "flag_correction": "保存助教对错段的更正出处，立即从复习片单下架。",
    "publish_recut": "为已标记的讲解发布新回放地址、时码和更正标签。",
    "record_viewing": "用当前片段修订号和完成度记录学员回看，关闭同版重复推荐。",
}
VIEWER_COMMANDS = {"record_viewing"}
PUBLISHER_COMMANDS = {"flag_correction", "publish_recut"}
