# Demo Video Guidelines

## What makes the video good

- **UI first.** Every action the UI supports is done in the UI. The terminal
  appears only for what the UI can't do, such as starting a service or sending
  traffic.
- **Setup is shown, not explained.** One short wrapper command, its one-line
  output, and a sentence on *why* we run it. About 5 seconds on screen.
- **Narration explains why, not just what.** "Anyone with the link could
  pay this invoice, so..." beats "now we click Next".
- **The viewer can follow every action.** A visible cursor travels to each
  target, clicks ripple, typing is at human speed, and the cursor rests on
  whatever the narration names.
- **One shot, one screen.** A shot is one thing on screen and the sentences about
  it. Say everything about a screen before leaving it, and name a result only
  once it is visible.
- **The picture waits for the voice.** A clip's last frame holds until its
  narration ends, so the voice never runs onto the next screen.
- **No dead air.** Waiting happens off camera, and typing nobody talks over is
  sped up.
- **Nothing is faked.** Commands, output and product states on screen are real.

## Every claim is verified

Narration is a set of product claims. Back each one with something observed in
the running product or stated in its docs. Reading the UI source is a lead, not
proof: labels, defaults, disabled buttons and confirmation dialogs routinely
differ. If a claim can't be verified, tell the user and leave it out.

## Hard limits

- **Record only when the user asks.** Approval of a script or a rehearsal is
  not a request to record.
- **Confirm before the first reset.** Show the user what `reset.sh` deletes and
  on which environment. Check that nothing else (a test run, a colleague) is
  using it. Later resets of the same scope need no new confirmation.
- **Ask before changing the product's settings** to make the demo faster. Say what the
  change affects and what has to restart, and record in `NOTES.md` how to undo it.
- **Credentials stay off camera and out of the repo.** They live in environment
  variables or a mode-600 file outside it, and never in the config, the notes, the
  logs or the chat. Log in before filming starts. Keep keys, tokens and private data
  out of shot, or use throwaway ones that die with the reset.
- **Clone only a voice whose owner agreed to it.** Normally that's the user's own.
- **Keep everything local** unless the user chooses a cloud voice service,
  knowing the script text is sent to it.

## Scripts first

Use the scripts for everything mechanical: timing, cutting, joining, applying
edits, finding what changed. Your own attention goes to what needs judgement:
the story, whether a picture fits its words, how to fix a flag. If you repeat a
mechanical step by hand, suggest adding it to a script.

## Escalate to the user when

- the product misbehaves in a planned scene: report the bug, then offer to
  reword, reorder or drop the scene
- a scene needs hardware, a license or data you can't create
- the same shot fails twice for different reasons
