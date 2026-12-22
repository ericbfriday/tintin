// darwin_shim.zig - Zig port of src/darwin_shim.c
//
// The translate-c modules were generated against Darwin headers and reference
// the Darwin libc symbols __stdoutp, __error, __tolower, __toupper, __maskrune
// and the _DefaultRuneLocale rune table.  This module supplies them on Linux by
// delegating to the glibc <stdio.h> / <errno.h> / <ctype.h> equivalents.  Like
// the C original it has no target gate and is compiled unconditionally.

const std = @import("std");

const FILE = std.c.FILE;

// glibc
extern var stdout: *FILE;
extern fn tolower(c: c_int) c_int;
extern fn toupper(c: c_int) c_int;
extern fn isalpha(c: c_int) c_int;
extern fn iscntrl(c: c_int) c_int;
extern fn isdigit(c: c_int) c_int;
extern fn isgraph(c: c_int) c_int;
extern fn islower(c: c_int) c_int;
extern fn ispunct(c: c_int) c_int;
extern fn isspace(c: c_int) c_int;
extern fn isupper(c: c_int) c_int;
extern fn isxdigit(c: c_int) c_int;
extern fn isblank(c: c_int) c_int;
extern fn isprint(c: c_int) c_int;

pub export var __stdoutp: ?*FILE = null;

pub export fn __error() *c_int {
    return std.c._errno();
}

pub export fn __tolower(c: c_int) c_int {
    return tolower(c);
}

pub export fn __toupper(c: c_int) c_int {
    return toupper(c);
}

// Darwin _CTYPE_* rune class masks (ctype.h)
const CTYPE_A: c_ulong = 0x00000100;
const CTYPE_C: c_ulong = 0x00000200;
const CTYPE_D: c_ulong = 0x00000400;
const CTYPE_G: c_ulong = 0x00000800;
const CTYPE_L: c_ulong = 0x00001000;
const CTYPE_P: c_ulong = 0x00002000;
const CTYPE_S: c_ulong = 0x00004000;
const CTYPE_U: c_ulong = 0x00008000;
const CTYPE_X: c_ulong = 0x00010000;
const CTYPE_B: c_ulong = 0x00020000;
const CTYPE_R: c_ulong = 0x00040000;

pub export fn __maskrune(c: c_int, f: c_ulong) c_int {
    var res: c_int = 0;
    if (f & CTYPE_A != 0) res |= isalpha(c);
    if (f & CTYPE_C != 0) res |= iscntrl(c);
    if (f & CTYPE_D != 0) res |= isdigit(c);
    if (f & CTYPE_G != 0) res |= isgraph(c);
    if (f & CTYPE_L != 0) res |= islower(c);
    if (f & CTYPE_P != 0) res |= ispunct(c);
    if (f & CTYPE_S != 0) res |= isspace(c);
    if (f & CTYPE_U != 0) res |= isupper(c);
    if (f & CTYPE_X != 0) res |= isxdigit(c);
    if (f & CTYPE_B != 0) res |= isblank(c);
    if (f & CTYPE_R != 0) res |= isprint(c);
    return if (res != 0) 1 else 0;
}

// Darwin _RuneLocale (runetype.h), as laid out by the C shim.
const _RuneEntry = extern struct {
    min: c_int = 0,
    max: c_int = 0,
    map: c_int = 0,
    types: [*c]c_uint = null,
};

const _RuneRange = extern struct {
    nranges: c_int = 0,
    ranges: [*c]_RuneEntry = null,
};

const _RuneLocale = extern struct {
    __magic: [8]u8 = @splat(0),
    __encoding: [32]u8 = @splat(0),
    __sgetrune: ?*anyopaque = null,
    __sputrune: ?*anyopaque = null,
    __invalid_rune: c_int = 0,
    __runetype: [256]u32 = @splat(0),
    __maplower: [256]c_int = @splat(0),
    __mapupper: [256]c_int = @splat(0),
    __runetype_ext: _RuneRange = .{},
    __maplower_ext: _RuneRange = .{},
    __mapupper_ext: _RuneRange = .{},
    __variable: ?*anyopaque = null,
    __variable_len: c_int = 0,
};

pub export var _DefaultRuneLocale: _RuneLocale = .{};

// __attribute__((constructor)) init_darwin_shim()
fn init_darwin_shim() callconv(.c) void {
    __stdoutp = stdout;

    for (0..256) |i| {
        const c: c_int = @intCast(i);
        var mask: u32 = 0;
        if (isalpha(c) != 0) mask |= @intCast(CTYPE_A);
        if (iscntrl(c) != 0) mask |= @intCast(CTYPE_C);
        if (isdigit(c) != 0) mask |= @intCast(CTYPE_D);
        if (isgraph(c) != 0) mask |= @intCast(CTYPE_G);
        if (islower(c) != 0) mask |= @intCast(CTYPE_L);
        if (ispunct(c) != 0) mask |= @intCast(CTYPE_P);
        if (isspace(c) != 0) mask |= @intCast(CTYPE_S);
        if (isupper(c) != 0) mask |= @intCast(CTYPE_U);
        if (isxdigit(c) != 0) mask |= @intCast(CTYPE_X);
        if (isblank(c) != 0) mask |= @intCast(CTYPE_B);
        if (isprint(c) != 0) mask |= @intCast(CTYPE_R);
        _DefaultRuneLocale.__runetype[i] = mask;
    }
}

// Constructor entry: the libc startup code calls this before main, like the C
// __attribute__((constructor)) did.  Zig emits *init_array sections with
// 16-byte alignment for an 8-byte entry, which leaves a NULL hole between the
// entry std.start contributes and ours when lld merges them in .init_array
// (glibc then calls NULL).  .preinit_array holds only this entry, so it has
// no such hole; glibc runs it for the main executable ahead of .init_array.
pub export const init_darwin_shim_entry: *const fn () callconv(.c) void linksection(".preinit_array") = &init_darwin_shim;
