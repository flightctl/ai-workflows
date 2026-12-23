---
name: mix
description: Join all shots into the final video.
---

# Mix

1. Run `python3 "{skill}/scripts/mix.py" "{ws}"`. It names shots that aren't filmed,
   and voice clips that are missing, older than the script text or made with another
   voice than the chosen one. Fix those
   first; with `voice.source` set to `none` it needs no clips.
2. It also lists shots the user hasn't approved. That doesn't block the mix, but
   tell the user.
3. Read its per-shot output. A long hold on a still picture is fine while the
   narration is about that picture. If the text has moved on to something else,
   suggest splitting the shot. For a moving screen, use `;live` and reshoot it.
4. Check frames at two or three subtitle times: each must show what its line
   describes.

**Done when** `out/final.mp4` passes step 4. Give the user the video, the
subtitles and the length, and recommend `/review` of the whole video. Publishing
or uploading is theirs to do or request.
