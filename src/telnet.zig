// Subnegotiations start with IAC SB option. Inside the payload, IAC IAC
// encodes one data byte even if the next byte is SE.
const IAC = 0xff;
const SE = 0xf0;

pub fn frameLength(src: [*]const u8, len: c_int) ?c_int {
    var i: usize = 3;
    while (i + 1 < len) : (i += 1) {
        if (src[i] != IAC) continue;
        switch (src[i + 1]) {
            SE => return @intCast(i + 2),
            IAC => i += 1,
            else => {},
        }
    }
    return null;
}

pub const Subnegotiation = struct {
    wire_len: c_int,
    payload_end: c_int,
};

// An incomplete frame must stay untouched for the next read. Compact
// only the payload. Following commands and text still start at wire_len.
pub fn decode(src: [*]u8, len: c_int) ?Subnegotiation {
    const wire_len = frameLength(src, len) orelse return null;
    const end: usize = @intCast(wire_len - 2);
    var read: usize = 3;
    var write: usize = 3;
    while (read < end) : (read += 1) {
        if (src[read] == IAC and read + 1 < end and src[read + 1] == IAC) read += 1;
        if (write != read) src[write] = src[read];
        write += 1;
    }
    return .{ .wire_len = wire_len, .payload_end = @intCast(write) };
}
