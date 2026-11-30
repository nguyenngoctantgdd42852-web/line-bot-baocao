import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone, timedelta

import requests
from flask import Flask, Response, request, send_from_directory

VN_TZ = timezone(timedelta(hours=7))


def now_vn():
    return datetime.now(VN_TZ)


env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

app = Flask(__name__)

DEFAULT_TOKEN = (
    "QJFui9vie8HNdqt8qdvqTIzpotE5h99uHrzoANf9R3l9H6Cs1Ow+8IHZhi7d9BoSmgSH6ZRL9zGOS+w4he44gzrucPH5hSk7aqZyY0XMhjgEUAM0mbqc1rCLNDqSJcSUd7WouvPghTJ0+peyc/EpggdB04t89/1O/w1cDnyilFU="
)
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", DEFAULT_TOKEN).strip()
BASE_URL = os.environ.get("BASE_URL", "").strip().rstrip("/")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

REPO_OWNER = os.environ.get("GITHUB_REPO_OWNER", "nguyenngoctantgdd42852-web").strip()
REPO_NAME = os.environ.get("GITHUB_REPO_NAME", "bhx-khu-vuc-dashboard").strip()
REPO_BRANCH = os.environ.get("GITHUB_REPO_BRANCH", "main").strip()

MONTH_REPO_OWNER = os.environ.get("MONTH_GITHUB_OWNER", REPO_OWNER).strip()
MONTH_REPO_NAME = os.environ.get("MONTH_GITHUB_REPO", "bhx-thang-dashboard").strip()
MONTH_REPO_BRANCH = os.environ.get("MONTH_GITHUB_BRANCH", "main").strip()
MONTH_IMAGE_REPO_PATH = os.environ.get("MONTH_IMAGE_PATH", "rtthangkhuvuc.png").strip().lstrip("/")
MONTH_STORE_FOLDER = os.environ.get("MONTH_STORE_FOLDER", "stores").strip().strip("/") or "stores"

FRESH_REPO_OWNER = os.environ.get("FRESH_GITHUB_OWNER", REPO_OWNER).strip()
FRESH_REPO_NAME = os.environ.get("FRESH_GITHUB_REPO", "bhx-fresh-dashboard").strip()
FRESH_REPO_BRANCH = os.environ.get("FRESH_GITHUB_BRANCH", "main").strip()
FRESH_IMAGE_REPO_PATH = os.environ.get("FRESH_IMAGE_PATH", "rtfreshkhuvuc.png").strip().lstrip("/")
FRESH_STORE_FOLDER = os.environ.get("FRESH_STORE_FOLDER", "stores").strip().strip("/") or "stores"

STATIC_DIR = os.environ.get("STATIC_DIR", os.path.join(os.path.dirname(__file__), "static")).strip()
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")
os.makedirs(STATIC_DIR, exist_ok=True)

CMD_COOLDOWN_SECONDS = int(os.environ.get("CMD_COOLDOWN_SECONDS", "180"))
COOLDOWN_FILE = os.path.join(STATIC_DIR, "cooldown_state.json")

STORE_NAMES = {
    "ngogiakham": "NGÔ GIA KHẢM",
    "vinhhai": "VĨNH HẢI",
    "171d24": "171 Đ2/4",
    "tubong": "TU BÔNG",
    "vanthang": "VẠN THẮNG",
    "lacan": "LẠC AN",
    "thongnhat": "THỐNG NHẤT",
    "ninhthuy": "NINH THỦY",
    "24ninhhoa": "2/4 NINH HOA",
    "chobau": "CHỢ BẦU",
    "nguyenhue": "NGUYỄN HUỆ",
    "binhthanh": "BÌNH THÀNH",
    "vinhluong": "VĨNH LƯƠNG",
    "ninhphung": "NINH PHỤNG",
    "ninhsim": "NINH SIM",
    "ninhhiep": "NINH HIỆP",
    "ninhdiem": "NINH DIÊM",
    "113d24": "113 Đ2/4",
    "vanninh": "VẠN NINH",
    "doclet": "DỐC LẾT",
    "giamy": "GIA MỸ",
    "nguyenxien": "NGUYỄN XIỂN",
    "thachthanh": "THẠCH THÀNH",
    "tranquycap": "TRẦN QUÝ CÁP",
    "maixuanthuong": "MAI XUÂN THƯỞNG",
    "duonghienquyen": "DƯƠNG HIẾN QUYỀN",
    "288d24": "288 Đ2/4",
}

STORE_ALIASES = {
    "171duong24": "171d24",
    "113duong24": "113d24",
    "288duong24": "288d24",
    "24ninhhoakhanhhoa": "24ninhhoa",
}


