// missing_goto.zig - Zig port of src/missing_goto.c
//
// check_buffer, show_buffer, cursor_input_tab_add, cursor_scrollback_tab_add and
// get_link_screen lived in C only because translate-c refuses goto.  Every jump
// in the C original is structurally simple:
//
//   - check_buffer: `goto end` is a forward jump to the common tail -> labeled
//     block around the rewrap loop.
//   - show_buffer: `goto eof` skips ahead to the prompt -> labeled block around
//     the middle/full-row printing.
//   - cursor_*_tab_add: `end:` sits at the bottom of the `while (*ptb)` body,
//     so `goto end` is simply `continue` of that loop.
//   - get_link_screen: `start:` sits at the top of the `while (*pts)` body, so
//     `goto start` is `continue` of the scan loop.
//
// The five entry points are exported under their C names; the other modules
// declare them `pub extern fn` exactly as before.

const std = @import("std");
const missing = @import("missing_phase5.zig");

const struct_session = missing.struct_session;

// Globals defined in main.zig
extern var gtd: [*c]missing.struct_tintin_data;

// Constants (tintin.h)
const STRING_SIZE: usize = missing.STRING_SIZE;
const BUFFER_SIZE: usize = missing.BUFFER_SIZE;
const TRUE = missing.TRUE;
const FALSE = missing.FALSE;
const FLAG_NONE = missing.FLAG_NONE;
const DEFAULT_OPEN = missing.DEFAULT_OPEN;
const DEFAULT_CLOSE = missing.DEFAULT_CLOSE;
const COMMAND_SEPARATOR = missing.COMMAND_SEPARATOR;
const ASCII_BEL = missing.ASCII_BEL;
const ASCII_ESC = missing.ASCII_ESC;
const LIST_COMMAND = missing.LIST_COMMAND;
const LIST_EVENT = missing.LIST_EVENT;
const LIST_HISTORY = missing.LIST_HISTORY;
const BUFFER_FLAG_GREP = missing.BUFFER_FLAG_GREP;
const SCREEN_FLAG_SCROLLMODE = missing.SCREEN_FLAG_SCROLLMODE;
const SCREEN_FLAG_SCROLLUPDATE = missing.SCREEN_FLAG_SCROLLUPDATE;
const SCROLL_FLAG_RESIZE = missing.SCROLL_FLAG_RESIZE;
const TAB_FLAG_FORWARD = missing.TAB_FLAG_FORWARD;
const TAB_FLAG_CASELESS = missing.TAB_FLAG_CASELESS;
const SES_FLAG_READMUD = missing.SES_FLAG_READMUD;
const SES_FLAG_SNOOPSCROLL = missing.SES_FLAG_SNOOPSCROLL;

// HAS_BIT / DEL_BIT / URANGE / IS_SPLIT (tintin.h)
inline fn HAS_BIT(bitvector: anytype, bit: c_int) bool {
    return (@as(c_int, bitvector) & bit) != 0;
}

inline fn DEL_BIT(bitvector: anytype, bit: c_int) void {
    bitvector.* &= ~bit;
}

inline fn URANGE(a: c_int, b: c_int, c: c_int) c_int {
    return if (b < a) a else if (b > c) c else b;
}

inline fn IS_SPLIT(ses: [*c]struct_session) bool {
    return gtd.*.screen.*.rows != ses.*.split.*.bot_row;
}

// C `unsigned short x = int` truncation.
inline fn toUshort(v: c_int) c_ushort {
    return @truncate(@as(c_uint, @bitCast(v)));
}

// C ptrdiff (both pointers into the same buffer).
inline fn ptrDiff(a: [*c]u8, b: [*c]u8) c_int {
    return @intCast(@as(isize, @bitCast(@intFromPtr(a) -% @intFromPtr(b))));
}

// libc / tintin C ABI
extern fn snprintf(buf: [*c]u8, n: usize, format: [*c]const u8, ...) c_int;
extern fn sprintf(buf: [*c]u8, format: [*c]const u8, ...) c_int;
extern fn strncmp(s1: [*c]const u8, s2: [*c]const u8, n: usize) c_int;
extern fn strncasecmp(s1: [*c]const u8, s2: [*c]const u8, n: usize) c_int;

