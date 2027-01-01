const std = @import("std");
const testing = std.testing;
const utf = @import("utf8.zig");
const encoding = @import("encoding.zig");

test "every Unicode scalar round trips with canonical bytes and a terminator" {
    var buf: [6]u8 = undefined;
    var expected: [4]u8 = undefined;
    for (0..0x110000) |value| {
        if (value >= 0xd800 and value <= 0xdfff) continue;
        @memset(&buf, 0x55);
        const size = try std.unicode.utf8Encode(@intCast(value), &expected);
        try testing.expectEqual(size, utf.unicode_to_utf8(@intCast(value), &buf));
        try testing.expectEqualSlices(u8, expected[0..size], buf[0..size]);
        try testing.expectEqual(0, buf[size]);
        try testing.expectEqual(0x55, buf[size + 1]);
        var index: c_int = undefined;
        try testing.expectEqual(size, utf.get_utf8_index(&buf, &index));
        try testing.expectEqual(@as(c_int, @intCast(value)), index);
    }
}

test "non-scalar values and malformed hex escapes become replacement characters" {
    var out: [5]u8 = undefined;
    for ([_]c_int{ -1, 0xd800, 0xdfff, 0x110000, 0x7fffffff }) |value| {
        try testing.expectEqual(3, utf.unicode_to_utf8(value, &out));
        try testing.expectEqualStrings("�\x00", out[0..4]);
    }
    const utils = @import("utils.zig");
    for ([_][:0]const u8{ "D800", "zzzz", "00-1", "a" }) |hex| {
        try testing.expectEqual(3, utils.unicode_16_bit(@constCast(hex.ptr), &out));
        try testing.expectEqualStrings("�\x00", out[0..4]);
    }
}

test "only potentially valid UTF-8 prefixes wait for keyboard input" {
    for ([_][:0]const u8{ "é", "ࠀ", "界", "😀", "\u{10ffff}" }) |text| {
        for (1..text.len) |len| {
            try testing.expect(encoding.decode(text.ptr, len).incomplete);
        }
        try testing.expect(!encoding.decodeZ(text.ptr).incomplete);
    }
    for ([_][:0]const u8{
        "\x80",      "\xbf",     "\xc0\x80", "\xc1\xbf", "\xe0\x9f", "\xed\xa0",
        "\xf0\x8f",  "\xf4\x90", "\xf5",     "\xf8",     "\xff",     "\xe2!",
        "\xf0\x9f!",
    }) |bad| try testing.expect(!encoding.decodeZ(bad.ptr).incomplete);
}

test "invalid UTF-8 consumes one raw byte without swallowing following text" {
    for ([_][:0]const u8{
        "\x80",             "\xc0\xaf",         "\xc1\xbf",         "\xe0\x80\xaf",         "\xed\xa0\x80",
        "\xf0\x80\x80\xaf", "\xf4\x90\x80\x80", "\xf5\x80\x80\x80", "\xf8\x88\x80\x80\x80", "\xfe",
        "\xff",             "\xe2",             "\xe2\x82",         "\xf0\x9f\x92",         "\xc2;",
        "\xe2\x82}",        "\xf0\x9f\x92A",    "\xe2\x00\x80\x80",
    }) |bad| {
        const ptr = @constCast(bad.ptr);
        var index: c_int = undefined;
        var width: c_int = undefined;
        try testing.expectEqual(1, utf.get_utf8_size(ptr));
        try testing.expectEqual(1, utf.get_utf8_index(ptr, &index));
        try testing.expectEqual(bad[0], index);
        try testing.expectEqual(1, utf.get_utf8_width(ptr, &width, &index));
        try testing.expectEqual(1, width);
        try testing.expectEqual(bad[0], index);
        const n = std.mem.indexOfScalar(u8, bad, 0) orelse bad.len;
        try testing.expectEqual(@as(c_int, @intCast(n)), utf.utf8_strlen(ptr, &width));
        try testing.expectEqual(@as(c_int, @intCast(n)), width);
    }
}

