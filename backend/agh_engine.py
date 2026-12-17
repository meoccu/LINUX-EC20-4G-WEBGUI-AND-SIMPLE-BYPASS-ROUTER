"""Real Native AdGuard Home Orchestrator & Control API Bridge.

- Optional user-supplied Linux AdGuard Home archives (`bin/adguardhome/AdGuardHome_linux_{amd64,arm64}.tar.gz`) are unpacked
  directly on one-click deploy without requiring internet download, and launched natively on DNS :53 + WebUI :3080.
- Calls real AdGuard Home `/control/*` REST APIs for live stats, protection toggle, DNS config, rewrites & cache clear.
"""
from __future__ import annotations

import os
import platform
import socket
import subprocess
import tarfile
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from . import database as db

ROOT_DIR = Path(__file__).resolve().parent.parent
AGH_BIN_DIR = ROOT_DIR / "bin" / "adguardhome"
AGH_ENV_URL = os.getenv("AGH_UPSTREAM_URL", "").rstrip("/")

_agh_proc: Optional[subprocess.Popen] = None


def _agh_exe_name() -> str:
    return "AdGuardHome.exe" if os.name == "nt" else "AdGuardHome"


def ensure_native_agh_extracted() -> Optional[Path]:
    """Offline one-click unpack: extract user-supplied official AdGuardHome archive (.tar.gz / .zip) into persistent data dir."""
    db.ensure_dirs()
    extract_root = db.AGH_DIR / "bin"
    extract_root.mkdir(parents=True, exist_ok=True)
    exe_name = _agh_exe_name()
    candidates = [
        extract_root / "AdGuardHome" / exe_name,
        AGH_BIN_DIR / "AdGuardHome" / exe_name,
    ]
    for c in candidates:
        if c.exists():
            if os.name != "nt":
                os.chmod(c, 0o755)
            return c
    if not AGH_BIN_DIR.exists():
        return None
    if os.name == "nt":
        for z in sorted(AGH_BIN_DIR.glob("*windows*.zip")):
            with zipfile.ZipFile(z) as zf:
                zf.extractall(extract_root)
            target = extract_root / "AdGuardHome" / exe_name
            if target.exists():
                return target
    else:
        arch = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "amd64"
        for t in sorted(AGH_BIN_DIR.glob(f"*linux*{arch}*.tar.gz")):
            with tarfile.open(t, "r:gz") as tf:
                tf.extractall(extract_root, filter="data")
            target = extract_root / "AdGuardHome" / exe_name
            if target.exists():
                os.chmod(target, 0o755)
                return target
    return None


def _is_port_free(port: int) -> bool:
    for sock_type in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
        try:
            s = socket.socket(socket.AF_INET, sock_type)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", port))
            s.close()
        except OSError:
            return False
    return True


def resolve_agh_base_url(web_port: int = 3080) -> str:
    if AGH_ENV_URL:
        return AGH_ENV_URL
    return f"http://127.0.0.1:{web_port}"


