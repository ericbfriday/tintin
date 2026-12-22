// missing_variadics.zig - Zig port of src/missing_variadics.c
//
// C-ABI entry points that translate-c demoted to `extern` declarations because
// they are variadic or goto-heavy: the printf family (show.c/text.c/main.c),
// the mapper helpers (create_room/create_exit/searchgrid_*), the tokenizer
// driver (parse_script), push_call, get_regex_range and the two draw.c
// functions.  Every function keeps its exact C name, parameter list and calling
// convention: src/variadics.zig forwards to them as `extern fn ... (...)` and
// the translate-c modules declare them through tintin.h.  Variadic bodies
// format once (vasprintf / vsprintf / vsnprintf through @cVaStart) exactly
// like the C originals; REFORMAT events still see the raw format string.
//
// Struct layouts come from the frozen mirror (missing_phase5.zig).  struct
// grid_node and struct draw_type were file-local in the C as well.

const std = @import("std");
const missing = @import("missing_phase5.zig");

const struct_session = missing.struct_session;
const struct_listnode = missing.struct_listnode;
const struct_listroot = missing.struct_listroot;
const struct_exit_data = missing.struct_exit_data;
const struct_room_data = missing.struct_room_data;
const struct_search_data = missing.struct_search_data;
const struct_scriptnode = missing.struct_scriptnode;
const struct_scriptroot = missing.struct_scriptroot;
const FILE = missing.FILE;

const BUFFER_SIZE = missing.BUFFER_SIZE;
const NAME_SIZE = missing.NAME_SIZE;
const TRUE = missing.TRUE;
const FALSE = missing.FALSE;
const GET_ONE = missing.GET_ONE;
const GET_ALL = missing.GET_ALL;
const COMMAND_SEPARATOR = missing.COMMAND_SEPARATOR;
const LIST_COMMAND = missing.LIST_COMMAND;
const LIST_EVENT = missing.LIST_EVENT;
const LIST_PATH = missing.LIST_PATH;
const LOG_FLAG_LINEFEED = missing.LOG_FLAG_LINEFEED;
const DRAW_FLAG_NONE: c_longlong = 0;
const DRAW_FLAG_ASCII: c_longlong = 1 << 0; // BV01
const DRAW_FLAG_BLANKED: c_longlong = 1 << 1; // BV02
const DRAW_FLAG_BOT: c_longlong = 1 << 2; // BV03
const DRAW_FLAG_BOXED: c_longlong = 1 << 3; // BV04
const DRAW_FLAG_BUMP: c_longlong = 1 << 4; // BV05
const DRAW_FLAG_CIRCLED: c_longlong = 1 << 5; // BV06
const DRAW_FLAG_COLOR1: c_longlong = 1 << 6; // BV07
const DRAW_FLAG_COLOR2: c_longlong = 1 << 7; // BV08
const DRAW_FLAG_CONVERT: c_longlong = 1 << 8; // BV09
const DRAW_FLAG_CORNERED: c_longlong = 1 << 9; // BV10
const DRAW_FLAG_CROSSED: c_longlong = 1 << 10; // BV11
const DRAW_FLAG_FILLED: c_longlong = 1 << 11; // BV12
const DRAW_FLAG_FOREGROUND: c_longlong = 1 << 12; // BV13
const DRAW_FLAG_GRID: c_longlong = 1 << 13; // BV14
const DRAW_FLAG_HOR: c_longlong = 1 << 14; // BV15
const DRAW_FLAG_HUGE: c_longlong = 1 << 15; // BV16
const DRAW_FLAG_JEWELED: c_longlong = 1 << 16; // BV17
const DRAW_FLAG_LEFT: c_longlong = 1 << 17; // BV18
const DRAW_FLAG_RIGHT: c_longlong = 1 << 21; // BV22
const DRAW_FLAG_NUMBERED: c_longlong = 1 << 19; // BV20
const DRAW_FLAG_PRUNED: c_longlong = 1 << 20; // BV21
const DRAW_FLAG_ROUNDED: c_longlong = 1 << 22; // BV23
const DRAW_FLAG_SCALED: c_longlong = 1 << 23; // BV24
const DRAW_FLAG_SCROLL: c_longlong = 1 << 24; // BV25
const DRAW_FLAG_SHADOWED: c_longlong = 1 << 25; // BV26
const DRAW_FLAG_TEED: c_longlong = 1 << 26; // BV27
const DRAW_FLAG_TOP: c_longlong = 1 << 27; // BV28
const DRAW_FLAG_TRACED: c_longlong = 1 << 28; // BV29
const DRAW_FLAG_TUBED: c_longlong = 1 << 29; // BV30
const DRAW_FLAG_UTF8: c_longlong = 1 << 30; // BV31
const DRAW_FLAG_VER: c_longlong = 1 << 31; // BV32 (1LL << 31)
const DRAW_FLAG_CURSIVE: c_longlong = 1 << 32; // BV33
const DRAW_FLAG_FAT: c_longlong = 1 << 33; // BV34
const DRAW_FLAG_SANSSERIF: c_longlong = 1 << 34; // BV35
const DRAW_FLAG_CALIGN: c_longlong = 1 << 35; // BV36
const DRAW_FLAG_LALIGN: c_longlong = 1 << 36; // BV37
const DRAW_FLAG_RALIGN: c_longlong = 1 << 37; // BV38
const DRAW_FLAG_TALIGN: c_longlong = 1 << 38; // BV39
const DRAW_FLAG_UALIGN: c_longlong = 1 << 39; // BV40
const DRAW_FLAG_BALIGN: c_longlong = 1 << 40; // BV41

const MAP_BF_SIZE = 10000;

inline fn HAS_BIT(x: anytype, b: anytype) bool {
    return (x & b) != 0;
}

inline fn UMIN(a: c_int, b: c_int) c_int {
    return if (a < b) a else b;
}

inline fn URANGE(a: c_int, b: c_int, c: c_int) c_int {
    return if (b < a) a else if (b > c) c else b;
}

// LINK(link, head, tail)
inline fn LINK(comptime T: type, link: [*c]T, head: *[*c]T, tail: *[*c]T) void {
    if (head.* == null) {
        head.* = link;
    } else {
        tail.*.*.next = link;
    }
    link.*.next = null;
    link.*.prev = tail.*;
    tail.* = link;
}

// RESTRING(point, value)
inline fn RESTRING(point: *[*c]u8, value: [*c]const u8) void {
    if (point.* != null) {
        free(point.*);
    }
    point.* = strdup(value);
}

inline fn cstr(comptime s: [:0]const u8) [*c]u8 {
    return @ptrCast(@constCast(s));
}

// Pointer difference in elements (both pointers into the same buffer).
inline fn pDiff(a: [*c]u8, b: [*c]u8) c_int {
    return @intCast(@as(isize, @intCast(@intFromPtr(a))) - @as(isize, @intCast(@intFromPtr(b))));
}

// ------------------------------------------------------------------
// libc
// ------------------------------------------------------------------

extern "c" fn sprintf(buf: [*c]u8, format: [*c]const u8, ...) c_int;
extern "c" fn snprintf(buf: [*c]u8, n: usize, format: [*c]const u8, ...) c_int;
extern "c" fn vsprintf(buf: [*c]u8, format: [*c]const u8, ap: *std.builtin.VaList) c_int;
extern "c" fn vsnprintf(buf: [*c]u8, n: usize, format: [*c]const u8, ap: *std.builtin.VaList) c_int;
extern "c" fn vasprintf(buf: *[*c]u8, format: [*c]const u8, ap: *std.builtin.VaList) c_int;
extern "c" fn calloc(nmemb: usize, size: usize) ?*anyopaque;
extern "c" fn realloc(ptr: ?*anyopaque, size: usize) ?*anyopaque;
extern "c" fn free(ptr: ?*anyopaque) void;
extern "c" fn strdup(s: [*c]const u8) [*c]u8;
extern "c" fn strcpy(dst: [*c]u8, src: [*c]const u8) [*c]u8;
extern "c" fn strlen(s: [*c]const u8) usize;
extern "c" fn memcpy(dst: ?*anyopaque, src: ?*const anyopaque, n: usize) ?*anyopaque;
extern "c" fn memset(s: ?*anyopaque, c: c_int, n: usize) ?*anyopaque;
extern "c" fn strerror(errnum: c_int) [*c]u8;
extern "c" fn fputs(s: [*c]const u8, stream: [*c]FILE) c_int;
extern "c" fn write(fd: c_int, buf: ?*const anyopaque, n: usize) isize;
extern "c" fn atoi(s: [*c]const u8) c_int;
extern "c" fn strcasecmp(a: [*c]const u8, b: [*c]const u8) c_int;
extern "c" fn atof(s: [*c]const u8) f64;
extern "c" fn __error() [*c]c_int;
extern fn puts_stdout(row: c_int, col: c_int, str: [*c]u8, prompt: c_int) void;

// ------------------------------------------------------------------
// globals defined in main.zig / draw.zig / command.zig
// ------------------------------------------------------------------

extern var gtd: [*c]missing.struct_tintin_data;
extern var gts: [*c]struct_session;
extern var draw_cnt: c_int;
extern var command_table: [100]missing.struct_command_type;

const DRAW = fn (ses: [*c]struct_session, top_row: c_int, top_col: c_int, bot_row: c_int, bot_col: c_int, rows: c_int, cols: c_int, flags: c_longlong, box_color: [*c]u8, txt_color: [*c]u8, arg: [*c]u8, arg1: [*c]u8, arg2: [*c]u8, arg3: [*c]u8) callconv(.c) void;

const struct_draw_type = extern struct {
    name: [*c]u8 = null,
    desc: [*c]u8 = null,
    flags: c_int = 0,
    fun: ?*const DRAW = null,
};

extern var draw_table: [11]struct_draw_type;

const struct_grid_node = extern struct {
    vnum: c_int = 0,
    from: c_int = 0,
    w: c_int = 0,
    x: c_int = 0,
    y: c_int = 0,
    z: c_int = 0,
    length: f64 = 0,
    exit: [*c]struct_exit_data = null,
};

// ------------------------------------------------------------------
// helpers exported by the other modules
// ------------------------------------------------------------------

