<p align="center">
  <img src="extension/icons/icon128.png" width="84" alt="Grab icon">
</p>

<h1 align="center">Grab</h1>

<p align="center">
  <b>Save videos, photos and sound from web pages with one click in your browser.</b><br>
  Free and open source. Everything runs on your own PC: no account, no cloud, no ads.
</p>

<p align="center">
  <a href="https://github.com/urbanvcode/grab/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/urbanvcode/grab?color=2fbf8f"></a>
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4">
  <img alt="Brave, Chrome, Edge" src="https://img.shields.io/badge/browser-Brave%20%7C%20Chrome%20%7C%20Edge-555">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<p align="center">
  <img src="docs/images/grab-downloads.png" alt="The Grab page: paste links, pick quality and what to get, and see the queue" width="100%">
</p>

> **Please use Grab responsibly.** Only download things you own, things that are freely licensed, or things
> you have permission to save. Respect copyright and each website's terms. Grab does not break copy protection
> (DRM), paywalls or logins, and it is not made by or connected to any website. See [Responsible use](#responsible-use).

## What it does

- **Hover to save**: hover over a photo or video and a small **Grab** button appears. On posts with several
  photos or videos, choose **This one** or **All**.
- **Toolbar button**: pick the quality (Best, 1080p, 720p, 480p or MP3 sound only), what to get (video, photos or
  everything) and where to save, and see your downloads as they go.
- **Videos playing on this page**: lists the videos a page has played, with their quality and size, so you can
  save one even on sites Grab doesn't know.
- **Right-click** a page or link: *Grab: download this page / link / save this / sound only*.
  Or press **Alt+Shift+G** to download the page you're on.
- **The Grab page**: paste one or more links, watch the queue, look back at your history and change settings.
- **Tidy folders**: one main folder, or a folder for each site and one for MP3s. Downloads can be sorted into
  *Site / Account* folders by themselves, and things you already have are skipped.
- **Private sites**: downloads from sites on this list go to their own folder and aren't kept in History.
- **Light and quiet**: the browser button starts Grab when it's needed, and Grab closes itself after 15
  minutes with nothing to do. It uses about 40 MB of memory, and the download tools only run while downloading.
- **On/off switch**: off means Grab does nothing and never starts the app. The hover buttons can be switched
  off everywhere, or only on the site you're on.

## Install

1. Download **Grab-x.y.z.zip** from the [latest release](https://github.com/urbanvcode/grab/releases/latest)
   and unzip it into a folder of your choice.
2. Double-click **Install Grab.bat**. It sets up everything inside that folder (Python, the download tools and
   ffmpeg), asks once where downloads should go, and puts a Grab shortcut on your desktop.
3. Add the extension to your browser: open `brave://extensions` (or `chrome://extensions`, `edge://extensions`),
   switch on **Developer mode**, click **Load unpacked** and pick the `extension` folder.

That's it. The Grab button starts the app by itself when needed.

To update the download tools later (sites change often), use **Settings → Update download tools**.
To repair or update Grab itself, run **Install Grab.bat** again.

## Screenshots

<p align="center">
  <img src="docs/images/grab-settings.png" alt="Grab settings: folders, private sites, quality, downloads at once, starting and closing, download tools" width="70%">
  <br><sub>Settings: folders, private sites, quality, and when Grab starts and closes.</sub>
</p>

## Privacy

- Grab runs only on your PC. Its page (`http://127.0.0.1:47391`) can't be reached from other computers, and
  websites can't use it.
- Nothing is sent anywhere except to the website you are downloading from.
- **Use my login for the site** (on by default, can be switched off) lets Grab use your browser's login for the
  site you are on, so it can save what *your own account* can already see. The login is passed only to Grab on
  your PC and deleted when the download ends.
- Your settings, history and download lists stay in the Grab folder (`settings.json`, `runtime/`, `logs/`) and
  are never part of this repository.

## Responsible use

Grab is a general tool, like a browser's own *Save as*. What you do with it is up to you, and so is following
the law where you live.

- Download only what you own, what is freely licensed (for example Creative Commons or public domain), or what
  you have permission to save.
- Respect copyright and the terms of the websites you use. Don't share what you download without the right to.
- Grab does **not** get around copy protection (DRM), paywalls or logins. Protected streaming services are not
  supported, and support for them will not be added.
- Grab is not made by, approved by or connected to any website or company. Website names are only used to
  describe what they are.

## Built with

Grab is a small app and browser extension around these open-source tools. The installer downloads them from
their own official sources. They are not included in this repository, and each one keeps its own licence:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense): video and sound downloads
- [gallery-dl](https://github.com/mikf/gallery-dl) (GPL-2.0): photo and gallery downloads
- [FFmpeg](https://ffmpeg.org/) (LGPL/GPL, builds by [BtbN](https://github.com/BtbN/FFmpeg-Builds)): joining and converting video and sound
- [uv](https://github.com/astral-sh/uv) (MIT/Apache-2.0): sets up Python inside the Grab folder
- [pystray](https://github.com/moses-palmer/pystray) (LGPL-3.0) and [Pillow](https://python-pillow.org/): the tray icon

## Licence

Grab is released under the [MIT licence](LICENSE): free for anyone to use, change and share.
It comes with no warranty.
