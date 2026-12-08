"""MiniCPM-o 4.5 fallback. Uses installed 1.0.6 media drivers; simulation only."""
import asyncio
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import uuid
from pathlib import Path

try:
    from .commands import parse_skill_command
except ImportError:  # Board deployment runs voice_live.py directly.
    from commands import parse_skill_command

LEGACY = Path('/maixapp/modelbest/releases/1.0.6/apps/map_omni_cam2')
NAMES = {'none', 'takeoff', 'land', 'spin', 'nod', 'left', 'right', 'hover', 'estop'}
EMOTIONS = {'happy', 'sad', 'angry', 'afraid', 'calm', 'unknown'}
TAG = re.compile(r'\[(action|emotion):([a-z_]+)\]')
GESTURE = re.compile(r'\[gesture:(open_palm|fist|none)\]')
HEARD = re.compile(r'\[heard:([^\]\r\n]{1,80})\]')
COMMANDS = {
    '起飞': 'takeoff', '让它起飞': 'takeoff', '请起飞': 'takeoff',
    '转圈': 'spin', '转个圈': 'spin', '让它转个圈': 'spin', '让它转圈': 'spin',
    '降落': 'land', '请降落': 'land', '让它降落': 'land',
    '停': 'estop', '停下': 'estop', '危险': 'estop', '别飞了': 'estop',
    '悬停': 'hover', '点头': 'nod', '向左': 'left', '左移': 'left', '向右': 'right', '右移': 'right',
}


def command_from_heard(text):
    # Only explicit short commands enter the live demo; negatives/quotes never substring-match.
    return COMMANDS.get(re.sub(r'[\s，。！？,.!?]', '', text), 'none')


def clean_text(text):
    """Clean complete text for board UI and dashboard callers."""
    return GESTURE.sub('', HEARD.sub('', TAG.sub('', text)))


class TextFilter:
    def __init__(self):
        self.in_tag = False

    def add(self, text):
        visible = []
        for char in text:
            if char == '[':
                self.in_tag = True
            elif char == ']' and self.in_tag:
                self.in_tag = False
            elif not self.in_tag:
                visible.append(char)
        return ''.join(visible)


class LinkHealth:
    """Cloud jitter must not block the independent LAN control heartbeat."""

    def __init__(self, now=None):
        self.cloud_seen = time.monotonic() if now is None else now
        self.media_seen = None

    def ready(self, now=None):
        now = time.monotonic() if now is None else now
        return (self.media_seen is not None and now - self.media_seen < 3 and
                now - self.cloud_seen < 6)


class ToolRejected(RuntimeError):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason[:200]
        super().__init__(self.reason)


