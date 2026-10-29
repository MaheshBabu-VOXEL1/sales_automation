# Content Plan

What the Content tab does today, what sir (Kesari, Voxel1 founder) asked for, and what is left to build.
Last updated: 29 Oct 2026.

---

## 1. How content works today

### Who makes the posts
- **Gemini** writes the post ideas automatically. Nobody has to press a button.
- It works for each offering on its own (BIM Services, VITALS, XIM, Academy).

### When ideas are made
- A background worker checks every 30 seconds.
- After the **ideas time** (09:00 IST by default), it plans **today plus the next 6 days**.
- First run: all 7 days are planned at once (one Gemini call per day).
- Every day after: only the new 7th day is missing, so only that one day is planned.
- All ideas show in **To review** straight away. Nothing is held back day by day.

### How many posts
- Each day gets **1 to 6 posts**, decided by Gemini.
- The offering's **content targets** cap it. If Facebook's target is 1, there is at most 1 Facebook post a day.
- Exactly one post a day: set the content target to 1 on a single channel.

### Who decides what

| What | Decided by |
|---|---|
| Date | The app (the day being planned) |
| Time | Gemini, using the **preferred publishing time** (16:00) as the main slot |
| Single image or carousel | Gemini (carousel for steps, lists, comparisons) |
| Number of slides | Fixed: cover plus 3 slides, 4 images at most |
| Channel and posts per day | Gemini, within the content targets |

### Approval flow
1. Gemini writes the idea and it lands in **To review**.
2. **Approve idea**: the caption and graphic are made within about 30 seconds.
3. **Approve final** (caption and graphic): the post is scheduled for its date and time.
4. At that time it publishes, but **only to Facebook** for now. Instagram and LinkedIn have to be posted by hand.

### The "Changes" box
The note is added to the post's brief, and the caption and graphic are made again.

| Can change | Cannot change |
|---|---|
| Caption (wording, length, tone, hashtags) | Date or time |
| Text on the graphic (headline, points) | Number of slides |
| | Single or carousel (sir asked for a button for this, see 2B) |
| | Use a real photo (no upload) |

### What stops it
- The offering is **paused** (BIM Services is paused right now).
- The offering has no content targets above 0.
- `VOXEL1_CONTENT_AUTOMATION` is not `1` on the server, or login is off.
- **Gemini HTTP 429**, a quota or rate limit error. Right now 6 days have failed with it. A failed day stays failed until someone taps **Try again**, so the app never retries a paid call on its own.

---

## 2. What sir asked for

### A. One post at a time (instead of a long scroll)
Sir's words: see posts like Instagram Reels, one post at a time.

Agreed design (after sir's changes):
- **One post fills the screen.**
- **A long post scrolls** up and down inside the screen to read it. Sir means **the text portion** (the caption).
- **Buttons at the bottom:** Approve, Changes, Reject, and **Previous** and **Next**.
  - Sir chose buttons over swipe for moving between posts ("that way we can have full control").
- Carousel slides still swipe left and right on the image.
- A counter shows where you are, like **"3 of 10"**.
- After Approve or Reject, it moves on to the next post by itself.

### B. Single image / Carousel button in Changes
Sir (10:55 am): "in changes...can you give 1 button to choose between single image vs. carousel?"

Design:
- When you tap **Changes**, the box shows a **Single image | Carousel** switch above "What should the agent change?", with the post's current format already selected.
- You can switch the format, type a note, or do both, then tap **Send to agent**.
- **Idea not approved yet:** only the format is saved (the server already supports this with `set-format`).
- **Post already made:** switching the format clears the caption and graphic, and the agent remakes it in the new format. Then it comes back for approval, the same as a note does.

Backend change needed: `set_format` in `content_rhythm.py` only works **before** the idea is approved. It needs to also work after approval, and send the post to be remade (like `request_changes`). The note becomes optional when only the format changes.

### C. Better image quality (backend)
Sir: "only thing we need to worry about is back end quality of images".
- Today the graphics are **plain branded text cards** (headline plus 3 points).
- An AI image is only made if a Google image model is set up on the server (`GEMINI_IMAGE_MODEL`).

### D. What comes next
Sir asked: "after this we will work on leads? or which portion?"
- Suggested order: finish Content first, then Leads.

---

## 3. Status

| Item | Status |
|---|---|
| One post at a time, "3 of 10", Previous/Next buttons | ✅ Done, checked on phone size |
| Move to next post after Approve/Reject/Changes | ✅ Done |
| Bottom bar stays at bottom, post text scrolls inside | ✅ Done |
| Keep scroll position when the page auto-refreshes | ✅ Done |
| Single / Carousel switch in Changes (before and after approval) | ✅ Done, with server tests |
| Better image prompt (exact headline/points, art direction per style) | ✅ Done in code |
| AI image model turned on for the live site (`GEMINI_IMAGE_MODEL` on Render) | ❓ Needs checking on Render |
| Gemini 429 quota | ❌ Needs billing or a higher quota in Google AI Studio (not a code fix) |

Not committed or pushed yet.

---

## 4. To-do list (in order)

1. **Finish the one-post view**
   - Previous/Next click handler (`feed-move`).
   - Auto-move after Approve, Reject or Send to agent.
   - CSS: post area scrolls, bottom bar (actions plus Previous/Next) stays fixed.
   - Reset to the first post when switching tabs or offerings.
   - Test on phone width in the browser.
2. **Single / Carousel switch in Changes**
   - Frontend: the switch in the Changes box, sent with the note.
   - Backend: allow the format change after the idea is approved, then remake the post.
   - Tests for both cases (before and after the idea is approved).
3. **Image quality**
   - Set up the Google image model and check its output.
   - Improve the graphic prompt and style (Architectural diagram, Editorial illustration, Photorealistic).
   - Fix the Gemini 429 quota problem (billing or limits), or ideas stop coming.
4. **Instagram and LinkedIn auto-publishing** (only Facebook works today).
5. **Nice to have** (not asked by sir)
   - Change one post's **date and time** from the feed (not possible today).
   - Remove "use a site photo instead" from the Changes box hint, since photos are not supported.
6. **Then move to Leads.**

---

## 5. Replies sent to sir (for reference)

- Reels idea: one post fills the screen, Approve/Changes/Reject at the bottom, moves to the next post.
- Long posts: they scroll inside the screen, and the buttons stay at the bottom.
- Buttons: Previous and Next added at the bottom with Approve, Changes and Reject.
- Images: the cards are plain text today; next is AI image generation in the backend.
- Next portion: finish Content (plus Instagram/LinkedIn publishing), then Leads.