def write_agh_yaml(settings: Dict[str, Any], rewrites: List[Dict[str, Any]], dns_port_override: Optional[int] = None) -> Path:
    """Write a valid official AdGuardHome.yaml."""
    db.ensure_dirs()
    dns_port = int(dns_port_override if dns_port_override is not None else settings.get("agh_dns_port", 53))
    web_port = int(settings.get("agh_web_port", 3080))
    upstream = str(settings.get("sr_dns_upstream", "https://dns.alidns.com/dns-query")).strip() or "https://dns.alidns.com/dns-query"
    protect = "true" if settings.get("agh_protection_enabled", True) else "false"
    safebrowsing = "true" if settings.get("agh_safebrowsing", True) else "false"
    safesearch = "true" if settings.get("agh_safesearch", False) else "false"
    edns = "true" if settings.get("agh_edns_cs", True) else "false"

    rewrite_lines = []
    for r in rewrites:
        if r.get("enabled"):
            rewrite_lines.append(f"    - domain: {r['domain']}\n      answer: {r['answer']}")
    rewrites_block = "\n".join(rewrite_lines) if rewrite_lines else "    []"

    yaml_content = f"""http:
  pprof:
    port: 6060
    enabled: false
  address: 0.0.0.0:{web_port}
  session_ttl: 720h
users: []
auth_attempts: 5
block_auth_min: 15
http_proxy: ""
language: zh-cn
theme: auto
dns:
  bind_hosts:
    - 0.0.0.0
  port: {dns_port}
  anonymize_client_ip: false
  ratelimit: 20
  ratelimit_subnet_len_ipv4: 24
  ratelimit_subnet_len_ipv6: 56
  refuse_any: true
  upstream_dns:
    - {upstream}
    - https://doh.pub/dns-query
    - https://1.1.1.1/dns-query
  upstream_dns_file: ""
  bootstrap_dns:
    - 223.5.5.5
    - 119.29.29.29
  fallback_dns:
    - 223.5.5.5
  upstream_mode: load_balance
  fastest_timeout: 1s
  allowed_clients: []
  disallowed_clients: []
  blocked_hosts:
    - version.bind
    - id.server
    - hostname.bind
  trusted_proxies:
    - 127.0.0.0/8
    - ::1/128
  cache_size: 4194304
  cache_ttl_min: 0
  cache_ttl_max: 0
  cache_optimistic: true
  bogus_nxdomain: []
  aaaa_disabled: false
  enable_dnssec: true
  edns_client_subnet:
    custom_ip: ""
    enabled: {edns}
    use_custom: false
  max_goroutines: 300
  handle_ddr: true
  ipset: []
  ipset_file: ""
  bootstrap_prefer_ipv6: false
  upstream_timeout: 10s
  private_networks: []
  use_private_ptr_resolvers: true
  local_ptr_upstreams: []
  use_dns64: false
  dns64_prefixes: []
  serve_http3: false
  use_http3_upstreams: false
  serve_plain_dns: true
  hostsfile_enabled: true
tls:
  enabled: false
  server_name: ""
  force_https: false
  port_https: 443
  port_dns_over_tls: 853
  port_dns_over_quic: 853
  port_dnscrypt: 0
  dnscrypt_config_file: ""
  allow_unencrypted_doh: false
  certificate_chain: ""
  private_key: ""
  certificate_path: ""
  private_key_path: ""
  strict_sni_check: false
querylog:
  dir_path: ""
  ignored: []
  interval: 2160h
  size_memory: 1000
  enabled: true
  file_enabled: true
statistics:
  dir_path: ""
  ignored: []
  interval: 24h
  enabled: true
filters:
  - enabled: true
    url: https://adguardteam.github.io/HostlistsRegistry/assets/filter_1.txt
    name: AdGuard DNS filter
    id: 1
  - enabled: true
    url: https://adguardteam.github.io/HostlistsRegistry/assets/filter_2.txt
    name: AdAway Default Blocklist
    id: 2
whitelist_filters: []
user_rules: []
dhcp:
  enabled: false
filtering:
  blocking_ipv4: ""
  blocking_ipv6: ""
  blocked_services:
    schedule:
      time_zone: Asia/Shanghai
    ids: []
  protection_disabled_until: null
  safe_search:
    enabled: {safesearch}
    bing: true
    duckduckgo: true
    ecosia: true
    google: true
    pixabay: true
    yandex: true
    youtube: true
  blocking_mode: default
  parental_block_host: family-block.dns.adguard.com
  safebrowsing_block_host: standard-block.dns.adguard.com
  rewrites:
{rewrites_block}
  safebrowsing_cache_size: 1048576
  safesearch_cache_size: 1048576
  parental_cache_size: 1048576
  cache_time: 30
  filters_update_interval: 24
  blocked_response_ttl: 10
  filtering_enabled: {protect}
  parental_enabled: false
  safebrowsing_enabled: {safebrowsing}
  protection_enabled: {protect}
clients:
  runtime_sources:
    whois: true
    arp: true
    rdns: true
    dhcp: true
    hosts: true
  persistent: []
log:
  enabled: true
  file: ""
  max_backups: 0
  max_size: 100
  max_age: 3
  compress: false
  local_time: true
  verbose: false
os:
  group: ""
  user: ""
  rlimit_nofile: 0
schema_version: 29
"""
    cfg_path = db.AGH_DIR / "conf" / "AdGuardHome.yaml"
    cfg_path.write_text(yaml_content, encoding="utf-8")
    return cfg_path


