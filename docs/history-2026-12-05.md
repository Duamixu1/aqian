# 龙虾驯飞虫：PineaCam + StampFly

## 语音与网页双控、手动接管

打开电脑控制页面，连接真实服务后可点击「手动接管」。接管无需云端语音就绪，但不允许解锁故障会话，也不允许在起飞/降落动作执行中接管；运动中接管会先请求回中。接管绑定当前页面，只允许该页面按钮继续发运动指令。语音普通运动被拒绝，语音降落/急停继续有效。

接管页面每次轮询发送独立心跳，3秒无心跳则停止发包并锁定，叠加原桥接失联检测及下降时间。不要关闭、刷新或让接管标签页进入后台休眠。浏览器心跳只代表页面可达，不代表操作者一直关注。语音关闭不会取消有效的手动接管；电脑/桥接故障保护保留。实际悬停为摇杆回中，不能保证位置不漂移。

落地并确认桨停止、动作结束后，可点「落地后交还语音双控」。交还后需新的有效语音心跳才能继续运动。状态仍是命令推断，页面无法验证实际落地。前端语法检查及43项本地测试已通过，尚未完成接管实飞验收；服务更新需在地面完成。

## 手势起飞与降落

源码中的模拟和真实应用均复用 MiniCPM-o 4.5 摄像头视觉识别：先说 **“开启手势控制”**，随后15秒内面对松果 CAM 展示单手，**五指张开请求起飞，握拳请求降落**。展示时说“看看手势”，让模型分析当前画面；这不是本地逐帧手部检测，不能保证静默展示就触发。看不清、多只手或不确定时不执行。

每次授权仅允许一次手势请求（包括请求被服务拒绝或网络失败），后续动作须重新说“开启手势控制”；说“关闭手势控制”可取消。起飞后先等至少4秒、现场观察稳定，再重新授权并握拳请求降落。语音降落与急停照常使用。手势沿用原动作接口、模式校验、会话控制权与心跳保护，不会自动重试。

这是云端模型解释的视觉结果，程序无法独立验证手形或图片/视频伪装，也无法验证模型忠实复述了授权口令。必须先在模拟服务验收；当前仅更新仓库代码，需在无人机落地后将 `pineacam_app/voice_sim.py` 同步到板端应用目录并重启，尚未完成板端识别和实飞验证。

## 真实语音演示（最新入口，待现场验收）

已在源码加入手势起降（尚未部署、未实飞验收，见下节）。独立首页应用 **阿钳语音实飞** 已部署至 `/maixapp/apps/lobster_voice_live`，继续使用 MiniCPM-o 4.5 和官方 1.0.6 音视频驱动。旧模拟应用仍保留且拒绝真实服务。当前40项本地测试通过；用户已确认首次语音起飞成功，完整起飞/转圈/降落仍待验收。

```sh
.venv/bin/python -u -m pet_server.server --host 0.0.0.0 --port /dev/cu.usbmodem101 --confirm-grounded --voice-watchdog --token-file .local/pet-token
```

先确认串口确属 Cardputer。启动服务后，给地面静止的无人机上电并配对；松果需独立供电、与Mac在同一热点。打开 **阿钳语音实飞 → 开始**，等屏幕显示“已就绪，可说起飞”，逐条说：**起飞 → 等至少4秒且观察悬停稳定 → 转个圈 → 等转圈完成 → 降落**。默认spin仍为yaw=0.5、2秒，名义一整圈，实际角度需现场校准；首次只试短转向可加 `--gentle`，但那不是整圈。

仅接受独立短口令。模型先返回 `[heard:用户原话]`，程序将其与白名单精确匹配，并要求动作标签一致；“不要起飞”“他说起飞”“如果起飞”不能通过此文本关卡。`heard` 是模型返回的原话解释，**不是独立ASR转录**；仍可能听错或错误改写，不能保证语音绝对可靠。流式屏幕过滤可跨分片隐藏标签，标签是否被音频朗读仍需现场听测。

动作失败保留HTTP 409具体原因，提示“先起飞”或“等待忙碌结束”；不会自动补起飞、不会排队执行过时口令。状态仍是命令推断，不是飞行遥测。