extern fn buffer_print(ses: [*c]struct_session, index: c_int, start: c_int, end: c_int) void;
extern fn push_call(format: [*c]const u8, ...) void;
extern fn pop_call() void;
extern fn show_error(ses: [*c]struct_session, index: c_int, format: [*c]const u8, ...) void;
extern fn str_len(str: [*c]u8) c_int;
extern fn get_scroll_cols(ses: [*c]struct_session) c_int;
extern fn get_scroll_rows(ses: [*c]struct_session) c_int;
extern fn word_wrap_split(ses: [*c]struct_session, textin: [*c]u8, textout: [*c]u8, wrap: c_int, start: c_int, end: c_int, flags: c_int, height: [*c]c_int, width: [*c]c_int) c_int;
extern fn erase_scroll_region(ses: [*c]struct_session) void;
extern fn save_pos(ses: [*c]struct_session) void;
extern fn goto_pos(ses: [*c]struct_session, row: c_int, col: c_int) void;
extern fn restore_pos(ses: [*c]struct_session) void;
extern fn get_vt102_width(ses: [*c]struct_session, str: [*c]u8, width: [*c]c_int) c_int;
extern fn inside_scroll_region(ses: [*c]struct_session, row: c_int, col: c_int) c_int;
extern fn strip_vt102_codes(str: [*c]u8, buf: [*c]u8) c_int;
extern fn search_node_list(root: [*c]missing.struct_listroot, text: [*c]u8) [*c]missing.struct_listnode;
extern fn create_node_list(root: [*c]missing.struct_listroot, arg1: [*c]u8, arg2: [*c]u8, arg3: [*c]u8, arg4: [*c]u8) [*c]missing.struct_listnode;
extern fn is_space(input: u8) u8;
extern fn is_digit(input: u8) u8;
extern fn is_varchar(input: u8) u8;

pub export fn check_buffer(ses: [*c]struct_session) void {
    var temp: [STRING_SIZE]u8 = undefined;

    if (!HAS_BIT(ses.*.scroll.*.flags, SCROLL_FLAG_RESIZE)) {
        return;
    }

    DEL_BIT(&ses.*.scroll.*.flags, SCROLL_FLAG_RESIZE);

    const wrap = get_scroll_cols(ses);

    end: {
        if (ses.*.scroll.*.width != 0) {
            if (wrap == ses.*.scroll.*.wrap) {
                return;
            }

            if (ses.*.scroll.*.width < ses.*.scroll.*.wrap and ses.*.scroll.*.width < wrap) {
                break :end;
            }
        }

        ses.*.scroll.*.width = 0;

        var index: c_int = ses.*.scroll.*.used - 1;
        while (index >= 0) : (index -= 1) {
            const buffer = ses.*.scroll.*.buffer[@intCast(index)];

            if (buffer.*.width < wrap and buffer.*.width < ses.*.scroll.*.wrap) {
                buffer.*.height = buffer.*.lines;
            } else {
                buffer.*.lines = toUshort(word_wrap_split(ses, buffer.*.str, &temp, wrap, 0, 0, FLAG_NONE, &buffer.*.height, &buffer.*.width));
            }

            if (ses.*.scroll.*.width < buffer.*.width) {
                ses.*.scroll.*.width = buffer.*.width;
            }
        }
    }

    ses.*.scroll.*.wrap = wrap;
    ses.*.scroll.*.time = gtd.*.time;
    ses.*.scroll.*.base = 0;
    ses.*.scroll.*.line = -1;

    return;
}

