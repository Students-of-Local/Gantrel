The person's request is the text after `</skill>` at the end of this message. Keep it in mind
the whole time: every step below works toward that one part.

1. Run `stone status` with the bash tool. Check that the job belongs to the current request.
   For a small model such as LFM3 1.7B making a recipe part, let stone handle the steps.
   Use a fresh job folder for a new part. Pass the exact request as one quoted argument to
   `STONE_TIER=S STONE_OPEN=0 stone go "A 92 mm fan guard with a honeycomb grille"`,
   replacing the example with the actual request. For the same unfinished job, run
   `STONE_TIER=S STONE_OPEN=0 stone go` without a request.
   If stone asks a question, relay it and stop. Save the person's exact answer with
   `stone note "their answer"` before resuming. Keep measurements and units unchanged.
   After a successful build, follow the tier card's load and heat checks, then step 4.
   On an error, report the failed check. For other workflows follow steps 2 and 3.
2. Do what its NEXT line says. When NEXT shows `<what to make>`, write the person's request
   there, for example `stone new "a wall hook for a 20 mm rod"`. Never run a NEXT line that
   still has `<` and `>` in it.
3. Keep going, one stone command per bash call, until stone says the part is ready. Run every
   command in the foreground and read its output before the next one: never run stone in the
   background, and use only the bash tool (there is no wait or jobs tool).
4. When stone says the part is ready, run `gantrel-studio --job ./stone-job --detach` once. It
   prints `Give the person this link: [Open Gantrel Studio](...)`. Put that Markdown link in your
   reply exactly as printed, so they can turn the part and adjust its sizes. If that command is
   not found, skip this step. Where the steps below say to stop when the part is ready, do this
   step first, then stop.

If bash prints `stone: command not found`, tell the person stone is not installed, give them
the install steps at https://github.com/Students-of-Local/Gantrel#local-studio-plugin (smoothstone commit
`@SHA@`), then stop. Never install it yourself.