def stop_local_agh() -> None:
    global _agh_proc
    if _agh_proc is not None:
        try:
            _agh_proc.terminate()
            _agh_proc.wait(timeout=3)
        except Exception:
            try:
                _agh_proc.kill()
            except Exception:
                pass
        _agh_proc = None


def start_local_agh_if_available(
    settings: Dict[str, Any], rewrites: List[Dict[str, Any]], force_restart: bool = True
) -> tuple[bool, int, str]:
    """Unpack user-supplied official AdGuardHome package (offline) and launch native AdGuard Home."""
    global _agh_proc
    web_port = int(settings.get("agh_web_port", 3080))
    desired_dns = int(settings.get("agh_dns_port", 53))
    base = f"http://127.0.0.1:{web_port}"

    if not force_restart:
        try:
            with httpx.Client(timeout=0.6, trust_env=False) as client:
                r = client.get(f"{base}/control/status")
                if r.status_code == 200:
                    actual_dns = int(r.json().get("dns_port") or desired_dns)
                    return True, actual_dns, f"原生 AdGuard Home 已在线运行 (WebUI :{web_port}, DNS :{actual_dns})"
        except Exception:
            pass

    exe = ensure_native_agh_extracted()
    if not exe or not exe.exists():
        write_agh_yaml(settings, rewrites, dns_port_override=desired_dns)
        return False, desired_dns, "Docker 模式：已写入 AdGuardHome.yaml，由 adguardhome 容器加载"

    stop_local_agh()
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/IM", "AdGuardHome.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.25)

    # Pick port 53 if bindable, else cleanly fallback to 5353 (e.g. non-admin Windows)
    actual_dns = desired_dns if _is_port_free(desired_dns) else 5353
    cfg_path = write_agh_yaml(settings, rewrites, dns_port_override=actual_dns)
    db.set_setting("agh_dns_port", actual_dns)

    work_dir = db.AGH_DIR / "runtime"
    work_dir.mkdir(parents=True, exist_ok=True)
    log_file = work_dir / "agh_runtime.log"
    try:
        fh = open(log_file, "ab")
    except OSError:
        fh = subprocess.DEVNULL
    _agh_proc = subprocess.Popen(
        [str(exe), "-c", str(cfg_path), "-w", str(work_dir), "--no-check-update", "--no-permcheck"],
        stdout=fh,
        stderr=subprocess.STDOUT,
    )
    # Wait up to 3 seconds for native WebUI :3080 to respond
    base = f"http://127.0.0.1:{web_port}"
    with httpx.Client(timeout=0.4, trust_env=False) as client:
        for _ in range(12):
            try:
                r = client.get(f"{base}/control/status")
                if r.status_code == 200:
                    return True, actual_dns, f"原生 AdGuard Home 已启动 (WebUI :{web_port}, DNS :{actual_dns})"
            except Exception:
                time.sleep(0.2)
    return _agh_proc.poll() is None, actual_dns, f"原生 AdGuard Home 启动中 (WebUI :{web_port}, DNS :{actual_dns})"


async def fetch_native_agh_status(web_port: int = 3080) -> Optional[Dict[str, Any]]:
    base = resolve_agh_base_url(web_port)
    try:
        async with httpx.AsyncClient(timeout=1.2, trust_env=False) as client:
            st = await client.get(f"{base}/control/status")
            if st.status_code != 200:
                return None
            status_json = st.json()
            stats_json = {}
            try:
                sr = await client.get(f"{base}/control/stats")
                if sr.status_code == 200:
                    stats_json = sr.json()
            except Exception:
                pass
            return {"status": status_json, "stats": stats_json, "base_url": base}
    except Exception:
        return None