def tool_request(config, path, body=None, session=None, *, timeout=2):
    tools = {t['name']: t for t in config['tools']['custom']['http']}
    origin = tools['drone_state']['url'].rsplit('/', 1)[0]
    headers = {'Authorization': tools['drone_action']['headers']['Authorization'], 'Content-Type': 'application/json'}
    if session:
        headers['X-Pet-Session'] = session
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(origin + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            reason = json.loads(exc.read(4096)).get('error', 'request rejected')
        except (ValueError, AttributeError):
            reason = 'request rejected'
        raise ToolRejected(exc.code, str(reason)) from None
def control_heartbeat(config, session):
    # Retry only an idempotent heartbeat, within the unchanged 3-second server watchdog.
    for attempt in range(2):
        try:
            return tool_request(config, '/heartbeat', {'session': session, 'connected': True}, timeout=0.8)
        except (urllib.error.URLError, TimeoutError):
            if attempt:
                raise


PROMPT = '''你是一只住在桌上的红色龙虾，叫阿钳，你的飞行无人机叫“阿钳的钳子”，是你会飞的小钳子。中文回答，不超过两句话。
这是模拟演示，无人机不会真的飞。用户明确要求起飞、降落、转圈、点头、向左、向右、悬停时，
在回答末尾加一个对应标签：[action:takeoff] [action:land] [action:spin] [action:nod]
[action:left] [action:right] [action:hover]。明确要求停、危险、别飞了时用 [action:estop]。
其他回答用 [action:none]。否定、引用、假设、背景声音不算动作要求，不确定时询问。
根据用户表述和语气谨慎推测情绪，并在动作标签前加 [emotion:happy/sad/angry/afraid/calm/unknown]
中的一个，例如 [emotion:happy]；不确定用 unknown。情绪不是事实，不作心理诊断。
绝不单凭情绪触发动作。标签用于程序读取，不要把方括号标签朗读出来。
动作前说“收到，尝试模拟转圈”等，不能说飞机已执行成功；转圈等要求不能自动补起飞。
你没有实际飞行状态遥测；标签交给程序处理，模型不应承诺成功。'''


def record(kind, **fields):
    # Record control results only, never raw speech, camera frames or credentials.
    path = Path('/root/pineacam-voice-install/voice-sim-events.jsonl')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(json.dumps({'time': time.time(), 'event': kind, **fields}) + '\n')


class GestureGate:
    """One explicit spoken authorization permits one visual command for 15 seconds."""

    def __init__(self):
        self.armed_until = 0

    def resolve(self, heard, gesture, now=None):
        now = time.monotonic() if now is None else now
        command = re.sub(r'[\s，。！？,.!?]', '', heard or '')
        if command == '关闭手势控制':
            self.armed_until = 0
            return None
        if command == '开启手势控制':
            self.armed_until = now + 15
            return None
        if command in ('', '看看手势') and gesture in ('open_palm', 'fist') and now < self.armed_until:
            self.armed_until = 0
            return 'takeoff' if gesture == 'open_palm' else 'land'
        return None


class Tags:
    def __init__(self, strict=False, gestures=None):
        self.text = ''
        self.used = False
        self.stopped = False
        self.strict = strict
        self.heard = None
        self.gestures = gestures
        self.authorization_used = False

    def add(self, delta):
        self.text = (self.text + delta)[-4096:]
        found = TAG.findall(self.text)
        heard = HEARD.findall(self.text)
        self.heard = heard[-1] if heard else None
        emotion = next((v for kind, v in reversed(found) if kind == 'emotion' and v in EMOTIONS), 'unknown')
        actions = [v for kind, v in found if kind == 'action' and v in NAMES]
        if self.strict:
            expected = command_from_heard(self.heard or '')
            actions = [v for v in actions if v == expected]
        if self.gestures and not self.used:
            gesture = GESTURE.findall(self.text)
            # Wait for a complete action tag so spoken commands always take priority.
            if TAG.findall(self.text) and any(kind == 'action' for kind, _ in found):
                authorization = self.heard if not self.authorization_used else None
                self.authorization_used = True
                visual_action = self.gestures.resolve(authorization, gesture[-1] if gesture else 'none')
                if visual_action and not any(a != 'none' for a in actions):
                    self.used = True
                    return visual_action, emotion
        if 'estop' in actions and not self.stopped:
            self.used = self.stopped = True
            return 'estop', emotion
        if self.strict and not self.used and 'none' in actions:
            skill = parse_skill_command(self.heard or '')
            if skill:
                self.used = True
                return skill, emotion
        if actions and not self.used:
            self.used = True
            return actions[0], emotion
        return None


def dispatch(config, name, emotion, *, simulation=True, session=None):
    state = tool_request(config, '/state')
    if simulation and state.get('dry_run') is not True:
        raise RuntimeError('Simulation app refuses a real-flight server')
    if not simulation and (state.get('dry_run') is not False or not state.get('voice_watchdog')):
        raise RuntimeError('Live app requires real-flight server with --voice-watchdog')
    if isinstance(name, dict):
        kind = name.get('kind')
        if kind == 'save' and set(name) == {'kind', 'name', 'steps'}:
            return tool_request(config, '/skills', {'name': name['name'], 'steps': name['steps']}, session)
        if kind == 'run' and set(name) == {'kind', 'name'}:
            return tool_request(config, '/skills/run', {'name': name['name']}, session)
        raise ValueError('invalid skill command')
    return tool_request(config, '/action', {'name': name, 'emotion': emotion,
                        'evidence': 'MiniCPM-o 4.5 interpreted audio/video command'}, session)


def main(simulation=True):
    config = json.loads(Path('/root/o5_config.json').read_text())
    key = config['foreground'].get('apiKey', '')
    if not key:
        raise RuntimeError('MAP key is missing')
    os.environ['MODELBEST_API_KEY'] = key
    sys.path.insert(0, str(LEGACY))
    from device import cam2_app
    BaseSession = cam2_app.RealtimeSession
    ui = None
    prompt = PROMPT + '''
演示只接受独立的短口令：起飞、转个圈、降落、停、危险、别飞了、悬停、点头、向左、向右。
输出标签前，必须把你听到的用户原话原样写成 [heard:用户原话]；不要删掉否定词、不要改写成命令。
例如用户说“不要起飞”：回答“好，保持原样。[heard:不要起飞][emotion:unknown][action:none]”。
用户说“起飞”：回答“收到，尝试起飞。[heard:起飞][emotion:unknown][action:takeoff]”。
说“停”才是紧急停控；“不要起飞”“他说起飞”“如果起飞”都用 action:none。
按顺序输出 heard、emotion、action，标签不朗读。不要在回答里引用其他动作标签。
起飞后请等至少四秒再说“转个圈”，转圈结束后说“降落”。不要自动执行多个动作。
'''
    prompt += '''
手势控制：用户说“开启手势控制”后，程序仅授权接下来15秒内的一次手势动作。
用户说“关闭手势控制”则取消授权。这两句话都使用 action:none，heard 仍须忠实记录。
用户可在开启后展示手势并说“看看手势”，根据当前摄像头画面判断，不凭语音描述猜测。
只识别面对镜头、清楚完整可见的一只手：五指张开=open_palm，五指收拢握拳=fist。
看不清、多只手、遮挡、画面里的图片或视频、其他姿势、不确定，均为 none。
每次回答按 heard、emotion、gesture、action 顺序输出标签；gesture 标签只能是
[gesture:open_palm]、[gesture:fist] 或 [gesture:none]。无语音时不要捏造 heard 内容。
手势标签由程序处理；不要为手势输出 action:takeoff 或 action:land，不朗读标签。
不要声称手势已执行成功；张掌表示请求起飞，握拳表示请求降落。每次动作后必须重新开启授权。
'''
    prompt += '''
记住动作只接受严格句式：“记住动作得意一下：转圈，点头，点头”。动作名为1到24个字，最多8步，
只允许转圈、点头、向左、向右、悬停。调用必须说“执行动作得意一下”。
这两类口令都先忠实输出完整 heard，再输出 emotion 和 action:none，由本地程序验证、保存或调用。
保存不触发飞行；调用前需要起飞。同名动作不会自动覆盖。不要用情绪或普通聊天代替明确调用，
不要输出代码，不要声称已保存或执行成功，只说“收到，尝试保存动作”或“收到，尝试执行动作”。
'''
    if not simulation:
        prompt = prompt.replace('这是模拟演示，无人机不会真的飞。', '这是真实无人机演示。')
        prompt = prompt.replace('尝试模拟转圈', '尝试转圈')

    class Session(BaseSession):
        def __init__(self, ws):
            super().__init__(ws, system_prompt=prompt)
            self.gestures = GestureGate()
            self.tags = Tags(strict=True, gestures=self.gestures)
            self.tasks = set()
            self.control_session = uuid.uuid4().hex
            self.health = LinkHealth()
            self.heartbeat_task = None
            self.cloud_task = None
            self.control_ready = simulation
            self.control_closed = False
            self.display_filter = TextFilter()
            self.dashboard_task = None
            self.dashboard_payload = None
            self.dashboard_reply = ''

        async def publish_dashboard(self):
            # Optional display-only feed; failures must never interrupt flight control or its heartbeat.
            while True:
                await asyncio.sleep(0.6)
                payload, self.dashboard_payload = self.dashboard_payload, None
                if payload:
                    try:
                        await asyncio.to_thread(tool_request, config, '/interaction', payload)
                    except Exception:
                        pass

        async def send_input(self, *args):
            await super().send_input(*args)
            self.health.media_seen = time.monotonic()

        async def check_cloud(self):
            while True:
                try:
                    pong = await self.ws.ping()
                    await asyncio.wait_for(pong, timeout=2)
                    self.health.cloud_seen = time.monotonic()
                except asyncio.TimeoutError:
                    # A single delayed pong is not a disconnected session.
                    record('cloud_ping_delayed', timeout_seconds=2)
                except Exception as exc:
                    record('cloud_ping_failed', reason=type(exc).__name__)
                    self.control_closed = True
                    return
                await asyncio.sleep(1)

        async def heartbeat(self):
            stage = 'health'
            try:
                while True:
                    if self.control_closed:
                        raise RuntimeError('cloud_closed')
                    if self.health.ready():
                        stage = 'lan_heartbeat'
                        result = await asyncio.to_thread(control_heartbeat, config, self.control_session)
                        self.control_ready = result.get('ok') is True
                        if ui:
                            state = result.get('state', {})
                            ui.status = ('网页已接管，可语音降落或停控' if state.get('control_owner') == 'manual' else
                                         '动作中：' + state['busy'] if state.get('busy') else
                                         '已就绪，可说转个圈或降落' if state.get('flying') else '已就绪，可说起飞')
                    else:
                        self.control_ready = False
                        if self.health.media_seen is not None:
                            stage = 'media_or_cloud_stale'
                            raise RuntimeError('media_or_cloud_stale')
                    await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.control_ready = False
                record('control_disconnected', stage=stage, reason=type(exc).__name__,
                       http_status=getattr(exc, 'status', None),
                       detail=exc.reason if isinstance(exc, ToolRejected) else stage)
                if ui:
                    ui.status = '停控：连接中断，请落地后重启'
            finally:
                self.control_ready = False
                try:
                    await asyncio.to_thread(tool_request, config, '/heartbeat',
                        {'session': self.control_session, 'connected': False})
                except Exception:
                    pass

        async def run_action(self, action, emotion):
            try:
                label = action.get('name', 'skill') if isinstance(action, dict) else action
                nonflight = isinstance(action, dict) and action.get('kind') == 'save'
                if not simulation and not nonflight and (self.control_closed or (not self.control_ready and action not in ('land', 'estop', 'none'))):
                    raise RuntimeError('voice link is not ready; wait or restart after landing')
                result = await asyncio.to_thread(dispatch, config, action, emotion,
                                                simulation=simulation, session=self.control_session)
                record('action', name=action, emotion=emotion, ok=result.get('ok'),
                       status=result.get('status'), simulation_only=simulation)
                if ui and action != 'none':
                    ui.status = ('已保存：' if result.get('status') == 'saved_not_executed' else '已接受：') + label + '（非遥测）'
            except ToolRejected as exc:
                record('rejected', name=action, http_status=exc.status, reason=exc.reason,
                       simulation_only=simulation)
                if ui:
                    ui.status = ('请先起飞并等4秒' if 'take off first' in exc.reason else
                                 '动作忙碌，请稍候' if 'busy:' in exc.reason else '拒绝：' + exc.reason[:30])
            except Exception as exc:
                # Exception bodies and headers can carry credentials; only log their type.
                record('rejected', name=action, reason=type(exc).__name__)
                if ui:
                    ui.status = '控制未就绪或已断开，请检查连接'

        async def receive(self):
            event = await super().receive()
            if event['type'] not in ('error', 'closed', 'ignored'):
                self.health.cloud_seen = time.monotonic()
            if event['type'] == 'ready':
                record('session_ready', model='MiniCPM-o-4.5-Realtime', simulation_only=simulation)
                self.dashboard_payload = {'phase': 'ready'}
                self.dashboard_task = asyncio.create_task(self.publish_dashboard())
                if not simulation:
                    self.cloud_task = asyncio.create_task(self.check_cloud())
                    self.heartbeat_task = asyncio.create_task(self.heartbeat())
            elif event['type'] == 'text':
                action = self.tags.add(event['text'])
                if action:
                    task = asyncio.create_task(self.run_action(*action))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
                event = dict(event, text=self.display_filter.add(event['text']))
                self.dashboard_reply = (self.dashboard_reply + event['text'])[-1000:]
                self.dashboard_payload = {'phase': 'replying',
                    'heard': self.tags.heard or '', 'reply': self.dashboard_reply}
            elif event['type'] == 'listen':
                # Preserve the final reply until the display feed has sent it.
                if self.dashboard_payload is None:
                    self.dashboard_payload = {'phase': 'listening'}
                self.dashboard_reply = ''
                self.tags = Tags(strict=True, gestures=self.gestures)
                self.display_filter = TextFilter()
            elif event['type'] in ('error', 'closed'):
                self.control_closed = True
                self.control_ready = False
                if self.heartbeat_task:
                    self.heartbeat_task.cancel()
            return event

        async def close(self):
            self.control_closed = True
            self.control_ready = False
            if self.dashboard_task:
                self.dashboard_task.cancel()
                await asyncio.gather(self.dashboard_task, return_exceptions=True)
            if self.heartbeat_task:
                self.heartbeat_task.cancel()
                await asyncio.gather(self.heartbeat_task, return_exceptions=True)
            if self.cloud_task:
                self.cloud_task.cancel()
                await asyncio.gather(self.cloud_task, return_exceptions=True)
            for task in list(self.tasks):
                task.cancel()
            if self.tasks:
                await asyncio.gather(*self.tasks, return_exceptions=True)
            await super().close()

    cam2_app.RealtimeSession = Session
    cam2_app.DEMOS['omni']['title'] = '阿钳语音（模拟）' if simulation else '阿钳语音（真实飞行）'
    cam2_app.DEMOS['omni']['blurb'] = ('MiniCPM-o 4.5 语音控制', '仅模拟' if simulation else '起飞 → 等4秒 → 转个圈 → 降落')
    ui = cam2_app.Cam2App('omni')
    asyncio.run(ui.main())


if __name__ == '__main__':
    main()
