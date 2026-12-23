# Copper lists of the intro and the title

Names that start with `native_`, `pc_` or `WS_`, and paths under `src/` and `instructions/`, are the port's
([benefactor](https://github.com/SomeoneIsWorking/benefactor)). Names in `config/symbols/` are this repository's.

## Memory and image identity

- Main-image chip RAM begins at guest address zero; the observed chip-RAM range
  is `$00000-$7FFFF` (512 KiB).
- The historical main-image context used `A5=$00531C`, `A6=$00DFF002`, and stack
  top `$080000`.
- Main/title, gameplay, and credits addresses are meaningful only with their
  executable-image identity and generation. A restored or newly loaded image
  creates a new generation before execution resumes.
- The shipping interpreter and native override registry use
  `(image kind, generation, guest address)`. Never dispatch by an address alone.

## Copper-list facts

- `$7BC8` is the zero-plane/loading-screen copper list when the flag at
  `A5-$117A` is zero.
- `$86CC` is the three-plane/gameplay copper list when that flag is nonzero.
- Guest routine `$0041A4` toggles the flag with `not.w -$117A(a5)`.
- Copper instructions are 16-bit register/value pairs. For list base `$86CC`,
  instruction `N` occupies `$86CC + N*4` and its value occupies the next word.

| Instruction | Address | Register | PUAE value | Meaning |
| --- | --- | --- | --- | --- |
| 21 | `$8720` | `$0100` | `$0200` | `BPLCON0` |
| 22 | `$8724` | `$0102` | `$0000` | `BPLCON1` |
| 23 | `$8728` | `$0104` | `$0040` | `BPLCON2` |
| 47 | `$8788` | `$01E0` | `$0002` | `BPL1PTH` |
| 47 value | `$878A` | — | `$5334` | `BPL1PTL` value |

The blitter fill launched by `$0041A4` uses `BLTCON0=$19F0`, source `$8748`,
and destination `$8720`. Its minterm produces `$FFFF`, clobbering the copper
entries through `$872C`. Guest routine `$00405C` rebuilds bitplane pointers at
`$8788-$87AE` but does not restore the `BPLCON` entries. The native owner must
therefore restore the proven list words after the blit. PUAE showed
`BPLCON2=$0040` at `$872A` after level setup.

## Confirmed native root causes

### Copper value writes

An old native path used a 32-bit write at copper value-word addresses such as
`$7C86`, `$7CDE`, `$878A`, and `$87E2`, overwriting the adjacent register word.
The correct operation is two explicitly addressed 16-bit writes. After this
fix, a three-frame comparison reported matching copper-list words.

### Static copper words and `$7BC8` pointers

The `$0041A4` fill clobbers `BPLCON0/1/2` and `BPL1/2MOD` at `$8720-$8732`.
Routine `$00405C` also writes screen-derived bitplane pointers into both lists,
which gives `$7BC8` the wrong screen-number values. The native wrappers restore
the static words and rewrite `$7BC8` with screen-zero bitplane pointers while
leaving the valid `$86CC` pointers unchanged.


## $7BC8 Copper List Structure (Title Screen)

The $7BC8 copper list has 3 sections active at different scanlines:

1. **Lines < 44** (before WAIT $2C11): background/border setup, COLOR registers, BPL1PT=$025334
2. **Lines 44-89** (after WAIT $2C11): display window, main title content  
3. **Lines 90+** (after WAIT $5A11 at $7CAC): different BPL pointers ($04F6F4) and palette (COLOR01=$0248 etc.)

The "final" value after full copper execution is from section 3. PUAE snapshots at section 1/2.

---


## RESOLVED: gp-overlay TITLE/cover-art ($0081D2) bottom-half + leaderboard reflection (2026-05-28)

After the car demo the flow reaches the **title/cover-art screen** cop1lc=**$0081D2**, rendered by the **gameplay-OVERLAY bank** (gp; its $345A sets the copper). With fire OFF it is an attract-mode cycle: cover art → right-panel "BENEFACTOR" title wipe → credits scroll → **leaderboard/high-score screen** cop1lc=**$00844A** (water-reflection effect).

### Bug 1 (FIXED, commit 3d0fa98): cover-art bottom half never drew
Symptom: only the TOP ~128 logical rows of the cover art drew; bottom stayed black.
**Root cause was the BLITTER, not the gp reveal logic** (my earlier "reveal index doesn't advance" theory was WRONG — the $47B0/$4534 reveal routines animate the RIGHT-panel title text, not the cover art). The cover art routine at `$003330` loads BLTAPT=$975A / BLTDPT=$49000 once ($3414/$341C) then triggers BLTSIZE=$C00D **twice** ($3424, $3430), relying on OCS auto-advancing the channel pointers so the 2nd blit continues into the bottom half ($50800+). `hw_do_blit()` advanced its *local* apt/bpt/cpt/dpt but never wrote them back to the BLTxPT shadow registers, so the 2nd blit restarted at $49000 → bottom half all zeros. FIX: write the advanced pointers back to s_regs at the end of hw_do_blit (`src/engine/hw_blitter.c`). Verified: full art + title matched the captured PUAE reference; no intro/credits regression.

### Bug 2 (FIXED): leaderboard ($00844A) water-reflection animation missing on PC
The reflection is a copper-driven per-scanline effect: ~78 per-line re-points of BPL2PT ($00E4/$00E6) + BPLCON1 ($0102) horizontal wobble + COLOR09 ($0192) shimmer (confirmed in PC's copper — it animates frame-to-frame). The native renderer (`native_renderer.c`) capped BPL-pointer anchors at `MAX_ANCHORS=16`, silently dropping reflection lines past ~16 → only the top of the mirror tracked, rest was static/wrong. FIX: raise `MAX_ANCHORS` to `HW_DISPLAY_H + 8` (one re-point per scanline). Reflection now renders fully and ripples.

### Historical oracle evidence for these screens
The title was reached by advancing with fire and then releasing it before the
title screen. gp image a5=$511E. Title reveal counters: bottom $4330
(a5-$dee), top $4332 (a5-$dec), toggle $34C8 (a5-$1c56). Leaderboard $00844A
appeared after roughly 2400 fire-off frames. These are evidence points, not a
current runnable command.

### Menu freeze — required interpreter semantics (2026-05-28)
Pressing fire on the title transitions to the **menu** (cop1lc=**$008302**, set at `$394A` in the routine beginning at `$003872`). The menu setup calls the original **ATN! decruncher `$3700`** (src $1339A "ATN!" $C800 → dest $49000). A historical CPU implementation spun forever because it violated two 68000 semantics:
1. **byte/word add/sub flags**: result truncated before the flag macro → carry/X always 0; byte ops used 16-bit N/Z/V. Broke the decruncher's `add.b d3,d3`→`bcc` bit-reader.
2. **`move X,-(An)` missing predecrement**: `wr()` only special-cased `(An)+`; `-(An)` wrote to `A[n]-sz` without decrementing `A[n]`. The decruncher's `move.b -(a3),-(a4)` literal copy left `a4` frozen → never terminated.
With those semantics corrected, the menu reached and rendered (left
"BENEFACTOR" panel, green textured background, beach scene, and a "NORMAL"
option). Preserve both cases as interpreter conformance tests.

### Menu → gameplay (NEXT PHASE — input model mapped, not yet launching)
The menu ($008302) main loop begins in the routine at `$003872`; its per-frame
wait is at `$3960`. It reads input via `jsr $3BAA(=a5-$1574)` → d0, then
`$39B8 btst #5,d0`:
- **bit5 clear** → `$39BE`: `tst $2be2(a5)`; if nonzero loop, else fade ($7C22) + `jmp $33E2` (back toward title/attract).
- **bit5 set** → `$39D0`: navigation keyed on selection `-$18be(a5)`(=$3860) and sub-flag `-$15b6(a5)`(=$3B68). With sel==0 & -$15b6==0 it falls to `$39F2`: the **start-game** path — palette fade, `jsr a5-$b22`, then sets low-mem timers `$1c.w=$bf`, `$20.w=1`, and runs a timer/flag-gated menu-out animation ($3A26–$3A6C) comparing `$1c`/`$20` vs `$bf`/`$3c` and testing flag `$38.w`.

Empirical oracle REPL evidence: idling the menu with NO fire stays rendered indefinitely (attract timer `$2be2`=900 does NOT decrement on PC — likely the gp timer ISR `$53A2` should decrement it; not yet). A *held fire* turns the screen **black** but does NOT reach the start path (`$1c`/`$20`/`$38` stay 0, sel stays 0) — so the harness's `hw_set_fire`/$bfe001 injection is NOT what `$3BAA` decodes as bit5. The menu's real input source ($3BAA / `$1e.w` = keyboard/CIA buffer) needs mapping before the menu can be driven to launch. NEXT: RE `$3BAA` (a5-$1574) to learn what bit5 is and where `$1e.w` is populated; ensure the gp timer ISR `$53A2` updates `$2be2`/`$1c`/`$20`; then the start path + gameplay/level entry.
- **Menu text**: a menu label renders as garbled "3MOLGPOLGP" (may be a scramble-in animation, or a remaining text-routine issue — unverified).
- **Title ($0081D2) music — tempo FIXED, volume residual OPEN.**
  - **FIXED (tempo, commit e7e45f0):** the gp music engine is the level-6 (CIA-B Timer A) ISR `$3544`→`$53A2`; on HW it fires several times/frame but `coro_deliver_timer_irq` delivered it once/frame → ~3× slow. Fix: live audio now QUEUE/push mode (`hw_audio_open` callback=NULL); `pc_run` renders each frame's 441 samples in `GP_MUSIC_TICKS=3` chunks, calling `pc_music_tick()` (delivers the $78/v6 ISR) before each chunk so the song advances at full tempo AND each sub-frame note is rendered. `g_pc_music_external` gates the v6 delivery out of `coro_deliver_timer_irq`. N=3 (not 7) — N=7 played right notes ~2.3× too fast. Harness BOOT_DISK has the same chunked render under `GP_MUS_MULT`.
  - **FIXED (left "break", commit 7ea079a):** Paula is hard-panned (ch0/3 L, ch1/2 R); PUAE's default `sound_stereo_separation=7` blends ~19% across sides. `hw_audio_mix` now applies that blend (`(l*26+r*6)/32`) so a resting left channel no longer collapses.
  - **OPEN (volumes ~3× low):** PC's engine writes channel volumes far below PUAE — confirmed via `PUAE_VOL_TRACE` (added to vendor audio.c `AUDxVOL`) vs PC `BENEFACTOR_AUD_TRACE`: PUAE ch0/ch3 reach **vol=64** (800+ writes), PC reaches **~17-22** (ch3 mostly $16). **Rate-independent** (identical at GP_MUS_MULT=3 and 18) → NOT a timer-rate issue, a **computation divergence** in the music engine. Localized to the volume written from the voice struct (`voice+12` → `AUDxVOL` at $5450) set by the note/effect handlers (jump table at $571c; instrument table base `lea $6a2c(pc)` = **$C16A**, 32-byte entries). Could not pinpoint the exact diverging instruction by reading (dense Protracker-style engine). NEXT: instruction-level PC-vs-PUAE trace (`-DBENEFACTOR_TRACE_INSNS=ON`, `RT_INSNS`/`BENEFACTOR_M68K_TRACE` + `BENEFACTOR_M68K_RANGE`, `BENEFACTOR_M68K_FRAMES`) over the $53A2 player → diff the voice-vol computation (same technique that found the RT_SET_NZ bug). Tooling: `AUDCH_ONLY` isolates one Paula channel; lockstep `STEP()` dumps PC PCM frame-aligned with PUAE under AUDIODUMP.
- Audio: the leaderboard/other-screen audio not separately investigated.