pub export fn show_buffer(ses: [*c]struct_session) c_int {
    var scroll_tmp: c_int = undefined;

    if (ses != gtd.*.ses and !HAS_BIT(ses.*.flags, SES_FLAG_SNOOPSCROLL)) {
        return TRUE;
    }

    push_call("show_buffer(%p)", ses);

    check_buffer(ses);

    const scroll_size = get_scroll_rows(ses);
    var scroll_add: c_int = 0;
    var scroll_cnt: c_int = URANGE(0, ses.*.scroll.*.line, ses.*.scroll.*.used - 1);
    var scroll_cut: c_int = 0;

    if (ses.*.scroll.*.base != 0) {
        scroll_add -= ses.*.scroll.*.base;
    }

    // scroll_cut is cut from top line

    while (true) {
        scroll_tmp = ses.*.scroll.*.buffer[@intCast(scroll_cnt)].*.height;

        if (scroll_add + scroll_tmp >= scroll_size) {
            if (scroll_add + scroll_tmp == scroll_size) {
                scroll_add += scroll_tmp;
            } else {
                scroll_cut = scroll_size - scroll_add;
            }
            break;
        }

        scroll_add += scroll_tmp;

        if (scroll_cnt == 0) { // home
            erase_scroll_region(ses);

            break;
        }

        scroll_cnt -= 1;
    }

    save_pos(gtd.*.ses);

    const row = if (scroll_cnt == 0) // home
        ses.*.split.*.bot_row - scroll_add
    else
        ses.*.split.*.top_row;
    goto_pos(ses, row, ses.*.split.*.top_col);

    if (IS_SPLIT(ses)) {
        ses.*.flags |= SES_FLAG_READMUD;
    }

    // scroll_cut is taken from top line
    // scroll_base is taken from the bot line

    eof: {
        if (scroll_cut != 0) {
            scroll_tmp = ses.*.scroll.*.buffer[@intCast(scroll_cnt)].*.height;

            var start: c_int = undefined;
            var end: c_int = undefined;

            // bottom

            if (scroll_cut == scroll_size) {
                start = scroll_tmp - scroll_cut;
                end = scroll_tmp;

                buffer_print(ses, scroll_cnt, start, end);
            }

            // middle chunk

            else if (scroll_cut > scroll_size) {
                start = scroll_tmp - scroll_cut;
                end = scroll_tmp - scroll_cut + scroll_size;

                buffer_print(ses, scroll_cnt, start, end);

                break :eof;
            }

            // top chunk

            else if (scroll_add == 0) {
                start = ses.*.scroll.*.base;
                end = scroll_tmp - scroll_cut;

                buffer_print(ses, scroll_cnt, start, end);

                break :eof;
            }

            // bot chunk

            else {
                start = scroll_tmp - scroll_cut;
                end = scroll_tmp;

                buffer_print(ses, scroll_cnt, start, end);
            }
            scroll_cnt += 1;
            scroll_cut = 0;
        }

        while (true) {
            if (scroll_cnt == ses.*.scroll.*.used) {
                break;
            }

            scroll_tmp = ses.*.scroll.*.buffer[@intCast(scroll_cnt)].*.height;

            if (scroll_add - scroll_tmp < 0) {
                break;
            }

            scroll_add -= scroll_tmp;

            buffer_print(ses, scroll_cnt, 0, scroll_tmp);

            scroll_cnt += 1;
        }

        if (scroll_cnt < ses.*.scroll.*.used and ses.*.scroll.*.base != 0) {
            scroll_tmp = ses.*.scroll.*.buffer[@intCast(scroll_cnt)].*.height;

            buffer_print(ses, scroll_cnt, 0, scroll_tmp - ses.*.scroll.*.base);
        }
    }

    // prompt

    buffer_print(ses, 0, 0, 0);

    restore_pos(gtd.*.ses);

    if (IS_SPLIT(ses)) {
        ses.*.flags &= ~SES_FLAG_READMUD;
    }

    if (HAS_BIT(gtd.*.screen.*.flags, SCREEN_FLAG_SCROLLMODE)) {
        gtd.*.screen.*.flags |= SCREEN_FLAG_SCROLLUPDATE;
    }

    pop_call();
    return TRUE;
}

// Shared inner loop of cursor_input_tab_add / cursor_scrollback_tab_add: walk
// the words of one history / scrollback line and add the first completion.
// Returns null when the line is exhausted (fall through to the next line),
// otherwise the C function's return value.
fn tab_add_word(flag: c_int, root: [*c]missing.struct_listroot, scroll_cnt: c_int, tail: [*c]u8, tail_len: c_int, ptb_in: [*c]u8) ?c_int {
    var tab: [BUFFER_SIZE]u8 = undefined;
    var ptb = ptb_in;

    word: while (ptb.* != 0) {
        skip: while (ptb.* != 0) {
            switch (ptb.*) {
                ' ', '[', ']', '"', ':', '\t', '\n', '\r', 0x0b, 0x0c => {
                    ptb += 1;
                    continue :skip;
                },
                else => {},
            }
            break;
        }

        if (HAS_BIT(flag, TAB_FLAG_CASELESS)) {
            if (strncasecmp(ptb, tail, @intCast(tail_len)) != 0) {
                continue :word; // goto end
            }
        } else {
            if (ptb.* != tail.* or strncmp(ptb, tail, @intCast(tail_len)) != 0) {
                continue :word; // goto end
            }
        }

        var ptt: [*c]u8 = &tab;

        var tab_len: c_int = 0;
        while (tab_len < tail_len) : (tab_len += 1) {
            ptt.* = ptb.*;
            ptt += 1;
            ptb += 1;
        }

        while (ptb.* != 0 and ptb.* != ' ') {
            switch (ptb.*) {
                ';', '.', ',', '!', '?', ':', '"', '[', ']' => {
                    ptt.* = 0;
                    ptt += 1;
                    ptb += 1;
                },
                else => {
                    ptt.* = ptb.*;
                    ptt += 1;
                    ptb += 1;
                },
            }
        }
        ptt.* = 0;

        if (search_node_list(command_root(), &tab) != null) {
            continue :word; // goto end
        }

        const node = create_node_list(command_root(), &tab, @constCast(""), @constCast(""), @constCast(""));

        @as(*missing.struct_listnode, @ptrCast(node)).unnamed_0.val32[0] = scroll_cnt;

        if (HAS_BIT(flag, TAB_FLAG_FORWARD)) {
            return TRUE;
        }

        if (root.*.used > 100) {
            return FALSE;
        }

        // end:

        while (ptb.* != 0 and is_space(ptb.*) == 0) {
            ptb += 1;
        }
    }
    return null;
}