// memory.zig
extern fn str_alloc_stack(size: c_int) [*c]u8;
extern fn str_cpy(str: [*c][*c]u8, buf: [*c]u8) [*c]u8;
extern fn str_cat(str: [*c][*c]u8, arg: [*c]u8) [*c]u8;
extern fn pop_call() void;
// show.zig
extern fn tintin_puts(ses: [*c]struct_session, string: [*c]u8) void;
extern fn tintin_puts2(ses: [*c]struct_session, string: [*c]u8) void;
extern fn tintin_puts3(ses: [*c]struct_session, string: [*c]u8, prompt: c_int) void;
extern fn show_lines(ses: [*c]struct_session, color: [*c]u8, str: [*c]u8) void;
// log.zig
extern fn logit(ses: [*c]struct_session, txt: [*c]u8, file: [*c]FILE, flags: c_int) void;
// substitute.zig
extern fn substitute(ses: [*c]struct_session, string: [*c]u8, result: [*c]u8, flags: c_int) c_int;
// list.zig
extern fn search_node_list(root: [*c]struct_listroot, text: [*c]u8) [*c]struct_listnode;
extern fn delete_node_list(ses: [*c]struct_session, list: c_int, node: [*c]struct_listnode) void;
// script.zig / tokenize.zig
extern fn script_driver(ses: [*c]struct_session, list: c_int, node: [*c]struct_listnode, str: [*c]u8) [*c]struct_session;
extern fn debugtoken(ses: [*c]struct_session, root: [*c]struct_scriptroot, token: [*c]struct_scriptnode) void;
extern fn breakforeachtoken(token: [*c]struct_scriptnode) void;
extern fn breaklooptoken(token: [*c]struct_scriptnode) void;
extern fn breakparsetoken(token: [*c]struct_scriptnode) void;
extern fn resetforeachtoken(ses: [*c]struct_session, token: [*c]struct_scriptnode) void;
extern fn resetlooptoken(ses: [*c]struct_session, token: [*c]struct_scriptnode) void;
extern fn get_arg_parse(ses: [*c]struct_session, token: [*c]struct_scriptnode) [*c]u8;
extern fn get_arg_foreach(root: [*c]struct_scriptroot, token: [*c]struct_scriptnode) [*c]u8;
extern fn resetparsetoken(ses: [*c]struct_session, token: [*c]struct_scriptnode) void;
extern fn handlereturntoken(ses: [*c]struct_session, token: [*c]struct_scriptnode) void;
extern fn handleswitchtoken(ses: [*c]struct_session, token: [*c]struct_scriptnode) void;
// variable.zig
extern fn get_variable_def(ses: [*c]struct_session, var_: [*c]u8, def: [*c]u8) [*c]u8;
// parse.zig / text.zig / input.zig
extern fn get_arg_in_braces(ses: [*c]struct_session, string: [*c]u8, result: [*c]u8, flag: c_int) [*c]u8;
extern fn parse_tintin_command(ses: [*c]struct_session, input: [*c]u8) [*c]struct_session;
extern fn parse_input(ses: [*c]struct_session, input: [*c]u8) [*c]struct_session;
extern fn repeat_history(ses: [*c]struct_session, line: [*c]u8) [*c]struct_session;
extern fn set_line_screen(ses: [*c]struct_session, ins: [*c]u8, row: c_int, col: c_int) void;
// screen.zig / math.zig
extern fn get_scroll_cols(ses: [*c]struct_session) c_int;
extern fn get_number(ses: [*c]struct_session, str: [*c]u8) c_longdouble;
extern fn is_math(ses: [*c]struct_session, str: [*c]u8) c_int;
extern fn mathswitch(ses: [*c]struct_session, left: [*c]u8, right: [*c]u8) c_longdouble;
extern fn get_row_index_arg(ses: [*c]struct_session, arg: [*c]u8) c_int;
extern fn get_col_index_arg(ses: [*c]struct_session, arg: [*c]u8) c_int;
extern fn save_pos(ses: [*c]struct_session) void;
extern fn restore_pos(ses: [*c]struct_session) void;
// color.zig / text.zig
extern fn color_gradient(pti: [*c]u8, low: c_int, max: c_int) c_int;
extern fn translate_color_names(ses: [*c]struct_session, string: [*c]u8, result: [*c]u8) c_int;
extern fn get_color_names(ses: [*c]struct_session, htype: [*c]u8, result: [*c]u8) c_int;
extern fn capitalize(str: [*c]u8) [*c]u8;
extern fn is_abbrev(str1: [*c]u8, str2: [*c]u8) c_int;
extern fn ntos(number: c_longlong) [*c]u8;
// regex.zig
extern fn find(ses: [*c]struct_session, str: [*c]u8, exp: [*c]u8, sub: c_int, flag: c_int) c_int;
// mapper.zig
extern fn get_exit_dir(ses: [*c]struct_session, arg: [*c]u8) c_int;
extern fn dir_to_grid(dir: c_int) c_int;
extern fn find_exit(ses: [*c]struct_session, room: c_int, arg: [*c]u8) [*c]struct_exit_data;
extern fn match_room(ses: [*c]struct_session, vnum: c_int, search: [*c]struct_search_data) c_int;
extern fn check_global(ses: [*c]struct_session, room: c_int) c_int;
extern fn tunnel_void(ses: [*c]struct_session, from: c_int, room: c_int, dir: c_int) c_int;
extern fn del_undo(ses: [*c]struct_session, link: [*c]missing.struct_link_data) void;
// draw.zig
extern fn draw_box(ses: [*c]struct_session, top_row: c_int, top_col: c_int, bot_row: c_int, bot_col: c_int, rows: c_int, cols: c_int, flags: c_longlong, box_color: [*c]u8, txt_color: [*c]u8, arg: [*c]u8, arg1: [*c]u8, arg2: [*c]u8, arg3: [*c]u8) void;
extern fn draw_text(ses: [*c]struct_session, top_row: c_int, top_col: c_int, bot_row: c_int, bot_col: c_int, rows: c_int, cols: c_int, flags: c_longlong, box_color: [*c]u8, txt_color: [*c]u8, arg: [*c]u8, arg1: [*c]u8, arg2: [*c]u8, arg3: [*c]u8) void;
extern fn scale_drawing(ses: [*c]struct_session, top_row: [*c]c_int, top_col: [*c]c_int, bot_row: [*c]c_int, bot_col: [*c]c_int, rows: [*c]c_int, cols: [*c]c_int, index: c_int, flags: c_longlong, arg: [*c]u8) void;

// ------------------------------------------------------------------
// debug stack
// ------------------------------------------------------------------

pub export fn push_call(format: [*c]const u8, ...) void {
    const len = gtd.*.memory.*.debug_len;

    if (len == gtd.*.memory.*.debug_max) {
        gtd.*.memory.*.debug_max += 1;

        gtd.*.memory.*.debug = @ptrCast(@alignCast(realloc(@ptrCast(gtd.*.memory.*.debug), @sizeOf([*c]missing.struct_str_data) * @as(usize, @intCast(gtd.*.memory.*.debug_max)))));

        gtd.*.memory.*.debug[@intCast(len)] = @ptrCast(@alignCast(calloc(1, @sizeOf(missing.struct_stack_data))));

        gtd.*.memory.*.debug[@intCast(len)].*.name = @ptrCast(calloc(1, NAME_SIZE));
    }

    _ = strcpy(gtd.*.memory.*.debug[@intCast(len)].*.name, format);

    gtd.*.memory.*.debug[@intCast(len)].*.index = gtd.*.memory.*.stack_len;

    gtd.*.memory.*.debug_len += 1;
}

var stack_warning: @TypeOf(@as(missing.struct_tintin_data, undefined).time) = 0;

pub export fn push_call_printf(format: [*c]const u8, ...) c_int {
    const len = gtd.*.memory.*.debug_len;

    if (len == gtd.*.memory.*.debug_max) {
        gtd.*.memory.*.debug_max += 1;

        gtd.*.memory.*.debug = @ptrCast(@alignCast(realloc(@ptrCast(gtd.*.memory.*.debug), @sizeOf([*c]missing.struct_str_data) * @as(usize, @intCast(gtd.*.memory.*.debug_max)))));

        gtd.*.memory.*.debug[@intCast(len)] = @ptrCast(@alignCast(calloc(1, @sizeOf(missing.struct_stack_data))));

        gtd.*.memory.*.debug[@intCast(len)].*.name = @ptrCast(calloc(1, NAME_SIZE));
    }

    var ap = @cVaStart();

    _ = vsnprintf(gtd.*.memory.*.debug[@intCast(len)].*.name, NAME_SIZE - 1, format, &ap);

    @cVaEnd(&ap);

    gtd.*.memory.*.debug[@intCast(len)].*.index = gtd.*.memory.*.stack_len;

    gtd.*.memory.*.debug_len += 1;

    if (gtd.*.memory.*.debug_len > 100 and stack_warning < gtd.*.time) {
        gtd.*.level.*.verbose += 1;

        tintin_printf2(gtd.*.ses, "\x1b[1;31merror: push_call_printf: stack size is going past 100.\n");

        for (0..20) |i| {
            const entry = gtd.*.memory.*.debug[i];
            tintin_printf2(gtd.*.ses, "\x1b[1;32mDEBUG_STACK[\x1b[0;36m%03d\x1b[1;32m] [\x1b[0;36m%03d\x1b[1;32m] = \x1b[0;36m%s\x1b[0m", @as(c_int, @intCast(i)), entry.*.index, entry.*.name);
        }
        gtd.*.level.*.verbose -= 1;

        stack_warning = gtd.*.time + 3600;
    } else if (gtd.*.memory.*.debug_len > 300) {
        return FALSE;
    }
    return TRUE;
}

// ------------------------------------------------------------------
// show.c
// ------------------------------------------------------------------

pub export fn tintin_printf(ses: [*c]struct_session, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("tintin_printf(%p,%p,...)"), ses, format);

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
        format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
    }

    const buffer = str_alloc_stack(0);

    var args = @cVaStart();
    _ = vsprintf(buffer, format, &args);
    @cVaEnd(&args);

    tintin_puts(ses, buffer);

    pop_call();
}

pub export fn tintin_printf2(ses: [*c]struct_session, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("tintin_printf2(%p,%p,...)"), ses, format);

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
        format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
    }

    var args = @cVaStart();
    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format, &args) == -1) {
        syserr_printf(ses, cstr("tintin_printf2: vasprintf:"));

        pop_call();
        return;
    }
    @cVaEnd(&args);

    tintin_puts2(ses, buffer);

    free(buffer);

    pop_call();
}

pub export fn tintin_printf3(ses: [*c]struct_session, format: [*c]const u8, ...) void {
    push_call(cstr("tintin_printf3(%p,%p,...)"), ses, format);

    var args = @cVaStart();
    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format, &args) == -1) {
        syserr_printf(ses, cstr("tintin_printf3: vasprintf:"));

        pop_call();
        return;
    }
    @cVaEnd(&args);

    tintin_puts3(ses, buffer, FALSE);

    free(buffer);

    pop_call();
}