真实服务必须启用 `--voice-watchdog`。局域网控制心跳与云端ping独立运行，单次2秒pong超时只记录延迟，不直接销毁控制会话。最近3秒内须有持续音视频发送，最近6秒内须收到云端模型事件或pong；过期、云连接关闭或应用退出则停控。电脑超过3秒无控制心跳也会锁住会话，再叠加约400ms桥接/无人机失联检测（不含下降时间）。云端无响应最长容忍6秒，不代表100ms保护。实际延迟需现场测量；WebSocket可达不保证模型语义正确。故障后须确认落地、重新上电并重启电脑服务，仅重开松果应用无法解锁。现场直接停控可拔Cardputer USB，不依赖云端识别“停”的延迟。

2026-12-05实测记录：第一次真实语音takeoff被接受且用户确认起飞成功；约15秒后记录TimeoutError，控制会话停止发包并锁住，后续spin/takeoff被拒绝。旧日志没有区分超时阶段，不能断言是云端或局域网。排查时LAN请求约0.03–0.32秒，云ping约0.07–0.12秒。修复将ping与控制心跳解耦，并记录具体故障阶段、HTTP状态和拒绝原因；部署后仍需地面稳定性复测。

语音动作结果继续写 `/root/pineacam-voice-install/voice-sim-events.jsonl`，以 `simulation_only` 区分模式。不记录原始音视频、密钥。源码入口 `pineacam_app/voice_live.py`；部署时同目录需包含 `voice_sim.py`。模型/媒体依赖仍以板端官方安装为准。

阿钳是一只通过松果 CAM 与人对话、控制 StampFly 的桌面龙虾。本仓库保存当前可运行的阶段成果，实际实现仍使用 ESP32-S3 串口桥接；无桥接板的 Wi-Fi 固件方案仅完成调研，尚未实现。

| 目录 | 内容 |
| --- | --- |
| `bridge/` | Arduino / PlatformIO 的 USB 串口 → ESP-NOW 桥接固件 |
| `pet_server/` | Python 50 Hz 控制、动作库、键盘工具和带令牌鉴权的 HTTP 服务 |
| `pineacam_app/configure_harness.py` | 保留原配置字段，生成阿钳人设及 O5 HTTP 工具配置 |
| `pineacam_app/voice_sim.py` | 依赖板端官方 1.0.6 媒体模块的 MiniCPM-o 4.5 语音模拟应用，仅允许模拟服务 |
| `tests/` | 主机故障处理、动作、HTTP、配置生成、标签解析及 C++ 协议测试 |

仓库不包含 MAP Key、工具令牌、实际设备配置、日志、固件备份或第三方官方媒体模块。运行语音模拟应用需要板上仍保留文中所述的 1.0.6 模块；它不是可独立安装到任意 Linux 设备的语音客户端。

当前进展：Cardputer ADV 桥接固件已编译、烧录并完成 PING/PONG 和配对检查，用户已报告桥接与无人机已打通。动作库和键盘测试按键已补齐；电脑侧 HTTP 服务、情绪观察字段及 O5 Harness 配置生成器已实现，23 项本地测试通过。松果语音/情绪识别与无人机的真机联调尚未完成；手势和自定义屏幕集成尚未完成。

桥接板已确认是 Cardputer ADV（Stamp-S3A / ESP32-S3，MAC `b8:1f:3f:6f:72:1c`）。烧录及配对时使用 `/dev/cu.usbmodem101`，USB 标识 `303a:1001`，设备序列号与 MAC 对应。这个端口编号此前也用于松果 CAM，不能只凭端口名判断设备。原固件 8 MB 备份、校验信息和烧录记录在 `backups/cardputer-adv-20261205/`。本次仅更新电脑端 Python，无需重新烧录 Cardputer；未修改松果、无人机或 JoyStick 固件，也未自动发送真实飞行指令。

## 本地测试

