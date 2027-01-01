# Changelog

Changes are recorded here for each release. Version entries follow Semantic Versioning. RONB Clips 1.0.0 is the first release.

## 1.1.4 - 2027-01-01

### Changed

- **Exporting moving shapes is about three times faster and takes less memory.** The slowest part of drawing them is now written in C. The picture is exactly the same. Shapes that stand still were already quick.

### Fixed

- **RONB Clips never finished loading on Windows.** The window kept spinning, and closing it showed an error.
- **"Unhandled exception in script" on Windows.** Closing RONB Clips while it was still starting showed this error window. It now closes quietly.
- **A window that cannot open on Windows** is explained, with what to install. Before, the same error window was all you saw.
- **Closing RONB Clips while it loads** always stops its background part too, also when a script started it.

## 1.1.3 - 2026-12-23

### Fixed

- **RONB Clips being closed by the computer because memory was full.** On a computer with less than 12 GB of memory, or while memory is nearly full, clips are made one at a time, the transcript of a long video waits until the clips before it are made, and the memory of the speech model is given back as soon as it is not needed. Before, it stayed in use for minutes, and on Linux part of it was never given back.
- **No room for the speech model.** The app waits up to a minute for free memory. If there is still too little, clips from YouTube are made with YouTube's own words, and a notification says so.
- **Clips that said "Waiting its turn" while they were being worked on.** They now say "Making this clip" from the start, also while their captions are written.
- **Clips left over after a restart start sooner.** YouTube is not asked for the transcript again, and the language is not worked out again.

## 1.1.2 - 2026-12-23

### Added

- **Delete a clip that is not finished.** A clip that is waiting its turn or being made can be deleted, one at a time or several with Select. The work on it stops at once and the next clip gets its turn.
- **Stop and delete a video** while it is being made. Before, you had to wait for it to finish.

### Fixed

- **Clips that seemed stuck on "Waiting its turn" after a restart.** The app searched the whole video for ad breaks again before making the clips that were left. It no longer does that when the clips are already chosen.

## 1.1.1 - 2026-12-23

The first version with the new editor on all three: Windows, Linux and Mac. (1.1.0 has no Mac app.)

### Added

- **Claude Code and Codex make the clips in the app too.** With one of them connected and no AI key, pressing Make clips lets it choose the moments and write the titles, on the plan you are signed in to. Before, that only worked when you asked for clips from Claude Code or Codex, and clips made in the app were picked by loudness. Live streams, captions and Show Potential Clips use it as well.
- **Choose it under Settings, AI.** Claude Code and Codex are in the list next to your keys, with a model to pick, Use this and Stop using. A key you already saved stays in use until you switch.

### Fixed

- **Finding Claude Code and Codex.** The copy inside the Claude app on a Mac, and the ones that come with the VS Code add-ons, are now found.
- **Buttons that kept spinning.** Remove, Disconnect, Turn off and other buttons that first ask "Are you sure?" never showed the question.

## 1.1.0 - 2026-12-22

### Added

- **AI chat in the editor.** Say what you want done and choose who does it: Claude Code, Codex or one of your AI keys, and which model. It uses the same tools you have: shapes, movement, transitions, speed, stacked videos and text. When something has to be drawn it asks whether you want layers you can edit or one video. Undo takes back anything it does. The AI button at the top turns the panel on and off.
- **Shapes.** Real objects on the timeline: squares, circles, stars, arrows and more, or a line you draw yourself. Colour them, turn them, fade them, let them follow a line, or press Animate for ready-made movement.
- **A Shapes list that grows.** It starts with the basic shapes. What the AI builds for you is added under Made for you, to use again in any video, and Save shape keeps something of your own there. Search it, rename or delete what's in it, or press Design an element and say what you need.
- **Speed.** Play a video, sound or animation from a tenth to ten times as fast, with voices at their own pitch. Dragging the end of something drawn now makes its movement faster or slower instead of cutting it off. Alt, or the Stretch button (R), does the same for video. Timing lets you choose: change the speed, or cut.
- **Transitions.** Press the mark between two clips: dissolve, through black, flash, circle, wipes and pushes.
- **Groups.** Tie things together (G) to select, move and speed them up as one. Press one again to change just that one.
- **More keyframes.** Turning, and for shapes how see-through they are, how much of the line is drawn and how far along a line they are. Drag a keyframe to another moment.
- **Codex and Claude Code can edit.** Connected assistants, and programs through the API, can change an edit with the same commands. An open editor shows it at once, and Undo takes it back.
- Knobs on the picture to resize and turn what is selected.
- Pictures and videos on top can fill a box of any height (for stacked layouts) and fade in and out.

## 1.0.4 - 2026-12-22

### Fixed

- **Updating a Linux install from the .deb.** The in-app update now works for the .deb too: Restart now asks for your computer's password, installs the new version and opens RONB Clips again. The Download link in the update panel also opens in a new window.

## 1.0.3 - 2026-12-22

### Added

- **Connected assistants.** Settings now shows whether Claude Code and Codex are connected, with a switch for each one to connect or disconnect it.

### Fixed

- **Connecting Claude Code from the Claude desktop app.** If Claude Code only comes with the Claude app (so there is no `claude` command in a terminal), RONB Clips now finds that copy and the Connect switch works. The settings page also explains the "command not found" message.

## 1.0.2 - 2026-12-18

### Added

- **Updates install themselves on a Mac too.** Press Install now and the update is downloaded; then the panel asks you to restart, and Restart now puts the new version in place and opens it again. Windows and Linux work the same way, so nothing is replaced until you choose to restart.

## 1.0.1 - 2026-12-18

### Fixed

- **YouTube "403 Forbidden".** When YouTube refuses the video data on a connection, RONB Clips now retries with other ways of asking before giving up.
- **Choppy playback in the editor.** The timeline now follows the video's own time and waits when the video waits, instead of running its own clock and jumping the video back and forth. The editor also redraws less often during playback.
- **Mac warning about a component.** The `ffprobe` tool inside the Mac app is now built for the Apple chip, so macOS no longer warns that a component will stop opening.

### Added

- The app's version number, small, in the bottom left corner of every page.

## 1.0.0 - 2026-12-18

### Added

- **Clips from any video.** Paste a YouTube, Twitch or Kick link (or drop a file) and RONB Clips finds the moments worth clipping, cuts them to 9:16 and burns word-by-word captions into every frame.
- **Live streams.** It records a creator's live stream and clips the highlights while the stream is still running.
- **The editor.** A manual editor with a timeline, text, pictures, music, AI clips and keys, **Clipping mode** (windows over a video, made into files or one back-to-back video) and **Edit clip** (open a finished clip on the timeline, press Save and it is made again in the background).
- **Follow speaker.** A layout that shows whoever is talking.
- **Captions in English, Hindi, Urdu and Nepali**, with the fast speech model for live streams and the accurate NepTrans model for everything else.
- **Your own AI.** Gemini, OpenAI, Claude, Groq, a model on your own machine (Ollama) and others, with your own key.
- **Posting** to your connected accounts, and a built-in MCP server for Codex and Claude Code.
- **Desktop apps** for Windows, Linux (`.deb` and AppImage) and Mac. They are free, not signed, and run on your own computer.
