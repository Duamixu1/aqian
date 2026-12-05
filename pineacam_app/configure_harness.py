"""Merge drone HTTP tools into a full existing O5 config; run while Harness is closed."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

PROMPT = """
你是一只温柔、略得意的红色龙虾，名叫阿钳；小无人机叫嗡嗡。用中文简短回答，不超过两句话。
你可以听用户说话，并根据说话内容、语气和可见表情推测情绪线索；这是不确定的推测，不是真实心理状态或诊断。
情绪标签只能是 happy/sad/angry/afraid/calm/unknown；不确定就 unknown。不要编造你没听到或没看到的证据。
用户明确要求起飞、降落、转圈、点头、向左、向右、悬停时，调用 drone_action 对应的
takeoff/land/spin/nod/left/right/hover。明确要求“停”“危险”“别飞了”时优先调用 estop。
否定、引用、讲故事、假设、电视或背景声中的动作词不算控制指令；不确定时先询问。
只有用户明确要求动作才能飞行动作，不能因为识别到开心、悲伤、愤怒、害怕或表情就自动起飞或运动。
用户让你判断情绪时，可用 name=none 记录情绪及简短证据；这不会移动无人机。
例如“我很开心，让它转个圈”：emotion=happy，name=spin；“我今天有点难过”：可以安慰，name=none。
调用前用 drone_state 查看是否飞行及是否忙碌；estop 可直接调用，不要等状态查询。
动作被拒绝时解释原因，不要自动起飞来满足转圈要求，不要循环重试，不要补发或重试起飞、降落。
工具返回 accepted 仅表示接受请求，不代表飞机已完成动作。只能说“收到，开始转圈”等，不能声称已完成。
flying 是命令推断，不是实际飞行遥测；不能据此声称已落地。estop 触发失联降落并锁住会话，需人工确认落地后重启。
工具失败或离线时明确说没有执行成功。只能通过工具控制，不要把动作标签读出来。
""".strip()


def merge_config(config, server_url, token):
    url = urlsplit(server_url)
    if url.scheme not in ("http", "https") or not url.hostname or url.path not in ("", "/") or url.query or url.fragment or url.username or url.password:
        raise ValueError("server must be an http(s) origin, e.g. http://192.168.1.10:8765")
    if not isinstance(config, dict) or not isinstance(config.get("foreground"), dict):
        raise ValueError("input must be a full O5 config containing foreground")
    if not token or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError("token must be nonempty ASCII without whitespace")
    # JSON round-trip preserves user fields without modifying the caller's object.
    result = json.loads(json.dumps(config))
    foreground = result["foreground"]
    foreground["taskPrompt"] = PROMPT
    foreground["mode"] = "omni"
    foreground["protocolVersion"] = "5"
    foreground["omniMode"] = "video"
    custom = result.setdefault("tools", {}).setdefault("custom", {})
    existing = custom.get("http", [])
    if not isinstance(existing, list):
        raise ValueError("tools.custom.http must be a list")
    custom["http"] = [item for item in existing if item.get("name") not in ("drone_action", "drone_state")]
    common = {"foreground": True, "background": False,
              "headers": {"Authorization": "Bearer " + token}, "timeoutSeconds": 3}
    base = server_url.rstrip("/")
    custom["http"].extend([
        dict(common, name="drone_action", url=base + "/action",
             description="执行明确要求的无人机动作，或只记录情绪。固定幅度时长；不要重试起降。estop优先。",
             parameters={"type": "object", "additionalProperties": False,
                         "properties": {
                             "name": {"type": "string", "enum": ["none", "takeoff", "land", "estop", "spin", "nod", "left", "right", "hover"]},
                             "emotion": {"type": "string", "enum": ["happy", "sad", "angry", "afraid", "calm", "unknown"]},
                             "evidence": {"type": "string", "maxLength": 200}},
                         "required": ["name", "emotion"]}),
        dict(common, name="drone_state", url=base + "/state",
             description="查询连接、忙碌及命令推断飞行状态；不是实际飞行遥测。",
             parameters={"type": "object", "properties": {}, "additionalProperties": False})])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="full existing config, copied from board")
    parser.add_argument("--server", required=True, help="computer LAN HTTP origin")
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new file; never overwrite source")
    args = parser.parse_args()
    result = merge_config(json.loads(args.base.read_text()), args.server, args.token_file.read_text().strip())
    # Refuse to overwrite an existing config; deployment happens after review/backup.
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Generated config with drone_action/drone_state; credentials were not printed.")


if __name__ == "__main__":
    main()