pub export fn show_critical(ses: [*c]struct_session, format_in: [*c]const u8, ...) void {
    var format_str = format_in;

    push_call(cstr("show_critical(%p,%p)"), ses, format_str);

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format_str) != 0) {
        format_str = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format_str)));
    }

    var args = @cVaStart();
    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format_str, &args) == -1) {
        @cVaEnd(&args);
        syserr_printf(ses, cstr("show_critical: vasprintf:"));

        pop_call();
        return;
    }
    @cVaEnd(&args);

    _ = check_all_events(ses, missing.SUB_SEC | missing.EVENT_FLAG_SYSTEM, 0, 1, cstr("RECEIVED ERROR"), buffer);

    // Unlike show_error, printed regardless of list message/debug settings.
    gtd.*.level.*.verbose += 1;
    tintin_puts2(ses, buffer);
    gtd.*.level.*.verbose -= 1;

    free(buffer);

    pop_call();
}

pub export fn show_error(ses: [*c]struct_session, index: c_int, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("show_error(%p,%p,%p)"), ses, index, format);

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
        format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
    }

    var args = @cVaStart();
    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format, &args) == -1) {
        syserr_printf(ses, cstr("show_error: vasprintf:"));

        pop_call();
        return;
    }
    @cVaEnd(&args);

    _ = check_all_events(ses, missing.SUB_SEC | missing.EVENT_FLAG_SYSTEM, 0, 1, cstr("RECEIVED ERROR"), buffer);

    end: {
        if (gtd.*.level.*.verbose != 0 or gtd.*.level.*.debug != 0) {
            tintin_puts2(ses, buffer);

            break :end;
        }

        const root = @as(*struct_session, @ptrCast(ses)).list[@intCast(index)];

        if (HAS_BIT(root.*.flags, missing.LIST_FLAG_DEBUG)) {
            tintin_puts2(ses, buffer);

            break :end;
        }

        if (HAS_BIT(root.*.flags, missing.LIST_FLAG_MESSAGE)) {
            tintin_puts2(ses, buffer);

            break :end;
        }

        if (HAS_BIT(root.*.flags, missing.LIST_FLAG_LOG)) {
            if (ses.*.log.*.file != null) {
                logit(ses, buffer, ses.*.log.*.file, LOG_FLAG_LINEFEED);
            }
        }
    }

    free(buffer);

    pop_call();
}

pub export fn show_message(ses: [*c]struct_session, index: c_int, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("show_message(%p,%p,%p)"), ses, index, format);

    const root = @as(*struct_session, @ptrCast(ses)).list[@intCast(index)];

    var display = false;

    if (gtd.*.level.*.verbose != 0 or gtd.*.level.*.debug != 0) {
        display = true;
    } else if (HAS_BIT(root.*.flags, missing.LIST_FLAG_DEBUG)) {
        display = true;
    } else if (!HAS_BIT(root.*.flags, missing.LIST_FLAG_MESSAGE)) {
        display = false;
    } else if (gtd.*.level.*.input != 0) {
        display = false;
    } else {
        display = true;
    }

    if (display) {
        if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
            format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
        }

        var args = @cVaStart();

        var buffer: [*c]u8 = null;
        if (vasprintf(&buffer, format, &args) == -1) {
            syserr_printf(ses, cstr("show_message: vasprintf1:"));

            pop_call();
            return;
        }

        @cVaEnd(&args);

        tintin_puts2(ses, buffer);

        free(buffer);

        pop_call();
        return;
    }

    if (HAS_BIT(root.*.flags, missing.LIST_FLAG_LOG)) {
        if (ses.*.log.*.file != null) {
            var args = @cVaStart();

            var buffer: [*c]u8 = null;
            if (vasprintf(&buffer, format, &args) == -1) {
                syserr_printf(ses, cstr("show_message: vasprintf2:"));

                pop_call();
                return;
            }
            @cVaEnd(&args);

            logit(ses, buffer, ses.*.log.*.file, LOG_FLAG_LINEFEED);

            free(buffer);
        }
    }

    pop_call();
}

pub export fn show_info(ses: [*c]struct_session, index: c_int, format: [*c]const u8, ...) void {
    push_call(cstr("show_info(%p,%p,%p)"), ses, index, format);

    const root = @as(*struct_session, @ptrCast(ses)).list[@intCast(index)];

    if (gtd.*.level.*.info == 0 and !HAS_BIT(root.*.flags, missing.LIST_FLAG_INFO)) {
        pop_call();
        return;
    }
    const buffer = str_alloc_stack(0);

    var args = @cVaStart();
    _ = vsprintf(buffer, format, &args);
    @cVaEnd(&args);

    gtd.*.level.*.verbose += 1;

    tintin_puts(ses, buffer);

    gtd.*.level.*.verbose -= 1;

    pop_call();
}

pub export fn show_debug(ses: [*c]struct_session, index: c_int, node: [*c]struct_listnode, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("show_debug(%p,%p,%p)"), ses, index, format);

    const root = @as(*struct_session, @ptrCast(ses)).list[@intCast(index)];

    if (node == null or !HAS_BIT(node.*.flags, missing.NODE_FLAG_DEBUG)) {
        if (gtd.*.level.*.debug == 0 and !HAS_BIT(root.*.flags, missing.LIST_FLAG_DEBUG) and !HAS_BIT(root.*.flags, missing.LIST_FLAG_LOG)) {
            pop_call();
            return;
        }
    }

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
        format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
    }

    var args = @cVaStart();

    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format, &args) == -1) {
        syserr_printf(ses, cstr("show_debug(%s): vasprintf:"), format);

        buffer = strdup(cstr("vasprintf error"));
    }
    @cVaEnd(&args);

    end: {
        if (gtd.*.level.*.debug != 0 or HAS_BIT(root.*.flags, missing.LIST_FLAG_DEBUG) or (node != null and HAS_BIT(node.*.flags, missing.NODE_FLAG_DEBUG))) {
            gtd.*.level.*.verbose += 1;

            tintin_puts2(ses, buffer);

            gtd.*.level.*.verbose -= 1;

            break :end;
        }

        if (HAS_BIT(root.*.flags, missing.LIST_FLAG_LOG)) {
            if (ses.*.log.*.file != null) {
                logit(ses, buffer, ses.*.log.*.file, LOG_FLAG_LINEFEED);
            }
        }
    }

    free(buffer);

    pop_call();
}

pub export fn tintin_header(ses: [*c]struct_session, width: c_int, format_in: [*c]const u8, ...) void {
    var format = format_in;

    push_call(cstr("tintin_header(%p,%p)"), ses, format);

    const cols = if (width != 0) UMIN(width, get_scroll_cols(ses)) else get_scroll_cols(ses);

    if (cols < 2) {
        pop_call();
        return;
    }

    if (HAS_BIT(gtd.*.event_flags, missing.EVENT_FLAG_REFORMAT) and check_all_events(ses, missing.EVENT_FLAG_REFORMAT, 1, 0, cstr("REFORMAT %s"), format) != 0) {
        format = get_variable_def(ses, cstr("result"), @ptrCast(@constCast(format)));
    }

    var args = @cVaStart();
    var title: [*c]u8 = null;
    var buffer: [*c]u8 = null;
    if (vasprintf(&title, format, &args) == -1) {
        syserr_printf(ses, cstr("tintin_header(%s): vasprintf:"), format);

        buffer = strdup(cstr("vasprintf error"));
    }
    @cVaEnd(&args);

    if (@as(c_int, @intCast(strlen(title))) > cols - 2) {
        title[@intCast(cols - 2)] = 0;
    }

    buffer = @ptrCast(@alignCast(calloc(1, @intCast(cols + 1))));

    if (HAS_BIT(ses.*.config_flags, missing.CONFIG_FLAG_SCREENREADER)) {
        _ = memset(buffer, ' ', @intCast(cols));
    } else {
        _ = memset(buffer, '#', @intCast(cols));
    }

    _ = memcpy(&buffer[@intCast(@divTrunc(cols - @as(c_int, @intCast(strlen(title))), 2))], title, strlen(title));

    tintin_puts2(ses, buffer);

    free(title);
    free(buffer);

    pop_call();
}

pub export fn print_lines(ses: [*c]struct_session, flags: c_int, color: [*c]u8, format: [*c]const u8, ...) void {
    push_call(cstr("print_lines(%p,%d,%p,...)"), ses, flags, format);

    var args = @cVaStart();

    var buffer: [*c]u8 = null;
    if (vasprintf(&buffer, format, &args) == -1) {
        syserr_printf(ses, cstr("print_lines: vasprintf:"));

        pop_call();
        return;
    }

    @cVaEnd(&args);

    if (flags != 0) {
        const str_buf = str_alloc_stack(@intCast(strlen(buffer) * 2));

        _ = substitute(ses, buffer, str_buf, flags);

        show_lines(ses, color, str_buf);
    } else {
        show_lines(ses, color, buffer);
    }

    free(buffer);

    pop_call();
}

// ------------------------------------------------------------------
// main.c
// ------------------------------------------------------------------

// Formats into a shared static buffer, overwritten by the next call.
comptime {
    @export(&format_static, .{ .name = "format" });
}

fn format_static(fmt: [*c]const u8, ...) callconv(.c) [*c]u8 {
    const S = struct {
        var out: [missing.STRING_SIZE]u8 = undefined;
    };

    var args = @cVaStart();
    const size = vsnprintf(&S.out, S.out.len, fmt, &args);
    @cVaEnd(&args);

    if (size < 0) {
        syserr_printf(gtd.*.ses, cstr("format(%s, ...):"), fmt);
        return cstr("(formatting error)");
    }

    if (size >= S.out.len) {
        tintin_printf2(gtd.*.ses, "#TINTIN ERROR: format(%s, ...): FORMAT LENGTH OF %d EXCEEDS STRING_SIZE.", fmt, size);
    }
    return &S.out;
}