Python 3.9+；主机运行依赖只有 pyserial。PlatformIO 仅用于编译和烧录桥接固件。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
clang++ -std=c++11 -Wall -Wextra -Werror -Ibridge/include tests/protocol_test.cpp -o /tmp/pineacam-protocol-test
/tmp/pineacam-protocol-test
.venv/bin/python -m pet_server.keys --dry-run
```

键盘：`t` 起飞，`l` 降落，`s` 转圈，`a/d` 左右平移，`n` 点头（高度先降后升），`h` 回中悬停，空格急停，`q` 退出。dry-run 不打开串口、不控制硬件。动作互斥，运动中 `h` 或 `l` 可打断；空格停止整个发包会话，不能直接恢复飞行。

Python 测试覆盖 ARM 高低电平时序、持续中立包、未配对禁止起飞、USB 断开、桥接重启、心跳丢失、线程卡顿不恢复发包、非法轴值、ARM 期间急停、退出时仅执行一次降落。C++ 测试直接运行固件使用的解析和组包代码，核对 25 字节布局、小端浮点和校验和。

本机验证结果：15 项 Python 测试通过，包括地面禁止运动、动作顺序及方向反转、动作结束归零、悬停/降落打断、急停后不恢复发包、退出时降落一次。此前 C++ 协议测试通过，ESP32 完整编译和烧录也已完成；Cardputer 收到连续三次 `PONG`、`ready=1`，并已收到无人机配对广播。

## 动作实测

若旧控制程序还开着，先用 `l` 降落，确认落地后按 `q` 退出；不要同时启动两个串口控制程序。重新给无人机上电并配对后，确认它在地面静止，再在 Mac 交互终端执行：

```sh
cd aqian
.venv/bin/python -m pet_server.keys --port /dev/cu.usbmodem101 --confirm-grounded --gentle
```

保持 JoyStick 关机、人员退后至少 1 米，按 `t` 一次，等至少 3 秒、悬停稳定后，每次只试一个动作：`s`（短转向）、`a` 或 `d`（短平移）、`n`（小幅高度起伏）。每个动作自动归零，观察稳定后再试下一个；`h` 立即取消运动并回中，`l` 取消运动并发降落。回中不代表有位置闭环，也不保证立即停止漂移。

`--gentle` 减小动作幅度和时长，`s` 名义上只转约 45°，用于先确认转向。若要测试规格中的约一整圈，先普通降落、退出，再去掉 `--gentle` 重新启动；默认 `s` 是 yaw=0.5、持续 2 秒，实际角度需现场验证。若左右相反，落地、退出后加 `--reverse-roll` 重新启动。基础参数和首次测试参数都在 `pet_server/config.py`。

急停测试单独进行：稳定低空悬停后按空格，不要与其他动作连按。程序停止发包并退出，桥接与无人机约 400 ms 后触发失联降落（不是立即断电或立即落地）。本次未实测这个延迟。触发后等实际落地，重新给无人机上电、配对、启动程序；不要在仍飞行时启动新会话。首轮可以先在 `--dry-run --gentle` 下熟悉按键。

## 桥接：阶段 1

当前 PlatformIO 配置是通用 ESP32-S3 DevKitC、原生 USB CDC、Arduino ESP32 2.x（espressif32 6.9.0）。**具体板型确认后再核对 USB 和供电要求**；有些 M5 板需额外初始化电源。不能仅凭芯片相同就声称适配所有板。

```sh
.venv/bin/python -m pip install platformio==6.2.0
.venv/bin/python -m platformio run -d bridge
```

连接并确认独立桥接板后，使用其明确串口路径替换 `BRIDGE_PORT`：

```sh
.venv/bin/python -m platformio run -d bridge -t upload --upload-port BRIDGE_PORT
.venv/bin/python -m serial.tools.miniterm BRIDGE_PORT 115200 --eol LF
```

1. 串口发送 `PING`，应收到 `PONG paired=0 mac=00:00:00:00:00:00 streaming=0 ready=1`。
2. 保持桥接上电，再给无人机上电，应收到 `PAIRED aa:bb:cc:dd:ee:ff`。配对广播只在无人机开机约 2.5 秒内发送；错过需重启无人机。
3. 再发 `PING`，应见 `paired=1`。已知无人机 MAC 时，也可以发 `MAC aa:bb:cc:dd:ee:ff`。
4. 地面检查可发 `S 0 0 0 0 0 0`。停止发送后约 300 ms 应打印 `ERR host_timeout`，并停止无线发包。**不要手工发 ARM=1 的测试包**。
5. 关闭串口监视器后，再启动键盘工具，避免两个程序争用端口。

桥接固定信道 3，广播 ESP-NOW、ANGLE=0、AUTO_ALT=4、AHRS=0，flip 始终禁用。接收回调只入队，不阻塞 Wi-Fi 线程；未配对或无有效 S 命令时不发控制包。遥测打印为可选功能，本阶段省略。

## 键盘起降：阶段 2，硬检查点

无人机必须是刚上电、静止放在地面上的状态。程序没有飞行遥测，`flying` 只是命令推断，不能接管已经飞行的无人机。不要让原厂遥控器同时发包；切换控制源前先落地并重新上电。

```sh
.venv/bin/python -m pet_server.keys --port BRIDGE_PORT --confirm-grounded
```

可加 `--mac aa:bb:cc:dd:ee:ff` 手动配对。程序打开串口后先用 PING 握手，未配对时拒绝起飞；接着持续发送 50 Hz 中立包。`t` 执行 0.2 秒 ARM 脉冲及 0.2 秒释放，然后锁定动作 3 秒。`l` 执行一次起降切换；不要连续按键，也不要把命令完成当作已落地。

正常退出或 Ctrl+C：若推断正在飞行且没有进行中的操作，发一次降落，等 1 秒后关闭串口。若正在执行 ARM/起飞、串口异常或状态不确定，则停止发包，交给失联降落；故障不会自动恢复，须确认落地、无人机重新上电后再启动工具。

空格急停在此检查点使用**停止发包并锁住会话**，与规格中“再次 ARM 执行 land”不同：ARM 是起降切换键，在起飞脉冲中或实际状态未知时再次切换可能误起飞。普通 `l` 保留 ARM 降落；忙碌时按 `l` 同样走失联降落。

**延迟区别**：主机停止时，桥接看门狗最多 300 ms，再叠加无人机约 100 ms 的失联检测，约 400 ms 后开始自动降落；并非程序崩溃后 100 ms 内落地。实际检测延迟、下降耗时、固件版本及任何无线干扰影响都需要现场验证。

验收顺序：在空旷区域、满电、人退后至少 1 m，验证 `t` 起飞至约 0.5 m → `l` 降落 → 重新上电后验证失联保护。完成记录后才进入动作库调参。所有当前时序在 `pet_server/config.py`。

## 语言、语音与情绪接入

### 2026-12-05 真机配置记录

- USB 已连接：松果 `10.133.37.1`，Mac USB 网卡 `10.133.37.100`，SSH 实测成功。
- 通过官方签名离线安装流程将 ModelBest 套件从 `1.0.6` 升至 `1.1.3`，首页应用名为 **MiniCPM-O Harness**。官方包来自 `https://pineapi2.openbmb.cn`；大小、SHA-256、板端签名和包内文件校验均通过。原版保留在 `/maixapp/modelbest/releases/1.0.6`，`previous` 指向它。
- 更新器和原配置备份在松果 `/root/pineacam-voice-backup/`；安装包和启动验证日志在 `/root/pineacam-voice-install/`。板端时间已按 Mac UTC 同步，以便验证签名及有效期。
- 已生成并部署 `/root/o5_config.json`（0600），包含阿钳提示词及 `drone_action`、`drone_state` 前台 HTTP 工具；没有写入 MAP 个人 Key。HTTP 工具 token 保存在电脑 `.local/pet-token` 和松果 `/root/pet-token`，不在日志中展示。
- 电脑模拟服务已启动，松果实测可调用状态接口，以及 `name=none` 观察接口；返回 `dry_run=true`、`flying=false`。启动检查确认新版 Harness 读取配置并拿到摄像头首帧，随后明确报 **未绑定 MAP** 并正常退出，未遗留摄像头进程。
- 检查时松果没有 WLAN 地址或默认路由、没有绑定凭证。因此尚不能验证云端语音、情绪判断和模型工具调用。用户需在屏幕上联网并完成 MAP 扫码绑定。
- 当前工具地址为 USB 路径 `http://10.133.37.100:8765`。之后拔掉松果 USB 改接 Cardputer 前，须先让松果和 Mac 接同一 Wi-Fi，并把工具地址改为 Mac 的 WLAN IP，验证可达后再切换；不能直接拔线继续用 USB 地址。

