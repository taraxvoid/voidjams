# Spec: performance-mining pipeline, clip rater, and clip radio

You are implementing this for me. I write TypeScript (Cloudflare) and Python. Build it milestone by milestone and stop for my review after each one. Verify current library, Wrangler and Cloudflare APIs and limits against their docs before relying on them. If my files don't match an assumption below, tell me before working around it.

## 1. What this is for

I perform on hardware (Elektron Digitakt plus several synths) and record to multitrack. I want to spend as little time as possible in a DAW. The code does the search and logistics: surface interesting chunks, let me rate them fast, publish the ones I pick. Every taste call stays mine. I only open Ableton to assemble a shortlist. Nothing here generates or alters music.

## 2. Inputs and machines

- First session: a ~2.5 hour live performance, about 9 GB: an Ableton set (`.als`) plus individual stems. Digitakt percussion tracks plus about 6 synths. More sessions will follow.
- MacBook M1 Pro: runs the whole pipeline.
- Mac Pro with Ableton Live Lite: final assembly only. Lite has a track cap (believed to be 8, check), and my stem count may exceed it.

**Do first:** an `inventory` command that lists every audio file with channels, sample rate, bit depth and length, and reports whether they are time-aligned (same start, same length). Raw recorded clips may not be. If they aren't, propose either reading clip offsets from the `.als` (gzipped XML) or my re-exporting full-length stems from Live. Don't guess offsets.

## 3. Pipeline (Python on the Mac)

Dependencies: `librosa`, `numpy`, `soundfile` (librosa already brings scipy and scikit-learn), plus stdlib `sqlite3`. One CLI, `mine`, with subcommands. Source audio is read-only. Stream it in blocks; never load the whole session into memory.

### 3.1 Analyze
Per track, compute and cache:
- RMS energy envelope. "Active" thresholds are per track, relative to that track's noise floor, and overridable in a config file.
- Per-window features (beat-synchronous or ~1 s hops): chroma, MFCC, onset density, spectral centroid.

Accept `--bpm` per session (the Digitakt sets the tempo). Otherwise estimate and record it as estimated. Snap candidate boundaries to bars when the grid is trustworthy, default 8 bars, else about 15 s with short fades at the cuts.

### 3.2 Detect
Produce candidates in three categories, with a quota for each so one can't crowd out the others:
1. **Ensemble:** spans where all tracks (or a configurable N of them) are active.
2. **Unique, per track:** moments that don't recur elsewhere in that track. Score each window by its distance to its nearest neighbors in the self-similarity space, excluding temporally adjacent windows. A plain checkerboard novelty curve finds section changes, which is not the same thing. Weight synth tracks above percussion, since they are easier to isolate and loop.
3. **Random:** a few active windows picked at random (~10%), so I can tell whether the detector beats chance and so re-weighting doesn't only learn from what it already likes.

Skip silence, merge heavy overlaps, and over-surface. The bits I love may be quiet or "wrong" and score badly.

### 3.3 Export
WAV at source sample rate and bit depth, filename `session_track_HHhMMmSSs_category.wav`. Ensemble candidates get a stereo preview mix plus aligned per-track stems. Playback previews are level-matched copies, so quiet clips get a fair hearing; exported WAVs are never normalized.

### 3.4 Storage
One SQLite file. Tables: `sessions`, `tracks`, `clips`, `features`, `votes`, `published`. A clip's ID derives from session, track, start sample and end sample, so re-running detection never orphans or duplicates votes. Votes are append-only.

## 4. Rater (terminal)

Uses macOS `afplay` through `subprocess`. No local web page, no server.

- `u` upvote, `U` strong upvote (double radio weight)
- `1`-`5` upvote and file under a mood section (names in config)
- `s` or space: skip
- `r` replay, `b` go back and re-vote, `q` quit

One keystroke, no Enter. A keypress stops playback and moves on. Shows track, timestamp, category and count remaining. Resumes where I left off. Order is shuffled so the detector's score doesn't bias me.

## 5. Re-weighting

`mine reweight`: join votes to features and fit a small logistic regression (scikit-learn). Use it to re-rank candidates in future runs. With fewer than ~200 votes or too few of either class, say so and keep the heuristic ranking. Report upvote rate for detector picks against random picks. Keep the category quotas and random share after re-weighting.

## 6. Back to Ableton

