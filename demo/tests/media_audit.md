# Media Asset Audit — Fixed-Data Demo

- **Date:** 2026-11-27
- **Worktree:** `D:\workspace\Commerce-Operations-Assistant-demo`
- **Branch / HEAD:** `feature/docker-demo` @ `012b792` (working tree has 17 uncommitted changes; audit reflects the working tree as found)
- **Scope:** `demo/api/assets/uploads/**` (13 files), their references in `demo/api/app/**` and `demo/tests/**`, fixture mapping, `web/src` URL handling, and in-process HTTP delivery.
- **Method:** SHA-256, magic-byte sniffing, Pillow, ffprobe/ffmpeg, static reference scan, FastAPI `TestClient` GET/HEAD/Range. Manual visual inspection of all 6 images and 3 sampled frames per video (10% / 50% / 90% of duration). Read-only: no asset, code, web, compose, or doc file was modified.
- **Reproduction:** `python demo/tests/media_audit.py` (mechanical checks; prints JSON).

## Verdict

| Question | Result |
|---|---|
| 13/13 files present? | **Yes** — 6 PNG-suffixed + 7 MP4-suffixed |
| 13/13 referenced? | **Yes** — 13/13 literal URLs in `constants.py:54-67`, all used by `catalog.py`/`creative.py`; **0 missing, 0 orphans** |
| Duplicate files? | **No** — 13 distinct SHA-256; 7 distinct video-stream MD5 |
| `asset_type` vs file type? | **Match** — 6 image rows map to image files, 7 video rows map to MP4 |
| Actual container vs suffix? | **Mismatch** — all 6 `.png` files are **JPEG** (`ff d8 ff`), served as `image/png` |
| HTTP delivery? | **13/13 HTTP 200**, correct lengths, `Accept-Ranges: bytes`; Range → **206** |
| Fixture metadata accuracy? | **Images exact** (1024×1024); **all 7 video resolutions wrong** (declared 1280×720, actual 1344×768), and **4/7 durations wrong** (declared 10 s, actual 4.458/6.583 s) |
| Visual content vs assigned product? | **Poor** — 1 match, 3 partial, 8 clear mismatches, 1 unclear (see §3.3) |
| Licensing/placeholder? | No visible watermarks; all 13 carry **MiniMax / TC260 AIGC** labels; fabricated nutrition/label text |

**Bottom line:** the media pipeline is technically healthy (present, referenced, served, seekable, no duplicates), but the **asset-to-product mapping is semantically wrong for most of the set**. The cup product shows a kite video, the mask product shows cookies and a kite, and the coffee product shows snack sticks. This is the main demo risk.

---

## 1. Inventory

### 1.1 Images (6)

All are **1024×1024, RGB, actual JPEG (JFIF)** despite the `.png` suffix; served by extension as `image/png`.

| # | File under `assets/uploads/` | Bytes | SHA-256 | Actual | Dims | Served as |
|---|---|---|---:|---|---|---|
| 1 | `generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png` | 151,027 | `2ea0ce9e71afe90697b8b19b0bacf3e828ab6482927f07e62d2107b3576cb61d` | JPEG | 1024×1024 | `image/png` |
| 2 | `generated/main-image-plan-103-05b5fdc26d494c1fb3f9d59526fc1fc6.png` | 322,122 | `0ba3704ee5787010ddb3eeeeb2fb2b7c71962d0b9074e386aedaf53e5cc64792` | JPEG | 1024×1024 | `image/png` |
| 3 | `generated/main-image-plan-19-8736fd09d4cc446f8ed2fb40e75e8057.png` | 211,475 | `93f27bc851a12b0b6cf501530c01eeee2b19cc53b8a071dcbf7c21570eec0391` | JPEG | 1024×1024 | `image/png` |
| 4 | `generated/main-image-plan-20-1a744ee95007480194b6aaca5968e9f8.png` | 238,774 | `47a351ab4689c3e37117b2936581a888154d3ede2ccdc7b20e4e66a6c07529e2` | JPEG | 1024×1024 | `image/png` |
| 5 | `generated/main-image-plan-7-2e43f113e78b4d4c9be0195f071d5966.png` | 255,519 | `b9fa88654e51619bc0438a18688b6528d30367908059a3f1f773519f11f2794e` | JPEG | 1024×1024 | `image/png` |
| 6 | `generated/main-image-plan-95-5eaef2f386214677b96da465f814e872.png` | 294,683 | `1f48253ae90a7b38badd58f82c6e6fc4d687091697b1dd016275040373d0aa07` | JPEG | 1024×1024 | `image/png` |

