#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Local-only, one selected video at a time. No server and no account access."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / "scripts" / "research-source.mjs"
LIMIT = 500 * 1024**2
MAX_SECONDS = 3600
EXTRACTORS = {
    "youtube": "youtube", "instagram": "instagram", "facebook": "facebook,facebook:reel",
    "tiktok": "tiktok", "x": "twitter", "vimeo": "vimeo", "reddit": "reddit",
    "bluesky": "bluesky", "bilibili": "BiliBili"
}
EXTS = {".mov", ".mp4", ".webm", ".mkv", ".m4v"}
ASR = None


class Problem(Exception):
    """Safe, user-facing diagnostic. Never include subprocess output or private URLs."""


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pending_size(folder):
    total = 0
    for f in folder.glob("source*"):
        try:
            total += f.stat().st_size
        except FileNotFoundError:
            # The downloader may rename a completed fragment between glob and stat.
            continue
    return total


def run(cmd, folder, timeout, data="", limit=False):
    """Bound temporary bytes, runtime and subprocess lifetime, including FFmpeg children."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.PIPE, stdout=out,
                             stderr=err, start_new_session=True)
        deadline = time.monotonic() + timeout
        try:
            p.stdin.write(data.encode())
            p.stdin.close()
            while p.poll() is None:
                if time.monotonic() >= deadline:
                    raise Problem("處理逾時，請改用較短的影片。")
                if limit and pending_size(folder) > LIMIT:
                    raise Problem("超出 500 MiB 下載上限。")
                time.sleep(.08)
        finally:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
        if p.returncode:
            err.seek(0)
            detail = err.read(65536).decode(errors="replace").lower()
            if re.search(r"429|rate.limit|too many requests", detail):
                raise Problem("平台限流，已停止。請稍後再試。")
            if re.search(r"login|sign in|logged.in|private|cookies|source_blocked|403|drm|members.only", detail):
                raise Problem("來源限制或需要登入。請改用有權使用的本機檔案。")
            if "too_large" in detail:
                raise Problem("超出 500 MiB 下載上限。")
            if cmd[0] in ("ffmpeg", "ffprobe"):
                raise Problem("影片格式不支援或內容不完整，請檢查原檔。")
            raise Problem("無法取得公開影片，請核對單片網址或改用本機檔案。")
        out.seek(0)
        return out.read(1048576)


def normalize(raw):
    if len(raw) > 2048:
        raise Problem("連結過長。")
    try:
        return json.loads(run(["node", str(BRIDGE)], ROOT, 10, raw))
    except Problem as exc:
        raise Problem("請貼單支公開影片的完整 HTTPS 網址，勿用個人頁或轉址短鏈。") from exc


def fetch(source, folder):
    if source["platform"] == "threads":
        run(["node", str(BRIDGE), "--threads"], folder, 180, source["url"], True)
        return folder / "source.mp4", {}
    # Positional arguments and a fixed filename. No shell, user configuration or browser state.
    command = [
        sys.executable, "-I", "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs",
        "--no-remote-components", "--no-js-runtimes", "--js-runtimes", "node",
        "--no-playlist", "--playlist-items", "1", "--no-cache-dir", "--no-progress",
        "--use-extractors", EXTRACTORS[source["platform"]], "--abort-on-unavailable-fragments",
        "--socket-timeout", "20", "--retries", "1", "--fragment-retries", "1",
        "--extractor-retries", "0", "--max-filesize", "500M", "--no-simulate",
        "--match-filters", "!is_live & !is_upcoming & duration<=?3600 & availability=?public",
        "--format", "bv*[height<=1080][ext=mp4][vcodec^=avc]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "--merge-output-format", "mp4", "-o", "source.%(ext)s",
        "--print", "after_move:%(.{title,uploader,upload_date,duration,id})j",
        "--", source["url"]
    ]
    output = run(command, folder, 900, limit=True).decode(errors="replace").splitlines()
    media = [f for f in folder.glob("source.*") if f.suffix.lower() in EXTS]
    if len(media) != 1 or len(output) != 1:
        raise Problem("未取得單支完整影片。請檢查來源、時長、檔案大小或登入限制。")
    info = json.loads(output[0])
    return media[0], {k: str(info[k])[:220] for k in ("title", "uploader", "upload_date", "id")
                      if info.get(k) is not None}


def probe(path):
    if not 0 < path.stat().st_size <= LIMIT:
        raise Problem("影片為空或大於 500 MiB。")
    obj = json.loads(run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                          "-f", demux(path), "-show_streams", "-show_format", "-of", "json", str(path)],
                         path.parent, 45))
    video = next((s for s in obj["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    secs = float(obj["format"].get("duration") or 0)
    if not video or not math.isfinite(secs) or not 0 < secs <= MAX_SECONDS:
        raise Problem("需要一支有畫面且長度不超過 60 分鐘的影片。")
    if video["width"] * video["height"] > 4096 * 4096:
        raise Problem("影片解像度過大。")
    return {"duration": round(secs, 3), "width": video["width"], "height": video["height"],
            "video_codec": video["codec_name"],
            "audio_codec": next((s["codec_name"] for s in obj["streams"] if s["codec_type"] == "audio"), None)}


def demux(path):
    return "matroska" if path.suffix.lower() in {".mkv", ".webm"} else "mov"


def ffinput(path):
    return ["-protocol_whitelist", "file", "-f", demux(path), "-i", str(path)]


def prepare(src, folder):
    spec = probe(src)
    target = folder / "video.mp4"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *ffinput(src),
           "-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1"]
    if spec["video_codec"] == "h264":
        cmd.extend(["-c:v", "copy"])
    else:
        cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                    "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-threads", "4"])
    cmd.extend(["-c:a", "copy" if spec["audio_codec"] == "aac" else "aac",
                "-movflags", "+faststart", "-fs", str(LIMIT + 1), str(target)])
    run(cmd, folder, 1200)
    final = probe(target)
    if abs(final["duration"] - spec["duration"]) > 1:
        raise Problem("轉換後長度與來源不符，未保存。")
    return target, final


def stamp(seconds, comma=False):
    ms = round(seconds * 1000)
    sec, ms = divmod(ms, 1000)
    minutes, sec = divmod(sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{sec:02}" + ("," if comma else ".") + f"{ms:03}"


def contact_sheet(video, secs, dest=None):
    dest = dest or video.parent
    from PIL import Image, ImageDraw, ImageFont
    count = min(12, max(1, math.ceil(secs/2)))
    cols = min(4, count)
    sheet = Image.new("RGB", (cols*330, math.ceil(count/cols)*236), "#0e2429")
    draw = ImageDraw.Draw(sheet)
    points = []
    for i in range(count):
        at = round(i*secs/count, 3)
        name = f"frame-{i+1:02}.jpg"
        run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(at), *ffinput(video),
             "-frames:v", "1", "-vf", "scale=640:640:force_original_aspect_ratio=decrease,setsar=1",
             "-q:v", "3", name], dest, 30)
        with Image.open(dest/name) as thumb:
            thumb.thumbnail((320, 202))
            x, y = i%cols*330, i//cols*236
            sheet.paste(thumb, (x+(330-thumb.width)//2, y+(208-thumb.height)//2))
        draw.text((x+12, y+210), f"{i+1:02}    ~{stamp(at)}", fill="#d3f5ed",
                  font=ImageFont.load_default(size=15))
        points.append({"seek_seconds": at, "frame": name})
    sheet.save(dest/"contact-sheet.jpg", quality=90)
    return points


def captions(video):
    """Use a previously installed local model. No implicit model fetch."""
    global ASR
    from faster_whisper import WhisperModel
    if ASR is None:
        ASR = WhisperModel("base", device="cpu", compute_type="int8",
                           cpu_threads=4, local_files_only=True)
    parts, lang = ASR.transcribe(str(video), beam_size=2, vad_filter=True,
                                 condition_on_previous_text=False)
    lines = [dict(start=round(s.start, 3), end=round(s.end, 3), text=s.text.strip())
             for s in parts if s.text.strip()]
    if not lines:
        return {"status":"no_speech"}
    write_captions(video.parent, lines)
    return {"status":"automatic", "language":lang.language, "segments":len(lines)}


def write_captions(folder, rows):
    for ext in ("srt","vtt"):
        body = "WEBVTT\n\n" if ext == "vtt" else ""
        for i, row in enumerate(rows, 1):
            if ext == "srt":
                body += f"{i}\n"
            body += f"{stamp(row['start'],ext=='srt')} --> {stamp(row['end'],ext=='srt')}\n"
            body += row["text"].replace("-->", "→") + "\n\n"
        (folder/f"captions.{ext}").write_text(body, encoding="utf-8")
    (folder/"transcript.txt").write_text("".join(
        f"[{stamp(row['start'])}] {row['text']}\n" for row in rows), encoding="utf-8")


def plain(value):
    # Untrusted metadata cannot introduce Obsidian embeds, HTML, tags or new lines.
    return re.sub(r"[^\w \u3400-\u9fff.,，。？！：、（）\-]", " ", " ".join(str(value).split()))[:150].strip()


def note(record, media, absolute=False):
    def link(filename):
        return (media/filename).as_uri() if absolute else filename
    spec, meta = record["media"], record["metadata"]
    fields = ["---", "type: video-research", "platform: "+record["platform"],
              'acquired: "'+record["acquired"]+'"', 'media_sha256: "'+record["sha256"]+'"',
              "---", "# "+(plain(meta.get("title","")) or "影片研究"), "",
              "來源　"+("[原始貼文]("+record["url"]+")" if record.get("url") else "本機匯入"),
              "", "作者　"+(plain(meta.get("uploader","")) or "未知")+"　／　發布日　"+
              (plain(meta.get("upload_date","")) or "未知"),
              "", f"片長　{stamp(spec['duration'])}　／　{spec['width']} × {spec['height']}",
              "", "[影片]("+link("video.mp4")+")　·　[來源紀錄]("+link("analysis.json")+")"]
    if record["transcription"]["status"] == "automatic":
        fields += ["", "自動轉錄，引用前請核聽。　"+"　·　".join(
            f"[{title}]({link(f)})" for title, f in
            [("逐字稿","transcript.txt"),("SRT","captions.srt"),("VTT","captions.vtt")])]
    elif record["transcription"]["status"] == "skipped":
        fields += ["", "如日後補做字幕，可在[影片資料夾]("+link(".")+")查看逐字稿、SRT 與 VTT。"]
    else:
        fields += ["", "字幕狀態　"+record["transcription"]["status"]]
    fields += ["", "## 畫面索引","", "時間為取樣位置，請回原片確認。", "",
               "![畫面總覽]("+link("contact-sheet.jpg")+")", "",
               "　".join(f"[{stamp(pt['seek_seconds'])}]({link(pt['frame'])})" for pt in record["frames"]),
               "", "## 研究筆記", "", "| 時間 | 畫面或原話 | 我的解讀 | 還需核對 |",
               "|---|---|---|---|", "| | | | |", "", "## 哪些做法可以移植到其他專案？", "", ""]
    return "\n".join(fields)


def index_records(root):
    for file in root.glob("*/analysis.json"):
        if file.is_symlink() or file.parent.is_symlink() or file.parent.name.startswith("."):
            continue
        try:
            item = json.loads(file.read_text())
            if (item.get("schema") == "framepocket/1" and item.get("status") == "ready"
                    and item.get("platform") in (*EXTRACTORS, "threads", "local")
                    and re.fullmatch(re.escape(item["platform"])+r"-[0-9a-f]{16}(-[0-9a-f]{8})?", file.parent.name)):
                yield file.parent, item
        except (OSError, ValueError, AttributeError):
            continue


def lookup(root, field, key):
    for folder, item in index_records(root):
        if item.get(field) != key and not (field == "url" and key in item.get("also_from", [])):
            continue
        video = folder / "video.mp4"
        if video.is_file() and not video.is_symlink() and digest(video)==item.get("sha256"):
            return folder, item
    return None


def publish_note(folder, item, vault):
    if not vault:
        return None
    suffix = folder.name.split("-",1)[-1]
    target = vault/("影片 "+item["platform"]+" "+suffix+".md")
    try:
        if vault.resolve().is_relative_to(ROOT):
            return "影片已保存，請將筆記放在專案外"
        vault.mkdir(exist_ok=True, parents=True)
        with target.open("x", encoding="utf-8") as stream:
            stream.write(note(item, folder, True))
    except FileExistsError:
        return "已保留原有 Obsidian 筆記"
    except OSError:
        return "影片已保存，Obsidian 目錄未能寫入"
    return None


def add_asr(folder, item):
    if not item["media"]["audio_codec"]:
        item["transcription"] = {"status":"no_audio"}
    else:
        try:
            item["transcription"] = captions(folder/"video.mp4")
        except Exception:
            item["transcription"] = {"status":"unavailable"}


def finish(folder, item, vault, reused, progress):
    if vault:
        progress("影片已保存，正在寫入 Obsidian")
    warning = publish_note(folder, item, vault)
    status = item["transcription"]["status"]
    result = "沿用已保存影片" if reused else "已建立研究卡"
    msgs = {"unavailable":"離線字幕模型不可用", "no_speech":"沒有辨識到語音",
            "no_audio":"原片沒有音軌", "automatic":"含 SRT、VTT 與逐字稿"}
    if status == "automatic" and not all((folder/f).is_file() for f in
                                         ["transcript.txt", "captions.srt", "captions.vtt"]):
        msgs["automatic"] = "字幕檔不完整，請檢查影片資料夾"
    return {"state":"reused" if reused else "ready", "folder":str(folder),
            "message":" · ".join(x for x in (result,msgs.get(status),warning) if x)}


def process(raw, root, vault=None, asr=False, progress=lambda s: None):
    local = Path(raw) if raw.startswith("/") else None
    if local:
        if not local.is_file() or local.suffix.lower() not in EXTS:
            raise Problem("請選擇 MP4、MOV、M4V、MKV 或 WebM 檔案。")
        if not 0 < local.stat().st_size <= LIMIT:
            raise Problem("本機檔案為空或大於 500 MiB。")
        source = {"platform":"local","url":None}
    else:
        source = normalize(raw)
    url = source["url"]

    def reuse(result):
        folder, item = result
        changed = False
        if url and url != item["url"] and url not in item.get("also_from",[]):
            item.setdefault("also_from",[]).append(url)
            changed = True
        expected = ["contact-sheet.jpg"] + [f"frame-{n+1:02}.jpg" for n in range(len(item["frames"]))]
        if any(not (folder/f).is_file() or not (folder/f).stat().st_size for f in expected):
            progress("從已保存的影片補回截圖")
            with tempfile.TemporaryDirectory(dir=root, prefix=".repair-") as temp:
                points = contact_sheet(folder/"video.mp4", item["media"]["duration"], Path(temp))
                for image in Path(temp).glob("*.jpg"):
                    target = folder/image.name
                    if not target.exists() or not target.stat().st_size:
                        image.replace(target)
                item["frames"] = points
            changed = True
        if asr and item["transcription"]["status"] in ("skipped","unavailable"):
            progress("補做離線字幕")
            add_asr(folder, item)
            changed = True
        if changed:
            temp = folder/".analysis.tmp"
            save(temp,item)
            temp.replace(folder/"analysis.json")
        card = folder/"research.md"
        if not card.exists():
            with card.open("x", encoding="utf-8") as stream:
                stream.write(note(item, folder))
        return finish(folder,item,vault,True,progress)

    existing = lookup(root,"url",url) if url else None
    if existing:
        return reuse(existing)
    with tempfile.TemporaryDirectory(dir=root,prefix=".incoming-") as tmp:
        work = Path(tmp)
        if local:
            progress("核對本機影片")
            src, info = local.resolve(), {"title":local.stem[:160]}
        else:
            progress("下載 "+source["platform"]+" 公開影片")
            src, info = fetch(source, work)
        sha = digest(src)
        existing = lookup(root,"source_sha256",sha) or lookup(root,"sha256",sha)
        if existing:
            return reuse(existing)
        progress("檢查影音與轉換 MP4")
        folder = work/"ready"
        folder.mkdir()
        video,spec = prepare(src,folder)
        movie_hash = digest(video)
        existing = lookup(root,"sha256",movie_hash)
        if existing:
            return reuse(existing)
        progress("建立時間碼與畫面總覽")
        frames = contact_sheet(video, spec["duration"])
        item = {"schema":"framepocket/1","status":"ready", "platform":source["platform"],
                "url":url,"acquired":now(),"metadata":info, "source_sha256":sha,
                "sha256":movie_hash,"bytes":video.stat().st_size,"media":spec,"frames":frames,
                "transcription":{"status":"skipped"}}
        if asr:
            progress("本機轉錄與字幕")
            add_asr(folder, item)
        save(folder/"analysis.json",item)
        (folder/"research.md").write_text(note(item,folder), encoding="utf-8")
        dest = root/(source["platform"]+"-"+movie_hash[:16])
        if dest.exists():
            dest = root/(dest.name+"-"+os.urandom(4).hex())
        folder.rename(dest)
        return finish(dest,item,vault,False,progress)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("items", nargs="*")
    parser.add_argument("--out", type=Path, default=Path.home()/"Movies"/"Video Research")
    parser.add_argument("--notes", type=Path, help="Optional local Obsidian note folder")
    parser.add_argument("--existing-notes",action="store_true",help="Never recreate disconnected note directories")
    parser.add_argument("--asr",action="store_true",help="Use cached faster-whisper base")
    parser.add_argument("--stdin",action="store_true",help="Read a JSON string array from stdin")
    opts=parser.parse_args()
    values=json.loads(sys.stdin.buffer.readline()) if opts.stdin else opts.items
    if not isinstance(values,list) or not 1 <= len(values) <= 10 or not all(isinstance(s,str) for s in values):
        parser.error("Provide 1–10 public video URLs or absolute local file paths.")
    root = opts.out.expanduser().resolve()
    if root.is_relative_to(ROOT):
        parser.error("Choose a private destination outside the repository.")
    vault = opts.notes.expanduser().absolute() if opts.notes else None
    if vault and vault.is_relative_to(ROOT):
        parser.error("Keep notes outside the repository.")
    os.umask(0o077)
    root.mkdir(parents=True, exist_ok=True)
    failures = 0
    with (root/".writer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            emit(state="failed",index=0,message="另一批研究正在執行。")
            return 2
        for i,raw in enumerate(values):
            try:
                offline = opts.existing_notes and vault and not vault.is_dir()
                result = process(raw.strip(), root, None if offline else vault, opts.asr,
                                 lambda msg:emit(index=i,state="busy",message=msg))
                if offline:
                    result["message"] += " · Obsidian 未連接，已保留本機研究卡"
            except Problem as exc:
                result={"state":"failed","message":str(exc)}
            except FileNotFoundError:
                result={"state":"failed","message":"缺少本機工具、影片或輸出檔。請檢查安裝與路徑。"}
            except Exception as exc:
                result={"state":"failed","message":"處理未完成，請檢查檔案及儲存空間。"+type(exc).__name__}
            failures += int(result["state"]=="failed")
            emit(index=i,**result)
    return int(failures>0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(130))
    raise SystemExit(main())
