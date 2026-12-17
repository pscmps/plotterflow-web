"""Three-button SD job menu on the 240x135 LCD.

The list shows one file at a time with its pen-path thumbnail (thumbs.py).
UP/DOWN select a file, ENTER opens the confirmation, ENTER again starts the
job, UP/DOWN in the confirmation go back. While a job runs, holding ENTER for
CANCEL_HOLD_MS stops it (motion cleared, pen up, torque off).

While a host drives the plotter over USB (App.usb_busy) the buttons do not
start jobs and the header shows USB or UPLOAD. Missing thumbnails (uploaded
files and G-code copied onto the card on a PC alike) are built here a few
lines per tick, only while the list is shown and nothing else is running, so
they just appear after a while.

The run screen shows the thumbnail in grey, the path already drawn in green
(the commanded position is sampled every RUN_SAMPLE_MS and joined while the
pen is down, no G-code parsing) and the pen position as a red cross.
"""

from clock import ticks_diff, ticks_ms
from colors import BLACK, BLUE, GREEN, GREY, RED, WHITE, YELLOW
from thumbs import H as TH, STRIDE, W as TW, Builder, _canvas

# Every string is drawn with lcd.text2(): 16x16 cells, 15 columns, full width.
CELL = 16
COLS = 15
W = 240
H = 135
HEADER_H = 18           # title bar, text at y=1
LINE0 = 19              # first content line (top of an 18 px slot)
LINE_H = 18
LINES = 5               # content slots 19..109
FOOTER_Y = 118          # footer bar 118..134, text at y=119
THUMB_X = (W - TW) // 2    # thumbnail box 160x80 below the file name
THUMB_Y = LINE0 + LINE_H + 1
BUILD_BUDGET_MS = 8         # thumbnail work per tick
BUILD_REFRESH_MS = 300      # partial thumbnail redraw while it is being built
RUN_SAMPLE_MS = 50          # drawn-path sampling while a job runs
RUN_REFRESH_MS = 500        # run screen redraw; compose and the two halves of
                            # the transfer go out on separate ticks (< ~10 ms each)
BREAKS = " _-./:"


def wrap(text, cols=COLS, max_lines=None):
    """Split text into lines of at most cols characters, preferring to break
    after a space or a file-name separator; the last kept line ends in '~'
    when text had to be cut."""
    lines = []
    while text:
        if len(text) <= cols:
            lines.append(text)
            break
        cut = cols  # hard break unless a separator is found below
        if text[cols] != " ":
            for i in range(cols, cols // 2, -1):
                if text[i - 1] in BREAKS:
                    cut = i
                    break
        lines.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:cols - 1] + "~"
    return lines


def _flip(rows):
    """thumbs.py bitmaps are bottom-up; the LCD wants top-down rows."""
    out = bytearray(len(rows))
    for r in range(TH):
        src = (TH - 1 - r) * STRIDE
        out[r * STRIDE:(r + 1) * STRIDE] = rows[src:src + STRIDE]
    return out


def line_y(slot):
    return LINE0 + slot * LINE_H + 1


class Buttons:
    """Debounced active-low buttons. read(name) -> True while pressed."""

    def __init__(self, read, debounce_ms=20, hold_ms=1000, clock=ticks_ms):
        self.read = read
        self.debounce = debounce_ms
        self.hold = hold_ms
        self.clock = clock
        self.state = {}
        for name in ("up", "down", "enter"):
            self.state[name] = [False, False, 0, False]  # raw, stable, changed, long_fired

    def poll(self):
        now = self.clock()
        events = []
        for name, s in self.state.items():
            raw = bool(self.read(name))
            if raw != s[0]:
                s[0] = raw
                s[2] = now
            if raw != s[1] and ticks_diff(now, s[2]) >= self.debounce:
                s[1] = raw
                if raw:
                    s[3] = False
                    if name != "enter":
                        events.append(name)
                elif name == "enter" and not s[3]:
                    events.append("enter")
            if name == "enter" and s[1] and not s[3] and ticks_diff(now, s[2]) >= self.hold:
                s[3] = True
                events.append("enter_long")
        return events


