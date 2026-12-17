"""Optional text-only adapter. No network on import, status, save or startup."""
import http.client
import json
import os
from urllib.parse import urlsplit
import library as lib

CONFIG = lib.WORKBENCH/"在线模型.local.json"
TEMPLATE = lib.WORKBENCH/"在线模型.example.json"
ENV_FILE = lib.PROJECT/".env"
TEXT = ("dialogue", "emotion", "translation")


def _read_env_file():
    """读取项目根目录 .env 中的键值对（不覆盖进程已设置的环境变量）。"""
    values = {}
    if not ENV_FILE.is_file():
        return values
    for raw in ENV_FILE.read_text("utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            values[k] = v
    return values


def env_value(key, default=""):
    """优先读取系统环境变量，其次读取项目根目录 .env。"""
    val = os.getenv(key)
    if val is not None and val != "":
        return val
    return _read_env_file().get(key, default)


def settings():
    cfg = dict(lib.read(CONFIG if CONFIG.exists() else TEMPLATE))
    use_api = env_value("PET_USE_API", "").strip().lower()
    if use_api in ("1", "true", "yes", "on"):
        cfg["enabled"] = True
    elif use_api in ("0", "false", "no", "off"):
        cfg["enabled"] = False
    ep = env_value("PET_API_ENDPOINT", "").strip()
    if ep:
        cfg["endpoint"] = ep
    md = env_value("PET_API_MODEL", "").strip()
    if md:
        cfg["model"] = md
    # 同步可选搜索密钥到当前进程环境，方便 providers.discover 直接读取
    brave = _read_env_file().get("BRAVE_SEARCH_API_KEY", "").strip()
    if brave and not os.getenv("BRAVE_SEARCH_API_KEY"):
        os.environ["BRAVE_SEARCH_API_KEY"] = brave
    return cfg


def endpoint(value):
    u = urlsplit(value.strip())
    if (u.scheme != "https" or not u.hostname or u.username is not None
            or u.password is not None or u.query or u.fragment or not u.path.strip("/")):
        raise ValueError("请填写完整 HTTPS 请求地址，不含密钥、查询参数或片段。")
    return u


def _resolve_key(cfg):
    return os.getenv("PET_ONLINE_API_KEY") or env_value("PET_API_KEY", "") or cfg.get("api_key", "")


def status():
    cfg = settings()
    return dict(enabled=cfg.get("enabled") is True, model=cfg.get("model",""),
                configured=bool(cfg.get("endpoint") and cfg.get("model")),
                key_present=bool(_resolve_key(cfg)),
                supported=list(TEXT))


def save(enabled, url, model, key):
    cfg = settings()
    if enabled or url:
        endpoint(url)
    if enabled and (not model or not (key or os.getenv("PET_ONLINE_API_KEY"))):
        raise ValueError("启用前请填写模型名和密钥，也可通过 PET_ONLINE_API_KEY 提供密钥。")
    cfg.update(enabled=bool(enabled), endpoint=url, model=model, api_key=key)
    lib.write(CONFIG,cfg)


def request_text(text, task="dialogue", system=""):
    cfg = settings()
    if cfg.get("enabled") is not True:
        raise ValueError("在线模型已关闭")
    if task not in TEXT or not isinstance(text,str) or not 0 < len(text.strip()) <= 8000:
        raise ValueError("任务类型或文本长度无效")
    model = cfg.get("routes",{}).get(task) or cfg.get("model")
    key = _resolve_key(cfg)
    if not key or not model:
        raise ValueError("缺少模型名或密钥")
    dest = endpoint(cfg.get("endpoint",""))
    timeout = max(1,min(60,int(cfg.get("timeout_seconds",15))))
    messages = ([{"role":"system","content":system}] if system else []) + [{"role":"user","content":text}]
    body = json.dumps({"model":model,"messages":messages,
                       "stream":False},ensure_ascii=False).encode("utf-8")
    conn = http.client.HTTPSConnection(dest.hostname,dest.port or 443,timeout=timeout)
    try:
        conn.request("POST",dest.path,body,{"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("在线服务 HTTP "+str(response.status))
        data = response.read(1048577)
        if len(data)>1048576:
            raise ValueError()
        result = json.loads(data)["choices"][0]["message"]["content"]
        if not isinstance(result,str) or not result.strip():
            raise ValueError()
        return result.replace(key,"[REDACTED]")
    except (OSError,http.client.HTTPException,ValueError,LookupError,TypeError):
        raise RuntimeError("在线请求失败，请检查网络和接口格式。") from None
    finally:
        conn.close()