test "display width accounts for combining marks, wide glyphs, tabs and controls" {
    var width: c_int = undefined;
    try testing.expectEqual(0, utf.utf8_strlen(@constCast(""), &width));
    try testing.expectEqual(0, width);
    const mixed = "e\u{301}界😀\t\r\n";
    try testing.expectEqual(@as(c_int, mixed.len), utf.utf8_strlen(@constCast(mixed), &width));
    try testing.expectEqual(1 + 0 + 2 + 2 + 8, width);
}

test "legacy parsers require a complete character and preserve invalid delimiters" {
    var ses: utf.struct_session = .{};
    for ([_]c_int{ utf.CHARSET_FLAG_BIG5, utf.CHARSET_FLAG_CP949, utf.CHARSET_FLAG_GBK1 }) |flag| {
        ses.charset = flag;
        for ([_][:0]const u8{ "\x81", "\x81;", "\x81\x7f", "\x81\xff", "\x810", "\x810\x81", "\x810\x81:" }) |bad| {
            const ptr = @constCast(bad.ptr);
            var width: c_int = undefined;
            try testing.expectEqual(0, utf.is_euc_head(&ses, ptr));
            try testing.expectEqual(1, utf.get_euc_size(&ses, ptr));
            try testing.expectEqual(1, utf.get_euc_width(&ses, ptr, &width));
            try testing.expectEqual(1, width);
        }
        try testing.expectEqual(2, utf.get_euc_size(&ses, @constCast("\xa1\xa1")));
    }
    ses.charset = utf.CHARSET_FLAG_GBK1;
    var width: c_int = undefined;
    try testing.expectEqual(4, utf.get_euc_width(&ses, @constCast("\x810\x819"), &width));
    try testing.expectEqual(2, width);
    try testing.expect(encoding.legacyIncomplete("\x810\x81", true));
    try testing.expect(!encoding.legacyIncomplete("\x810\x81;", true));
}

test "session charset conversion round trips known byte sequences" {
    const Case = struct { flag: c_int, raw: [:0]const u8, text: [:0]const u8 };
    var ses: utf.struct_session = .{};
    var out: [64]u8 = undefined;
    var back: [64]u8 = undefined;
    for ([_]Case{
        .{ .flag = utf.CHARSET_FLAG_ISO1TOUTF8, .raw = "a\xe9\xff!", .text = "aéÿ!" },
        .{ .flag = utf.CHARSET_FLAG_ISO2TOUTF8, .raw = "a\xa1\xb1!", .text = "aĄą!" },
        .{ .flag = utf.CHARSET_FLAG_CP1251TOUTF8, .raw = "a\xdf\x88!", .text = "aЯ€!" },
        .{ .flag = utf.CHARSET_FLAG_KOI8TOUTF8, .raw = "a\xe1\x80!", .text = "aА─!" },
        .{ .flag = utf.CHARSET_FLAG_BIG5TOUTF8, .raw = "a\x81\x40\xa4\xa4!", .text = "a\u{eeb8}中!" },
        .{ .flag = utf.CHARSET_FLAG_GBK1TOUTF8, .raw = "a\x81\x40\xd6\xd0\x80!", .text = "a丂中€!" },
        .{ .flag = utf.CHARSET_FLAG_CP949TOUTF8, .raw = "a\x81\x41\xb0\xa1!", .text = "a갂가!" },
        .{ .flag = utf.CHARSET_FLAG_FANSITOUTF8, .raw = "a\xb3!", .text = "a│!" },
    }) |case| {
        ses.charset = case.flag | utf.CHARSET_FLAG_UTF8;
        try testing.expectEqual(@as(c_int, @intCast(case.text.len)), utf.all_to_utf8(&ses, @constCast(case.raw.ptr), &out));
        try testing.expectEqualStrings(case.text, std.mem.sliceTo(&out, 0));
        const expected = if (case.flag == utf.CHARSET_FLAG_FANSITOUTF8) case.text else case.raw;
        try testing.expectEqual(@as(c_int, @intCast(expected.len)), utf.utf8_to_all(&ses, &out, &back, @intCast(case.text.len)));
        try testing.expectEqualStrings(expected, std.mem.sliceTo(&back, 0));
    }
}