Magic bytes for every image: `ff d8 ff e0 00 10 4a 46` (JPEG SOI + JFIF APP0).

### 1.2 Videos (7)

All: **MP4 (`ftyp`/`isom`)**, H.264 High profile level 3.2, `yuv420p`, BT.709, progressive, 24 fps, AAC audio, **1344×768**. The `moov` atom is at the **end** of every file (not faststart).

| # | File under `assets/uploads/` | Bytes | SHA-256 | Duration | Resolution | Stream MD5 (video) |
|---|---|---|---:|---|---:|---|---|
| 7 | `generated-videos/video-plan-106-5919ee1005994a16b12f7c2a74f39fc9.mp4` | 1,366,529 | `01d09fa97477d30c30f003df5779eca9da34816dd8e21cc5479b527cea660a00` | 10.125 s | 1344×768 | `957f798ab7f40c0afdb1c2987c98972f` |
| 8 | `generated-videos/video-plan-107-c1ba0ac8e8914dc98d511fb1e18e3410.mp4` | 1,090,884 | `45c5877c15b22c6e014060eb6535403f04e4b121b4eabf2304ed5d962a9a1611` | 10.125 s | 1344×768 | `101004e62e29d0777c094150300b3388` |
| 9 | `generated-videos/video-plan-2-523b0f3963404d04b5a1bad84348f613.mp4` | 473,105 | `1a0313af6f2a861b6433f8bbea7b3937312f08cb47729cc65596feaf06eacc76` | 6.583 s | 1344×768 | `7c767ea174ee08e89b6634e0f7403aa3` |
| 10 | `generated-videos/video-plan-2-84e57cd1089648cc8c577128bcecd698.mp4` | 604,849 | `3b1ca8f8c1bb1b53b9b9f0ec507c28799d7e2b158e4173ba21019f6ed4bdaa6c` | 6.583 s | 1344×768 | `92123097df77b614d63777342a44c0ae` |
| 11 | `generated-videos/video-plan-26-f406d64b7c7e4f81ab32f2fb1d405b7c.mp4` | 532,182 | `1dc2d07b9b48ab403fbc38323ef017de5d0d54a0aadc3460dd704da63d94befc` | 4.458 s | 1344×768 | `eb91e9389406b40648e17ece13e40938` |
| 12 | `generated-videos/video-plan-43-2dc85e90778a4069b58ae10a1c59884c.mp4` | 734,884 | `1a394a81c85481a67976501d7b8abd02716418bd21936dcb068834c7eceb651e` | 4.458 s | 1344×768 | `7291cbabe28ebe79d259d542704d3815` |
| 13 | `generated-videos/video-plan-99-5beaf762f7c34306bb410979ba6ff47f.mp4` | 1,409,311 | `340cc98b6ec9a6c938c38dd7e3a3e236f94e678b51f8d8c692e2afe811592bec` | 10.125 s | 1344×768 | `b1730aafec242c1369b1d0dfb5913a25` |

Video magic bytes: `00 00 00 20 66 74 79 70` (`ftyp` box).

### 1.3 Totals, duplicates, footprint

