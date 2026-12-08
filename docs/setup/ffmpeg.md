# Install ffmpeg

video-chain uses `ffmpeg` and `ffprobe` to read a video's duration and size, to make a muted copy, and to
take a few still frames for the Claude writer. Both must be on your PATH.

**Windows**
```
winget install --id Gyan.FFmpeg -e
```
Close and reopen the terminal afterwards.

**macOS** (with Homebrew)
```
brew install ffmpeg
```

**Debian / Ubuntu**
```
sudo apt install ffmpeg
```

Check it worked:
```
ffmpeg -version
uv run videochain doctor
```
The `ffmpeg` and `ffprobe` lines in `doctor` should say `ok`.