inline fn command_root() [*c]missing.struct_listroot {
    return @as(*struct_session, @ptrCast(gtd.*.ses)).list[@intCast(LIST_COMMAND)];
}

pub export fn cursor_input_tab_add(flag: c_int) c_int {
    const root = command_root();

    const tail = root.*.list[0].*.arg1;
    const tail_len = str_len(tail);

    var scroll_cnt: c_int = undefined;

    const history = @as(*struct_session, @ptrCast(gtd.*.ses)).list[@intCast(LIST_HISTORY)];

    const last: *missing.struct_listnode = @ptrCast(root.*.list[@intCast(root.*.used - 1)]);
    if (last.unnamed_0.val32[0] != 0) {
        scroll_cnt = @min(last.unnamed_0.val32[0], history.*.used - 1);
    } else {
        scroll_cnt = history.*.used - 1;
    }

    while (scroll_cnt > 0) : (scroll_cnt -= 1) {
        const ptb: [*c]u8 = history.*.list[@intCast(scroll_cnt)].*.arg1;

        if (tab_add_word(flag, root, scroll_cnt, tail, tail_len, ptb)) |res| {
            return res;
        }
    }
    return FALSE;
}

pub export fn cursor_scrollback_tab_add(flag: c_int) c_int {
    var buf: [BUFFER_SIZE]u8 = undefined;
    const root = command_root();

    const tail = root.*.list[0].*.arg1;
    const tail_len = str_len(tail);

    var scroll_cnt: c_int = undefined;

    const last: *missing.struct_listnode = @ptrCast(root.*.list[@intCast(root.*.used - 1)]);
    if (last.unnamed_0.val32[0] != 0) {
        scroll_cnt = @min(last.unnamed_0.val32[0], gtd.*.ses.*.scroll.*.used - 1);
    } else {
        scroll_cnt = gtd.*.ses.*.scroll.*.used - 1;
    }

    while (scroll_cnt > 0) : (scroll_cnt -= 1) {
        const buffer = gtd.*.ses.*.scroll.*.buffer[@intCast(scroll_cnt)];

        if (HAS_BIT(buffer.*.flags, BUFFER_FLAG_GREP)) {
            continue;
        }

        _ = strip_vt102_codes(buffer.*.str, &buf);

        if (tab_add_word(flag, root, scroll_cnt, tail, tail_len, &buf)) |res| {
            return res;
        }
    }
    return FALSE;
}