pub export fn syserr_printf(ses: [*c]struct_session, fmt: [*c]const u8, ...) void {
    var buf: [BUFFER_SIZE]u8 = undefined;
    var name: [BUFFER_SIZE]u8 = undefined;

    const err = __error().*;
    const errstr = strerror(err);

    var args = @cVaStart();
    _ = vsprintf(&buf, fmt, &args);
    @cVaEnd(&args);

    if (ses != null) {
        _ = sprintf(&name, cstr("(%s)"), ses.*.name);
    } else {
        _ = sprintf(&name, cstr("(null)"));
    }

    _ = check_all_events(ses, missing.SUB_SEC | missing.EVENT_FLAG_SYSTEM, 0, 4, cstr("SYSTEM ERROR"), @as([*c]u8, &name), @as([*c]u8, &buf), ntos(err), errstr);

    if (check_all_events(ses, missing.SUB_SEC | missing.EVENT_FLAG_SYSTEM, 0, 4, cstr("CATCH SYSTEM ERROR"), @as([*c]u8, &name), @as([*c]u8, &buf), ntos(err), errstr) == 0) {
        if (gts != null) {
            tintin_printf2(gts, cstr("#SYSTEM ERROR %s %s (%d: %s)\x1b[0m"), @as([*c]u8, &name), @as([*c]u8, &buf), err, errstr);
        }

        if (ses != null and ses != gts) {
            tintin_printf2(ses, cstr("#SYSTEM ERROR: %s %s (%d: %s)\x1b[0m"), @as([*c]u8, &name), @as([*c]u8, &buf), err, errstr);
        }

        if (ses != null and gtd.*.ses != ses and gtd.*.ses != gts) {
            tintin_printf2(gtd.*.ses, cstr("#SYSTEM ERROR: %s %s (%d: %s)\x1b[0m"), @as([*c]u8, &name), @as([*c]u8, &buf), err, errstr);
        }
    }
}

// ------------------------------------------------------------------
// text.c / input.c
// ------------------------------------------------------------------

inline fn isIgnored(listtype: c_int) bool {
    return (gtd[0].ignore_flags[gtd.*.level.*.ignore] & (@as(c_int, 1) << @intCast(listtype))) != 0;
}

pub export fn print_stdout(row: c_int, col: c_int, format: [*c]const u8, ...) void {
    var args = @cVaStart();
    var buffer: [*c]u8 = null;
    const len = vasprintf(&buffer, format, &args);
    @cVaEnd(&args);

    if (gtd.*.detach_port != 0) {
        if (gtd.*.detach_sock != 0) {
            if (write(gtd.*.detach_sock, buffer, @intCast(len)) == -1) {
                syserr_printf(gtd.*.ses, cstr("print_stdout: write:"));
            }
        }
    } else {
        if (!isIgnored(missing.LIST_MAX)) {
            gtd.*.flags |= missing.TINTIN_FLAG_DISPLAYUPDATE;
        }

        _ = fputs(buffer, missing.stdout());

        if (row != 0 and col != 0) {
            set_line_screen(gtd.*.ses, buffer, row, col);
        }
    }
    free(buffer);
}

pub export fn input_printf(format: [*c]const u8, ...) void {
    if (!HAS_BIT(gtd.*.ses.*.input.*.flags, missing.INPUT_FLAG_HISTORYSEARCH) and !HAS_BIT(gtd.*.ses.*.input.*.flags, missing.INPUT_FLAG_REDRAW)) {
        if (!HAS_BIT(gtd.*.ses.*.telopts, missing.TELOPT_FLAG_ECHO) and gtd.*.ses.*.input.*.buf[0] != gtd.*.tintin_char) {
            return;
        }
    }

    var args = @cVaStart();

    var buf: [*c]u8 = null;
    if (vasprintf(&buf, format, &args) == -1) {
        syserr_printf(gtd.*.ses, cstr("input_printf(%s): vasprintf:"), format);
    } else {
        puts_stdout(0, 0, buf, 1);

        free(buf);
    }
    @cVaEnd(&args);
}

// ------------------------------------------------------------------
// event.c
// ------------------------------------------------------------------

pub export fn check_all_events(ses: [*c]struct_session, flags_in: c_int, args: c_int, vars: c_int, fmt: [*c]const u8, ...) c_int {
    var flags = flags_in;

    if (ses != null and ses[0].list[LIST_EVENT].*.used == 0) {
        return 0;
    }

    if (isIgnored(LIST_EVENT)) {
        return 0;
    }

    const sub: c_int = if (HAS_BIT(flags, missing.SUB_SEC)) missing.SUB_ARG | missing.SUB_SEC else if (HAS_BIT(flags, missing.SUB_BRA)) missing.SUB_ARG | missing.SUB_BRA else missing.SUB_ARG;

    flags &= ~(@as(c_int, missing.SUB_ARG | missing.SUB_SEC | missing.SUB_BRA));

    if (flags == 0) {
        tintin_printf2(ses, cstr("\x1b[1;31merror: check_all_events: flags = %d"), flags);

        return 0;
    }

    if (gtd.*.level.*.info == 0 and !HAS_BIT(@as(*struct_session, @ptrCast(gtd.*.ses)).list[LIST_EVENT].*.flags, missing.LIST_FLAG_INFO)) {
        if (!HAS_BIT(gtd.*.event_flags, flags)) {
            return 0;
        }

        if (ses != null and !HAS_BIT(ses.*.event_flags, flags)) {
            return 0;
        }
    }

    var name: [*c]u8 = undefined;

    if (args != 0) {
        var list = @cVaStart();

        if (vasprintf(&name, fmt, &list) == -1) {
            syserr_printf(ses, cstr("check_all_events: vasprintf:"));
        }

        @cVaEnd(&list);
    } else {
        name = strdup(fmt);
    }

    push_call(cstr("check_all_events(%p,%d,%d,%d,%s, ...)"), ses, flags, args, vars, name);

    const buf = str_alloc_stack(0);

    var found: c_int = 0;

    end: {
        var ses_ptr = if (ses != null) ses else gts;

        while (ses_ptr != null) : (ses_ptr = ses_ptr.*.next) {
            if (!HAS_BIT(@as(*struct_session, @ptrCast(ses_ptr)).list[LIST_EVENT].*.flags, missing.LIST_FLAG_IGNORE)) {
                if (!HAS_BIT(flags, missing.EVENT_FLAG_UPDATE)) {
                    show_info(ses_ptr, LIST_EVENT, cstr("#INFO EVENT {%s} ARGUMENTS {%d}"), name, vars);
                }

                const node = search_node_list(@as(*struct_session, @ptrCast(ses_ptr)).list[LIST_EVENT], name);

                if (node != null) {
                    // GAG and CATCH events need to use EVENT_FLAG_GAG and EVENT_FLAG_CATCH

                    if (@as(*struct_listnode, @ptrCast(node)).unnamed_0.val32[1] != flags) {
                        tintin_printf2(ses_ptr, cstr("\x1b[1;31merror: check_all_events: %s: flags: %d != %d"), name, flags, @as(*struct_listnode, @ptrCast(node)).unnamed_0.val32[1]);
                    }

                    if (vars > 0 and found == 0) {
                        found = 1;

                        var list = @cVaStart();

                        var cnt: c_int = 0;
                        while (cnt < args) : (cnt += 1) {
                            _ = @cVaArg(&list, [*c]u8);
                        }

                        cnt = 0;
                        while (cnt < vars) : (cnt += 1) {
                            RESTRING(&@as(*missing.struct_tintin_data, @ptrCast(gtd)).vars[@intCast(cnt)], @cVaArg(&list, [*c]u8));
                        }
                        @cVaEnd(&list);
                    }

                    _ = substitute(ses_ptr, node.*.arg2, buf, sub);

                    if (!HAS_BIT(flags, missing.EVENT_FLAG_UPDATE)) {
                        if (HAS_BIT(@as(*struct_session, @ptrCast(ses_ptr)).list[LIST_EVENT].*.flags, missing.LIST_FLAG_DEBUG) or HAS_BIT(node.*.flags, missing.NODE_FLAG_DEBUG)) {
                            show_debug(ses_ptr, LIST_EVENT, node, cstr("\x1b[38;5;037m#DEBUG EVENT \x1b[38;5;164m{\x1b[38;5;188m%s\x1b[38;5;164m}"), node.*.arg1);
                        }
                    }

                    if (node.*.shots != 0) {
                        node.*.shots -= 1;
                        if (node.*.shots == 0) {
                            delete_node_list(ses_ptr, LIST_EVENT, node);
                        }
                    }

                    if (HAS_BIT(flags, missing.EVENT_FLAG_UPDATE)) {
                        gtd.*.level.*.quiet += 1;
                    }

                    _ = script_driver(ses_ptr, LIST_EVENT, node, buf);

                    if (HAS_BIT(flags, missing.EVENT_FLAG_UPDATE)) {
                        gtd.*.level.*.quiet -= 1;
                    }

                    if (ses != null) {
                        free(name);

                        pop_call();
                        return TRUE;
                    }
                }
            }

            if (ses != null) {
                break :end;
            }
        }
    }

    free(name);

    pop_call();
    return 0;
}

// ------------------------------------------------------------------
// mapper.c
// ------------------------------------------------------------------

pub export fn add_undo(ses: [*c]struct_session, format: [*c]const u8, ...) void {
    push_call(cstr("add_undo(%s,%s)"), ses.*.name, format);

    const buf = str_alloc_stack(0);
    const dir = str_alloc_stack(0);
    const rev = str_alloc_stack(0);
    const val = str_alloc_stack(0);

    var args = @cVaStart();
    _ = vsprintf(buf, format, &args);
    @cVaEnd(&args);

    var arg = get_arg_in_braces(ses, buf, dir, GET_ONE);
    arg = get_arg_in_braces(ses, arg, rev, GET_ONE);
    arg = get_arg_in_braces(ses, arg, val, GET_ONE);

    const link: [*c]missing.struct_link_data = @ptrCast(@alignCast(calloc(1, @sizeOf(missing.struct_link_data))));

    link.*.str1 = strdup(dir);
    link.*.str2 = strdup(rev);
    link.*.str3 = strdup(val);

    LINK(missing.struct_link_data, link, &ses.*.map.*.undo_head, &ses.*.map.*.undo_tail);

    ses.*.map.*.undo_size += 1;

    if (ses.*.map.*.undo_size > 100) {
        del_undo(ses, ses.*.map.*.undo_head);
    }
    pop_call();
}