- **13 files / 7,685,344 bytes (7.33 MiB)**: images 1,473,600 B; videos 6,211,744 B.
- Largest: `main-image-plan-103...png` 322,122 B; `video-plan-99...mp4` 1,409,311 B.
- **0 duplicate SHA-256**, **0 duplicate video-stream MD5**.
- Three video durations repeat in pairs (10.125, 6.583, 4.458 s), but the streams are distinct.

---

## 2. Reference integrity

Scan roots: `demo/api/app/**` and `demo/tests/**` (`.py`, `.md`, `.txt`, `.json`, `.yaml`, `.yml`), excluding this report and `media_audit.py`.

- **Referenced: 13/13**; **missing: 0**; **orphans: 0**.
- The only literal `/uploads/...` strings in application code are the 13 constants in `demo/api/app/constants.py:54-67`. Every constant is imported and used outside that file:
  - `catalog.py`: all 6 image constants (product `images`, competitor/snapshot `main_image`).
  - `creative.py`: all 13 constants (`IMAGES_BY_PRODUCT`/`VIDEOS_BY_PRODUCT` at lines 74-88, plans at 905-1266, jobs at 1272-1456, `GENERATED_ASSETS` at 1462-1736).
- `demo/tests/docker_verify.md` contains 2 full URL references (asset 1) and 4 intentionally truncated `...` references; the truncated ones are documentation abbreviations, not broken paths.
- `demo/tests/verify_demo.py:1771-1772` resolves URLs dynamically from API responses and checks `(ASSETS / relative).is_file()`; it does not assert MIME or media metadata.
- **Semantic re-use note (low):** `IMG_OAT_ALT` and `IMG_COFFEE_ALT` are also used as **competitor** main images/snapshots (`catalog.py:817,847,909,931,999`), so competitor cards display the brand's own generated creative.

---

## 3. Product mapping

### 3.1 Fixture mapping (13 `GENERATED_ASSETS` rows)

Source: `creative.py:1462-1736`; product names from `creative.py:25-71`; plans from `creative.py:905-1266`; jobs from `creative.py:1272-1456`.

