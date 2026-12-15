# Mac 影片研究

[English](../en/video-research.md) · **繁體中文** · [Codex 技能](../../skills/dl-anything-you-want/SKILL.md)

每行貼一條單片網址，或選「加入本機影片」，一次最多十項。按 **下載並建立研究卡** 或 **⌘ Return**。完成後可直接開啟研究卡、播放影片或顯示資料夾。這個 App 可獨立使用，無需啟動網站、Docker、GitHub Actions 或其他 AI 服務。

## 首次安裝

使用 macOS 14 或以上、Xcode Command Line Tools 與 Swift 5.9 以上、Node 22 以上、uv、具備 libx264 的 FFmpeg 及 ffprobe。需要時先執行 `xcode-select --install`。已有 Homebrew 的 Mac 可用 `brew install node uv ffmpeg` 安裝其餘工具。

1. 下載專案，查看[安裝程式](../../Install%20Video%20Research.command)及 [Python 套件清單](../../macos/requirements.txt)。
2. 在專案資料夾雙擊 **Install Video Research.command**，或執行下方指令。安裝程式會透過 uv 準備 Python 3.12 和套件，在本機編譯、簽署並開啟 App。沒有背景常駐服務。
3. 之後可從個人資料夾內的「應用程式 → Framepocket」開啟 **Video Research**。拖到 Dock 即可一鍵啟動。要升級時請退出 App、更新專案，再執行一次安裝程式。

```sh
git clone https://github.com/jacbus1/dl-anything-you-want.git
cd dl-anything-you-want
./Install\ Video\ Research.command
```

預設安裝在 `~/Applications/Framepocket`，請保留 App 旁邊的隱藏執行環境。影片保存在 `~/Movies/Video Research`。如需更改，可在安裝前用 `FRAMEPOCKET_HOME` 和 `FRAMEPOCKET_OUTPUT` 指定專案外的絕對路徑。程式在本機編譯，未經 Apple 公證。

## 可辨識的格式

| 平台 | 請貼這類網址 |
|---|---|
| YouTube | watch、youtu.be、Shorts 或已完成的錄播 |
| Instagram | 帶有貼文編號的 reel、p 或 tv |
| Threads | 指定貼文、t 或可解析到單篇的 Threads 分享網址，屬實驗功能 |
| Facebook | 帶 v 的 watch、reel 或專頁的 videos 影片 |
| TikTok | 完整的 @作者/video 網址 |
| X／Twitter | status 貼文 |
| Vimeo | 數字編號影片頁 |
| Reddit | 內含原生影片的完整討論串網址 |
| Bluesky | profile/帳號/post/編號 |
| Bilibili | BV 或 av 影片頁，可帶 p 指定分集 |
| 本機 | MP4、MOV、WebM、MKV 或 M4V |

只處理你有權保存的公開影片或本機檔案。辨識到網址後，仍可能受平台、地區、內容或解析工具限制。請先在瀏覽器打開轉址短鏈，複製單片完整網址。每條連結最多取一支影片，每支最多 500 MiB、60 分鐘。即時直播、私人內容、整個帳號和播放清單不在範圍內。單項失敗會繼續下一項。下載時會連接來源平台及其媒體服務。工具不讀取瀏覽器 Cookie，也不代登入或繞過存取限制。

## 研究資料和重用

每項會保存 H.264 MP4，有聲時使用 AAC，另附最多十二張 JPEG、畫面總覽、`analysis.json` 和 `research.md`。可取得時會記錄標準網址、作者及發布日，另有 UTC 取得時間、SHA-256 及取樣位置。取樣時間只供定位，引用前請回看原片。

首次按 **連接 Obsidian**，選擇私人 vault 裡的筆記資料夾。之後執行會額外寫入帶有本機檔案連結的研究卡，保留現有筆記。移動影片資料夾會令舊連結失效。外接磁碟離線時保留本機檔案。重新接上後再貼同一網址，可補寫缺少的研究卡。同一標準網址會沿用已保存的版本，不會檢查網上內容有沒有變動。工具會核對已存影片的雜湊，能補回缺少的取樣圖，也能辨認改名後內容相同的本機影片。

**本機轉錄** 使用已快取的多語言 faster-whisper base 模型。若尚未備妥，可先執行以下指令下載模型。轉錄在本機 CPU 上執行，產出 TXT、SRT 和 VTT。日後補做的字幕可以從「顯示」查看，原有手寫卡不會被覆寫。引用前請核聽。

```sh
py="$HOME/Applications/Framepocket/.framepocket-runtime/bin/python"
"$py" -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

## 命令列和離線測試

安裝後從專案資料夾執行。先把 `SOURCE` 設成指定影片網址或本機絕對路徑。可在 `--` 前加 `--notes "/筆記庫/子目錄"`，另加 `--existing-notes` 則只寫入已存在的資料夾。每行回傳一個 JSON 事件，項目編號從零開始。整批有失敗項目便回傳非零狀態。其他介面可用 `--stdin` 傳入單行 JSON 字串陣列。

```sh
py="$HOME/Applications/Framepocket/.framepocket-runtime/bin/python"
"$py" -I scripts/research.py --out "$HOME/Movies/Video Research" -- "$SOURCE"
npm run check && npm test
"$py" -m unittest discover -s test -p 'test_*.py'
```

離線測試涵蓋網址驗證、解析工具相容性、本機轉換、去重、筆記及字幕格式。測試不會向社交平台下載資料。請將影片、逐字稿、筆記及個人設定留在版本庫外。