- `mine bounce CLIP_ID...`: a folder per pick with every track's audio for that span, time-aligned, for dragging into Live.
- `mine cut SESSION --from 01:02:03 --to 01:03:10 [--tracks ...]`: slice any span by hand. This is how I make Bandcamp tracks from the archive.
- Warn when a folder has more stems than the Lite cap, and offer to group the percussion into one.

## 7. Radio and sample site (TypeScript on Cloudflare)

A small niche web radio in the spirit of mazemod.org: themed sections, a playlist per section, zip downloads. Borrow the shape, not the code.

- **Worker** with static assets for the UI and a small read-only API.
- **R2:** AAC previews for streaming (encode with macOS `afconvert`), WAVs, and prebuilt zips. Serve through the Worker or a custom domain, with range requests.
- **D1:** `clips` (id, title, section, duration, bpm, bpm_source, key, key_source, weight, audio_key, wav_key) and `packs` (id, section, zip_key, size).
- **Player:** each listener gets their own weighted shuffle, computed client-side, no repeats until the section is exhausted. No accounts, no public voting, no tracking.
- **Sections:** by instrument by default, by mood where I tagged one.
- **Downloads:** single clip WAV, or a section zip. Build zips on the Mac at publish time, not inside the Worker. Each zip carries a LICENSE and a manifest (CSV or JSON).
- **Metadata:** BPM and key per clip, always labeled `estimated` unless I set them. No key for percussion.
- The design should be simple and fast, usable on a phone.

## 8. Publishing

- Nothing goes public automatically. `mine publish --dry-run` lists upvoted, unpublished clips; `mine publish` asks for confirmation, then uploads to R2 and updates D1 (Wrangler). It is safe to re-run.
- `mine unpublish CLIP_ID` removes a clip from the radio and packs.
- **Samples repo (GitHub):** `mine export-repo` writes the published clips, manifest, README and LICENSE into a local folder. I review and push it myself. GitHub blocks files over 100 MiB and recommends repos under 1 GB; put large packs in Releases or link to R2.
- **License:** CC, variant not chosen yet (CC0 or CC BY 4.0 are the candidates for remix-friendly). Ask me, and don't publish until it's set. Also remind me to check that no published clip contains third-party samples I can't relicense.

## 9. Out of scope

Public voting, user accounts, Durable Objects (only if I later want one shared "now playing"), Cloudflare Stream Live or Liquidsoap/Icecast (only for a real live broadcast), ML beyond the small re-ranker, editing the `.als`, Strudel or tracker integration.

## 10. Milestones and acceptance

1. **Inventory and detection.** Prints candidate timestamps with category and score. I spot-check them by ear before you build anything else.
2. **Export and SQLite.** Clips on disk; re-running changes nothing that already has a vote.
3. **Rater.** I can rate 100 clips without touching the mouse, quit, and resume.
4. **Bounce and cut.** Stems line up when dropped into Live.
5. **Site and publish.** Works locally with `wrangler dev`, then deploys. Shuffle, range playback and zip downloads work on a phone.
6. **Re-weighting.** Reports detector vs random upvote rate.

Deliver a README with setup and the exact commands, plus tests on short synthetic audio for alignment, clip IDs and detection (a planted one-off should surface).

## Start by

Asking me for the `inventory` output (write that command first), and where the stems live.

## Amendments

Decisions made during milestone 1. Where they differ from the text above, these apply.

- **Upvotes (4):** Shift plus `1`-`5` means strong upvote and file under that mood.
- **Titles (7):** generated from track and time, and can be overridden when publishing.
- **Silence (3.1):** an absolute floor of -60 dBFS, adjustable in config.
- **Playback (10):** `mine play` is part of milestone 1.
- **Unpublish (8):** the README says that `unpublish` can't recall downloads or CC grants.
- **Tempo (3.1):** tempo changes within a take, so BPM is set per section, not once per session.
- **Levels (3.3):** sources and WAV exports are left alone. Previews and published audio peak at -1 dBFS.
- **Clip IDs (3.4):** the take is part of the ID, as two takes can share a track and timestamp.
- **Uploads (8):** section zips are split into parts under the 300 MB upload limit of `cf r2 objects put`.
- **Votes (7):** votes are saved locally first and should sync to D1 later. The sync design is open.
- **Vocals (2, 3):** the long vocal tracks are left out of clips and publishing. The short vocal files are individual samples and are kept whole.