| Asset | URL / constant | Product | Plan (type) | Job | Type | Declared | Actual | Visual fit |
|---:|---|---|---|---|---|---|---|---|
| 1 | `generated/main-image-plan-102...png` / `IMG_OAT_MAIN` | 1 低糖燕麦饼干 | 101 (main_image) | 1001 | image | 1024×1024 | 1024×1024 JPEG | **MATCH** — oatmeal cookie pack |
| 2 | `generated/main-image-plan-103...png` / `IMG_OAT_ALT` | 1 低糖燕麦饼干 | 101 (main_image) | null | image | 1024×1024 | 1024×1024 JPEG | **PARTIAL** — oat cookies in office drawer; not the "ingredients/packaging proof" described |
| 3 | `generated-videos/video-plan-106...mp4` / `VID_OAT_1` | 1 低糖燕麦饼干 | 102 (video_script) | 1002 | video | 1280×720, 10 s | 1344×768, 10.125 s | **PARTIAL** — low-sugar oat-cookie office ad; price overlay ¥19.9 ≠ ¥29.90; not the commuting-breakfast script |
| 4 | `generated-videos/video-plan-107...mp4` / `VID_OAT_2` | 1 低糖燕麦饼干 | 102 (video_script) | null | video | 1280×720, 10 s | 1344×768, 10.125 s | **PARTIAL** — generic snack box at ¥32.9/¥29.9; different packaging from asset 1 |
| 5 | `generated/main-image-plan-19...png` / `IMG_COFFEE_MAIN` | 2 便携冷萃咖啡液 | 201 (main_image) | 1003 | image | 1024×1024 | 1024×1024 JPEG | **UNCLEAR** — flat beige stick/pack with gibberish callouts; not recognizable as cold brew |
| 6 | `generated/main-image-plan-20...png` / `IMG_COFFEE_ALT` | 2 便携冷萃咖啡液 | 201 (main_image) | null | image | 1024×1024 | 1024×1024 JPEG | **MISMATCH** — woman eating an oat cookie; no coffee |
| 7 | `generated-videos/video-plan-2-523b...mp4` / `VID_COFFEE_1` | 2 便携冷萃咖啡液 | 202 (video_script) | null | video | 1280×720, 10 s | 1344×768, 6.583 s | **MISMATCH** — woman eating a wafer stick in a kitchen; no cold brew |
| 8 | `generated-videos/video-plan-2-84e...mp4` / `VID_COFFEE_2` | 2 便携冷萃咖啡液 | 202 (video_script) | null | video | 1280×720, 10 s | 1344×768, 6.583 s | **MISMATCH** — "低卡脆" snack bag, 16:00 kitchen scene; no coffee |
| 9 | `generated/main-image-plan-7...png` / `IMG_CUP_MAIN` | 3 轻量保温杯 | 301 (main_image) | 1005 | image | 1024×1024 | 1024×1024 JPEG | **MISMATCH** — puffed-snack ad at ¥29.90; no thermos cup (cup price is ¥129) |
| 10 | `generated-videos/video-plan-26...mp4` / `VID_CUP` | 3 轻量保温杯 | 302 (video_script) | null | video | 1280×720, 10 s | 1344×768, 4.458 s | **MISMATCH** — family/kite in a park; no cup, no packing/temperature test |
| 11 | `generated/main-image-plan-95...png` / `IMG_MASK_MAIN` | 4 水润修护面膜 | 401 (main_image) | null | image | 1024×1024 | 1024×1024 JPEG | **MISMATCH** — "Low Sugar" cookie box and nutrition facts; no face mask |
| 12 | `generated-videos/video-plan-43...mp4` / `VID_MASK` | 4 水润修护面膜 | 402 (video_script) | 1008 | video | 1280×720, 10 s | 1344×768, 4.458 s | **MISMATCH** — kite assembly/flight; no mask or application |
| 13 | `generated-videos/video-plan-99...mp4` / `VID_EXTRA` | 4 水润修护面膜 | 402 (video_script) | null | video | 1280×720, 10 s | 1344×768, 10.125 s | **MISMATCH** — office woman eating a cookie; no mask |

`asset_type` vs file suffix: **13/13 consistent** (6 image rows ↔ 6 image files; 7 video rows ↔ 7 MP4s). Plan ownership and job-result URLs are internally consistent: `plan_matches_product=true` for all 13, and every non-null job's `result.url` equals the asset URL.

### 3.2 Counts per product

| Product | Images | Videos | Total | Plan IDs | Job IDs |
|---|---:|---:|---:|---|---|
| 1 低糖燕麦饼干 | 2 | 2 | 4 | 101, 102 | 1001, 1002 |
| 2 便携冷萃咖啡液 | 2 | 2 | 4 | 201, 202 | 1003, 1004 (failed) |
| 3 轻量保温杯 | 1 | 1 | 2 | 301, 302 | 1005, 1006 (cancelled) |
| 4 水润修护面膜 | 1 | 2 | 3 | 401, 402 | 1007 (running), 1008 |
| 5 蓝牙运动耳机 | 0 | 0 | 0 | none | none |
| **Total** | **6** | **7** | **13** | 8 plans | 8 jobs |

Product 5 has `images: []`, `platform_status: 待上架` (`catalog.py:255-269`) and no creative plans; the zero-media state appears intentional, but confirm it is meant to demo the empty state.

### 3.3 Visual content check (manual, sampled)

All 6 images were viewed in full; each video was sampled at 10% / 50% / 90% of duration.