pub export fn create_room(ses: [*c]struct_session, format: [*c]const u8, ...) [*c]struct_room_data {
    var buf: [BUFFER_SIZE]u8 = undefined;
    var arg1: [BUFFER_SIZE]u8 = undefined;

    var args = @cVaStart();
    _ = vsprintf(&buf, format, &args);
    @cVaEnd(&args);

    const newroom: [*c]struct_room_data = @ptrCast(@alignCast(calloc(1, @sizeOf(struct_room_data))));

    var arg = get_arg_in_braces(ses, &buf, &arg1, GET_ONE);

    newroom.*.vnum = atoi(&arg1);

    if (newroom.*.vnum < 0 or newroom.*.vnum >= ses.*.map.*.size) {
        show_critical(ses, cstr("#ERROR: #MAP CREATE_ROOM %.100s: INVALID VNUM."), @as([*c]u8, &arg1));

        free(newroom);
        return null;
    }

    if (HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_SYNC) and ses.*.map.*.room_list[@intCast(newroom.*.vnum)] != null) {
        const vnum = newroom.*.vnum;

        free(newroom);

        return ses.*.map.*.room_list[@intCast(vnum)];
    }

    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.flags = atoi(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.color = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.name = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.symbol = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.desc = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.area = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.note = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.terrain = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.data = strdup(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.weight = atof(&arg1);
    arg = get_arg_in_braces(ses, arg, &arg1, GET_ONE);
    newroom.*.id = strdup(&arg1);

    if (HAS_BIT(newroom.*.flags, missing.ROOM_FLAG_AVOID)) {
        newroom.*.flags |= missing.ROOM_FLAG_AVOID_TMP;
    }
    if (HAS_BIT(newroom.*.flags, missing.ROOM_FLAG_HIDE)) {
        newroom.*.flags |= missing.ROOM_FLAG_HIDE_TMP;
    }
    if (HAS_BIT(newroom.*.flags, missing.ROOM_FLAG_LEAVE)) {
        newroom.*.flags |= missing.ROOM_FLAG_LEAVE_TMP;
    }
    if (HAS_BIT(newroom.*.flags, missing.ROOM_FLAG_VOID)) {
        newroom.*.flags |= missing.ROOM_FLAG_VOID_TMP;
    }
    if (HAS_BIT(newroom.*.flags, missing.ROOM_FLAG_CURVED)) {
        newroom.*.flags |= missing.ROOM_FLAG_CURVED_TMP;
    }

    if (newroom.*.weight <= 0) {
        newroom.*.weight = 1;
    }

    if (newroom.*.vnum <= 0) {
        return newroom;
    }

    if (newroom.*.vnum < ses.*.map.*.size) {
        ses.*.map.*.room_list[@intCast(newroom.*.vnum)] = newroom;
    }

    if (gtd.*.level.*.debug != 0 or !HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_READ)) {
        show_message(ses, LIST_PATH, cstr("#MAP CREATE ROOM %5d {%s}."), newroom.*.vnum, newroom.*.name);
    }

    if (!HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_READ)) {
        _ = check_all_events(ses, missing.EVENT_FLAG_MAP, 0, 2, cstr("MAP CREATE ROOM"), ntos(newroom.*.vnum), newroom.*.name);
    }

    return newroom;
}

pub export fn create_exit(ses: [*c]struct_session, vnum: c_int, format: [*c]const u8, ...) [*c]struct_exit_data {
    var buf: [BUFFER_SIZE]u8 = undefined;

    push_call(cstr("create_exit(%p,%d,%p)"), ses, vnum, format);

    var args = @cVaStart();
    _ = vsprintf(&buf, format, &args);
    @cVaEnd(&args);

    if (vnum <= 0 or vnum >= ses.*.map.*.size or ses.*.map.*.room_list[@intCast(vnum)] == null) {
        show_critical(ses, cstr("#ERROR: #MAP CREATE_EXIT %d: INVALID VNUM"), vnum);

        pop_call();
        return null;
    }

    const newexit: [*c]struct_exit_data = @ptrCast(@alignCast(calloc(1, @sizeOf(struct_exit_data))));

    const room = ses.*.map.*.room_list[@intCast(vnum)];

    var arg: [*c]u8 = &buf;

    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.vnum = atoi(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);

    if (HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_SYNC) and find_exit(ses, vnum, &buf) != null) {
        free(newexit);

        pop_call();
        return find_exit(ses, vnum, &buf);
    }
    newexit.*.name = strdup(&buf);

    arg = get_arg_in_braces(ses, arg, &buf, GET_ALL);
    newexit.*.cmd = strdup(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.dir = atoi(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.flags = atoi(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ALL);
    newexit.*.data = strdup(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.weight = atof(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.color = strdup(&buf);
    arg = get_arg_in_braces(ses, arg, &buf, GET_ONE);
    newexit.*.delay = atof(&buf);

    if (!HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_READ)) {
        if (newexit.*.dir == 0) {
            newexit.*.dir = get_exit_dir(ses, newexit.*.name);
        }
    }
    newexit.*.grid = dir_to_grid(newexit.*.dir);

    if (@as(*missing.struct_room_data, @ptrCast(room)).exit_grid[@intCast(newexit.*.grid)] == null) {
        @as(*missing.struct_room_data, @ptrCast(room)).exit_grid[@intCast(newexit.*.grid)] = newexit;
    }

    if (newexit.*.weight <= 0) {
        newexit.*.weight = 1;
    }

    LINK(struct_exit_data, newexit, &room.*.f_exit, &room.*.l_exit);

    room.*.exit_size += 1;

    room.*.exit_dirs |= @as(c_longlong, 1) << @as(u6, @truncate(@as(c_uint, @bitCast(newexit.*.dir))));

    if (gtd.*.level.*.debug != 0 or !HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_READ)) {
        show_message(ses, LIST_PATH, cstr("#MAP CREATE EXIT {%s} {%s} TO ROOM %d."), newexit.*.name, newexit.*.cmd, newexit.*.vnum);
    }

    if (!HAS_BIT(ses.*.map.*.flags, missing.MAP_FLAG_READ)) {
        _ = check_all_events(ses, missing.EVENT_FLAG_MAP, 0, 4, cstr("MAP CREATE EXIT"), ntos(room.*.vnum), newexit.*.name, newexit.*.cmd, ntos(newexit.*.vnum));
    }
    pop_call();
    return newexit;
}

pub export fn searchgrid_find(ses: [*c]struct_session, from: c_int, search: [*c]struct_search_data) c_int {
    var list: [MAP_BF_SIZE]struct_grid_node = undefined;
    var node_list: [MAP_BF_SIZE][*c]struct_grid_node = undefined;

    search.*.stamp +%= 1;

    var head: c_int = 0;
    var tail: c_int = 1;

    var node: [*c]struct_grid_node = &list[@intCast(head)];

    node.*.vnum = from;
    node.*.length = ses.*.map.*.room_list[@intCast(from)].*.weight;

    var room = ses.*.map.*.room_list[@intCast(node.*.vnum)];

    room.*.search_stamp = search.*.stamp;
    room.*.length = node.*.length + 0.0001;

    room.*.flags &= ~missing.ROOM_FLAG_PATH;

    // for map_list

    room.*.w = 0;
    node.*.w = 0;
    room.*.x = 0;
    node.*.x = 0;
    room.*.y = 0;
    node.*.y = 0;
    room.*.z = 0;
    node.*.z = 0;

    for (0..MAP_BF_SIZE) |loop| {
        node_list[loop] = &list[loop];
    }

    while (head != tail) {
        node = node_list[@intCast(head)];

        room = ses.*.map.*.room_list[@intCast(node.*.vnum)];

        const length = node.*.length;

        head = @rem(head + 1, MAP_BF_SIZE);

        if (length >= room.*.length) {
            continue;
        }
        room.*.length = length;

        if (search.*.vnum != 0) {
            if (room.*.vnum == search.*.vnum) {
                return room.*.vnum;
            }
        } else {
            if (match_room(ses, room.*.vnum, search) != 0) {
                return room.*.vnum;
            }
        }

        var exit = if (check_global(ses, room.*.vnum) != 0) ses.*.map.*.global_exit else room.*.f_exit;

        exits: while (exit != null) : (exit = exit.*.next) {
            next_exit: {
                const vnum = tunnel_void(ses, room.*.vnum, exit.*.vnum, exit.*.dir);

                if (HAS_BIT(exit.*.flags, missing.EXIT_FLAG_AVOID | missing.EXIT_FLAG_BLOCK) or HAS_BIT(ses.*.map.*.room_list[@intCast(vnum)].*.flags, missing.ROOM_FLAG_AVOID | missing.ROOM_FLAG_BLOCK)) {
                    break :next_exit;
                }

                const toroom = ses.*.map.*.room_list[@intCast(vnum)];

                const length2 = room.*.length + exit.*.weight + toroom.*.weight;

                const temp = node_list[@intCast(tail)];

                temp.*.w = if (toroom.*.vnum == ses.*.map.*.global_vnum) 1 else room.*.w;
                temp.*.x = node.*.x + @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_E) == missing.MAP_EXIT_E)) - @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_W) == missing.MAP_EXIT_W));
                temp.*.y = node.*.y + @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_N) == missing.MAP_EXIT_N)) - @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_S) == missing.MAP_EXIT_S));
                temp.*.z = node.*.z + @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_U) == missing.MAP_EXIT_U)) - @as(c_int, @intFromBool((exit.*.dir & missing.MAP_EXIT_D) == missing.MAP_EXIT_D));

                if (search.*.stamp == toroom.*.search_stamp) {
                    if (length2 >= toroom.*.length) {
                        // overwrite coordinates obtained through global exits

                        if (toroom.*.w != 0 and node.*.w == 0) {
                            toroom.*.w = temp.*.w;
                            toroom.*.x = temp.*.x;
                            toroom.*.y = temp.*.y;
                            toroom.*.z = temp.*.z;
                        }
                        break :next_exit;
                    }
                } else {
                    toroom.*.search_stamp = search.*.stamp;

                    // first come first serve like with spatialgrid_find

                    toroom.*.w = temp.*.w;
                    toroom.*.x = temp.*.x;
                    toroom.*.y = temp.*.y;
                    toroom.*.z = temp.*.z;

                    toroom.*.flags &= ~missing.ROOM_FLAG_PATH;
                }
                toroom.*.length = length2 + 0.0001;

                temp.*.vnum = vnum;
                temp.*.length = length2;

                // list must remain ordered by length

                var index = tail;

                while (index != head) {
                    const iprev: c_int = if (index != 0) index - 1 else MAP_BF_SIZE - 1;

                    if (temp.*.length >= node_list[@intCast(iprev)].*.length) {
                        break;
                    }
                    node_list[@intCast(index)] = node_list[@intCast(iprev)];

                    index = iprev;
                }
                node_list[@intCast(index)] = temp;
                tail = @rem(tail + 1, MAP_BF_SIZE);

                if (tail == head) {
                    show_error(ses, LIST_COMMAND, cstr("#SHORTEST PATH: MAP TOO LARGE FOR BF STACK OF %d."), @as(c_int, MAP_BF_SIZE));
                    break :exits;
                }
            }

            if (exit == ses.*.map.*.global_exit) {
                exit.*.next = room.*.f_exit;
            }
        }
    }
    return 0;
}

