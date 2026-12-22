const std = @import("std");

pub const banner = @import("banner.zig");
pub const base = @import("base.zig");
pub const buffer = @import("buffer.zig");
pub const chat = @import("chat.zig");
pub const class = @import("class.zig");
pub const command = @import("command.zig");
pub const config = @import("config.zig");
pub const cursor = @import("cursor.zig");
pub const daemon = @import("daemon.zig");
pub const data = @import("data.zig");
pub const debug = @import("debug.zig");
pub const dict = @import("dict.zig");
pub const draw = @import("draw.zig");
pub const edit = @import("edit.zig");
pub const event = @import("event.zig");
pub const files = @import("files.zig");
pub const forkpty = @import("forkpty.zig");
pub const help = @import("help.zig");
pub const history = @import("history.zig");
pub const input = @import("input.zig");
pub const line = @import("line.zig");
pub const list = @import("list.zig");
pub const log = @import("log.zig");
pub const mapper = @import("mapper.zig");
pub const math = @import("math.zig");
pub const mccp = @import("mccp.zig");
pub const memory = @import("memory.zig");
pub const misc = @import("misc.zig");
pub const missing_regex = @import("missing_regex.zig");
pub const missing_sort = @import("missing_sort.zig");
pub const missing_variadics = @import("missing_variadics.zig");
pub const missing_goto = @import("missing_goto.zig");

pub const msdp = @import("msdp.zig");
pub const nest = @import("nest.zig");
pub const net = @import("net.zig");
pub const parse = @import("parse.zig");
pub const path = @import("path.zig");
pub const port = @import("port.zig");
pub const regex = @import("regex.zig");
pub const scan = @import("scan.zig");
pub const screen = @import("screen.zig");
pub const session = @import("session.zig");
pub const show = @import("show.zig");
pub const sort = @import("sort.zig");
pub const split = @import("split.zig");
pub const ssl = @import("ssl.zig");
pub const string = @import("string.zig");
pub const substitute = @import("substitute.zig");
pub const system = @import("system.zig");
pub const tables = @import("tables.zig");
pub const telopt_client = @import("telopt_client.zig");
pub const telopt_server = @import("telopt_server.zig");
pub const terminal = @import("terminal.zig");
pub const text = @import("text.zig");
pub const tokenize = @import("tokenize.zig");
pub const trigger = @import("trigger.zig");
pub const update_a = @import("update_a.zig");
pub const update_b = @import("update_b.zig");
pub const utf8 = @import("utf8.zig");
pub const utils = @import("utils.zig");
pub const variable = @import("variable.zig");
pub const vt102_a = @import("vt102_a.zig");
pub const vt102_b = @import("vt102_b.zig");
pub const main = @import("main.zig");
pub const missing_phase8 = @import("missing_phase8.zig");

test {
    _ = banner;
    _ = base;
    _ = buffer;
    _ = chat;
    _ = class;
    _ = command;
    _ = config;
    _ = cursor;
    _ = daemon;
    _ = data;
    _ = debug;
    _ = dict;
    _ = draw;
    _ = edit;
    _ = event;
    _ = files;
    _ = forkpty;
    _ = help;
    _ = history;
    _ = input;
    _ = line;
    _ = list;
    _ = log;
    _ = mapper;
    _ = math;
    _ = mccp;
    _ = memory;
    _ = misc;
    _ = missing_regex;
    _ = missing_sort;
    _ = missing_variadics;
    _ = missing_goto;
    if (!@import("builtin").os.tag.isDarwin()) {
        _ = &@import("darwin_shim.zig").init_darwin_shim_entry;
    }
    _ = msdp;
    _ = nest;
    _ = net;
    _ = parse;
    _ = path;
    _ = port;
    _ = regex;
    _ = scan;
    _ = screen;
    _ = session;
    _ = show;
    _ = sort;
    _ = split;
    _ = ssl;
    _ = string;
    _ = substitute;
    _ = system;
    _ = tables;
    _ = telopt_client;
    _ = telopt_server;
    _ = terminal;
    _ = text;
    _ = tokenize;
    _ = trigger;
    _ = update_a;
    _ = update_b;
    _ = utf8;
    _ = utils;
    _ = variable;
    _ = vt102_a;
    _ = vt102_b;
    _ = main;
    _ = main.gtd;
    _ = main.gts;
    _ = main.winch_handler;
    _ = main.quitmsg;
    _ = main.syserr_fatal;
    _ = missing_phase8;
    // Force emission of exports referenced across module boundaries so the
    // test binary links (namespaces alone do not pull in pub export decls).
    _ = &command.command;
    _ = &command.execute;
    _ = &command.init_commands;
    _ = &command.command_table;
    _ = &missing_phase8.port_call;
    _ = &missing_phase8.daemon_attach;
    _ = &missing_phase8.tintin2msdp;
    _ = &missing_phase8.threaded_chat_call;
}

pub const missing_phase5 = @import("missing_phase5.zig");
pub const tintin_c = @import("tintin_c.zig");

// The frozen Darwin termios and the padded Linux header must agree on
// every subsequent offset, including in modules with private type copies.
const header = @cImport({
    @cInclude("tintin.h");
});

test "shared struct layouts agree with tintin.h" {
    if (@import("builtin").os.tag != .linux) return;
    comptime {
        @setEvalBranchQuota(1000000);
        for (std.meta.declarations(@This())) |decl| {
            const mirror = @field(@This(), decl.name);
            if (@TypeOf(mirror) != type) continue;
            for (.{ "tintin_data", "session", "listnode", "port_data", "map_data", "room_data", "search_data", "event_type", "ttre_data" }) |name| {
                if (!@hasDecl(mirror, "struct_" ++ name)) continue;
                const Zig = @field(mirror, "struct_" ++ name);
                const C = @field(header, "struct_" ++ name);
                if (@sizeOf(Zig) != @sizeOf(C) or @alignOf(Zig) != @alignOf(C))
                    @compileError("ABI size or alignment mismatch for " ++ @typeName(Zig));
                for (std.meta.fields(Zig)) |field| {
                    if (@offsetOf(Zig, field.name) != @offsetOf(C, field.name))
                        @compileError("ABI offset mismatch for " ++ @typeName(Zig) ++ "." ++ field.name);
                }
            }
        }
    }
}

test "client version matches tintin.h" {
    try std.testing.expectEqualStrings(std.mem.sliceTo(header.CLIENT_VERSION, 0), main.CLIENT_VERSION);
}