| Asset | Observed content | Fit |
|---|---|---|
| 1 (102) | Oatmeal cookie twin pack on beige, nutrition panel | Match product; label text is AI-gibberish |
| 2 (103) | Overhead office desk, hand taking oat-cookie sachets from a drawer, coffee cup | Product-consistent, but not "ingredients proof" |
| 3 (106) | Office woman at 15:00; hands holding "Low-Sugar Oat Cookie"; woman eating it; ¥19.9 overlay | Product family fits; script/price do not |
| 4 (107) | Snack box "新振控制" at ¥32.9/¥29.9, nutrition panel, woman holding box | Partial; generic snack, packaging differs |
| 5 (19) | Close-up of a flat beige stick/paper object on a textured tray; callouts read "ENITO FLBE", "SAFE MATERIALS" | Unclear / not cold brew |
| 6 (20) | Smiling woman in an office holding an oat cookie | Wrong product (cookie, not coffee) |
| 7 (2-523b) | Woman in a kitchen eating a chocolate/wafer stick | Wrong product |
| 8 (2-84e) | Woman at 16:00 in a kitchen; "低卡脆" snack bag | Wrong product |
| 9 (7) | Ad-style snack pouch "29.90", puffed snacks, multiple price callouts | Wrong product (snack, not thermos cup) |
| 10 (26) | Family flying a kite in a park; kite assembly close-ups | Wrong product |
| 11 (95) | "Low Sugar" cookie box + large nutrition-facts panel | Wrong product (cookies, not mask) |
| 12 (43) | Kite close-ups; child flying a kite in a field | Wrong product |
| 13 (99) | Woman at an office desk; close-up of her eating a cookie | Wrong product |

**Fit tally: 1 match, 3 partial, 8 clear mismatches, 1 unclear.** The assets look like a mixed pool of generic food/lifestyle clips; the fixture assignment by product order (1→oat, 2→coffee, 3→cup, 4→mask) does not follow the actual visual content. Filenames retain original plan IDs (`plan-2`, `plan-7`, `plan-19`, `plan-26`, `plan-43`, `plan-95`, `plan-99`, `plan-102/103/106/107`) that do not correspond to the demo plan IDs (`101/102/201/202/301/302/401/402`), which supports the "reassigned without re-checking content" hypothesis.

---

## 4. HTTP delivery evidence

### 4.1 GET every referenced URL (in-process `TestClient`)

All 13 returned **200**, with a content length exactly equal to the on-disk byte size, `Accept-Ranges: bytes`, and no `X-Content-Type-Options: nosniff`.

| # | URL (short) | Status | Content-Type | Content-Length | First bytes |
|---:|---|---:|---|---:|---|
| 1 | `/uploads/generated/main-image-plan-102...png` | 200 | `image/png` | 151,027 | `ffd8ffe000104a46` |
| 2 | `/uploads/generated/main-image-plan-103...png` | 200 | `image/png` | 322,122 | `ffd8ffe000104a46` |
| 3 | `/uploads/generated/main-image-plan-19...png` | 200 | `image/png` | 211,475 | `ffd8ffe000104a46` |
| 4 | `/uploads/generated/main-image-plan-20...png` | 200 | `image/png` | 238,774 | `ffd8ffe000104a46` |
| 5 | `/uploads/generated/main-image-plan-7...png` | 200 | `image/png` | 255,519 | `ffd8ffe000104a46` |
| 6 | `/uploads/generated/main-image-plan-95...png` | 200 | `image/png` | 294,683 | `ffd8ffe000104a46` |
| 7 | `/uploads/generated-videos/video-plan-106...mp4` | 200 | `video/mp4` | 1,366,529 | `0000002066747970` |
| 8 | `/uploads/generated-videos/video-plan-107...mp4` | 200 | `video/mp4` | 1,090,884 | `0000002066747970` |
| 9 | `/uploads/generated-videos/video-plan-2-523b...mp4` | 200 | `video/mp4` | 473,105 | `0000002066747970` |
| 10 | `/uploads/generated-videos/video-plan-2-84e...mp4` | 200 | `video/mp4` | 604,849 | `0000002066747970` |
| 11 | `/uploads/generated-videos/video-plan-26...mp4` | 200 | `video/mp4` | 532,182 | `0000002066747970` |
| 12 | `/uploads/generated-videos/video-plan-43...mp4` | 200 | `video/mp4` | 734,884 | `0000002066747970` |
| 13 | `/uploads/generated-videos/video-plan-99...mp4` | 200 | `video/mp4` | 1,409,311 | `0000002066747970` |