pub export fn searchgrid_walk(ses: [*c]struct_session, from: c_int, dest: c_int) [*c]struct_exit_data {
    var list: [MAP_BF_SIZE]struct_grid_node = undefined;
    var node_list: [MAP_BF_SIZE][*c]struct_grid_node = undefined;

    var head: c_int = 0;
    var tail: c_int = 1;

    var node: [*c]struct_grid_node = &list[@intCast(head)];

    node.*.vnum = from;
    node.*.length = 0;
    node.*.exit = null;

    for (0..MAP_BF_SIZE) |loop| {
        node_list[loop] = &list[loop];
    }

    while (head != tail) {
        node = node_list[@intCast(head)];

        const room = ses.*.map.*.room_list[@intCast(node.*.vnum)];

        const length = node.*.length;

        head = @rem(head + 1, MAP_BF_SIZE);

        if (length >= room.*.length) {
            continue;
        }
        room.*.length = length;

        if (room.*.vnum == dest) {
            return node.*.exit;
        }

        var exit = if (check_global(ses, room.*.vnum) != 0) ses.*.map.*.global_exit else room.*.f_exit;

        const last = tail;

        exits: while (exit != null) : (exit = exit.*.next) {
            next_exit: {
                const vnum = tunnel_void(ses, room.*.vnum, exit.*.vnum, exit.*.dir);

                const toroom = ses.*.map.*.room_list[@intCast(vnum)];

                if (HAS_BIT(exit.*.flags, missing.EXIT_FLAG_AVOID | missing.EXIT_FLAG_BLOCK) or HAS_BIT(toroom.*.flags, missing.ROOM_FLAG_AVOID | missing.ROOM_FLAG_BLOCK)) {
                    break :next_exit;
                }

                if (ses.*.map.*.search.*.stamp != toroom.*.search_stamp) {
                    break :next_exit;
                }

                const length2 = room.*.length + exit.*.weight + toroom.*.weight;

                if (length2 >= toroom.*.length or length2 >= ses.*.map.*.room_list[@intCast(dest)].*.length) {
                    break :next_exit;
                }

                toroom.*.length = length2 + 0.0001;

                const temp = node_list[@intCast(tail)];

                temp.*.vnum = vnum;
                temp.*.length = length2;
                temp.*.exit = if (node.*.exit != null) node.*.exit else exit;

                // list must remain ordered by length

                var index = tail;

                while (index != head) {
                    const iprev: c_int = if (index != 0) index - 1 else MAP_BF_SIZE - 1;

                    if (temp.*.length >= node_list[@intCast(iprev)].*.length) {
                        break;
                    }
                    node_list[@intCast(index)] = node_list[@intCast(iprev)];

                    index = iprev;
                }
                node_list[@intCast(index)] = temp;
                tail = @rem(tail + 1, MAP_BF_SIZE);

                if (tail == head) {
                    show_error(ses, LIST_COMMAND, cstr("#SHORTEST PATH: MAP TOO LARGE FOR BF STACK OF %d."), @as(c_int, MAP_BF_SIZE));
                    break :exits;
                }
            }

            if (exit == ses.*.map.*.global_exit) {
                exit.*.next = room.*.f_exit;
            }
        }

        if (last == tail) {
            room.*.search_stamp -%= 1;
        }
    }
    return null;
}

// ------------------------------------------------------------------
// regex.c
// ------------------------------------------------------------------

pub export fn get_regex_range(in: [*c]u8, out: [*c]u8, var_: [*c]c_int, arg: [*c]c_int) c_int {
    _ = var_;
    _ = arg;
    var range: [BUFFER_SIZE]u8 = undefined;

    var pto: [*c]u8 = out;
    var pti: [*c]u8 = in;
    var ptr: [*c]u8 = &range;

    if ((in - 2)[0] != '!') {
        pto[0] = '(';
        pto += 1;
    }

    end: {
        if (pti[0] < '0' or pti[0] > '9') {
            break :end;
        }

        while (pti[0] != 0) {
            switch (pti[0]) {
                '0'...'9' => {
                    ptr[0] = pti[0];
                    ptr += 1;
                    pti += 1;
                    continue;
                },

                '.' => {
                    if ((pti + 1)[0] != '.') {
                        break :end;
                    }
                    if (@intFromPtr(ptr) == @intFromPtr(&range)) {
                        ptr[0] = '0';
                        ptr += 1;
                    }
                    ptr[0] = ',';
                    ptr += 1;
                    pti += 2;
                    continue;
                },

                'a' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[^\\0]"))),
                'A' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("\\n"))),
                'c' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("(?:\\e\\[[0-9;]*m)"))),
                'd' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[0-9]"))),
                'D' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[^0-9]"))),
                'p' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[\\x20-\\xfe]"))),
                'P' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[^\\x20-\\xfe]"))),
                's' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("\\s"))),
                'S' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("\\S"))),
                'u' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("(?:[\\x00-\\x7F]|[\\xC0-\\xF4][\\x80-\\xC0]{1,3})"))),
                'U' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("[\\xF5-\\xFF]"))),
                'w' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("\\w"))),
                'W' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("\\W"))),
                '*' => pto += @intCast(sprintf(pto, cstr("%s"), cstr("."))),

                else => break :end,
            }
            ptr[0] = 0;
            pti += 1;

            pto += @intCast(sprintf(pto, cstr("{%s}%s%s"), &range, @as([*c]u8, if (pti[0] != 0) cstr("?") else cstr("")), @as([*c]u8, if ((in - 2)[0] != '!') cstr(")") else cstr(""))));

            return pDiff(pti, in);
        }
    }

    pto += @intCast(sprintf(pto, cstr("%s%s"), @as([*c]u8, if (in[0] != 0) cstr(".+?") else cstr(".+")), @as([*c]u8, if ((in - 2)[0] != '!') cstr(")") else cstr(""))));

    return 0;
}

// ------------------------------------------------------------------
// tokenize.c
// ------------------------------------------------------------------

// do { token = token->next; } while (token && token->lvl > lvl);
inline fn skipPast(token_in: [*c]struct_scriptnode, lvl: c_int) [*c]struct_scriptnode {
    var token = token_in;
    while (true) {
        token = token.*.next;
        if (!(token != null and token.*.lvl > lvl)) {
            break;
        }
    }
    return token;
}

