const std = @import("std");

pub fn headLength(byte: u8) u3 {
    return switch (byte) {
        0xc2...0xdf => 2,
        0xe0...0xef => 3,
        0xf0...0xf4 => 4,
        else => 0,
    };
}

pub const Character = struct {
    value: u21,
    size: u3 = 1,
    incomplete: bool = false,
};

// The caller has at least one byte, and supplies either a C string or a
// byte limit. Preserve a malformed byte as a single unit for raw text APIs.
// Only a prefix that can still become a scalar should delay keyboard input.
pub fn decode(bytes: [*]const u8, limit: usize) Character {
    const first = bytes[0];
    const single: Character = .{ .value = first };
    const size = headLength(first);
    if (size == 0) return single;
    for (1..size) |i| {
        if (i == limit or bytes[i] == 0) return .{ .value = first, .incomplete = true };
        const next = bytes[i];
        if (next & 0xc0 != 0x80) return single;
        if (i == 1) switch (first) {
            0xe0 => if (next < 0xa0) return single,
            0xed => if (next >= 0xa0) return single,
            0xf0 => if (next < 0x90) return single,
            0xf4 => if (next >= 0x90) return single,
            else => {},
        };
    }
    return .{ .value = std.unicode.utf8Decode(bytes[0..size]) catch return single, .size = size };
}

pub fn decodeZ(bytes: [*]const u8) Character {
    return decode(bytes, 4);
}

pub fn encodeZ(value: c_int, out: [*]u8) u3 {
    const scalar: u21 = if (value >= 0 and value <= 0x10ffff and
        (value < 0xd800 or value > 0xdfff)) @intCast(value) else std.unicode.replacement_character;
    const len = std.unicode.utf8CodepointSequenceLength(scalar) catch unreachable;
    const size = std.unicode.utf8Encode(scalar, out[0..len]) catch unreachable;
    out[size] = 0;
    return size;
}

pub fn legacyLead(byte: u8) bool {
    return byte >= 0x81 and byte <= 0xfe;
}

pub fn legacyIncomplete(bytes: [*]const u8, gbk: bool) bool {
    if (!legacyLead(bytes[0])) return false;
    if (bytes[1] == 0) return true;
    if (!gbk or bytes[1] < '0' or bytes[1] > '9') return false;
    return bytes[2] == 0 or (legacyLead(bytes[2]) and bytes[3] == 0);
}