后续复查：松果已连接热点（`172.20.10.2`），Mac 是 `172.20.10.4`；板端实测访问 Mac WLAN 的 `/state` 成功，返回模拟模式。已将板端两个 HTTP 工具 URL 改为 `http://172.20.10.4:8765`，USB 版配置另存于 `/root/pineacam-voice-backup/o5_config.usb.json`。设备当前只发现 `/root/.config/modelbest/device_p256.pem`，没有 `binding.json`、已绑定记录或待恢复记录，个人 MAP Key 也为空；因此用户完成网页操作后还需确认板端实际显示“已绑定账号”。在板端凭证落盘前，不能声称语音云会话或模型工具调用已验证。

用户随后授权使用现有个人 MAP Key，已通过隐藏输入写入松果 `/root/o5_config.json`（0600），旧配置备份为 `/root/pineacam-voice-backup/o5_config.before-personal-key.json`。没有在聊天中显示 Key。鉴权 `GET /v1/models` 返回 200；`minicpm-o5-realtime` 的 WebSocket 返回 404，而 `MiniCPM-o-4.5-Realtime` 已完成 WebSocket 连接、`session.queue_done` 和 `session.created`。o5 Harness 的一次带相机启动期间观察到板子重启，原因未确证；没有继续重复启动该摄像头路径。