Response headers for asset 1: `content-type: image/png`, `accept-ranges: bytes`, `content-length: 151027`, `last-modified`, `etag`; **no** `content-security-policy`, `x-content-type-options`, or explicit `cache-control`.

### 4.2 Range / HEAD (video seeking)

| Request | Status | Content-Range | Body | Notes |
|---|---:|---|---:|---|
| `GET /uploads/generated-videos/video-plan-106...mp4` + `Range: bytes=0-99` | **206** | `bytes 0-99/1366529` | 100 B | `video/mp4` |
| `GET /uploads/generated/main-image-plan-102...png` + `Range: bytes=0-99` | **206** | `bytes 0-99/151027` | 100 B | `image/png` |
| `HEAD /uploads/generated-videos/video-plan-106...mp4` | **200** | — | 0 B body | `content-length: 1366529`, `accept-ranges: bytes` |

Starlette `FileResponse`/`StaticFiles` range support is working; browser video seeking is supported. Note that every MP4 has `moov` **after** `mdat` (no `+faststart`), so the player fetches the tail via a range request before it can seek; fine for 0.5–1.4 MB local files, suboptimal over a slow remote link.

---

## 5. Frontend expectations (`web/src`)

- The API returns **relative** `/uploads/...` paths (`constants.py:54-67`). The product page converts them with `absoluteMediaUrl()`:

  ```ts
  function absoluteMediaUrl(url: string): string {
    if (url.startsWith("http://") || url.startsWith("https://")) return url;
    return `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"}${url}`;
  }
  ```

  Locations: `web/src/app/products/[id]/page.tsx:3459-3464` (`absoluteImageUrl()` delegates to it); `web/src/app/products/[id]/generation-jobs/[jobId]/page.tsx:279-284`.
- Media rendering uses plain `<img>` (no `next/image`) and `<video controls>`:
  - product page `:849-862` (asset library), `:1266-1272` (plan video), `:1404-1409` (plan image), plus `:900`, `:1039`, `:2043`, `:2361`;
  - job page `:132-143`.
- **No `poster` and no `preload` attribute exists anywhere in `web/src`.** Consequence: video shows a black box until the first frame/metadata loads. Local files are small, so the practical impact is low; adding `poster` (prefer a matching product image) or `preload="metadata"` improves first paint.
- Videos use `aspect-video` (16:9) with `object-contain`; actual 1344×768 is 7:4 (1.75), so there is a small pillarbox. Harmless.
- **MIME mismatch is currently tolerated**: the frontend uses plain `<img>`, so the browser sniffs and decodes the JPEG even though the response says `image/png`; FastAPI does not send `nosniff`. Introducing `next/image` (sharp validates content), a `nosniff` header, or a strict CDN would turn this into a visible failure.
- **Base URL wiring:**
  - `docker-compose.demo.yml:55` bakes `NEXT_PUBLIC_API_BASE_URL` = `http://127.0.0.1:8020` into the web image (build arg); `:64` sets the same at runtime.
  - `.env.demo.example:5` documents `http://127.0.0.1:8020`.
  - `web/Dockerfile:38-39` defaults the build arg to `http://127.0.0.1:8000`.
  - The view of the product page is server-rendered, but `NEXT_PUBLIC_*` values are inlined by Next at build time. Changing the API port/host without **rebuilding** the web image will leave stale URLs in SSR output and client bundles.
  - `127.0.0.1` only works when the browser runs on the Docker host. If the demo is opened from another machine (LAN/remote), images and videos point at the viewer's own loopback and fail; set the host IP/domain and rebuild, or front both services behind one origin.
