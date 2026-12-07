# 本地验证 · 2026-12-07

基于 `a13057ef5ede780185ec7c192ea45520f706d62e`，分支 `codex/restore-control-and-persistent-skills`。

- Python 3.12.16 / Windows：59 项测试通过（原有 37 项，新增 22 项）。
- Node.js：`node --check pet_server/web/app.js` 通过。
- C++：`g++ -std=c++11 -Wall -Wextra -Werror -Ibridge/include tests/protocol_test.cpp` 编译并运行通过。
- `git diff --check` 通过。
- Edge / Playwright，本机 dry-run 服务：连接 → 接管 → 起飞 → 保存 → 执行两次点头 → 降落 → 确认交还 → 再次接管 → 关闭页面触发心跳超时；全部通过，页面运行异常为 0。

新增测试验证技能重启持久化、失败写入保留旧文件、拒绝任意代码及起降步骤、严格语音句式、控制权隔离、断线锁定与重连不解锁、降落和停控打断序列，以及真实语音客户端到 HTTP 服务的接口契约。

测试未打开真实串口，没有连接或控制实体无人机。接口契约测试通过模拟传输和返回的真实模式标志验证协议；不构成松果 CAM 多媒体部署、云端识别准确率或飞行效果的验收。新版本需在相应设备继续验证。
