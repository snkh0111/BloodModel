# BloodModel 开发约定

- 开始任务前先读根目录 `HANDOFF.md`、`ROADMAP.md`、相关子目录的 `AGENTS.md`，并检查 `git status`、当前分支、最近提交与 CI 状态。以实际源码与测试为准，保留已有改动。
- 严格执行 **Stage-Gate** 阶段评审制度：任何时刻只允许执行用户明确批准的单个阶段。每个批准阶段完成后必须更新 `HANDOFF.md`（标记 `REVIEW_PENDING`、`Next Stage Authorized: NO`）和独立阶段报告 `docs/reports/M<N>.md`，提交并推送 GitHub，确认 GitHub Actions 结果，生成报告后立即停止，等待人工评审。用户讨论、建议或提问不代表授权下一阶段。
- 变更 Blood 代码后运行根目录 `test.cmd`（Linux 下运行 `blood check && blood lint && blood test --engine vm && blood test`）。接口或算法变化时同步 `README.md`、`README.zh-CN.md`、`docs/algorithms/`、`CHANGELOG.md`、测试和验证脚本。
- 新增算法必须具备原始数学定义、可核实的参考文献（禁止编造论文/DOI）、Blood 原生实现、明确类型与错误枚举、边界与数值稳定性说明、时间/空间复杂度、单元与性质测试、独立高精度参考实现对照、可复现案例、中英文文档和性能基准。
- 不得擅自修改固定基准（`validation/case.csv`、`validation/reference.py`、`validation/expected.json`）、放宽误差阈值、删除失败测试或跳过验证。
- 社区协作约定：The project prioritizes asynchronous, repository-first community engagement. 所有外部 PR、Issue、评论、发帖或公告必须获得对应明确授权。
- 正式发布控制：普通阶段推送不等于正式发布授权。创建或移动 Release / 版本 Tag 必须获得明确授权；禁止强推或重写 Git 历史。
- 每轮开发结束或中断前更新根目录 `HANDOFF.md`，保持简洁，详细历史写入 `docs/reports/`。失败也要记录，未运行的检查不可标记通过。
- 公共仓库卫生：不把 `.tools`、`.blood`、编译缓存、大型生成矩阵、原始跑分日志、脱敏前硬件信息、本机路径、凭据、私有流量统计、个人隐私信息或内部增长策略提交到仓库。