async def sync_setting_to_native_agh(key: str, value: Any, web_port: int = 3080) -> bool:
    """Push live setting changes directly to native AdGuard Home /control/* REST API."""
    base = resolve_agh_base_url(web_port)
    try:
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
            if key == "agh_protection_enabled":
                r = await client.post(f"{base}/control/dns_config", json={"protection_enabled": bool(value)})
                return r.status_code == 200
            if key == "agh_safebrowsing":
                ep = "/control/safebrowsing/enable" if value else "/control/safebrowsing/disable"
                r = await client.post(f"{base}{ep}")
                return r.status_code == 200
            if key == "agh_safesearch":
                r = await client.put(f"{base}/control/safesearch/settings", json={"enabled": bool(value)})
                return r.status_code == 200
            if key == "agh_edns_cs":
                r = await client.post(f"{base}/control/dns_config", json={"edns_cs_enabled": bool(value)})
                return r.status_code == 200
            if key == "sr_dns_upstream":
                r = await client.post(f"{base}/control/dns_config", json={"upstream_dns": [str(value), "https://doh.pub/dns-query"]})
                return r.status_code == 200
    except Exception:
        pass
    return False


async def sync_rewrite_to_native_agh(action: str, domain: str, answer: str, web_port: int = 3080) -> bool:
    base = resolve_agh_base_url(web_port)
    ep = "/control/rewrite/add" if action == "add" else "/control/rewrite/delete"
    try:
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
            r = await client.post(f"{base}{ep}", json={"domain": domain, "answer": answer})
            return r.status_code == 200
    except Exception:
        return False


async def flush_native_agh_cache(web_port: int = 3080) -> bool:
    base = resolve_agh_base_url(web_port)
    try:
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
            r = await client.post(f"{base}/control/cache_clear")
            return r.status_code == 200
    except Exception:
        return False


async def get_agh_overview(settings: Dict[str, Any]) -> Dict[str, Any]:
    web_port = int(settings.get("agh_web_port", 3080))
    native = await fetch_native_agh_status(web_port)
    rewrites = db.list_dns_rewrites()

    if native:
        st = native["status"]
        ss = native["stats"]
        dns_port = int(st.get("dns_port") or settings.get("agh_dns_port", 53))
        total_q = int(ss.get("num_dns_queries", 0))
        blocked_q = int(ss.get("num_blocked_filtering", 0))
        avg_ms = round(float(ss.get("avg_processing_time", 0.0)) * 1000, 1)
        return {
            "deployed": True,
            "running": bool(st.get("running", True)),
            "native_alive": True,
            "version": st.get("version", "native"),
            "dns_port": dns_port,
            "web_port": web_port,
            "setup_port": int(settings.get("agh_setup_port", 3000)),
            "doh_port": int(settings.get("agh_doh_port", 443)),
            "local_dns_target": f"127.0.0.1:{dns_port}",
            "use_local_dns": bool(settings.get("agh_use_local_dns", True)),
            "protection_enabled": bool(st.get("protection_enabled", True)),
            "upstream": settings.get("sr_dns_upstream", "https://dns.alidns.com/dns-query"),
            "stats": {
                "total_queries": total_q,
                "blocked_ads": blocked_q,
                "block_ratio": round(blocked_q / max(1, total_q) * 100, 1),
                "avg_ms": avg_ms,
            },
            "rewrites": rewrites,
        }

    dns_port = int(settings.get("agh_dns_port", 53))
    return {
        "deployed": (db.AGH_DIR / "conf" / "AdGuardHome.yaml").exists(),
        "running": False,
        "native_alive": False,
        "version": "未启动",
        "dns_port": dns_port,
        "web_port": web_port,
        "setup_port": int(settings.get("agh_setup_port", 3000)),
        "doh_port": int(settings.get("agh_doh_port", 443)),
        "local_dns_target": f"127.0.0.1:{dns_port}",
        "use_local_dns": bool(settings.get("agh_use_local_dns", True)),
        "protection_enabled": bool(settings.get("agh_protection_enabled", True)),
        "upstream": settings.get("sr_dns_upstream", "https://dns.alidns.com/dns-query"),
        "stats": {"total_queries": 0, "blocked_ads": 0, "block_ratio": 0.0, "avg_ms": 0.0},
        "rewrites": rewrites,
    }
