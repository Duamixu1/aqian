# 阿钳 · 给 AI 一个会飞的身体

PineaCam（松果 CAM）负责音视频交互，电脑上的 Python 服务验证并执行指令，Cardputer 通过 ESP-NOW 控制 StampFly。

```text
语音 / 摄像头 → MiniCPM-o 解释 → 严格口令校验 → 本地 HTTP 服务
网页手动控制 ────────────────────────────┘
本地服务 → 动作互斥 / 心跳 / 技能存储 → USB Cardputer → ESP-NOW → StampFly
```

当前语音实现使用 MiniCPM-o 4.5。项目愿景中的 OpenClaw 大脑、OpenClaw Skill 注册和调用尚未在此仓库接入。下文的“技能”指本地保存的受限动作序列，不会生成或运行模型返回的代码。

## 当前可用功能

- 起飞、降落、转圈、点头、左右短移、摇杆回中、紧急停控。一次执行一个动作；地面禁用运动，不会为运动口令自动补起飞。
- 语音只接受独立短口令，并将模型的 `heard` 文本与动作标签匹配；否定、引用和假设不通过文本关卡。`heard` 来自模型解释，不能替代独立语音转录，也不能保证不误听。
- 授权一次、15 秒内使用一次的云端手势起降；需要展示手势并说“看看手势”。未实现本地逐帧手部检测。
- 网页状态页、最近事件、语音对话文本、手动接管和交还语音。接管绑定当前页面会话，其他页面及普通语音运动无法抢占；降落与紧急停控仍可请求。
- 服务端语音心跳接口与 `voice_live.py` 的协议对齐。真实语音客户端要求 `--voice-watchdog`；手动页面始终有 3 秒心跳保护。心跳超时或紧急停控会锁定，重连不能自动解锁。
- 命名、保存和执行动作技能。最多 50 个技能，每个 1～8 步，仅允许 `spin/nod/left/right/hover`，执行前按当前参数检查总运动预算不超过 20 秒。组合动作可以被降落、回中和停控打断，打断后不恢复剩余步骤。
- Windows 和 macOS/Linux 终端键盘控制。

`flying`、`busy` 和 accepted 状态都来自已发送的指令，**不是飞行遥测或完成确认**。没有高度、电量、位置闭环或自主跟随。`hover` 只是摇杆回中，不能保证位置不漂移。

## 本机模拟演示

要求 Python 3.9+，模拟模式和测试只用标准库。真实串口才需要 `python -m pip install -r requirements.txt`。

PowerShell：

```powershell
$env:PET_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m pet_server.server --dry-run --voice-watchdog
```

macOS/Linux：

```sh
export PET_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -m pet_server.server --dry-run --voice-watchdog
```

打开 `http://127.0.0.1:8765/`，填入 `PET_TOKEN` 的值并连接。令牌只保存在页面内存。点击“手动接管”，再点击“起飞”；网页显示“模拟模式”时不会向硬件发包。也可以运行 `python -m pet_server.keys --dry-run` 测试终端按键。

网页接管期间保持页面连接，不要刷新或关闭标签页；页面每 800ms 发起轮询，心跳超时 3 秒触发停控锁定。语音连接中断不会撤销有效的网页接管。交还语音需要指令状态已降落、动作结束、操作者确认实物落地；之后仍须新的语音心跳。

## 记住与调用动作

网页输入动作名“得意一下”、顺序“转圈，点头，点头”，点击保存。保存只写文件，不会起飞或执行。

语音端也支持两种严格句式：

```text
记住动作得意一下：转圈，点头，点头
执行动作得意一下
```

语音教学只支持白名单动作，不接受“开心时自动飞”等开放条件规则。模型应忠实输出 `[heard:原话]` 和 `[action:none]`，本地解析器决定是否保存/调用。模型不能直接指定任意代码。已有同名动作不会被语音自动覆盖；网页可确认覆盖。

默认存到 `.local/skills.json`，可用 `--skills-file 路径` 更改。写入使用临时文件加原子替换，服务重启后加载；文件损坏时启动报错，不会静默清空。该目录已加入 `.gitignore`。保存成功、请求接受和实际完成是三个不同状态。

## 真实硬件与板端部署

串口服务启动示例（将 COM3 替换为实际 Cardputer 串口）：

```powershell
python -m pip install -r requirements.txt
python -m pet_server.server --port COM3 --host 0.0.0.0 --confirm-grounded --voice-watchdog --gentle
```

macOS 串口可为 `/dev/cu.usbmodem101`。`--confirm-grounded` 表示已经人工确认无人机重新上电且在地面；启动不会自动 ARM 或起飞。`--gentle` 使用较短、较小幅度动作，转圈变为短转向。桥接固件的烧录、配对与旧现场记录见 [历史文档](docs/history-2026-12-05.md)。历史文档包含当时设备上的部署描述和计划，当前源码能力以本文为准。

真实语音入口为 `pineacam_app/voice_live.py`，模拟入口为 `voice_sim.py`。沿用板端官方 1.0.6 音视频依赖及 `/root/o5_config.json`。将以下 **三个文件放在同一板端应用目录** 后再启动：

```text
voice_live.py
voice_sim.py
commands.py
```

使用 `pineacam_app/configure_harness.py` 更新 HTTP 服务地址和令牌，其 CLI 参数可运行 `python pineacam_app/configure_harness.py --help` 查看。服务必须与松果 CAM 可通过局域网互通；令牌及模型密钥不要提交到仓库。网页使用同源接口；当前服务是局域网 HTTP，不应暴露到公网。

紧急停控会停止串口控制流并保留故障，不代表已落地。确认实物落地、电机停止后，重新上电并重启电脑服务才能恢复。桥接原有失联检测继续保留。此更新通过本机模拟和协议测试，**尚未在松果 CAM、Cardputer 和 StampFly 上完成新版本实飞验收**。

## HTTP 接口

除静态页面外，所有接口都要求 `Authorization: Bearer <PET_TOKEN>`。运动请求用 `X-Pet-Session` 携带心跳会话标识。

| 方法 / 路径 | 用途 |
| --- | --- |
| `GET /state` | 模式、配对、指令状态、控制权及最近互动 |
| `POST /heartbeat` | `session`、`connected`，可选 `mode: voice/manual` |
| `POST /control` | `mode: manual/voice`、`session`；交还需 `confirm_grounded: true` |
| `POST /action` | 语音单动作；`name` 以及可选 `emotion/evidence` |
| `POST /manual-action` | 当前接管页面的单动作 |
| `GET /skills` | 所有已保存动作 |
| `POST /skills` | `name`、`steps`、可选 `overwrite: true`，只保存 |
| `POST /skills/run` | `name`；网页请求带 `manual: true` |
| `POST /interaction` | `phase: ready/listening/replying`，可选 `heard/reply` |
| `GET /events` | 内存中最近 100 条控制事件，不持久保存音视频 |

动作请求不会自动重试。HTTP 409 表示控制前置条件不满足，返回具体原因。故障后重新发动作不会解锁。尚未提供 OpenClaw 的适配器。

## 本地验证

```sh
python -m unittest discover -s tests -v
node --check pet_server/web/app.js
g++ -std=c++11 -Wall -Wextra -Werror -Ibridge/include tests/protocol_test.cpp -o protocol_test
```

运行编译出的 `protocol_test`。Python 测试使用 dry-run 或假传输，覆盖心跳与控制权、动作中断、技能持久化和语音客户端到 HTTP 服务的协议；不会连接实物无人机。网页视觉、板端多媒体依赖及真实飞行须在相应设备验收。
