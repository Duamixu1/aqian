"""MiniCPM-o 4.5 fallback. Uses installed 1.0.6 media drivers; simulation only."""
import asyncio
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

LEGACY = Path('/maixapp/modelbest/releases/1.0.6/apps/map_omni_cam2')
NAMES = {'none', 'takeoff', 'land', 'spin', 'nod', 'left', 'right', 'hover', 'estop'}
EMOTIONS = {'happy', 'sad', 'angry', 'afraid', 'calm', 'unknown'}
TAG = re.compile(r'\[(action|emotion):([a-z_]+)\]')
PROMPT = '''你是一只住在桌上的红色龙虾，叫阿钳，你的小无人机叫嗡嗡。中文回答，不超过两句话。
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


class Tags:
    def __init__(self):
        self.text = ''
        self.used = False
        self.stopped = False

    def add(self, delta):
        self.text = (self.text + delta)[-4096:]
        found = TAG.findall(self.text)
        emotion = next((v for kind, v in reversed(found) if kind == 'emotion' and v in EMOTIONS), 'unknown')
        actions = [v for kind, v in found if kind == 'action' and v in NAMES]
        if 'estop' in actions and not self.stopped:
            self.used = self.stopped = True
            return 'estop', emotion
        if actions and not self.used:
            self.used = True
            return actions[0], emotion
        return None


def dispatch(config, name, emotion):
    tools = {t['name']: t for t in config['tools']['custom']['http']}
    token = tools['drone_action']['headers']['Authorization']
    def request(url, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, headers={'Authorization': token, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.load(r)
    state = request(tools['drone_state']['url'])
    if state.get('dry_run') is not True:
        raise RuntimeError('Simulation app refuses a real-flight server')
    return request(tools['drone_action']['url'], {'name': name, 'emotion': emotion, 'evidence': 'MiniCPM-o 4.5 voice simulation'})


def main():
    config = json.loads(Path('/root/o5_config.json').read_text())
    key = config['foreground'].get('apiKey', '')
    if not key:
        raise RuntimeError('MAP key is missing')
    os.environ['MODELBEST_API_KEY'] = key
    sys.path.insert(0, str(LEGACY))
    from device import cam2_app
    BaseSession = cam2_app.RealtimeSession

    class Session(BaseSession):
        def __init__(self, ws):
            super().__init__(ws, system_prompt=PROMPT)
            self.tags = Tags()
            self.tasks = set()

        async def run_action(self, action, emotion):
            try:
                result = await asyncio.to_thread(dispatch, config, action, emotion)
                record('action', name=action, emotion=emotion, ok=result.get('ok'), status=result.get('status'))
            except Exception as exc:
                # Exception bodies and headers can carry credentials; only log their type.
                record('rejected', name=action, reason=type(exc).__name__)

        async def receive(self):
            event = await super().receive()
            if event['type'] == 'ready':
                record('session_ready', model='MiniCPM-o-4.5-Realtime', simulation_only=True)
            elif event['type'] == 'text':
                action = self.tags.add(event['text'])
                if action:
                    task = asyncio.create_task(self.run_action(*action))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
                event = dict(event, text=TAG.sub('', event['text']))
            elif event['type'] == 'listen':
                self.tags = Tags()
            return event

        async def close(self):
            for task in list(self.tasks):
                task.cancel()
            if self.tasks:
                await asyncio.gather(*self.tasks, return_exceptions=True)
            await super().close()

    cam2_app.RealtimeSession = Session
    cam2_app.DEMOS['omni']['title'] = '阿钳语音（模拟）'
    cam2_app.DEMOS['omni']['blurb'] = ('MiniCPM-o 4.5 语音控制', '仅模拟，不触发真实飞行')
    asyncio.run(cam2_app.Cam2App('omni').main())


if __name__ == '__main__':
    main()