test "legacy conversions handle truncated input, invalid pairs and unmappable scalars" {
    var out: [16]u8 = undefined;
    @memset(&out, 0x55);
    for ([_]c_int{ -1, 0, 1, 2 }) |limit| {
        const len: usize = @intCast(@max(limit, 0));
        try testing.expectEqual(@as(c_int, @intCast(len)), utf.utf8_to_gbk1(@constCast("中!"), &out, limit));
        try testing.expectEqualStrings("中!"[0..len], std.mem.sliceTo(&out, 0));
        try testing.expectEqual(0x55, out[len + 1]);
    }
    try testing.expectEqual(2, utf.utf8_to_gbk1(@constCast("\u{14e2d}"), &out, 4));
    try testing.expectEqualStrings("??", std.mem.sliceTo(&out, 0));
    try testing.expectEqual(1, utf.utf8_to_iso1(@constCast("😀"), &out));
    try testing.expectEqualStrings("?", std.mem.sliceTo(&out, 0));
    for ([_]c_int{ utf.CHARSET_FLAG_BIG5TOUTF8, utf.CHARSET_FLAG_GBK1TOUTF8, utf.CHARSET_FLAG_CP949TOUTF8 }) |flag| {
        var ses: utf.struct_session = .{ .charset = flag };
        try testing.expectEqual(7, utf.all_to_utf8(&ses, @constCast("\x81;\x81"), &out));
        try testing.expectEqualStrings("�;�", std.mem.sliceTo(&out, 0));
    }
}

test "expanding legacy text stops before a partial scalar or buffer overrun" {
    var input: [34000]u8 = undefined;
    @memset(&input, 0x88);
    input[0] = 'x';
    input[input.len - 1] = 0;
    var out: [(utf.BUFFER_SIZE + 1)]u8 = undefined;
    @memset(&out, 0x55);
    const size: usize = @intCast(utf.cp1251_to_utf8(&input, &out));
    try testing.expectEqual(1 + (utf.BUFFER_SIZE - 2) / 3 * 3, size);
    try testing.expect(std.unicode.utf8ValidateSlice(out[0..size]));
    try testing.expectEqual(0, out[size]);
    try testing.expectEqual(0x55, out[size + 1]);
}

test "every mapped Big5, GBK and CP949 pair decodes to its full Unicode value" {
    const Table = struct { flag: c_int, keys: []const u16, values: []const u16 };
    var ses: utf.struct_session = .{};
    for ([_]Table{
        .{ .flag = utf.CHARSET_FLAG_BIG5TOUTF8, .keys = &utf.big5_to_unicode_keys, .values = &utf.big5_to_unicode_vals },
        .{ .flag = utf.CHARSET_FLAG_GBK1TOUTF8, .keys = &utf.gbk1_to_unicode_keys, .values = &utf.gbk1_to_unicode_vals },
        .{ .flag = utf.CHARSET_FLAG_CP949TOUTF8, .keys = &utf.cp949_to_unicode_keys, .values = &utf.cp949_to_unicode_vals },
    }) |table| {
        ses.charset = table.flag;
        for (table.keys, table.values) |key, value| {
            var raw = [_]u8{ @intCast(key >> 8), @truncate(key), 0 };
            var expected: [4]u8 = undefined;
            const size = try std.unicode.utf8Encode(value, &expected);
            var out: [7]u8 = undefined;
            try testing.expectEqual(size, utf.all_to_utf8(&ses, &raw, &out));
            try testing.expectEqualStrings(expected[0..size], std.mem.sliceTo(&out, 0));
        }
    }
}

test "MSDP encoding preserves UTF-8, empty values and trailing commands" {
    const msdp = @import("missing_phase8.zig");
    var input = "#send {NAME}{Zoë;猫;}{HP}{42};#nop".*;
    var out: [msdp.BUFFER_SIZE]u8 = undefined;
    const size: usize = @intCast(msdp.tintin2msdp(&input, &out));
    try testing.expectEqualStrings("#send \xff\xfaE\x01NAME\x02Zoë\x02猫\x02\x01HP\x0242\xff\xf0;#nop", out[0..size]);
    try testing.expectEqual(0, out[size]);
}