def normalize_cmd(text: str) -> str:
    s = (text or "").strip().lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


def resolve_store_key(raw_token: str) -> str:
    k = normalize_cmd(raw_token)
    if k in STORE_ALIASES:
        return STORE_ALIASES[k]
    if k in STORE_NAMES:
        return k
    return k


def _github_headers() -> dict:
    headers = {
        "Accept": "application/vnd.github.v3.raw",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


def _fetch_github_bytes(
    repo_path: str,
    owner: str = REPO_OWNER,
    repo: str = REPO_NAME,
    branch: str = REPO_BRANCH,
):
    clean_path = str(repo_path or "").strip().lstrip("/")
    if not clean_path:
        return None
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{clean_path}?ref={branch}"
    try:
        resp = requests.get(url, headers=_github_headers(), timeout=25)
        if resp.status_code == 200 and resp.content:
            return resp.content
        print(f"[GH FETCH] status={resp.status_code} owner={owner} repo={repo} path={clean_path}")
    except Exception as e:
        print(f"[GH FETCH ERR] owner={owner} repo={repo} path={clean_path}: {e}")
    return None


def sync_dashboard_from_github(
    repo_path: str,
    local_filename: str,
    owner: str = REPO_OWNER,
    repo: str = REPO_NAME,
    branch: str = REPO_BRANCH,
):
    data = _fetch_github_bytes(repo_path, owner=owner, repo=repo, branch=branch)
    if data:
        local_path = os.path.join(STATIC_DIR, local_filename)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(data)
        return local_path
    return None


def _find_matching_store_repo_path(
    skey: str,
    folder: str,
    owner: str,
    repo: str,
    branch: str,
):
    """Tìm file ảnh khớp nhất trong thư mục stores/ trên GitHub nếu tên exact không trùng."""
    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{folder}?ref={branch}"
    try:
        resp = requests.get(
            api_url,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                **({"Authorization": f"Bearer {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}),
            },
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        entries = resp.json() or []
        norm_target = normalize_cmd(skey)
        for item in entries:
            if not isinstance(item, dict) or item.get("type") != "file":
                continue
            fname = str(item.get("name") or "")
            if not fname.lower().endswith(IMAGE_EXTS):
                continue
            stem_norm = normalize_cmd(os.path.splitext(fname)[0])
            if norm_target and (norm_target == stem_norm or norm_target in stem_norm):
                return str(item.get("path") or f"{folder}/{fname}").lstrip("/")
    except Exception as e:
        print(f"[GH LIST ERR] {folder}: {e}")
    return None


def _fetch_github_json(
    repo_path: str,
    owner: str,
    repo: str,
    branch: str,
):
    data = _fetch_github_bytes(repo_path, owner=owner, repo=repo, branch=branch)
    if data:
        try:
            return json.loads(data.decode("utf-8"))
        except Exception:
            pass
    return None


def _extract_ddmm_hhmm_from_text(text: str):
    if not text:
        return None
    m = re.search(
        r"\b([01]?\d|2[0-3]):([0-5]\d)\s+([0-3]?\d)/([01]?\d)(?:/(\d{2,4}))?\b",
        text,
    )
    if m:
        hh, mm, dd, mo = m.group(1).zfill(2), m.group(2).zfill(2), m.group(3).zfill(2), m.group(4).zfill(2)
        return f"{dd}/{mo}", f"{hh}:{mm}"

    m2 = re.search(
        r"\b([0-3]?\d)/([01]?\d)(?:/(\d{2,4}))?\s+([01]?\d|2[0-3]):([0-5]\d)\b",
        text,
    )
    if m2:
        dd, mo, hh, mm = m2.group(1).zfill(2), m2.group(2).zfill(2), m2.group(4).zfill(2), m2.group(5).zfill(2)
        return f"{dd}/{mo}", f"{hh}:{mm}"
    return None


def _get_github_file_last_commit_dt_vn(
    repo_path: str,
    owner: str = REPO_OWNER,
    repo: str = REPO_NAME,
    branch: str = REPO_BRANCH,
    extra_sidecars=None,
):
    base_no_ext, _ = os.path.splitext(repo_path)
    sidecar_candidates = [
        f"{base_no_ext}.json",
        f"{base_no_ext}.txt",
        "summary_ngay.json",
        "summary_thang.json",
        "summary_fresh.json",
        "metadata.json",
        "meta.json",
    ]
    if extra_sidecars:
        sidecar_candidates = list(extra_sidecars) + sidecar_candidates

    for cand in sidecar_candidates:
        data = _fetch_github_bytes(cand, owner=owner, repo=repo, branch=branch)
        if data:
            parsed = _extract_ddmm_hhmm_from_text(data.decode("utf-8", errors="ignore"))
            if parsed:
                return parsed

    try:
        commits_url = f"https://api.github.com/repos/{owner}/{repo}/commits"
        resp = requests.get(
            commits_url,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                **({"Authorization": f"Bearer {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}),
            },
            params={"path": repo_path, "sha": branch, "per_page": 1},
            timeout=15,
        )
        if resp.status_code == 200:
            items = resp.json() or []
            if items:
                commit_obj = (items[0] or {}).get("commit") or {}
                author_date = ((commit_obj.get("author") or {}).get("date")) or (
                    (commit_obj.get("committer") or {}).get("date")
                )
                if author_date:
                    dt_utc = datetime.fromisoformat(author_date.replace("Z", "+00:00"))
                    dt_vn = dt_utc.astimezone(VN_TZ)
                    return dt_vn.strftime("%d/%m"), dt_vn.strftime("%H:%M")
    except Exception:
        pass

    return None


def get_dashboard_datetime_label(
    repo_path: str = "rtkhuvuc.png",
    owner: str = REPO_OWNER,
    repo: str = REPO_NAME,
    branch: str = REPO_BRANCH,
    extra_sidecars=None,
):
    found = _get_github_file_last_commit_dt_vn(
        repo_path,
        owner=owner,
        repo=repo,
        branch=branch,
        extra_sidecars=extra_sidecars,
    )
    if found:
        return found
    n = now_vn()
    return n.strftime("%d/%m"), n.strftime("%H:%M")


def _fresh_store_slug_from_name(store_name: str, store_code=None) -> str:
    raw = str(store_name or "").strip()
    if " - " in raw:
        raw = raw.split(" - ", 1)[1].strip()
    elif "-" in raw and not raw.upper().startswith("BHX"):
        raw = raw.split("-", 1)[1].strip()
    raw = re.sub(r"^BHX_[A-Z0-9_]+\s*", "", raw, flags=re.IGNORECASE).strip()
    slug = normalize_cmd(raw)
    return slug if slug else (f"st{store_code}" if store_code is not None else "store")


def get_fresh_stores_catalog():
    summary = _fetch_github_json(
        "summary_fresh.json",
        owner=FRESH_REPO_OWNER,
        repo=FRESH_REPO_NAME,
        branch=FRESH_REPO_BRANCH,
    )
    entries = []
    if isinstance(summary, dict) and isinstance(summary.get("stores"), list):
        for item in summary["stores"]:
            if not isinstance(item, dict):
                continue
            ten_st = str(item.get("ten_sieu_thi") or "").strip()
            ma_st = item.get("ma_sieu_thi")
            slug_raw = str(item.get("slug") or "").strip()
            img_rel = str(item.get("image") or "").strip().lstrip("/")

            base_key = _fresh_store_slug_from_name(ten_st or slug_raw, ma_st)
            matched_key = resolve_store_key(base_key)
            if matched_key in STORE_NAMES:
                key_final = matched_key
                label_final = STORE_NAMES[matched_key]
            else:
                key_final = base_key
                label_final = ten_st if ten_st else base_key.upper()

            if not img_rel:
                clean_slug = slug_raw or key_final
                img_rel = f"{FRESH_STORE_FOLDER}/{clean_slug}.png"

            safe_local = f"fresh_{img_rel.replace('/', '_')}"
            entries.append({
                "key": key_final,
                "label": label_final,
                "repo_path": img_rel,
                "local_filename": safe_local,
                "view_key": f"fresh_{key_final}",
            })
        if entries:
            return entries

    fallback = []
    for skey, sname in STORE_NAMES.items():
        rel_p = f"{FRESH_STORE_FOLDER}/{skey}.png"
        fallback.append({
            "key": skey,
            "label": sname,
            "repo_path": rel_p,
            "local_filename": f"fresh_{skey}.png",
            "view_key": f"fresh_{skey}",
        })
    return fallback


def build_view_url(key_or_area: str, ver: str) -> str:
    if BASE_URL and BASE_URL.startswith("https://") and "your-tunnel" not in BASE_URL:
        return f"{BASE_URL}/view/{key_or_area}?v={ver}"
    if key_or_area == "khuvuc":
        return f"https://raw.githubusercontent.com/{REPO_OWNER}/{REPO_NAME}/{REPO_BRANCH}/rtkhuvuc.png?v={ver}"
    if key_or_area == "thang_khuvuc":
        return f"https://raw.githubusercontent.com/{MONTH_REPO_OWNER}/{MONTH_REPO_NAME}/{MONTH_REPO_BRANCH}/{MONTH_IMAGE_REPO_PATH}?v={ver}"
    if key_or_area.startswith("thang_"):
        skey = key_or_area[len("thang_"):]
        return f"https://raw.githubusercontent.com/{MONTH_REPO_OWNER}/{MONTH_REPO_NAME}/{MONTH_REPO_BRANCH}/{MONTH_STORE_FOLDER}/rtthang{skey}.png?v={ver}"
    if key_or_area == "fresh_khuvuc":
        return f"https://raw.githubusercontent.com/{FRESH_REPO_OWNER}/{FRESH_REPO_NAME}/{FRESH_REPO_BRANCH}/{FRESH_IMAGE_REPO_PATH}?v={ver}"
    if key_or_area.startswith("fresh_"):
        skey = key_or_area[len("fresh_"):]
        for st in get_fresh_stores_catalog():
            if st["key"] == skey or st["view_key"] == key_or_area:
                return f"https://raw.githubusercontent.com/{FRESH_REPO_OWNER}/{FRESH_REPO_NAME}/{FRESH_REPO_BRANCH}/{st['repo_path']}?v={ver}"
        return f"https://raw.githubusercontent.com/{FRESH_REPO_OWNER}/{FRESH_REPO_NAME}/{FRESH_REPO_BRANCH}/{FRESH_STORE_FOLDER}/{skey}.png?v={ver}"
    return f"https://raw.githubusercontent.com/{REPO_OWNER}/{REPO_NAME}/{REPO_BRANCH}/stores/rt{key_or_area}.png?v={ver}"


def build_rtngay_links_message() -> str:
    ddmm, hhmm = get_dashboard_datetime_label(
        repo_path="rtkhuvuc.png",
        owner=REPO_OWNER,
        repo=REPO_NAME,
        branch=REPO_BRANCH,
        extra_sidecars=["summary_ngay.json"],
    )
    ver = now_vn().strftime("%Y%m%d%H%M%S")
    lines = [
        f"TÂN CẬP NHẬT DOANH THU NGÀY {ddmm} KHU VỰC VÀ SIÊU THỊ LÚC {hhmm}",
        f"- KHU VỰC: {build_view_url('khuvuc', ver)}",
    ]
    for skey, sname in STORE_NAMES.items():
        lines.append(f"- {sname}: {build_view_url(skey, ver)}")
    return "\n".join(lines)


def _extract_latest_ddmm_from_filename_or_text(name_or_text: str):
    if not name_or_text:
        return None
    matches = []
    for m in re.finditer(r"(?<!\d)([0-3]\d)[_/-]([01]\d)(?:[_/-](\d{2,4}))?(?!\d)", name_or_text):
        dd = int(m.group(1))
        mo = int(m.group(2))
        yr_raw = m.group(3)
        if 1 <= dd <= 31 and 1 <= mo <= 12:
            yr = int(yr_raw) if yr_raw else now_vn().year
            if yr < 100:
                yr += 2000
            matches.append(((yr, mo, dd), f"{dd:02d}/{mo:02d}", f"{mo:02d}"))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    _, ddmm, mm = matches[-1]
    return mm, ddmm


def get_latest_input_month_day_label():
    for folder in ("input", "INPUT"):
        try:
            url = f"https://api.github.com/repos/{MONTH_REPO_OWNER}/{MONTH_REPO_NAME}/contents/{folder}?ref={MONTH_REPO_BRANCH}"
            resp = requests.get(
                url,
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    **({"Authorization": f"Bearer {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}),
                },
                timeout=15,
            )
            if resp.status_code == 200:
                entries = resp.json() or []
                candidates = []
                for item in entries:
                    if not isinstance(item, dict) or item.get("type") != "file":
                        continue
                    fname = item.get("name") or ""
                    parsed = _extract_latest_ddmm_from_filename_or_text(fname)
                    if parsed:
                        mm, ddmm = parsed
                        d_int, m_int = map(int, ddmm.split("/"))
                        candidates.append(((m_int, d_int, fname), mm, ddmm))
                if candidates:
                    candidates.sort(key=lambda x: x[0])
                    _, mm, ddmm = candidates[-1]
                    return mm, ddmm
        except Exception:
            pass

    ddmm, _ = get_dashboard_datetime_label(
        repo_path=MONTH_IMAGE_REPO_PATH,
        owner=MONTH_REPO_OWNER,
        repo=MONTH_REPO_NAME,
        branch=MONTH_REPO_BRANCH,
        extra_sidecars=["summary_thang.json"],
    )
    mm = ddmm.split("/")[1] if "/" in ddmm else now_vn().strftime("%m")
    return mm, ddmm


def build_rtthang_links_message() -> str:
    mm, ddmm = get_latest_input_month_day_label()
    ver = now_vn().strftime("%Y%m%d%H%M%S")
    lines = [
        f"TÂN CẬP NHẬT DOANH THU THÁNG {mm} KHU VỰC VÀ SIÊU THỊ TỚI NGÀY {ddmm}",
        f"- KHU VỰC: {build_view_url('thang_khuvuc', ver)}",
    ]
    for skey, sname in STORE_NAMES.items():
        lines.append(f"- {sname}: {build_view_url(f'thang_{skey}', ver)}")
    return "\n".join(lines)


def get_fresh_status_note() -> str:
    summary = _fetch_github_json(
        "summary_fresh.json",
        owner=FRESH_REPO_OWNER,
        repo=FRESH_REPO_NAME,
        branch=FRESH_REPO_BRANCH,
    )
    if isinstance(summary, dict):
        sub = str(summary.get("subtitle") or "").strip()
        if sub:
            return sub
    ddmm, hhmm = get_dashboard_datetime_label(
        repo_path=FRESH_IMAGE_REPO_PATH,
        owner=FRESH_REPO_OWNER,
        repo=FRESH_REPO_NAME,
        branch=FRESH_REPO_BRANCH,
        extra_sidecars=["summary_fresh.json"],
    )
    return f"Cập nhật {ddmm} lúc {hhmm}"


def build_rtfresh_links_messages() -> list:
    ver = now_vn().strftime("%Y%m%d%H%M%S")
    note = get_fresh_status_note()
    header_lines = [
        "TÂN CẬP NHẬT HIỂU QUẢ FRESH KHU VỰC VÀ SIÊU THỊ ĐẾN HIỆN TẠI",
        f"({note})",
        f"- KHU VỰC: {build_view_url('fresh_khuvuc', ver)}",
    ]
    store_lines = []
    for st in get_fresh_stores_catalog():
        store_lines.append(f"- {st['label']}: {build_view_url(st['view_key'], ver)}")

    chunks = []
    cur = list(header_lines)
    for line in store_lines:
        candidate = "\n".join(cur + [line])
        if len(candidate) > 4800:
            chunks.append("\n".join(cur))
            cur = [line]
        else:
            cur.append(line)
    if cur:
        chunks.append("\n".join(cur))
    return chunks[:5]


def build_rtbaocaotonghop_message() -> str:
    ver = now_vn().strftime("%Y%m%d%H%M%S")
    link_ngay_kv = build_view_url("khuvuc", ver)
    link_thang_kv = build_view_url("thang_khuvuc", ver)
    link_fresh_kv = build_view_url("fresh_khuvuc", ver)

    return (
        "Hi Team !\n"
        "TÂN Cập Nhật Báo Cáo Tổng Hợp Khu Vực Và Siêu Thị Nhé !\n\n"
        "1. BÁO CÁO REALTIME DOANH THU NGÀY\n"
        f"- Link KHU VỰC ( Chọn ST muốn xem trong link) : {link_ngay_kv}\n\n"
        "2. BÁO CÁO REALTIME DOANH THU THÁNG\n"
        f"- Link KHU VỰC ( Chọn ST muốn xem trong link) : {link_thang_kv}\n\n"
        "3. BÁO CÁO HIỆU QUẢ FRESH\n"
        f"- Link KHU VỰC ( Chọn ST muốn xem trong link) : {link_fresh_kv}"
    )


def render_dashboard_viewer_html(title: str, img_url: str, key_or_area: str, ver: str) -> str:
    is_fresh = str(key_or_area).startswith("fresh")
    is_month = str(key_or_area).startswith("thang")

    if is_fresh:
        kv_target = "fresh_khuvuc"
        kv_active = "active" if key_or_area == "fresh_khuvuc" else ""
        nav_items = [f'<a href="/view/{kv_target}?v={ver}" class="{kv_active}">KHU VỰC</a>']
        for st in get_fresh_stores_catalog():
            target = st["view_key"]
            active_cls = "active" if key_or_area == target else ""
            nav_items.append(f'<a href="/view/{target}?v={ver}" class="{active_cls}">{st["label"]}</a>')
    else:
        kv_target = "thang_khuvuc" if is_month else "khuvuc"
        kv_active = "active" if key_or_area in {"khuvuc", "thang_khuvuc"} else ""
        nav_items = [f'<a href="/view/{kv_target}?v={ver}" class="{kv_active}">KHU VỰC</a>']
        for skey, sname in STORE_NAMES.items():
            target = f"thang_{skey}" if is_month else skey
            active_cls = "active" if key_or_area == target else ""
            nav_items.append(f'<a href="/view/{target}?v={ver}" class="{active_cls}">{sname}</a>')

    nav_html = "\n      ".join(nav_items)

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      background: #111827;
      color: #f9fafb;
    }}
    header {{
      position: sticky;
      top: 0;
      z-index: 10;
      background: #1f2937;
      border-bottom: 1px solid #374151;
      padding: 12px 16px;
    }}
    .title {{
      font-size: 16px;
      font-weight: 700;
      margin-bottom: 8px;
    }}
    .nav {{
      display: flex;
      gap: 6px;
      overflow-x: auto;
      padding-bottom: 4px;
    }}
    .nav a {{
      flex: 0 0 auto;
      text-decoration: none;
      color: #d1d5db;
      background: #374151;
      padding: 6px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
    }}
    .nav a.active {{
      background: #16a34a;
      color: #ffffff;
    }}
    main {{
      padding: 16px;
      display: flex;
      justify-content: center;
      align-items: flex-start;
    }}
    img {{
      max-width: 100%;
      height: auto;
      border-radius: 8px;
      box-shadow: 0 10px 25px rgba(0, 0, 0, 0.45);
      background: #ffffff;
    }}
  </style>
</head>
<body>
  <header>
    <div class="title">{title}</div>
    <div class="nav">
      {nav_html}
    </div>
  </header>
  <main>
    <img src="{img_url}" alt="{title}">
  </main>
</body>
</html>"""


def _validate_line_config(require_base_url: bool = True) -> bool:
    if not LINE_CHANNEL_ACCESS_TOKEN:
        return False
    if require_base_url:
        if not BASE_URL or not BASE_URL.startswith("https://") or "your-tunnel" in BASE_URL:
            return False
    return True


def _send_line_messages(target_id: str, messages: list, reply_token: str = ""):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
    }
    if reply_token:
        resp = requests.post(
            "https://api.line.me/v2/bot/message/reply",
            headers=headers,
            json={"replyToken": reply_token, "messages": messages},
            timeout=30,
        )
        if resp.status_code == 200:
            return
    resp = requests.post(
        "https://api.line.me/v2/bot/message/push",
        headers=headers,
        json={"to": target_id, "messages": messages},
        timeout=30,
    )
    resp.raise_for_status()


def send_text_only(target_id: str, text_content: str, reply_token: str = ""):
    if not _validate_line_config(require_base_url=False):
        return
    if isinstance(text_content, (list, tuple)):
        msgs = [{"type": "text", "text": str(t)[:4900]} for t in text_content if str(t).strip()][:5]
    else:
        msgs = [{"type": "text", "text": str(text_content)[:4900]}]
    if not msgs:
        return
    _send_line_messages(target_id, msgs, reply_token=reply_token)


def send_single_link_message(target_id: str, title: str, link_url: str, reply_token: str = ""):
    if not _validate_line_config(require_base_url=False):
        return
    msg = f"{title}\n{link_url}"
    _send_line_messages(
        target_id,
        [{"type": "text", "text": msg[:4900]}],
        reply_token=reply_token,
    )


def _load_cmd_cooldowns() -> dict:
    if not os.path.exists(COOLDOWN_FILE):
        return {}
    try:
        with open(COOLDOWN_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                if isinstance(data.get("cmd"), dict):
                    return data["cmd"]
                return {k: v for k, v in data.items() if isinstance(v, (int, float))}
    except Exception:
        pass
    return {}


def _save_cmd_cooldowns(cmd_state: dict):
    try:
        with open(COOLDOWN_FILE, "w", encoding="utf-8") as f:
            json.dump({"cmd": cmd_state}, f)
    except Exception:
        pass


def check_and_mark_cooldown(target_id: str, cmd_clean: str) -> bool:
    now_ts = time.time()
    cmd_state = _load_cmd_cooldowns()
    active_state = {
        k: float(ts)
        for k, ts in cmd_state.items()
        if (now_ts - float(ts or 0)) < CMD_COOLDOWN_SECONDS
    }
    cmd_key = f"{target_id}::{cmd_clean}"
    if cmd_key in active_state:
        _save_cmd_cooldowns(active_state)
        return False
    active_state[cmd_key] = now_ts
    _save_cmd_cooldowns(active_state)
    return True


def resolve_view_target(raw_text: str):
    cmd = normalize_cmd(raw_text)
    if not cmd:
        return None

    if cmd in {"rtfreshkhuvuc", "rtfreshkv"}:
        return ("rtfreshkhuvuc", "DASHBOARD FRESH - KHU VỰC", "fresh_khuvuc")

    if cmd.startswith("rtfresh") and len(cmd) > len("rtfresh"):
        raw_store = cmd[len("rtfresh"):]
        store_key = resolve_store_key(raw_store)
        store_label = STORE_NAMES.get(store_key, store_key.upper())
        return (f"rtfresh{store_key}", f"DASHBOARD FRESH - {store_label}", f"fresh_{store_key}")

    if cmd in {"rtthangkhuvuc", "rtthangkhuvucthang", "rtthangkv", "rtthang"}:
        mm, _ = get_latest_input_month_day_label()
        month_num = int(mm) if str(mm).isdigit() else int(now_vn().strftime("%m"))
        return ("rtthangkhuvuc", f"KV QLTP VĂN LƯỢM - 25191 | BÁO CÁO DOANH THU THÁNG {month_num}", "thang_khuvuc")

    for prefix in ("rtthang", "rthang"):
        if cmd.startswith(prefix) and len(cmd) > len(prefix):
            mm, _ = get_latest_input_month_day_label()
            month_num = int(mm) if str(mm).isdigit() else int(now_vn().strftime("%m"))
            store_key = resolve_store_key(cmd[len(prefix):])
            store_label = STORE_NAMES.get(store_key, store_key.upper())
            return (f"rtthang{store_key}", f"SIÊU THỊ {store_label} | BÁO CÁO DOANH THU THÁNG {month_num}", f"thang_{store_key}")

    if not cmd.startswith("rt"):
        return None

    if cmd in {"rtkhuvuc", "rtkv", "rtngaykhuvuc", "rtngaykv"}:
        return ("rtkhuvuc", "DASHBOARD NGÀY - KHU VỰC", "khuvuc")

    if len(cmd) > 2:
        raw_store = cmd[4:] if cmd.startswith("rtngay") and len(cmd) > 6 else cmd[2:]
        store_key = resolve_store_key(raw_store)
        store_label = STORE_NAMES.get(store_key, store_key.upper())
        return (f"rt{store_key}", f"DASHBOARD NGÀY - {store_label}", store_key)

    return None


@app.route("/", methods=["GET"])
def home():
    return "Bot is running", 200


@app.route("/static/<path:filename>")
def serve_static(filename):
    resp = send_from_directory(STATIC_DIR, filename)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


@app.route("/fresh/raw", methods=["GET"])
def fresh_raw_image():
    rel_path = (request.args.get("path") or "").strip().lstrip("/")
    if not rel_path or ".." in rel_path:
        return Response("Bad path", status=400)
    data = _fetch_github_bytes(
        rel_path,
        owner=FRESH_REPO_OWNER,
        repo=FRESH_REPO_NAME,
        branch=FRESH_REPO_BRANCH,
    )
    if not data:
        return Response("Image not found on GitHub", status=404)
    return Response(
        data,
        status=200,
        mimetype="image/png",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.route("/view/<target_key>", methods=["GET"])
def view_dashboard(target_key):
    key_clean = resolve_store_key(target_key)
    ver = (request.args.get("v") or now_vn().strftime("%Y%m%d%H%M%S")).strip()

    if key_clean.startswith("fresh"):
        if key_clean in {"fresh", "freshkhuvuc", "freshkv", "rtfreshkhuvuc"}:
            repo_path = FRESH_IMAGE_REPO_PATH
            local_filename = "fresh_rtfreshkhuvuc.png"
            title = "DASHBOARD FRESH - KHU VỰC"
            active_key = "fresh_khuvuc"
        else:
            skey = key_clean[5:] if key_clean.startswith("fresh") and len(key_clean) > 5 else key_clean
            matched_st = None
            for st in get_fresh_stores_catalog():
                if st["key"] == skey or st["view_key"] == key_clean:
                    matched_st = st
                    break
            if matched_st:
                repo_path = matched_st["repo_path"]
                local_filename = matched_st["local_filename"]
                title = f"DASHBOARD FRESH - {matched_st['label']}"
                active_key = matched_st["view_key"]
            else:
                store_label = STORE_NAMES.get(skey, skey.upper())
                repo_path = f"{FRESH_STORE_FOLDER}/{skey}.png"
                local_filename = f"fresh_{skey}.png"
                title = f"DASHBOARD FRESH - {store_label}"
                active_key = f"fresh_{skey}"
        owner, repo, branch = FRESH_REPO_OWNER, FRESH_REPO_NAME, FRESH_REPO_BRANCH
    elif key_clean.startswith("thang"):
        mm, _ = get_latest_input_month_day_label()
        month_num = int(mm) if str(mm).isdigit() else int(now_vn().strftime("%m"))
        if key_clean in {"thang", "thangkhuvuc", "thangkv", "rtthangkhuvuc"}:
            repo_path = MONTH_IMAGE_REPO_PATH
            local_filename = "rtthangkhuvuc.png"
            title = f"KV QLTP VĂN LƯỢM - 25191 | BÁO CÁO DOANH THU THÁNG {month_num}"
            active_key = "thang_khuvuc"
            owner, repo, branch = MONTH_REPO_OWNER, MONTH_REPO_NAME, MONTH_REPO_BRANCH
        else:
            skey = key_clean[5:] if key_clean.startswith("thang") and len(key_clean) > 5 else key_clean
            store_label = STORE_NAMES.get(skey, skey.upper())
            local_filename = f"rtthang{skey}.png"
            repo_path = f"{MONTH_STORE_FOLDER}/{local_filename}"
            title = f"SIÊU THỊ {store_label} | BÁO CÁO DOANH THU THÁNG {month_num}"
            active_key = f"thang_{skey}"
            owner, repo, branch = MONTH_REPO_OWNER, MONTH_REPO_NAME, MONTH_REPO_BRANCH
    elif key_clean in {"khuvuc", "kv", "rtkhuvuc"}:
        repo_path = "rtkhuvuc.png"
        local_filename = "rtkhuvuc.png"
        title = "DASHBOARD NGÀY - KHU VỰC"
        active_key = "khuvuc"
        owner, repo, branch = REPO_OWNER, REPO_NAME, REPO_BRANCH
    else:
        store_label = STORE_NAMES.get(key_clean, key_clean.upper())
        local_filename = f"rt{key_clean}.png"
        repo_path = f"stores/{local_filename}"
        title = f"DASHBOARD NGÀY - {store_label}"
        active_key = key_clean
        owner, repo, branch = REPO_OWNER, REPO_NAME, REPO_BRANCH

    local_path = os.path.join(STATIC_DIR, local_filename)
    synced = sync_dashboard_from_github(repo_path, local_filename, owner=owner, repo=repo, branch=branch)

    if not synced and key_clean.startswith("fresh") and active_key != "fresh_khuvuc":
        skey_fb = active_key[len("fresh_"):]
        found_path = _find_matching_store_repo_path(
            skey_fb,
            folder=FRESH_STORE_FOLDER,
            owner=owner,
            repo=repo,
            branch=branch,
        )
        if found_path:
            repo_path = found_path
            synced = sync_dashboard_from_github(repo_path, local_filename, owner=owner, repo=repo, branch=branch)

    if synced and os.path.exists(local_path) and os.path.getsize(local_path) > 0:
        img_url = f"/static/{local_filename}?v={ver}"
    elif key_clean.startswith("fresh"):
        img_url = f"/fresh/raw?path={repo_path}&v={ver}"
    else:
        img_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{repo_path}?v={ver}"

    html = render_dashboard_viewer_html(title, img_url, active_key, ver)
    return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


@app.route("/webhook", methods=["POST"])
def webhook():
    body = request.get_json(silent=True) or {}
    events = body.get("events", [])

    for event in events:
        if event.get("type") != "message":
            continue
        msg = event.get("message", {})
        if msg.get("type") != "text":
            continue

        raw_text = (msg.get("text") or "").strip()
        reply_token = event.get("replyToken", "")
        source = event.get("source", {})
        user_id = source.get("userId", "")
        target_id = source.get("groupId") or source.get("roomId") or user_id
        if not target_id:
            continue

        cmd = normalize_cmd(raw_text)

        if cmd == "rtbaocaotonghop":
            if not check_and_mark_cooldown(target_id, "rtbaocaotonghop"):
                continue
            send_text_only(target_id, build_rtbaocaotonghop_message(), reply_token=reply_token)
            continue

        if cmd == "rtfresh":
            if not check_and_mark_cooldown(target_id, "rtfresh"):
                continue
            send_text_only(target_id, build_rtfresh_links_messages(), reply_token=reply_token)
            continue

        if cmd == "rtngay":
            if not check_and_mark_cooldown(target_id, "rtngay"):
                continue
            send_text_only(target_id, build_rtngay_links_message(), reply_token=reply_token)
            continue

        if cmd == "rtthang":
            if not check_and_mark_cooldown(target_id, "rtthang"):
                continue
            send_text_only(target_id, build_rtthang_links_message(), reply_token=reply_token)
            continue

        view_target = resolve_view_target(raw_text)
        if view_target:
            cmd_clean, title, view_key = view_target
            if not check_and_mark_cooldown(target_id, cmd_clean):
                continue
            ver = now_vn().strftime("%Y%m%d%H%M%S")
            send_single_link_message(target_id, title, build_view_url(view_key, ver), reply_token=reply_token)

    return "OK", 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port)
