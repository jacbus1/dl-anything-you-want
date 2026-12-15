# Video Research for Mac

**English** · [繁體中文](../zh-TW/video-research.md) · [Codex skill](../../skills/dl-anything-you-want/SKILL.md)

Paste up to ten selected video links, one per line, or choose a local movie. Click **下載並建立研究卡** or press **⌘ Return**. Each result opens its movie, Markdown card or folder. The app runs locally and works independently of the web service, Docker, GitHub Actions and model providers.

## Install once

Use macOS 14 or later, Xcode Command Line Tools with Swift 5.9+, Node 22+, uv, FFmpeg with libx264 and ffprobe. If needed, install the command line tools with `xcode-select --install` and the remaining tools with `brew install node uv ffmpeg` on a Mac with Homebrew.

1. Clone this repository. Review [the installer](../../Install%20Video%20Research.command) and [Python dependencies](../../macos/requirements.txt).
2. Double-click **Install Video Research.command** in the checkout or run the commands below. The installer fetches Python 3.12 and packages using uv, builds and locally signs the app, and opens it. It creates no background service.
3. Next time, open **Video Research** in **Applications → Framepocket** inside your home folder. Drag it to the Dock for one-click access. To update, quit the app, update the checkout and run the installer again.

```sh
git clone https://github.com/jacbus1/dl-anything-you-want.git
cd dl-anything-you-want
./Install\ Video\ Research.command
```

The default installation is `~/Applications/Framepocket`. Keep the app and its hidden Python runtime together. Video data goes to `~/Movies/Video Research`. Set absolute paths in `FRAMEPOCKET_HOME` and `FRAMEPOCKET_OUTPUT` when installing to change them. Keep both outside the checkout. This is a local build, without Apple notarization.

## Sources

| Site | Selected URL |
|---|---|
| YouTube | watch, youtu.be, Shorts or a completed live recording |
| Instagram | reel, p or tv with a post ID |
| Threads | exact post, t or resolvable Threads share, experimental |
| Facebook | watch with v, reel or a page's videos link |
| TikTok | full @creator/video link |
| X / Twitter | status link |
| Vimeo | numeric video page |
| Reddit | full subreddit comments link for a native video |
| Bluesky | profile/handle/post/key |
| Bilibili | BV or av video page, optional p for a specific part |
| Local | MP4, MOV, WebM, MKV or M4V |

Only use public material you have permission to save or your own authorized files. A recognized URL indicates a supported format. Access depends on the platform, region, media and extractor. Use full URLs instead of redirect shorteners. At most one video per link, 500 MiB and 60 minutes per item. Live streams, private posts, accounts and playlists are out of scope. A rejected item does not stop the rest. No browser cookies, login automation or attempts to defeat access controls. Downloads contact the platform and its media providers.

## Evidence and reuse

Every successful item has an H.264 MP4, AAC when audio exists, up to 12 sampled JPEGs, a contact sheet, `analysis.json` and `research.md`. The JSON holds a canonical URL if available, UTC acquisition time, available creator and publication data, SHA-256 hashes and seek points. Sampling is approximate. Inspect the original time range before drawing conclusions.

Click **連接 Obsidian** and select a folder in a private vault once. The next run writes a separate card with local file links. Existing annotations stay untouched. Keep the movie folder in place for those links to resolve. If disconnected, reconnect and run the same inputs to export missing cards. A canonical URL is reused without refreshing the source. The worker checks the saved movie hash, can repair missing sampled images, and also recognizes identical local bytes. When an existing item gets captions later, access those files in its folder.

**本機轉錄** uses a cached multilingual faster-whisper base model on CPU. If desired, run this once to fetch the model before enabling transcription. The app itself uses local files only for transcription. Verify automatically generated TXT, SRT and VTT against the audio.

```sh
py="$HOME/Applications/Framepocket/.framepocket-runtime/bin/python"
"$py" -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

## CLI and offline tests

Run from this checkout after installation. Set `SOURCE` to a single URL or an absolute movie path. Add `--notes "/path/to/vault/subfolder"` before `--` for a separate card. Add `--existing-notes` to require an existing directory. The worker emits JSON lines with a zero-based index. Any failed item makes the batch exit nonzero. For GUI clients, `--stdin` reads a one-line JSON array of strings.

```sh
py="$HOME/Applications/Framepocket/.framepocket-runtime/bin/python"
"$py" -I scripts/research.py --out "$HOME/Movies/Video Research" -- "$SOURCE"
npm run check && npm test
"$py" -m unittest discover -s test -p 'test_*.py'
```

The tests validate URL handling, extractor compatibility, local conversion, duplicate detection, offline note handling and caption formatting. They never fetch social media. Keep recordings, transcripts, vault files and personal settings out of commits.