pub export fn parse_script(root: [*c]struct_scriptroot, lvl: c_int, token_in: [*c]struct_scriptnode, shift: [*c]struct_scriptnode) [*c]struct_scriptnode {
    var token = token_in;
    var split: [*c]struct_scriptnode = null;

    end: {
        while (token != null) {
            if (token.*.lvl < lvl) {
                if (shift.*.lvl + 1 == lvl) {
                    switch (shift.*.type) {
                        missing.TOKEN_TYPE_FOREACH, missing.TOKEN_TYPE_LOOP, missing.TOKEN_TYPE_PARSE, missing.TOKEN_TYPE_WHILE => {
                            debugtoken(root.*.ses, root, token);
                            return shift;
                        },

                        missing.TOKEN_TYPE_BROKEN_FOREACH, missing.TOKEN_TYPE_BROKEN_LOOP, missing.TOKEN_TYPE_BROKEN_PARSE, missing.TOKEN_TYPE_BROKEN_WHILE => {
                            shift.*.type -= 1;
                            return token;
                        },
                        else => {},
                    }
                }
                return token;
            }

            debugtoken(root.*.ses, root, token);

            switch (token.*.type) {
                missing.TOKEN_TYPE_BREAK => {
                    switch (shift.*.type) {
                        missing.TOKEN_TYPE_FOREACH => {
                            breakforeachtoken(shift);
                            shift.*.type += 1;
                        },
                        missing.TOKEN_TYPE_LOOP => {
                            breaklooptoken(shift);
                            shift.*.type += 1;
                        },
                        missing.TOKEN_TYPE_PARSE => {
                            breakparsetoken(shift);
                            shift.*.type += 1;
                        },
                        missing.TOKEN_TYPE_WHILE => {
                            shift.*.type += 1;
                        },
                        else => {},
                    }

                    token = skipPast(token, shift.*.lvl);

                    continue;
                },

                missing.TOKEN_TYPE_CASE => {
                    if (shift.*.unnamed_0.data != null and mathswitch(root.*.ses, shift.*.unnamed_0.data.*.str, token.*.str) != 0) {
                        token = token.*.next;

                        token = parse_script(root, lvl + 1, token, shift);

                        while (token != null and token.*.lvl >= lvl) {
                            token = token.*.next;
                        }
                    } else {
                        token = skipPast(token, lvl);
                    }
                    continue;
                },

                missing.TOKEN_TYPE_COMMAND => {
                    if (push_call_printf(cstr("do_%s(%s,%p)"), command_table[@intCast(token.*.cmd)].name, root.*.ses.*.name, token.*.str) != 0) {
                        switch (command_table[@intCast(token.*.cmd)].args) {
                            0 => root.*.ses = command_table[@intCast(token.*.cmd)].command.?(root.*.ses, token.*.str, null, null, null, null),
                            1 => root.*.ses = command_table[@intCast(token.*.cmd)].command.?(root.*.ses, token.*.str, str_alloc_stack(0), null, null, null),
                            2 => root.*.ses = command_table[@intCast(token.*.cmd)].command.?(root.*.ses, token.*.str, str_alloc_stack(0), str_alloc_stack(0), null, null),
                            3 => root.*.ses = command_table[@intCast(token.*.cmd)].command.?(root.*.ses, token.*.str, str_alloc_stack(0), str_alloc_stack(0), str_alloc_stack(0), null),
                            4 => {
                                tintin_printf2(gtd.*.ses, cstr("error: parse_script: command_table[%d].command == 4"), token.*.cmd);
                                root.*.ses = command_table[@intCast(token.*.cmd)].command.?(root.*.ses, token.*.str, str_alloc_stack(0), str_alloc_stack(0), str_alloc_stack(0), str_alloc_stack(0));
                            },
                            else => {},
                        }
                    }
                    pop_call();
                },

                missing.TOKEN_TYPE_CONTINUE => {
                    token = skipPast(token, shift.*.lvl);

                    continue;
                },

                missing.TOKEN_TYPE_DEFAULT => {
                    token = token.*.next;

                    token = parse_script(root, lvl + 1, token, shift);

                    while (token != null and token.*.lvl >= lvl) {
                        token = token.*.next;
                    }
                    continue;
                },

                missing.TOKEN_TYPE_ELSE => {
                    if (split != null) {
                        token = parse_script(root, lvl + 1, token.*.next, shift);

                        split = null;
                    } else {
                        token = skipPast(token, lvl);
                    }
                    continue;
                },

                missing.TOKEN_TYPE_ELSEIF => {
                    if (split != null and get_number(root.*.ses, token.*.str) != 0) {
                        token = parse_script(root, lvl + 1, token.*.next, shift);

                        split = null;
                    } else {
                        token = skipPast(token, lvl);
                    }
                    continue;
                },

                missing.TOKEN_TYPE_END => {},

                missing.TOKEN_TYPE_FOREACH => {
                    if (token.*.unnamed_0.data.*.arg[0] == 0) {
                        resetforeachtoken(root.*.ses, token);
                    }

                    if (token.*.unnamed_0.data.*.arg[0] == 0) {
                        token = skipPast(token, lvl);
                    } else {
                        _ = missing.set_nest_node_ses(root.*.ses, token.*.str, "%s", .{get_arg_foreach(root, token)});
                        if (token.*.unnamed_0.data.*.arg[0] == 0) {
                            token.*.type += 1;
                        }
                        token = parse_script(root, lvl + 1, token.*.next, token);
                    }
                    continue;
                },

                missing.TOKEN_TYPE_IF => {
                    split = null;

                    if (get_number(root.*.ses, token.*.str) != 0) {
                        token = parse_script(root, lvl + 1, token.*.next, shift);
                    } else {
                        split = token;

                        token = skipPast(token, lvl);
                    }
                    continue;
                },

                missing.TOKEN_TYPE_LOOP => {
                    if (token.*.unnamed_0.data.*.cnt == token.*.unnamed_0.data.*.max + token.*.unnamed_0.data.*.inc) {
                        resetlooptoken(root.*.ses, token);
                    }

                    _ = missing.set_nest_node_ses(root.*.ses, token.*.str, "%lld", .{token.*.unnamed_0.data.*.cnt});
                    token.*.unnamed_0.data.*.cnt += token.*.unnamed_0.data.*.inc;

                    if (token.*.unnamed_0.data.*.cnt == token.*.unnamed_0.data.*.max + token.*.unnamed_0.data.*.inc) {
                        token.*.type += 1;
                    }

                    token = parse_script(root, lvl + 1, token.*.next, token);

                    continue;
                },

                missing.TOKEN_TYPE_PARSE => {
                    if (token.*.unnamed_0.data.*.arg[0] == 0) {
                        resetparsetoken(root.*.ses, token);

                        if (token.*.unnamed_0.data.*.arg[0] == 0) {
                            token = skipPast(token, lvl);

                            continue;
                        }
                    }

                    _ = missing.set_nest_node_ses(root.*.ses, token.*.str, "%s", .{get_arg_parse(root.*.ses, token)});
                    if (token.*.unnamed_0.data.*.arg[0] == 0) {
                        token.*.type += 1;
                    }
                    token = parse_script(root, lvl + 1, token.*.next, token);

                    continue;
                },

                missing.TOKEN_TYPE_REGEX => {
                    split = null;

                    token.*.unnamed_0.regex.*.val = find(root.*.ses, token.*.str, token.*.unnamed_0.regex.*.str, missing.SUB_VAR | missing.SUB_FUN, missing.REGEX_FLAG_CMD);

                    if (token.*.unnamed_0.regex.*.val != 0) {
                        _ = substitute(root.*.ses, token.*.unnamed_0.regex.*.bod, token.*.unnamed_0.regex.*.buf, missing.SUB_CMD);

                        root.*.ses = script_driver(root.*.ses, LIST_COMMAND, null, token.*.unnamed_0.regex.*.buf);
                    } else {
                        split = token;
                    }
                },

                missing.TOKEN_TYPE_RETURN => {
                    handlereturntoken(root.*.ses, token);

                    break :end;
                },

                missing.TOKEN_TYPE_SESSION => {
                    root.*.ses = parse_tintin_command(root.*.ses, token.*.str);
                },

                missing.TOKEN_TYPE_STRING => {
                    root.*.ses = parse_input(root.*.ses, token.*.str);
                },

                missing.TOKEN_TYPE_REPEAT => {
                    root.*.ses = repeat_history(root.*.ses, token.*.str);
                },

                missing.TOKEN_TYPE_SWITCH => {
                    handleswitchtoken(root.*.ses, token);

                    token = parse_script(root, lvl + 1, token.*.next, token);
                    continue;
                },

                missing.TOKEN_TYPE_WHILE => {
                    if (get_number(root.*.ses, token.*.str) != 0) {
                        token = parse_script(root, lvl + 1, token.*.next, token);
                    } else {
                        token = skipPast(token, lvl);
                    }
                    continue;
                },

                else => {},
            }

            if (token != null) {
                token = token.*.next;
            }
        }
    }

    if (lvl != 0) {
        return null;
    }

    return @ptrCast(@alignCast(root.*.ses));
}

// ------------------------------------------------------------------
// draw.c
// ------------------------------------------------------------------

