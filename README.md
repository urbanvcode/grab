# Grab

Download videos and photos from almost any website, with a button in Brave (or any Chrome-based browser).
Everything runs on your own PC. Version 0.2.0.

## Install
1. Double-click **Install Grab.bat**. It asks once where downloads should go, and puts a Grab shortcut on the desktop.
2. Brave: open `brave://extensions`, switch on **Developer mode**, click **Load unpacked**, pick the `extension` folder.
3. That's it: the Grab button starts the app by itself when needed.

## Use
- **Hover** a photo or video: a **Grab** button appears. On posts and stories with several items: **This one** or **All**.
- **The Grab button** in the toolbar: quality, what to get, where to save, and the downloads in progress.
  **Videos playing on this page** lists the videos the page played (with quality and size), for sites Grab does not know.
- **Right-click**: *Grab: download this page / link / save this / sound only*.
- **Alt+Shift+G** downloads the current page.
- **The Grab page** (tray icon → Open Grab, or http://127.0.0.1:47391): paste links, queue, history, settings.

## Folders
Settings → **Main folder** is used for everything by default and is remembered.
Add a folder per site (instagram.com, youtube.com, …) and one for MP3s. The popup lets you change it for one download.

## Private sites
Settings → **Private sites**: their downloads go to a private folder, are not kept in History or the
"already downloaded" list, and leave the queue shortly after they finish.

## Starting and stopping
- The Brave button starts Grab when it is not running.
- Grab closes itself after 15 minutes with nothing to do (Settings). Or: tray icon → **Quit Grab**, or **⏻** in the popup or page.
- Memory: about 40 MB while running; the download tools only run while downloading.

## Switching the hover buttons off
In the Grab button popup: everywhere, or only for the site you are on.

## When a site stops working
Settings → **Update download tools**.

## What is not kept in git
`settings.json` (your folders and private sites), `runtime/` (tools, history, download lists, login cookies while
downloading) and `logs/`. See `.gitignore`.

Uses [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://github.com/mikf/gallery-dl), ffmpeg and pystray.
DRM streaming (Netflix and similar) is not supported.

## Licence
MIT (see `LICENSE`). Free for anyone to use, change and share.
