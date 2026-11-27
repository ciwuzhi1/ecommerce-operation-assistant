"""媒体素材审计脚本（只读，不修改 assets）。

用途：盘点 demo/api/assets/uploads 下的全部图片/视频，校验演示数据引用与
HTTP 静态服务行为，输出 JSON 供 media_audit.md 引用。

运行：
    python demo/tests/media_audit.py
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

DEMO = Path(__file__).resolve().parents[1]
API_DIR = DEMO / "api"
UPLOADS = API_DIR / "assets" / "uploads"
SCAN_DIRS = [API_DIR / "app", DEMO / "tests"]
SELF_FILES = {Path(__file__).resolve(), (DEMO / "tests" / "media_audit.md").resolve()}

MEDIA_RE = re.compile(r"/uploads/[A-Za-z0-9_./-]+\.(?:png|jpe?g|webp|mp4)", re.IGNORECASE)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sniff_container(path: Path) -> tuple[str, str]:
    """按魔数返回 (容器, 说明性 MIME)，不信任扩展名。"""
    head = path.read_bytes()[:32]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg", "image/jpeg"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "webp", "image/webp"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mp4", "video/mp4"
    return "unknown", "application/octet-stream"


def probe_video(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"available": False}
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration,format_name:stream=codec_name,codec_type,width,height,avg_frame_rate,nb_frames",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        return {"available": True, "error": result.stderr.strip()}
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {
        "available": True,
        "format": data.get("format", {}).get("format_name"),
        "duration": round(float(data.get("format", {}).get("duration", 0) or 0), 3),
        "video_codec": video.get("codec_name"),
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": video.get("avg_frame_rate"),
        "frames": video.get("nb_frames"),
        "audio_codec": audio.get("codec_name"),
    }


def inventory() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(p for p in UPLOADS.rglob("*") if p.is_file()):
        container, mime = sniff_container(path)
        row: dict[str, Any] = {
            "path": path.relative_to(DEMO).as_posix(),
            "url": "/uploads/" + path.relative_to(UPLOADS).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
            "container": container,
            "sniffed_mime": mime,
            "suffix_mime": {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".mp4": "video/mp4",
            }.get(path.suffix.lower(), "unknown"),
        }
        if container in {"png", "jpeg", "webp"}:
            with Image.open(path) as image:
                row["pillow_format"] = image.format
                row["width"], row["height"] = image.size
                row["mode"] = image.mode
                row["pixel_total"] = image.size[0] * image.size[1]
        elif container == "mp4":
            row["video"] = probe_video(path)
        rows.append(row)
    return rows


def scan_references() -> dict[str, Any]:
    occurrences: dict[str, list[str]] = {}
    per_file: dict[str, int] = {}
    for base in SCAN_DIRS:
        for path in sorted(p for p in base.rglob("*") if p.is_file()):
            if path.suffix.lower() not in {".py", ".md", ".txt", ".json", ".yaml", ".yml"}:
                continue
            if path.resolve() in SELF_FILES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            matches = MEDIA_RE.findall(text)
            if not matches:
                continue
            rel = path.relative_to(DEMO).as_posix()
            per_file[rel] = len(matches)
            for url in set(matches):
                occurrences.setdefault(url, []).append(f"{rel} x{matches.count(url)}")
    on_disk = {
        "/uploads/" + p.relative_to(UPLOADS).as_posix()
        for p in UPLOADS.rglob("*")
        if p.is_file()
    }
    # 文档里用 "..." 省略了文件名中段，这类不是真实可解析的引用。
    truncated = sorted(url for url in occurrences if "..." in url)
    referenced = set(occurrences) - set(truncated)
    return {
        "occurrences": {
            url: sorted(files) for url, files in sorted(occurrences.items()) if url not in truncated
        },
        "truncated_doc_references": {
            url: sorted(occurrences[url]) for url in truncated
        },
        "files_scanned_with_hits": per_file,
        "referenced_count": len(referenced),
        "on_disk_count": len(on_disk),
        "missing_on_disk": sorted(referenced - on_disk),
        "orphans_on_disk": sorted(on_disk - referenced),
    }


def mapping() -> dict[str, Any]:
    sys.path.insert(0, str(API_DIR))
    from app import constants as const  # noqa: PLC0415
    from app.domains import creative  # noqa: PLC0415

    constants = {
        name: value
        for name, value in vars(const).items()
        if name.startswith(("IMG_", "VID_")) and isinstance(value, str)
    }
    url_to_const: dict[str, list[str]] = {}
    for name, url in constants.items():
        url_to_const.setdefault(url, []).append(name)

    plans = {int(p["id"]): p for p in creative.CREATIVE_PLANS}
    jobs = {int(j["id"]): j for j in creative.GENERATION_JOBS}
    assets: list[dict[str, Any]] = []
    problems: list[str] = []
    for asset in creative.GENERATED_ASSETS:
        url = str(asset["url"])
        rel = url.removeprefix("/uploads/")
        path = UPLOADS / rel
        plan = plans.get(int(asset["creative_plan_id"]))
        job_id = asset.get("generation_job_id")
        job = jobs.get(int(job_id)) if job_id is not None else None
        suffix = path.suffix.lower()
        expected_type = "video" if suffix == ".mp4" else "image"
        check = {
            "asset_id": asset["id"],
            "product_id": asset["product_id"],
            "product_name": creative.PRODUCTS[int(asset["product_id"])]["name"],
            "creative_plan_id": asset["creative_plan_id"],
            "plan_type": plan.get("type") if plan else None,
            "generation_job_id": job_id,
            "asset_type": asset["asset_type"],
            "expected_type": expected_type,
            "url": url,
            "constants": url_to_const.get(url, []),
            "exists": path.is_file(),
            "plan_matches_product": bool(plan and int(plan["product_id"]) == int(asset["product_id"])),
            "job_result_matches": (
                None
                if job is None
                else str(job.get("result", {}).get("url")) == url
            ),
            "declared_size": asset.get("size"),
            "declared_duration": asset.get("duration"),
        }
        if not check["exists"]:
            problems.append(f"asset {asset['id']} 文件不存在：{url}")
        if check["asset_type"] != expected_type:
            problems.append(f"asset {asset['id']} asset_type={check['asset_type']} 与扩展名不符")
        if plan is None:
            problems.append(f"asset {asset['id']} creative_plan_id 不存在")
        elif not check["plan_matches_product"]:
            problems.append(f"asset {asset['id']} 方案归属商品不一致")
        if job_id is not None and job is None:
            problems.append(f"asset {asset['id']} generation_job_id 不存在")
        if job is not None and not check["job_result_matches"]:
            problems.append(f"asset {asset['id']} 任务结果 URL 不一致")
        assets.append(check)

    per_product: dict[str, dict[str, int]] = {}
    for item in assets:
        bucket = per_product.setdefault(
            str(item["product_id"]), {"image": 0, "video": 0, "total": 0}
        )
        bucket[item["asset_type"]] = bucket.get(item["asset_type"], 0) + 1
        bucket["total"] += 1
    return {
        "assets": assets,
        "assets_total": len(assets),
        "per_product_counts": per_product,
        "image_files": sum(1 for a in assets if a["expected_type"] == "image"),
        "video_files": sum(1 for a in assets if a["expected_type"] == "video"),
        "problems": problems,
        "constants_total": len(constants),
    }


def runtime_checks() -> dict[str, Any]:
    sys.path.insert(0, str(API_DIR))
    from fastapi.testclient import TestClient  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415

    client = TestClient(app)
    urls = sorted(
        "/uploads/" + p.relative_to(UPLOADS).as_posix()
        for p in UPLOADS.rglob("*")
        if p.is_file()
    )
    results: list[dict[str, Any]] = []
    for url in urls:
        response = client.get(url)
        results.append(
            {
                "url": url,
                "status": response.status_code,
                "content_type": response.headers.get("content-type"),
                "content_length": response.headers.get("content-length"),
                "accept_ranges": response.headers.get("accept-ranges"),
                "first_bytes": response.content[:8].hex(),
                "body_bytes": len(response.content),
            }
        )

    video_url = next((u for u in urls if u.endswith(".mp4")), None)
    image_url = next((u for u in urls if u.endswith(".png")), None)
    range_checks: list[dict[str, Any]] = []
    for label, url in (("video", video_url), ("image", image_url)):
        if not url:
            continue
        response = client.get(url, headers={"Range": "bytes=0-99"})
        range_checks.append(
            {
                "target": label,
                "url": url,
                "status": response.status_code,
                "content_range": response.headers.get("content-range"),
                "content_length": response.headers.get("content-length"),
                "body_bytes": len(response.content),
                "content_type": response.headers.get("content-type"),
            }
        )

    head = client.head(video_url) if video_url else None
    return {
        "get": results,
        "range": range_checks,
        "head_video": (
            {
                "status": head.status_code,
                "content_type": head.headers.get("content-type"),
                "content_length": head.headers.get("content-length"),
                "accept_ranges": head.headers.get("accept-ranges"),
            }
            if head is not None
            else None
        ),
    }


def metadata_mismatches(rows: list[dict[str, Any]], mapped: dict[str, Any]) -> list[str]:
    """比对 fixture 声明值与真实容器尺寸/时长。"""
    by_url = {row["url"]: row for row in rows}
    issues: list[str] = []
    for asset in mapped["assets"]:
        row = by_url.get(asset["url"])
        if row is None:
            continue
        declared = asset.get("declared_size")
        video = row.get("video") or {}
        actual_width = video.get("width") or row.get("width")
        actual_height = video.get("height") or row.get("height")
        if declared and actual_width and actual_height:
            width, height = (int(part) for part in declared.split("*", 1))
            if (actual_width, actual_height) != (width, height):
                issues.append(
                    f"asset {asset['asset_id']} size 声明 {declared}，实际 {actual_width}x{actual_height}"
                )
        duration = asset.get("declared_duration")
        if duration is not None and video.get("available"):
            if abs(float(video["duration"]) - float(duration)) > 0.5:
                issues.append(
                    f"asset {asset['asset_id']} duration 声明 {duration}s，实际 {video['duration']}s"
                )
    return issues


def main() -> None:
    rows = inventory()
    hashes: dict[str, list[str]] = {}
    for row in rows:
        hashes.setdefault(row["sha256"], []).append(row["url"])
    mapped = mapping()
    report = {
        "uploads_dir": UPLOADS.as_posix(),
        "inventory": rows,
        "duplicate_hashes": {h: urls for h, urls in hashes.items() if len(urls) > 1},
        "references": scan_references(),
        "mapping": mapped,
        "metadata_mismatches": metadata_mismatches(rows, mapped),
        "runtime": runtime_checks(),
    }
    report["totals"] = {
        "files": len(rows),
        "png_suffix": sum(1 for r in rows if r["path"].endswith(".png")),
        "mp4_suffix": sum(1 for r in rows if r["path"].endswith(".mp4")),
        "actual_png": sum(1 for r in rows if r["container"] == "png"),
        "actual_jpeg": sum(1 for r in rows if r["container"] == "jpeg"),
        "actual_mp4": sum(1 for r in rows if r["container"] == "mp4"),
        "suffix_mismatches": [
            {"url": r["url"], "container": r["container"], "suffix": Path(r["path"]).suffix}
            for r in rows
            if r["container"]
            != {
                ".png": "png",
                ".jpg": "jpeg",
                ".jpeg": "jpeg",
                ".webp": "webp",
                ".mp4": "mp4",
            }.get(Path(r["path"]).suffix.lower())
        ],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