class UI:
    def __init__(self, lcd, buttons, app, clock=ticks_ms):
        self.lcd = lcd
        self.buttons = buttons
        self.app = app
        self.clock = clock
        self.screen = "list"
        self.files = []
        self.error = None
        self.index = 0
        self.message = ("", GREY, [])
        self.last_status = 0
        self.scroll_at = clock()
        self.tag = ""
        self.thumb = None       # (name, bitmap or None)
        self.checked = {}       # name -> True when its thumbnail is known good
        self.builder = None
        self.build_drawn = 0
        self.frame = None       # work-area rectangle inside the thumbnail
        self.name_shown = ""
        self.run = None         # run screen state while a job is shown
        self.reload()
        self.draw()

    # ----- data --------------------------------------------------------
    def _thumbs(self):
        return self.app.controller.sd.thumbs

    def reload(self):
        self._stop_builder()
        self.checked = {}
        self.thumb = None
        try:
            self.files = self.app.controller.sd.files()
            self.error = None
        except Exception as error:
            self.files = []
            self.error = "SD: " + str(error)
            self.app.controller.sd.unmount_hint()
        self.index = min(self.index, max(0, len(self.files) - 1))
        self._sync_selection()

    def _sync_selection(self):
        self.app.selected = self.files[self.index][0] if self.files else None
        self.scroll_at = self.clock()
        if self.builder is not None and self.builder.name != self.app.selected:
            self._stop_builder()  # the newly selected file goes first

    def _selected_thumb(self):
        name, size = self.files[self.index]
        if self.thumb is None or self.thumb[0] != name:
            thumbs = self._thumbs()
            bitmap = None
            if thumbs is not None:
                try:
                    bitmap = thumbs.load(name, size)
                except Exception:
                    bitmap = None
            if bitmap is not None:
                self.checked[name] = True
            self.thumb = (name, bitmap)
        return self.thumb[1]

    # ----- drawing -----------------------------------------------------
    def _text(self, text, x, y, colour):
        self.lcd.text2(text[:(W - x) // CELL], x, y, colour)

    def _header(self, title, colour=BLUE, right=""):
        d = self.lcd
        d.fill_rect(0, 0, W, HEADER_H, colour)
        room = COLS - len(right) - (1 if right else 0)
        self._text(title[:room], 0, 1, WHITE)
        if right:
            self._text(right, W - CELL * len(right), 1, WHITE)

    def _footer(self, text, colour=GREY):
        d = self.lcd
        d.fill_rect(0, FOOTER_Y, W, H - FOOTER_Y, BLACK)
        d.hline(0, FOOTER_Y, W, GREY)
        self._text(text, 0, FOOTER_Y + 1, colour)

    def _torque(self):
        return "TQ ON" if self.app.controller.backend.enabled else "TQ OFF"

    def _list_tag(self):
        if self.app.controller.sd.upload is not None:
            return "UPLOAD"
        if self.app.usb_busy():
            return "USB"
        return self._torque()

    def _list_header(self):
        self.tag = self._list_tag()
        count = "{}/{}".format(self.index + 1, len(self.files)) if self.files else ""
        title = "SD " + count
        if len(title) + len(self.tag) + 1 > COLS:
            title = count
        colour = YELLOW if self.tag in ("USB", "UPLOAD") else BLUE
        self._header(title, colour, self.tag)

    def _name_text(self, name):
        if len(name) <= COLS:
            return name
        span = len(name) - COLS + 1
        elapsed = ticks_diff(self.clock(), self.scroll_at) - 800
        offset = 0 if elapsed < 0 else (elapsed // 350) % span
        return name[offset:offset + COLS]

    def _name_row(self, name=None):
        self.name_shown = self._name_text(name or self.files[self.index][0])
        self.lcd.fill_rect(0, LINE0, W, LINE_H, BLACK)
        self._text(self.name_shown, 0, line_y(0), WHITE)

    def _frame_rect(self):
        thumbs = self._thumbs()
        if self.frame is None:
            self.frame = thumbs.tracer().frame(thumbs.cfg)
        fx, fy, fw, fh = self.frame
        self.lcd.rect(THUMB_X + fx, THUMB_Y + TH - fy - fh, fw, fh, GREY)

    def _thumb_box(self):
        """Thumbnail area: work-area frame plus the stored or partial drawing."""
        d = self.lcd
        d.fill_rect(0, THUMB_Y, W, TH, BLACK)
        name = self.files[self.index][0]
        bitmap = self._selected_thumb()
        building = self.builder is not None and self.builder.name == name
        if bitmap is None and building:
            bitmap = self.builder.tracer.buf
        thumbs = self._thumbs()
        if thumbs is not None:
            self._frame_rect()
        if bitmap is not None:
            d.bitmap(bitmap, TW, TH, THUMB_X, THUMB_Y, WHITE)
        else:
            text = "no preview" if thumbs is None else "preview..."
            self._text(text, (W - CELL * len(text)) // 2, THUMB_Y + (TH - CELL) // 2, GREY)

    def _lines(self, items, first=0):
        """items: (text, colour) pairs, each already at most COLS wide."""
        for slot, (text, colour) in enumerate(items[:LINES - first]):
            self._text(text, 0, line_y(first + slot), colour)

    def draw(self):
        d = self.lcd
        d.fill(BLACK)
        if self.screen == "list":
            self._list_header()
            if self.error:
                self._lines([(t, RED) for t in wrap(self.error, max_lines=3)])
                self._footer("ENTER: retry")
            elif not self.files:
                self._lines([("No G-code file", YELLOW), (".gcode .gc .nc", GREY)])
                self._footer("ENTER: reload")
            else:
                self._name_row()
                self._thumb_box()
                self._footer("UP/DN  ENT:open")
        elif self.screen == "confirm":
            name, size = self.files[self.index]
            self._header("Run this file?", YELLOW)
            items = [(t, WHITE) for t in wrap(name, max_lines=3)]
            items.append(("", WHITE))
            items.append(("{} bytes".format(size), GREY))
            self._lines(items)
            self._footer("ENT:go  UP:back", GREEN)
        elif self.screen == "run":
            job = self.app.job
            if self.run is not None:
                self._run_header()
                self._name_row(self.run["name"])
                self._run_box()
            else:  # no thumbnail support: text only
                self._header("RUNNING", GREEN, self._torque())
                if job:
                    self._lines([(t, WHITE) for t in wrap(job.name, max_lines=2)])
                self._run_lines()
            self._footer("HOLD ENT: STOP", RED)
        elif self.screen == "message":
            title, colour, items = self.message
            self._header(title, colour)
            self._lines(items)
            self._footer("ANY KEY: back")
        d.show()

    def _run_lines(self):
        """Slots 2..4 of the run screen: line number and position."""
        d = self.lcd
        job = self.app.job
        top = LINE0 + 2 * LINE_H
        d.fill_rect(0, top, W, 3 * LINE_H, BLACK)
        if job:
            self._text("line {}".format(job.line_no), 0, line_y(2), YELLOW)
        x, y = self.app.controller.work_position()
        self._text("X {:8.2f}".format(x), 0, line_y(3), WHITE)
        self._text("Y {:8.2f}".format(y), 0, line_y(4), WHITE)

    # ----- run screen with the drawing --------------------------------
    def _start_run(self):
        """Prepare the picture for the job that just started (or None when
        the card has no thumbnail support)."""
        thumbs = self._thumbs()
        job = self.app.job
        self.run = None
        if thumbs is None or job is None:
            return
        size = None
        for name, s in self.files:
            if name == job.name:
                size = s
        if size is None:
            try:
                import os
                size = os.stat(self.app.controller.sd.path(job.name))[6]
            except Exception:
                size = -1
        try:
            picture = thumbs.load(job.name, size)
        except Exception:
            picture = None
        if picture is not None:
            picture = _flip(picture)  # once, so every redraw is a plain blit
        mapping = thumbs.tracer()  # thumbnail mapping (x_px / y_px)
        done = bytearray(STRIDE * TH)  # drawn path, top-down like the LCD
        m = self.app.controller.motion
        self.run = {"name": job.name, "picture": picture, "map": mapping,
                    "done": done, "canvas": _canvas(done),
                    "last": (m.x, m.y), "sampled": self.clock(), "drawn": self.clock(),
                    "header": "", "phase": 0}
        self.scroll_at = self.clock()

    def _run_header(self):
        job = self.app.job
        right = "L{}".format(job.line_no if job else 0)
        self.run["header"] = right
        self._header("RUN", GREEN, right)

    def _run_sample(self):
        """Join the last and the current commanded position while the pen is down."""
        run = self.run
        c = self.app.controller
        x, y = c.motion.x, c.motion.y
        lx, ly = run["last"]
        if (x, y) != (lx, ly):
            if c.pen.is_down:
                p = run["map"]
                top = TH - 1  # flip y for the top-down canvas
                run["canvas"].line(p.x_px(lx), top - p.y_px(ly), p.x_px(x), top - p.y_px(y), 1)
            run["last"] = (x, y)

    def _run_box(self):
        self._run_box_base()
        self._run_box_path()

    def _run_box_base(self):
        """Frame and the planned drawing (grey)."""
        run = self.run
        d = self.lcd
        d.fill_rect(0, THUMB_Y, W, TH, BLACK)
        self._frame_rect()
        if run["picture"] is not None:
            d.bitmap(run["picture"], TW, TH, THUMB_X, THUMB_Y, GREY, False)

    def _run_box_path(self):
        """Drawn path (green) and the pen position (red cross)."""
        run = self.run
        d = self.lcd
        d.bitmap(run["done"], TW, TH, THUMB_X, THUMB_Y, GREEN, False)
        p = run["map"]
        x, y = run["last"]
        px = THUMB_X + p.x_px(x)
        py = THUMB_Y + TH - 1 - p.y_px(y)
        d.hline(max(THUMB_X, px - 3), py, 7, RED)
        d.vline(px, max(THUMB_Y, py - 3), 7, RED)

    def _run_tick(self, now):
        run = self.run
        if ticks_diff(now, run["sampled"]) >= RUN_SAMPLE_MS:
            run["sampled"] = now
            self._run_sample()
        name = run["name"]
        if len(name) > COLS and self._name_text(name) != self.name_shown:
            self._name_row(name)
            self.lcd.show_rows(LINE0, LINE_H)
        phase = run["phase"]
        if phase == 0 and ticks_diff(now, run["drawn"]) >= RUN_REFRESH_MS:
            run["drawn"] = now
            self._run_box_base()
            run["phase"] = 1
        elif phase == 1:
            self._run_box_path()
            run["phase"] = 2
        elif phase == 2:
            self.lcd.show_rows(THUMB_Y, TH // 2)
            run["phase"] = 3
        elif phase == 3:
            self.lcd.show_rows(THUMB_Y + TH // 2, TH - TH // 2)
            run["phase"] = 4
        elif phase == 4:
            job = self.app.job
            if job is not None and run["header"] != "L{}".format(job.line_no):
                self._run_header()
                self.lcd.show_rows(0, HEADER_H)
            run["phase"] = 0

    def _set_message(self, title, colour, text_items):
        self.message = (title, colour, text_items)
        self.screen = "message"

    # ----- thumbnails built on the device ------------------------------
    def _stop_builder(self):
        if self.builder is not None:
            self.builder.close()
            self.builder = None

    def _may_build(self):
        app = self.app
        return (self.screen == "list" and self.files and not self.error
                and self._thumbs() is not None and app.job is None and not app.usb_busy())

    def _next_target(self):
        """Selected file first, then the others in list order; checks at most
        one thumbnail header per call to keep the tick short."""
        n = len(self.files)
        for k in range(n):
            name, size = self.files[(self.index + k) % n]
            if self.checked.get(name) is not None:
                continue
            self.checked[name] = self._thumbs().valid(name, size)
            if self.checked[name]:
                return None
            return name, size
        return None

    def _build_tick(self, now):
        if not self._may_build():
            self._stop_builder()
            return
        selected = self.files[self.index][0]
        try:
            if self.builder is None:
                target = self._next_target()
                if target is None:
                    return
                self.builder = Builder(self._thumbs(), self.app.controller.sd, target[0], target[1])
                self.build_drawn = now
            builder = self.builder
            finished = builder.step(BUILD_BUDGET_MS, self.clock, ticks_diff)
        except Exception:
            if self.builder is not None:
                self.checked[self.builder.name] = True  # unreadable: do not retry forever
            self._stop_builder()
            return
        if finished:
            self.checked[builder.name] = True
            self.builder = None
            if builder.name == selected:
                self.thumb = None
                self._thumb_box()
                self.lcd.show_rows(THUMB_Y, TH)
        elif builder.name == selected and ticks_diff(now, self.build_drawn) >= BUILD_REFRESH_MS:
            self.build_drawn = now
            self._thumb_box()
            self.lcd.show_rows(THUMB_Y, TH)

    # ----- loop --------------------------------------------------------
    def tick(self):
        for event in self.app.events:
            if event == "job_started":
                self._stop_builder()
                self.screen = "run"
                self._start_run()
                self.draw()
            elif event == "job_finished":
                self.run = None
                job = self.app.last_job
                ok = job.result == "completed"
                colour = GREEN if ok else (YELLOW if job.result == "cancelled" else RED)
                items = [(t, WHITE) for t in wrap(job.name, max_lines=2)]
                items += [(t, colour) for t in wrap(job.result, max_lines=2)]
                items.append(("line {}".format(job.line_no), GREY))
                self._set_message("Finished" if ok else "Stopped", colour, items)
                self.draw()
            elif event == "files_changed" and self.screen == "list":
                self.reload()
                self.draw()
        self.app.events = []
        for event in self.buttons.poll():
            self._button(event)
        now = self.clock()
        if ticks_diff(now, self.last_status) >= 500:
            self.last_status = now
            if self.screen == "list":
                if self._list_tag() != self.tag:
                    self._list_header()
                    self.lcd.show_rows(0, HEADER_H)
            elif self.screen == "run" and self.run is None:
                self._run_lines()
                self.lcd.show_rows(LINE0 + 2 * LINE_H, 3 * LINE_H)
        if self.screen == "run" and self.run is not None:
            self._run_tick(now)
        if self.screen == "list" and self.files and not self.error:
            name = self.files[self.index][0]
            if len(name) > COLS and self._name_text(name) != self.name_shown:
                self._name_row()  # only when the scroll position moved
                self.lcd.show_rows(LINE0, LINE_H)
            self._build_tick(now)

    def _button(self, event):
        if self.screen == "run":
            if event == "enter_long":
                self.app.abort_job("cancelled")
            return
        if self.screen == "message":
            if event != "enter_long":
                self.screen = "list"
                self.reload()
                self.draw()
            return
        if self.screen == "confirm":
            if event in ("up", "down"):
                self.screen = "list"
                self.draw()
            elif event == "enter":
                try:
                    reply = self.app.start_job(self.files[self.index][0], "button")
                except Exception as error:
                    reply = "error:" + str(error)
                if reply.startswith("error"):
                    self._set_message("Error", RED,
                                      [(t, WHITE) for t in wrap(reply, max_lines=LINES)])
                    self.draw()
            return
        # list
        if event == "up" and self.files:
            self.index = (self.index - 1) % len(self.files)
            self._sync_selection()
            self.draw()
        elif event == "down" and self.files:
            self.index = (self.index + 1) % len(self.files)
            self._sync_selection()
            self.draw()
        elif event == "enter":
            if self.error or not self.files:
                self.reload()
                self.draw()
            elif self.app.job is None and not self.app.usb_busy():
                self._stop_builder()
                self.screen = "confirm"
                self.draw()
