"""Explicit skill grammar shared by the board application and host tests."""
import re

ALIASES = {'转圈': 'spin', '转个圈': 'spin', '点头': 'nod', '向左': 'left',
           '左移': 'left', '向右': 'right', '右移': 'right', '悬停': 'hover'}
NAME = r'[\w\u4e00-\u9fff-]{1,24}'


def parse_skill_command(text):
    if not isinstance(text, str):
        return None
    text = re.sub(r'\s+', '', text).rstrip('。！？.!?')
    match = re.fullmatch(r'记住动作(' + NAME + r')[:：](.+)', text)
    if match:
        steps = re.split(r'[,，、]', match.group(2))
        if not 1 <= len(steps) <= 8 or any(step not in ALIASES for step in steps):
            return None
        return {'kind': 'save', 'name': match.group(1), 'steps': [ALIASES[step] for step in steps]}
    match = re.fullmatch(r'执行动作(' + NAME + r')', text)
    if match:
        return {'kind': 'run', 'name': match.group(1)}
    return None