为使用已验证可连接的 4.5，另安装独立应用 `/maixapp/apps/lobster_voice_sim`，首页名 **阿钳语音模拟**，源码在 `pineacam_app/voice_sim.py`。它复用保留的官方 1.0.6 Python 音视频与回声抑制模块，使用回答中的固定动作/情绪标签，替代 o5 的原生 Function Call。显示文字去除完整标签，要求模型不朗读标签，但实际音频是否会读出标签仍需现场验证。每次派发前检查服务端 `dry_run=true`，拒绝控制真实飞行服务，不能直接作为真机控制入口。26 项测试通过；板端 HTTP 派发检查通过。实际麦克风语音识别、回复音频及端到端动作触发等待用户现场口令验证。

模拟应用只将会话就绪和动作处理结果写入 `/root/pineacam-voice-install/voice-sim-events.jsonl`，不记录原始语音、画面或凭证。测试顺序：打开新图标 → 开始 → “你好阿钳” → “起飞” → “我很开心，让它转个圈” → “降落” → “不要起飞”；最后一句应不触发起飞。不要运行 O5 Harness 与该应用抢占相机/麦克风。

路径：松果摄像头/麦克风 → 预装 O5 Harness / MiniCPM-o 5 → 前台 HTTP 工具 → 电脑 `pet_server.server` → 当前桥接 → StampFly。Harness 已提供实时音视频、语音回答、回声消除和打断，因此无需另做 ASR→LLM→TTS 三段服务。先打开首页 O5 Harness，验证能正常对话；摄像头/音频由它独占，此阶段不另起 Pose 程序。

语言理解对应明确动作意图；语音承载说话内容和语气；情绪只表示模型根据用户表述、语气和可见表情作出的不确定推测。尚未验证模型情绪识别准确率，也没有可靠的情绪置信度。`unknown` 是正常结果。默认不因情绪自动起飞或移动；“我很开心”只记录/口头回应，“我很开心，让它转个圈”才请求 `spin`，且必须已在飞行。后续若要情绪自主触发动作，需要另定义触发条件、冷却和允许动作。

### 1. 先用模拟模式验证 HTTP

生成电脑与松果共用的本地工具访问令牌（不是 MAP Key，不提交仓库）：

```sh
mkdir -p .local
.venv/bin/python -c 'import os,secrets; fd=os.open(".local/pet-token",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.write(fd,secrets.token_urlsafe(32).encode()); os.close(fd)'
.venv/bin/python -m pet_server.server --dry-run --host 0.0.0.0 --token-file .local/pet-token
```

另一终端可测试：

```sh
curl http://127.0.0.1:8765/state -H "Authorization: Bearer $(cat .local/pet-token)"
curl http://127.0.0.1:8765/action -H "Authorization: Bearer $(cat .local/pet-token)" -H 'Content-Type: application/json' -d '{"name":"none","emotion":"happy","evidence":"用户说很开心"}'
```

`POST /action` 接受 `name`（固定动作或 `none`）、可选 `emotion`、可选 `evidence`（最多 200 字）。`none` 只记录观察、不调用飞行动作。其余动作复用既有动作库；地面拒绝转圈/平移/点头，忙碌拒绝普通新动作，`land`/`hover` 可打断运动，`estop` 随时停止发包并锁住会话。未知动作、flip、自定义摇杆值一律拒绝。

