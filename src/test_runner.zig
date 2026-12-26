const std = @import("std");
const manifest = @import("port_manifest.zig");
const header = @import("tintin_header");

test "all ported exports are analyzed" {
    if (!@import("builtin").os.tag.isDarwin()) {
        _ = &@import("darwin_shim.zig").init_darwin_shim_entry;
    }
    comptime {
        @setEvalBranchQuota(1000000);
        for (manifest.modules) |entry| {
            var names = std.mem.tokenizeScalar(u8, entry[1], ' ');
            while (names.next()) |name| {
                _ = &@field(entry[0], name);
            }
        }
        _ = &@import("command.zig").command_table;
        _ = &@import("main.zig").main;
    }
}

fn fieldNames(comptime T: type) []const [:0]const u8 {
    if (@hasField(std.builtin.Type.Struct, "field_names")) return @typeInfo(T).@"struct".field_names;
    return std.meta.fieldNames(T);
}

// Compare each translated copy to the host bindings. The header's Linux
// padding must keep offsets after the terminal storage in sync.
test "shared struct layouts agree with tintin.h" {
    if (@import("builtin").os.tag != .linux) return;
    comptime {
        @setEvalBranchQuota(5000000);
        for (manifest.modules) |entry| {
            const mirror = entry[0];
            for (manifest.structs) |name| {
                if (!@hasDecl(mirror, name)) continue;
                const Zig = @field(mirror, name);
                const C = @field(header, name);
                if (@sizeOf(Zig) != @sizeOf(C) or @alignOf(Zig) != @alignOf(C))
                    @compileError("ABI size or alignment mismatch for " ++ @typeName(Zig));
                for (fieldNames(Zig)) |field| {
                    if (@offsetOf(Zig, field) != @offsetOf(C, field))
                        @compileError("ABI offset mismatch for " ++ @typeName(Zig) ++ "." ++ field);
                }
            }
        }
    }
}

test "client version matches tintin.h" {
    try std.testing.expectEqualStrings(std.mem.sliceTo(header.CLIENT_VERSION, 0), @import("main.zig").CLIENT_VERSION);
}

test {
    _ = @import("encoding_test.zig");
}