pub export fn get_link_screen(ses: [*c]struct_session, var_: [*c]u8, val: [*c]u8, flags: c_int, row: c_int, col_in: c_int) c_int {
    _ = flags;
    var col = col_in;

    var ptl: [*c]u8 = null;
    var pts: [*c]u8 = undefined;
    var ptw: [*c]u8 = undefined;
    var skip: c_int = undefined;
    var width: c_int = undefined;
    var start: c_int = 0;
    var len: c_int = 0;
    var opt: c_int = 0;
    var level: c_int = 0;

    var_.* = 0;
    val.* = 0;

    if (inside_scroll_region(ses, row, col) != 0) {
        col -= ses.*.split.*.top_col;
        pts = gtd.*.screen.*.line[@intCast(row - 1)].*.str;
        ptw = pts;
    } else {
        col -= 1;
        pts = gtd.*.screen.*.grid[@intCast(row - 1)].*.str;
        ptw = pts;
    }

    scan: while (pts.* != 0) {
        // start:

        if (pts.* == ASCII_ESC) {
            if (pts[1] == ']' and pts[2] == '6' and pts[3] == '8' and pts[4] == ';') {
                var pto: [*c]u8 = undefined;

                var_.* = 0;
                val.* = 0;
                opt = 0;
                level = 0;

                pts += 5;

                opt = 0;

                while (is_digit(pts.*) != 0) {
                    opt = opt * 10 + (@as(c_int, pts.*) - '0');
                    pts += 1;
                }

                if (opt == 0 or pts.* != ';') {
                    show_error(ses, LIST_EVENT, "get_link_screen: invalid link: invalid option or missing semicolon.");

                    return FALSE;
                }
                pts += 1;

                pto = var_;

                while (is_varchar(pts.*) != 0) {
                    pto.* = pts.*;
                    pto += 1;
                    pts += 1;
                }

                pto.* = 0;

                const sep = pts.*;
                pts += 1;
                if (sep != ';') {
                    show_error(ses, LIST_EVENT, "get_link_screen: invalid link: missing semicolon.");

                    return FALSE;
                }

                pto = val;

                if (opt != 2 and pts.* == gtd.*.tintin_char) {
                    pto += @intCast(sprintf(pto, "\\x%x", @as(c_int, pts.*)));
                    pts += 1;
                }

                while (pts.* != 0) {
                    switch (pts.*) {
                        DEFAULT_OPEN => {
                            level += 1;
                            pto.* = pts.*;
                            pto += 1;
                            pts += 1;
                        },
                        DEFAULT_CLOSE => {
                            level -= 1;
                            pto.* = pts.*;
                            pto += 1;
                            pts += 1;
                        },

                        ASCII_BEL => {
                            pto.* = 0;

                            if (level != 0) {
                                if (level < 0) {
                                    show_error(ses, LIST_EVENT, "get_link_screen: invalid link: missing %d opening braces.", @abs(level));
                                } else {
                                    show_error(ses, LIST_EVENT, "get_link_screen: invalid link: missing %d closing braces.", @abs(level));
                                }
                                return FALSE;
                            }
                            pts += 1;
                            continue :scan;
                        },

                        '\\', '$', '*', '@', COMMAND_SEPARATOR => {
                            if (opt != 2) {
                                pto.* = '\\';
                                pto += 1;
                                pto.* = pts.*;
                                pto += 1;
                                pts += 1;
                            } else {
                                pto.* = pts.*;
                                pto += 1;
                                pts += 1;
                            }
                        },

                        else => {
                            pto.* = pts.*;
                            pto += 1;
                            pts += 1;
                        },
                    }
                }
                show_error(ses, LIST_EVENT, "get_link_screen: invalid link: missing string terminator");

                return 0;
            } else if (pts[1] == '[' and pts[2] == '4') {
                if (pts[3] == 'm') {
                    ptl = pts + 4;
                    start = len;
                } else if (pts[3] == ';' and pts[4] == '2' and pts[5] == '4' and pts[6] == 'm') {
                    ptl = pts + 7;
                    start = len;
                }
            } else if (pts[1] == '[' and pts[2] == '2' and pts[3] == '4' and pts[4] == 'm') {
                if (ptl != null and col >= start and col < len) {
                    if (val.* == 0) {
                        _ = snprintf(val, BUFFER_SIZE, "%.*s", ptrDiff(pts, ptl), ptl);
                    }
                    return if (opt != 0) opt else 1;
                } else {
                    ptl = null;
                    val.* = 0;
                }
            }
        } else if (pts.* == ' ') {
            if (ptl == null and len >= col) {
                break;
            }
            ptw = pts;
        }

        skip = get_vt102_width(gtd.*.ses, pts, &width);

        len += width;
        pts += @intCast(skip);
    }

    if (ptl != null and col >= start and col < len) {
        if (val.* == 0) {
            _ = snprintf(val, BUFFER_SIZE, "%.*s", ptrDiff(pts, ptl), ptl);
        }
        return if (opt != 0) opt else 1;
    }

    _ = snprintf(val, BUFFER_SIZE, "%.*s", ptrDiff(pts, ptw), ptw);

    return FALSE;
}