- CORS is `allow_origins=["*"]` (`main.py:36-42`); media tags do not require CORS, and range requests work cross-origin.

---

## 6. Risks

| # | Severity | Risk | Evidence |
|---:|---|---|---|
| 1 | **Critical** | **Wrong product visuals.** Most assets do not depict the product they are mapped to. Cup → kite, mask → cookies/kite, coffee → snack sticks, etc. A demo walkthrough will show visibly incorrect media. | §3.3; `creative.py:74-88,1462-1736` |
| 2 | **High** | **JPEG bytes in `.png` files.** All 6 images are JPEG, served as `image/png` by extension. Browsers render them today, but strict clients, some OS viewers, `next/image`, or a `nosniff` proxy will reject or mis-handle them. | §1.1, §4.1; already noted in `docker_verify.md:192` |
| 3 | **Medium** | **Fixture metadata is inaccurate for every video.** All 7 declare `1280*720` but are `1344×768`; 4 of 7 declare 10 s but are 4.458/6.583 s (the other 3 are 10.125 s). `asset_metadata.aspect_ratio` says `16:9`; actual 7:4. The UI prints these values next to the video. | §1.2, §3.1; `creative.py:1514-1522,1534-1543,...` |
| 4 | **Medium** | **Job/asset narrative inconsistency.** Jobs 1004 (failed), 1006 (cancelled), 1007 (running) still have assets for the same plans, while 8/13 assets have `generation_job_id: null` (including assets on plans whose jobs succeeded). Users may ask how a failed job produced a "通过" asset. | `creative.py:1343-1432,1462-1736` |
| 5 | **Medium** | **Fixed API base URL baked into the web image.** `127.0.0.1:8020` breaks for LAN/remote viewers; changing `.env.demo` without rebuilding leaves stale URLs. | `docker-compose.demo.yml:51-65`, `web/Dockerfile:38-39`, `.env.demo.example:5` |
| 6 | **Medium** | **AI label/text artifacts and fabricated claims.** Packaging carries gibberish English/Chinese ("ENITO FLBE", "新振控制", "CoFirine") and invented nutrition panels / "0 sugar", "低卡" claims. Undermines credibility and is unsafe to reuse as real ad copy. | §3.3 visual inspection |
| 7 | **Medium (legal/compliance)** | **AIGC provenance metadata.** All 13 assets are MiniMax-generated and carry TC260 AIGC labels (images: EXIF UserComment tag 0x9286; videos: MP4 `AIGC` format tag, with `ContentProducer: MiniMax`). Re-encoding/transcoding strips them; publishing without labels may violate applicable AI-content labeling rules. Verify MiniMax commercial-use terms. No watermarks were visible in the inspected images or sampled frames. | EXIF/ffprobe inspection |
| 8 | **Low** | **No faststart / no poster / no preload.** `moov` is after `mdat` in all videos; videos show black until data loads; minor pillarboxing from 7:4 in a 16:9 container. | §1.2, §4.2, §5 |
| 9 | **Low** | **Product 5 has no media and no plans.** Probably an intentional "待上架" empty state, but confirm it is not an accidental omission. | `catalog.py:255-269`; `creative.py` has no product-5 plan |
| 10 | **Low** | **Cross-entity reuse.** `IMG_OAT_ALT` and `IMG_COFFEE_ALT` also appear as competitor main images, so a competitor card shows the brand's own creative. | `catalog.py:817,847,909,931,999` |
| 11 | **Low** | **Large files?** Not an issue: 7.33 MiB total, max 1.34 MiB per video, ~1.1 Mbps. Docker image growth is negligible. | §1.3 |

No unused assets, no missing assets, no byte-identical duplicates.

---

## 7. Recommendations

**P0 — fix the product/content mapping before any demo**
1. Reassign or regenerate media so each asset depicts its product/plan: cup video should show the cup and packing/temperature test; mask video should show mask application; coffee images/videos should show the cold-brew stick/liquid; mask image should show a mask; cup image should show the cup. The current filenames and content suggest the assets came from a different product pool.
2. After reassignment, spot-check every product page (product 1–4) and every generation-job result page; the "asset library" grid is where mismatches are most visible.

