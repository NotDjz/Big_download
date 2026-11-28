# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

(A pywebview window rendering a local Flask page in Edge WebView2 on Windows. The design language is the web's,
not a native OS one.)

## Users

The author first: a personal tool its author uses daily and also publishes. Other Windows users who find it on GitHub
are welcome, but they are a bonus, not the target. The job: grab a video, a song or photos from a platform, or
trim a local file, without going through an online service.

## Product Purpose

Download media from YouTube, Instagram, TikTok, X/Twitter and SoundCloud, and cut a video or audio file, in one
native Windows app. Success is the file on disk, at the best quality on offer, with nothing sent anywhere else.

## Positioning

- **Everything stays local and private.** There is no account and no telemetry. Files go to the user's own
  folder, and the app calls no third party beyond the platforms being downloaded from.
- **One tool.** Download from several platforms and cut, in the same place, instead of a chain of websites.
- **Trust is proven, not claimed.** The exe is unsigned, but every release is built by GitHub Actions from its
  tag with a provenance attestation. The project page says what the exe does to the machine, and every claim on
  it is checked against the code.
- **The best quality on offer.** Best streams up to 4K, and a cut that is accurate to the millisecond.

## Operating Context

- Windows only: a portable exe or a per-user MSI.
- A single 1100×800 window with two tabs, Download and Cut, plus a shared player.
- The library lives in `downloads/` beside the exe.
- Downloads and cuts run as background jobs whose progress streams to the page. They can be stopped at any time.

## Capabilities and Constraints

- Downloads:
  - formats: MP4 video, MP3 audio, Instagram photos (JPG);
  - YouTube playlists;
  - Instagram needs the user's cookies file.
- Cut: local files up to 5 GB in common video and audio formats, re-encoded with FFmpeg. Only a successful cut
  removes the uploaded file.
- All interface text, messages and docs are in English.
- The page runs under a strict CSP (`default-src 'self'`): no inline handlers and no third-party resources.
  The project page in `docs/` serves its own font for the same reason.

## Brand Commitments

- Name: Big Downloader, short form BIG DL.
- A DL monogram icon (`create_icon.py`).
- Voice: plain and factual, explaining what the software does rather than selling it.

## Evidence on Hand

- `docs/index.html`, the trust page, and `docs/screenshot.png`, generated with invented file names because the
  real library is private.
- GitHub releases with attestations.
- No testimonials, user counts or press exist, and none may be invented.

## Product Principles

1. Nothing leaves the machine that the user did not ask to fetch.
2. A claim is only made once the code proves it.
3. The user's files are never lost to a failure of the app.
4. One clear path per job; a stop button for anything that runs.

## Accessibility & Inclusion

WCAG 2.2 AA: text contrast and keyboard operation of every control.