`GET /state` 或 `POST /state {}` 返回 paired、flying、busy、error、dry_run、last_observation。`flying` 是命令推断；HTTP 返回 200 是已接受请求，不代表实际飞行完成，模型不能口播“已落地”等未经验证的结论。模型调用存在延迟，不能作为毫秒级急停；保留现场的直接停控手段。松果或云服务掉线时，本版 HTTP 服务不会自行判断掉线并降落，仍需主机/桥接现有失联保护或人工降落。

### 2. 生成完整 Harness 配置

先在松果首页退出 O5 Harness，避免它退出时覆盖配置。通过 SSH 读取 `/root/o5_config.json`，不存在则读取 `/maixapp/modelbest/current/apps/map_omni_cam2/config.example.json`，保存到电脑 `.local/o5_config.base.json`。文件可能含已有凭证，勿粘贴到对话或提交仓库。

```sh
.venv/bin/python pineacam_app/configure_harness.py --base .local/o5_config.base.json --server http://COMPUTER_IP:8765 --token-file .local/pet-token --output .local/o5_config.ready.json
```

`COMPUTER_IP` 是松果能访问的电脑网卡地址：USB 直连用电脑 USB 网卡 IP，共享 Wi-Fi 用电脑局域网 IP；不能填写松果自己的 IP。松果还需要网络访问 MAP 云端服务。生成器保留现有 Key、音色、其他工具和音频字段；替换阿钳人设，并增加前台 `drone_action` 和 `drone_state` HTTP 工具，不启用后台模型。输出文件权限 0600，拒绝覆盖已有文件，不自动部署。

把板端旧 `/root/o5_config.json` 备份，再将生成文件部署到这个位置，设权限 600；不要改 OTA 管理的目录。重新打开 Harness。先让它调用 `drone_state`，确认 `dry_run=true`，再测试“我很开心”“让它转个圈”“起飞”“降落”“危险，停”。重点检验否定和引用句如“不要起飞”“他说转圈”不会触发动作。情绪限制和明确意图规则在提示词中，不能把它视为对模型误判的绝对保证。

### 3. 真机验证

模拟模式的语音工具调用通过后，关闭模拟服务；旧键盘控制程序也必须退出。无人机重新上电且在地面时才运行：

```sh
.venv/bin/python -m pet_server.server --host 0.0.0.0 --port BRIDGE_PORT --confirm-grounded --gentle --token-file .local/pet-token
```

确认串口确属当前桥接板。该命令启动时不会自动起飞；不应同时运行另一个键盘程序争抢串口。`--gentle` 下 spin 仅为短转向，并非完整一圈；幅度、时间和方向仍按动作实测步骤校准。Ctrl+C/SIGTERM 通过既有退出流程降落或停止发包。

本阶段新增测试验证真实 localhost HTTP 请求的鉴权、地面禁动、动作互斥与急停、情绪只观察、非法参数拒绝、状态来源标注、关闭期间拒绝新动作，以及配置合并保留凭证和其他工具。不包含松果硬件/云模型准确率或无人机实飞验证。

## 开源项目对照

检索日期：2026-12-05。尚未找到已经验证可直接运行的“松果 CAM + 原厂 StampFly + 手势 + 语音”完整项目。