pub export fn do_draw(ses: [*c]struct_session, arg_in: [*c]u8, arg1: [*c]u8, arg2_in: [*c]u8, arg3_in: [*c]u8, arg4_in: [*c]u8) [*c]struct_session {
    var arg = arg_in;
    var arg2 = arg2_in;
    var arg3 = arg3_in;
    var arg4 = arg4_in;

    const input = str_alloc_stack(0);

    _ = substitute(ses, arg, input, missing.SUB_VAR | missing.SUB_FUN);

    arg = input;

    draw_cnt = 0;

    if (arg[0] == 0) {
        tintin_header(ses, 80, cstr(" DRAW OPTIONS "));

        var index: c_int = 0;
        while (draw_table[@intCast(index)].fun != null) : (index += 1) {
            if (draw_table[@intCast(index)].name[0] != 0) {
                tintin_printf2(ses, cstr("  [%-24s] %s"), draw_table[@intCast(index)].name, draw_table[@intCast(index)].desc);
            }
        }
        tintin_header(ses, 80, cstr(""));

        return ses;
    }

    arg4 = str_alloc_stack(0);

    const box_color = str_alloc_stack(0);
    const txt_color = str_alloc_stack(0);

    const code1 = str_alloc_stack(0);
    const code2 = str_alloc_stack(0);

    var flags: c_longlong = if (HAS_BIT(ses.*.charset, missing.CHARSET_FLAG_UTF8)) DRAW_FLAG_UTF8 else 0;

    option: {
        while (arg[0] != 0) {
            arg = get_arg_in_braces(ses, arg, arg1, GET_ONE);

            if (!HAS_BIT(flags, DRAW_FLAG_COLOR1) and translate_color_names(ses, arg1, code1) != 0) {
                _ = get_color_names(ses, arg1, box_color);

                flags |= DRAW_FLAG_COLOR1;

                continue;
            }

            if (!HAS_BIT(flags, DRAW_FLAG_COLOR2) and translate_color_names(ses, arg1, code2) != 0) {
                _ = get_color_names(ses, arg1, txt_color);

                flags |= DRAW_FLAG_COLOR2;

                continue;
            }

            sw: switch (arg1[0] % 32) {
                missing.CTRL_A => {
                    if (is_abbrev(arg1, cstr("ASCII")) != 0) {
                        flags &= ~DRAW_FLAG_UTF8;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_B => {
                    if (is_abbrev(arg1, cstr("BALIGN")) != 0) {
                        flags |= DRAW_FLAG_BALIGN;
                    } else if (is_abbrev(arg1, cstr("BLANKED")) != 0) {
                        flags |= DRAW_FLAG_BLANKED;
                    } else if (is_abbrev(arg1, cstr("BOTTOM")) != 0) {
                        flags |= DRAW_FLAG_BOT;
                    } else if (strcasecmp(arg1, cstr("BOXED")) == 0) {
                        flags |= DRAW_FLAG_BOXED | DRAW_FLAG_LEFT | DRAW_FLAG_RIGHT | DRAW_FLAG_TOP | DRAW_FLAG_BOT;
                    } else if (is_abbrev(arg1, cstr("BUMPED")) != 0) {
                        flags |= DRAW_FLAG_BUMP;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_C => {
                    if (is_abbrev(arg1, cstr("CALIGN")) != 0) {
                        flags |= DRAW_FLAG_CALIGN;
                    } else if (is_abbrev(arg1, cstr("CIRCLED")) != 0) {
                        flags |= DRAW_FLAG_CIRCLED;
                    } else if (is_abbrev(arg1, cstr("CONVERT")) != 0) {
                        flags |= DRAW_FLAG_CONVERT;
                    } else if (is_abbrev(arg1, cstr("CROSSED")) != 0) {
                        flags |= DRAW_FLAG_CROSSED;
                    } else if (is_abbrev(arg1, cstr("CURSIVE")) != 0) {
                        flags |= DRAW_FLAG_CURSIVE;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_F => {
                    if (is_abbrev(arg1, cstr("FAT")) != 0) {
                        flags |= DRAW_FLAG_FAT;
                    } else if (is_abbrev(arg1, cstr("FILLED")) != 0) {
                        flags |= DRAW_FLAG_FILLED;
                    } else if (is_abbrev(arg1, cstr("FOREGROUND")) != 0) {
                        flags |= DRAW_FLAG_FOREGROUND;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_G => {
                    if (is_abbrev(arg1, cstr("GRID")) != 0) {
                        flags |= DRAW_FLAG_GRID;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_H => {
                    if (is_abbrev(arg1, cstr("HORIZONTAL")) != 0) {
                        flags |= DRAW_FLAG_HOR;
                    } else if (is_abbrev(arg1, cstr("HUGE")) != 0) {
                        flags |= DRAW_FLAG_HUGE;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_J => {
                    if (is_abbrev(arg1, cstr("JEWELED")) != 0) {
                        flags |= DRAW_FLAG_JEWELED;
                    } else if (is_abbrev(arg1, cstr("JOINTED")) != 0) {
                        flags |= DRAW_FLAG_CORNERED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_L => {
                    if (is_abbrev(arg1, cstr("LALIGN")) != 0) {
                        flags |= DRAW_FLAG_LALIGN;
                    } else if (is_abbrev(arg1, cstr("LEFT")) != 0) {
                        flags |= DRAW_FLAG_LEFT;
                    } else {
                        break :option;
                    }
                    continue;
                },

                missing.CTRL_N => {
                    if (is_abbrev(arg1, cstr("NUMBERED")) != 0) {
                        flags |= DRAW_FLAG_NUMBERED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_P => {
                    if (is_abbrev(arg1, cstr("PRUNED")) != 0) {
                        flags |= DRAW_FLAG_PRUNED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_R => {
                    if (is_abbrev(arg1, cstr("RALIGN")) != 0) {
                        flags |= DRAW_FLAG_RALIGN;
                    } else if (is_abbrev(arg1, cstr("RIGHT")) != 0) {
                        flags |= DRAW_FLAG_RIGHT;
                    } else if (is_abbrev(arg1, cstr("ROUNDED")) != 0) {
                        flags |= DRAW_FLAG_ROUNDED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_S => {
                    if (is_abbrev(arg1, cstr("SANSSERIF")) != 0) {
                        flags |= DRAW_FLAG_SANSSERIF;
                    } else if (is_abbrev(arg1, cstr("SCALED")) != 0) {
                        flags |= DRAW_FLAG_SCALED;
                    } else if (is_abbrev(arg1, cstr("SCROLL")) != 0) {
                        flags |= DRAW_FLAG_SCROLL;
                    } else if (is_abbrev(arg1, cstr("SHADOWED")) != 0) {
                        flags |= DRAW_FLAG_SHADOWED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_T => {
                    if (is_abbrev(arg1, cstr("TALIGN")) != 0) {
                        flags |= DRAW_FLAG_TALIGN;
                    } else if (is_abbrev(arg1, cstr("TEED")) != 0) {
                        flags |= DRAW_FLAG_TEED;
                    } else if (is_abbrev(arg1, cstr("TOP")) != 0) {
                        flags |= DRAW_FLAG_TOP;
                    } else if (is_abbrev(arg1, cstr("TRACED")) != 0) {
                        flags |= DRAW_FLAG_TRACED;
                    } else if (is_abbrev(arg1, cstr("TUBED")) != 0) {
                        flags |= DRAW_FLAG_TUBED;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_U => {
                    if (is_abbrev(arg1, cstr("UALIGN")) != 0) {
                        flags |= DRAW_FLAG_UALIGN;
                    } else if (is_abbrev(arg1, cstr("UNICODE")) != 0) {
                        flags |= DRAW_FLAG_UTF8;
                    } else {
                        break :option;
                    }
                    continue;
                },
                missing.CTRL_V => {
                    if (is_abbrev(arg1, cstr("VERTICAL")) != 0) {
                        flags |= DRAW_FLAG_VER;
                    } else {
                        break :sw;
                    }
                    continue;
                },

                else => break :option,
            }
        }
    }

    var index: c_int = 0;
    while (draw_table[@intCast(index)].name[0] != 0) : (index += 1) {
        if (is_abbrev(arg1, draw_table[@intCast(index)].name) != 0) {
            arg = get_arg_in_braces(ses, arg, arg1, GET_ONE);
            arg = get_arg_in_braces(ses, arg, arg2, GET_ONE);
            arg = get_arg_in_braces(ses, arg, arg3, GET_ONE);
            arg = get_arg_in_braces(ses, arg, arg4, GET_ONE);

            var top_row = get_row_index_arg(ses, arg1);
            var top_col = get_col_index_arg(ses, arg2);
            var bot_row = get_row_index_arg(ses, arg3);
            var bot_col = get_col_index_arg(ses, arg4);

            if (is_math(ses, arg1) == 0 or is_math(ses, arg2) == 0 or is_math(ses, arg3) == 0 or is_math(ses, arg4) == 0) {
                show_error(ses, LIST_COMMAND, cstr("#ERROR: #DRAW: INVALID SQUARE: %s {%s} {%s} {%s} {%s}"), draw_table[@intCast(index)].name, arg1, arg2, arg3, arg4);

                return ses;
            }

            if (top_row == 0 and top_col == 0) {
                show_error(ses, LIST_COMMAND, cstr("#SYNTAX: #DRAW [COLOR] [OPTIONS] {%s} <TOP_ROW> <TOP_COL> <BOT_ROW> <BOT_COL> [TEXT]"), draw_table[@intCast(index)].name);

                return ses;
            }

            if (top_row == 0) {
                flags |= DRAW_FLAG_SCROLL;
            } else {
                if (!HAS_BIT(flags, DRAW_FLAG_SCROLL) and !HAS_BIT(flags, DRAW_FLAG_FOREGROUND) and ses != gtd.*.ses) {
                    show_message(ses, LIST_COMMAND, cstr("#WARNING: #DRAW %s %d %d %d %d: SESSION IS IN THE BACKGROUND."), draw_table[@intCast(index)].name, top_row, top_col, bot_row, bot_col);

                    return ses;
                }
            }

            if (top_row == 0) top_row = 1;
            if (top_col == 0) top_col = 1;
            if (bot_row == 0) bot_row = 1;
            if (bot_col == 0) bot_col = 1;

            if (top_row > bot_row or top_col > bot_col) {
                show_error(ses, LIST_COMMAND, cstr("#ERROR: #DRAW: INVALID SQUARE: %s {%d %d %d %d} ROWS: %d COLS: %d"), draw_table[@intCast(index)].name, top_row, top_col, bot_row, bot_col, 1 + bot_row - top_row, 1 + bot_col - top_col);

                return ses;
            }

            var rows = URANGE(1, 1 + bot_row - top_row, gtd.*.screen.*.rows);
            var cols = URANGE(1, 1 + bot_col - top_col, gtd.*.screen.*.cols);

            if (HAS_BIT(flags, DRAW_FLAG_SCALED)) {
                scale_drawing(ses, &top_row, &top_col, &bot_row, &bot_col, &rows, &cols, index, draw_table[@intCast(index)].flags | flags, arg);
            }

            arg1[0] = 0;
            arg2[0] = 0;
            arg3[0] = 0;

            save_pos(ses);

            if (HAS_BIT(flags, DRAW_FLAG_BUMP)) {
                tintin_printf2(ses, cstr(""));
            }

            _ = str_cpy(&arg2, code1);
            _ = str_cpy(&arg3, code2);

            draw_table[@intCast(index)].fun.?(ses, top_row, top_col, bot_row, bot_col, rows, cols, draw_table[@intCast(index)].flags | flags, box_color, txt_color, arg, arg1, arg2, arg3);

            print_stdout(0, 0, cstr("\x1b[0m"));

            restore_pos(ses);

            return ses;
        }
    }
    show_error(ses, LIST_COMMAND, cstr("#ERROR: #DRAW {%s} IS NOT A VALID OPTION."), capitalize(arg1));

    return ses;
}

pub export fn draw_hbar(ses: [*c]struct_session, top_row: c_int, top_col: c_int, bot_row: c_int, bot_col: c_int, rows: c_int, cols: c_int, flags: c_longlong, box_color: [*c]u8, txt_color: [*c]u8, arg_in: [*c]u8, arg1: [*c]u8, arg2: [*c]u8, arg3: [*c]u8) void {
    var arg = arg_in;

    var bar = cols;

    if (HAS_BIT(flags, DRAW_FLAG_LEFT)) {
        bar -= 1;
    }
    if (HAS_BIT(flags, DRAW_FLAG_RIGHT)) {
        bar -= 1;
    }

    if (bar <= 0) {
        show_error(ses, LIST_COMMAND, cstr("#ERROR: #DRAW BAR %d %d %d %d: DRAWING WIDTH (%d) MUST BE GREATER THAN 0."), top_row, top_col, bot_row, bot_col, bar);

        return;
    }

    const buf = str_alloc_stack(0);
    const col1 = str_alloc_stack(0);

    _ = str_cpy(&gtd.*.buf, cstr(""));

    bar *= 8;

    while (true) {
        arg = get_arg_in_braces(ses, arg, buf, GET_ALL);

        var nest: [*c]u8 = buf;
        nest = get_arg_in_braces(ses, nest, arg1, GET_ALL);
        if (nest[0] == COMMAND_SEPARATOR) {
            nest += 1;
        }
        nest = get_arg_in_braces(ses, nest, arg2, GET_ALL);
        if (nest[0] == COMMAND_SEPARATOR) {
            nest += 1;
        }
        nest = get_arg_in_braces(ses, nest, arg3, GET_ALL);

        var min: c_longdouble = get_number(ses, arg1);
        const max: c_longdouble = get_number(ses, arg2);

        if (max <= 0) {
            show_error(ses, LIST_COMMAND, cstr("#ERROR: #DRAW BAR {%s;%s;%s}: MAX (%Lg) MUST BE GREATER THAN 0."), arg1, arg2, arg3, max);

            return;
        }

        if (min > max) {
            min = max;
        }

        _ = color_gradient(arg3, @intFromFloat(min), @intFromFloat(max));

        _ = translate_color_names(ses, arg3, col1);

        var ptb: [*c]u8 = buf;

        ptb += @intCast(sprintf(ptb, cstr("{%s"), col1));

        const val: c_int = @intFromFloat(@as(c_longdouble, @floatFromInt(bar)) * min / max);

        var cnt: c_int = 8;
        while (cnt <= bar + 8) : (cnt += 8) {
            if (cnt > val) {
                break;
            }
            ptb += @intCast(sprintf(ptb, cstr("█")));
        }

        if (cnt <= bar) {
            switch (val + 8 - cnt) {
                0 => ptb += @intCast(sprintf(ptb, cstr(" "))),
                1 => ptb += @intCast(sprintf(ptb, cstr("▏"))),
                2 => ptb += @intCast(sprintf(ptb, cstr("▎"))),
                3 => ptb += @intCast(sprintf(ptb, cstr("▍"))),
                4 => ptb += @intCast(sprintf(ptb, cstr("▌"))),
                5 => ptb += @intCast(sprintf(ptb, cstr("▋"))),
                6 => ptb += @intCast(sprintf(ptb, cstr("▊"))),
                7 => ptb += @intCast(sprintf(ptb, cstr("▉"))),
                8 => ptb += @intCast(sprintf(ptb, cstr("█"))),
                else => {},
            }
            ptb += @intCast(snprintf(ptb, BUFFER_SIZE, cstr("%*s%s}"), @divTrunc(bar - cnt, 8), cstr(""), box_color));
        } else {
            ptb += @intCast(sprintf(ptb, cstr("%s}"), box_color));
        }

        _ = str_cat(&gtd.*.buf, buf);

        if (arg[0] != 0) {
            continue;
        }
        break;
    }

    arg1[0] = 0;
    arg2[0] = 0;
    arg3[0] = 0;

    if (HAS_BIT(flags, DRAW_FLAG_TOP | DRAW_FLAG_BOT)) {
        draw_box(ses, top_row, top_col, bot_row, bot_col, rows, cols, flags, box_color, txt_color, gtd.*.buf, arg1, arg2, arg3);
    } else {
        draw_text(ses, top_row, top_col, bot_row, bot_col, rows, cols, flags, box_color, txt_color, gtd.*.buf, arg1, arg2, arg3);
    }
}