test "MSDP reserves space for framing and rejects oversized input before writing a partial command" {
    const msdp = @import("missing_phase8.zig");
    const limit = msdp.BUFFER_SIZE - 6;
    var input: [limit + 2]u8 = @splat('x');
    var out: [msdp.BUFFER_SIZE + 1]u8 = @splat(0x55);
    input[limit] = 0;
    try testing.expectEqual(msdp.BUFFER_SIZE - 1, msdp.tintin2msdp(&input, &out));
    try testing.expectEqualSlices(u8, "\xff\xfaE\xff\xf0\x00\x55", out[limit..]);

    input[limit] = 'x';
    input[limit + 1] = 0;
    @memset(&out, 0x55);
    try testing.expectEqual(0, msdp.tintin2msdp(&input, &out));
    try testing.expectEqual(0, out[0]);
    try testing.expectEqual(0x55, out[1]);
    try testing.expectEqual(0x55, out[msdp.BUFFER_SIZE]);
}

test "Telnet subnegotiation consumes only the first complete frame" {
    const telnet = @import("telopt_client.zig");
    const server = @import("telopt_server.zig");
    var ses: telnet.struct_session = .{};
    const end = "\xff\xf0";
    const next = "after\xff\xfa\x2a\x03" ++ end;
    for ([_][]const u8{
        "\xff\xfa\x45" ++ end,
        "\xff\xfa\x45\xff\xff\xf0x" ++ end,
        "\xff\xfa\x45\xff\xff" ++ end,
        "\xff\xfa\x45\xff\xff\xff\xff" ++ end,
        "\xff\xfa\xff\xf0\xf0" ++ end,
    }) |frame| {
        var buf: [64]u8 = undefined;
        @memcpy(buf[0..frame.len], frame);
        @memcpy(buf[frame.len..][0..next.len], next);
        for (0..frame.len) |cut| {
            const available: c_int = @intCast(cut);
            try testing.expect(telnet.client_skip_sb(&ses, available, &buf) > available);
            try testing.expect(server.skip_sb(null, null, &buf, available) > available);
            try testing.expect(server.scan_sb(null, null, &buf, available) > available);
        }
        for (frame.len..frame.len + next.len + 1) |available| {
            try testing.expectEqual(@as(c_int, @intCast(frame.len)), telnet.client_skip_sb(&ses, @intCast(available), &buf));
            try testing.expectEqual(@as(c_int, @intCast(frame.len)), server.skip_sb(null, null, &buf, @intCast(available)));
            try testing.expectEqual(@as(c_int, @intCast(frame.len)), server.scan_sb(null, null, &buf, @intCast(available)));
        }
        try testing.expectEqualSlices(u8, frame, buf[0..frame.len]);
    }
}

test "an escaped IAC followed by SE is data until an unescaped terminator arrives" {
    const telnet = @import("telnet.zig");
    const prefix = "\xff\xfa\x45\x01VAR\x02abc\xff\xff\xf0AFTER\r\nEND\r\n";
    const wire = prefix ++ "\xff\xff\xff\xf0tail";
    var buf = wire.*;
    for (0..wire.len - 4) |cut| {
        try testing.expect(telnet.decode(&buf, @intCast(cut)) == null);
        try testing.expectEqualSlices(u8, wire, &buf);
    }
    const frame = telnet.decode(&buf, buf.len) orelse return error.MissingFrame;
    try testing.expectEqualStrings("\x01VAR\x02abc\xff\xf0AFTER\r\nEND\r\n\xff", buf[3..@intCast(frame.payload_end)]);
    try testing.expectEqualStrings("tail", buf[@intCast(frame.wire_len)..]);
}

test "format H uses the target plain char promotion and wraps at 64 bits" {
    const hash = @import("variable.zig").generate_hash_key;
    const signed = @typeInfo(c_char).int.signedness == .signed;
    try testing.expectEqual(@as(c_ulonglong, 155392746), hash(@constCast("abc")));
    try testing.expectEqual(@as(c_ulonglong, if (signed) 4703471 else 4712175), hash(@constCast("é")));
    try testing.expectEqual(@as(c_ulonglong, if (signed) 142466 else 142722), hash(@constCast("\x80")));
    try testing.expectEqual(@as(c_ulonglong, 7839536641909550330), hash(@constCast("abcdefghijklmnopqrstuvwxyz")));
}