**P1 — fix the technical mismatches**
3. Make the image encoding match the extension: either re-encode the 6 JPEGs to real PNG, or rename them to `.jpg` and update `constants.py:54-59`, filenames, fixtures, tests, and docs. Renaming is cheaper and avoids quality loss; a real PNG re-encode will roughly double image bytes.
4. Correct video metadata in the fixtures: `size` → `1344*768`, `duration` → 10 / 7 / 4 (or actual decimals), and `asset_metadata.aspect_ratio` → `7:4` or `1344x768`. Keep the UI label honest.
5. Extend `demo/tests/verify_demo.py` to assert:
   - magic-byte container matches the suffix and the served `Content-Type`;
   - Pillow/ffprobe dimensions and duration match the fixture fields;
   - every `GENERATED_ASSETS.url` is reachable and has a non-zero body.
   This would have caught items 2 and 3 automatically.

**P2 — robustness and UX**
6. Add `poster` (a matching product image) and/or `preload="metadata"` to the three `<video>` elements; consider `-movflags +faststart` if videos will ever be served over a WAN.
7. Resolve the job/asset contradiction: either attach assets to the succeeded job, or annotate the null-job assets as "手动上传/历史素材" in the UI/fixture so a failed or cancelled job does not appear to have produced them.
8. Document that `NEXT_PUBLIC_API_BASE_URL` is baked at build time: changing `DEMO_API_PORT` or deploying to a LAN host requires rebuilding the web image with the browser-visible URL. For remote demos, prefer a same-origin reverse proxy and relative `/uploads` URLs.

**P3 — content/compliance**
9. Replace the AI-gibberish packaging/nutrition text with verified mock copy before showing the demo to customers; do not reuse these creatives as real advertising (fabricated "0 sugar"/"低卡" claims).
10. Preserve the AIGC metadata; do not re-encode assets if the labels must remain. Add a visible "AI generated" notice where the demo publishes media, and confirm MiniMax's terms for commercial demonstration use.
11. Confirm product 5's zero-media state is intentional, and consider whether competitor cards should reuse the brand's own creative (`IMG_*_ALT`).

---

## 8. Evidence and reproduction

- **Mechanical audit:** `demo/tests/media_audit.py` — inventory, hashes, magic bytes, Pillow, ffprobe, reference scan, fixture mapping, `TestClient` GET/HEAD/Range. It is read-only.
- **Key code paths:**
  - static mount: `demo/api/app/main.py:17,48-49` (`StaticFiles(directory=UPLOADS_DIR)`);
  - URL constants: `demo/api/app/constants.py:52-67`;
  - product/media maps: `demo/api/app/domains/creative.py:74-88`;
  - assets/plans/jobs: `creative.py:905-1266,1272-1456,1462-1736`;
  - catalog media reuse: `catalog.py:199,216,233,250,817,847,909,931,999`;
  - frontend helper: `web/src/app/products/[id]/page.tsx:3459-3464`, `.../generation-jobs/[jobId]/page.tsx:279-284`;
  - container packaging: `demo/api/Dockerfile:27-28` (`COPY assets ./assets`);
  - demo URL wiring: `docker-compose.demo.yml:51-65`, `web/Dockerfile:38-39`, `.env.demo.example:5`;
  - existing MIME caveat: `demo/tests/docker_verify.md:192`.
- **Environment used for HTTP checks:** Python 3.12, FastAPI 0.139.2, Starlette 1.6.0, Pillow 12.1.0, ffprobe/ffmpeg 8.1.2. Range behavior is Starlette `FileResponse` behavior and is expected to hold for the versions pulled by `demo/api/requirements.txt` (`fastapi>=0.115,<1.0`).
- **No files modified** other than this report and the optional audit script.
