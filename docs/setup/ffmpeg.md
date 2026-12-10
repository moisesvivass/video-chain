# Install ffmpeg

ffmpeg is a free program that reads video files. video-chain uses it to read a video's length and size, to
make a muted copy when you ask for one, and to take a few still frames.

**This is the one step that needs a terminal**, even if you use the desktop extension. It is one line that
you paste. It takes about five minutes.

## Windows

1. Click the **Start** button, type `Terminal`, and press **Enter**. A dark window opens.
2. Copy this line, click inside the window, paste it with **Ctrl+V**, and press **Enter**:
   ```
   winget install --id Gyan.FFmpeg -e
   ```
3. If it asks you to agree to terms, type `Y` and press **Enter**. Wait for `Successfully installed`.
4. Close the terminal window.
5. **Quit Claude completely and open it again.** Closing the window is not enough: right-click the Claude
   icon near the clock (it may be behind the small **^** arrow) and choose **Quit**. Claude only notices
   newly installed programs when it starts.

If Windows answers that `winget` is not recognized, install **App Installer** from the Microsoft Store,
then start again from step 1.

## Mac

These steps use Homebrew, a free installer for Mac programs.

1. Press **Cmd+Space**, type `Terminal`, and press **Enter**.
2. Paste this line and press **Enter**:
   ```
   brew install ffmpeg
   ```
3. If the Mac answers `command not found: brew`, you do not have Homebrew yet. Open https://brew.sh, copy
   the install line at the top of that page, paste it into the Terminal window and press **Enter**. It asks
   for your Mac password. When it finishes, do step 2 again.
4. **Quit Claude completely** (**Cmd+Q**) and open it again.

On a Mac, the desktop extension may still say ffmpeg is missing after a correct install, because apps opened
from the Dock do not always see the folder Homebrew installs into. We have not confirmed this either way
yet. If it happens to you, see [troubleshooting](../troubleshooting.md#ffmpeg-was-not-found).

## Linux (Debian, Ubuntu)

```
sudo apt install ffmpeg
```

## Check that it worked

- **Desktop extension:** in a new chat, ask "set up video-chain". The `ffmpeg` and `ffprobe` lines should say
  `ok`.
- **Command line:** close and reopen the terminal, then run:
  ```
  ffmpeg -version
  uv run videochain doctor
  ```
  The `ffmpeg` and `ffprobe` lines in `doctor` should say `ok`.