| 项目 | 可复用内容 | 对本 MVP 的适用性 |
| --- | --- | --- |
| [m5stack/Atom-JoyStick](https://github.com/m5stack/Atom-JoyStick/tree/main/examples/StampFlyController)（MIT） | 原厂遥控器的配对、25 字节组包、遥测处理 | 最贴近原厂协议的参考，但不是现成 USB 命令桥；不烧录现有 JoyStick |
| [m5stack/M5StampFly](https://github.com/m5stack/M5StampFly)（MIT） | 无人机协议、ARM 去抖、定高和失联处理 | 保持无人机固件不改，按其协议实现桥接；本地核对提交 `2b96752c72c465c63b260996046c71c7675f81b2` |
| [sipeed/MaixPy 人体关键点示例](https://github.com/sipeed/MaixPy/blob/main/docs/doc/en/vision/body_key_points.md) | 摄像头、YOLOv8/YOLO11 Pose、17 点骨架绘制和屏幕显示 | 视觉阶段优先复用，板上版本是 4.12.6，需核对实际 API 和预装模型，不能直接照搬最新示例 |
| [M5Fly-kanazawa/stampfly_ecosystem](https://github.com/M5Fly-kanazawa/stampfly_ecosystem)（MIT） | Python SDK 教程、Tello SDK 兼容 API、起降/旋转/平移 CLI、仿真 | 高层控制更现成，但需要替换无人机固件；当前规格明确排除，先作为备选 |
| [hybridgroup/tinyflight](https://github.com/hybridgroup/tinyflight) | TinyGo 飞控、地面站 TakeOff/Hover/Land、浏览器仿真 | 同样需要替换无人机固件；不是原厂固件直接可用的主机 SDK |
| [esp32_remote_control](https://github.com/gr82morozr/esp32_remote_control) | 串口到 ESP-NOW 桥、Python 键盘工具 | 自定义 32 字节消息与发现握手协议，不兼容原厂 25 字节包，不能原样替换 |

最省事的当前组合：**原厂飞控 + 官方遥控器协议参考 + 小桥接程序 + MaixPy Pose 示例**。仅补手势判定、动作调度和 HTTP 接口。

语音可复用松果预装的 [O5 Harness HTTP 工具能力](https://github.com/TheNight-Watch/pineacam-docs/blob/main/docs/03-CPM-Harness.md)，保留已有回声消除和打断，再让前台调用 `/action`；但 Harness 本体不开放源码，不能把它算成开源项目。它和独立 Pose 程序不能同时独占相机/音频，后续必须设计资源切换或统一采集，不能直接并行启动两个应用。

已读 [松果开发文档](https://github.com/TheNight-Watch/pineacam-docs) 全部四篇、README 和 AGENTS。后续板端开发遵守：`/maixapp/modelbest/` 由 OTA 管理、不改预装应用；运行期间写 `run/busy`；相机/麦克风/扬声器独占；相机拍完关闭后再初始化。板端访问需提供设备 IP（设置 → 设备信息，或 USB 虚拟网卡对应地址）。

## 投屏网页：阿钳与嗡嗡的互动舞台

网页已集成到现有 Python 服务，无需 Node、npm、外部字体或 CDN。启动**新版服务**后打开根地址，例如 `http://127.0.0.1:8765/`。原有运行中的 Python 进程不会自动加载新代码；需要先确认无人机已落地，再退出旧服务、按原参数重启。不要在飞行中重启服务。

单独排练可使用空闲端口，不打开任何串口：

```sh
.venv/bin/python -m pet_server.server --dry-run --http-port 18876 --token-file .local/pet-token
```

浏览器打开 `http://127.0.0.1:18876/`：

- 初次打开为**本地排练**。角色、对白和流程高亮均为明确标注的预设排练，不申请麦克风，不向无人机发送指令。
- 点击「连接设备」，输入该服务启动时使用的控制令牌，即可读取真实 `/state`。令牌仅保存在当前标签页的 sessionStorage，关闭标签页后不保留；无令牌不能读取状态、对白或发送动作。
- 网页不能把模拟服务器改成实机服务器。真实控制仍须使用既有 `--port … --confirm-grounded` 等参数启动服务，UI 会显示醒目的“真实飞行”标识，并在真实起飞前确认。
- 大按钮支持起飞、降落、转圈、点头、左右、悬停和紧急停控。快捷键 `T/L/S/N/A/D/H`，空格停控，`F` 全屏。输入框和弹窗内不响应动作快捷键。
- 地面禁动、忙碌互斥、急停锁定继续由服务端执行。网页手动接口 `/manual-action` 可以使用已经活跃的语音会话，但**不会创建或续期语音心跳**；开启 `--voice-watchdog` 时，语音断线依然阻止运动。
- 「演示脚本」在本地模式可逐步排练；连接服务后只提示口令，不自动发送飞行动作。「互动记录」显示服务接受/拒绝原因；`/events` 是最近 100 条内存记录，服务重启后清空。
- 网页动画只表示指令过程，不是无人机实时位置；服务 `flying` 仍为命令推断。按钮显示“指令已接受”，不声称已到目标高度或已真实落地。急停是停止发包后触发失联降落，无法保证网页断网时还能传送急停请求。

对白上报适配已加入 `pineacam_app/voice_sim.py`：新版板端程序通过鉴权 `/interaction` 上报可见回复和模型理解的口令。要看到**实际松果对白**，需将新版文件同步到板上对应应用并重启应用；只更新电脑网页不会自动更新板端文件。模拟应用仍保持模拟限制，真实应用保持现有看门狗。没有上报时，网页明确显示等待对白，不伪造模型回答。口令来源是模型复述，**不是独立 ASR 转录**；对白仅保留在服务器内存与当前网页，不另写持久化日志。

本次网页验证使用独立 dry-run 服务，不重启原有 8765 服务、不烧录设备、不发送真实飞行指令。预览端口如被占用，换一个空闲端口即可。

### 陪伴小屋与阿钳的性格

默认主界面已改成以阿钳为主角的陪伴小屋，飞行按钮收进「嗡嗡的飞行工具」。顶部仍可紧急停控，飞行 API、令牌和服务端保护保持既有逻辑。陪伴小屋默认不响应字母飞行快捷键，打开飞行面板后才允许这些快捷键。

阿钳使用参考像素龙虾风格的分层 SVG，包含鼠标视线跟随、自然眨眼、触角微动、挥钳问好、摸头贴贴、庆祝跳动、假装生气、难过表情与闭眼休息。点击龙虾或按 Enter/空格可摸头；遵循减少动态效果的系统设置。

三种网页性格是「温柔陪伴」「元气小太阳」「傲娇护短」，会改变本地回应和部分动作节奏，并在当前浏览器保存选择。聊天输入和六个陪伴按钮只触发本地预设回应，不发送飞行动作；不会把“难过”直接映射为起飞。页面明确标注预设回应。可选择开启浏览器朗读（默认关闭，效果取决于浏览器的中文语音支持）。

网页性格设置**尚未同步松果的模型提示词**。连接现场服务时，已有实际对白仍从 `/interaction` 显示；角色可根据已有情绪观察与倾听/回应阶段改变表情，但不是新增情绪识别模型或可靠的心理判断。用户附的 HTML 用作信息层级参考，未复制其中无鉴权的飞行调用。

### 参考交互整合：陪伴空间 + 连续聊天 + 设备抽屉

整体交互已按用户的 `index(2).html` 调整为浅色双栏：左侧保留指定的像素龙虾和四环无人机，提供温柔、活泼、傲娇、害羞四种网页性格，以及打招呼、转眼睛、跳舞、害羞、生气、哭哭、惊讶、睡觉；右侧连续显示观众输入、阿钳回应和动作反馈卡片。聊天只保留最近 80 条当前页面消息，可独立清空，不会删除板端记录或更改服务器状态。

顶部保留连接设备、全屏和紧急停控。`嗡嗡遥控 · 设备` 打开侧边抽屉，分为遥控、设备连接、日志三个页签：包括现有动作按钮、手动接管/交还、情绪灯光、配对/语音心跳/控制权状态、令牌连接入口及请求拒绝原因。抽屉模式以实际 `/state` 为准，不采用参考文件中单纯切换 UI 就进入实机的逻辑，也不复制其无令牌的飞行请求。

本地排练可在聊天中输入独立、明确的“起飞”“让嗡嗡转个圈”“让它回来休息”等口令，只有浏览器动画；地面运动、忙碌互斥与停控锁定继续生效。“不要起飞”“他说起飞”“如果起飞”和混合指令不会匹配动作。连接服务后，网页文字只做本地陪伴回应或给出语音提示，真实动作仍由松果语音或已鉴权的遥控按钮发起。性格设定仍不自动覆盖板端模型配置。

可额外执行 `node tests/test_web_commands.js` 检查本地口令精确匹配与否定/引用句不触发动作。

### 2026-12-05 舞台联调记录

实机页面为 http://127.0.0.1:8765/ ，18876 仍为独立排练。角色更名为“阿钳的钳子”，真实语音应用人设同步。网页鉴权连接、桥接配对、真实对话回复同步通过。用户确认实物起飞成功；日志记录三组网页 takeoff/land 接受及序列完成。随后网页 estop 两次，服务锁定。短转向及完整语音起降尚待验收。

板端 LAN 心跳曾出现 URLError。修复只对幂等心跳设0.8秒超时，最多尝试两次；不重试动作、不延长服务端3秒看门狗。47项测试通过；恢复后约24秒地面心跳和完整自我介绍通过，长时间稳定性仍待观察。网页同时修复停控与回复交替造成的重复聊天，并排除 none 情绪观察的飞行动作卡片。

正常收尾用降落，紧急停控会锁定。恢复需确认落地、桨停，无人机重新上电，退出板端语音应用并重启电脑服务。本轮使用 --gentle，小幅短转向不代表整圈。
