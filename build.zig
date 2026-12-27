const std = @import("std");

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});

    const exe_mod = b.createModule(.{
        .root_source_file = b.path("src/main.zig"),
        .target = target,
        .optimize = optimize,
    });
    exe_mod.addCMacro("_GNU_SOURCE", "1");
    exe_mod.addIncludePath(b.path("src"));
    exe_mod.addIncludePath(.{ .cwd_relative = "/opt/homebrew/include" });
    exe_mod.link_libc = true;

    // Zig 0.16's self-hosted ELF linker rejects the R_X86_64_PC64 relocs in the
    // .sframe sections of glibc 2.44 crt1.o. Pair LLD with LLVM for the root
    // compilation to avoid a crash with the 0.16 self-hosted backend.
    const linux_016 = target.result.os.tag == .linux and
        @import("builtin").zig_version.order(.{ .major = 0, .minor = 17, .patch = 0 }) == .lt;
    const use_lld: ?bool = if (linux_016) true else null;

    const exe = b.addExecutable(.{
        .name = "tt++",
        .root_module = exe_mod,
        .use_lld = use_lld,
        .use_llvm = use_lld,
    });

    exe.root_module.addIncludePath(b.path("src"));
    exe.root_module.linkSystemLibrary("pcre2-8", .{});
    exe.root_module.linkSystemLibrary("z", .{});
    exe.root_module.linkSystemLibrary("gnutls", .{});
    exe.root_module.linkSystemLibrary("zstd", .{});
    exe.root_module.linkSystemLibrary("util", .{});

    // Generate host ABI bindings in the build cache, alongside each target.
    const native = b.addTranslateC(.{
        .root_source_file = b.path("src/native.h"),
        .target = target,
        // Zig 0.16 rejects glibc's optimized fcntl wrappers during translation.
        // Only import the plain declarations. Client objects keep the requested mode.
        .optimize = if (linux_016 and target.result.isGnuLibC()) .Debug else optimize,
    }).createModule();

    const header = b.addTranslateC(.{
        .root_source_file = b.path("src/tintin.h"),
        .target = target,
        .optimize = optimize,
    });
    header.defineCMacro("_GNU_SOURCE", "1");
    header.addIncludePath(.{ .cwd_relative = "/opt/homebrew/include" });
    const bindings = header.createModule();
    const dictionary = b.addTranslateC(.{
        .root_source_file = b.path("src/dict.h"),
        .target = target,
        .optimize = optimize,
    }).createModule();

    const objects = @import("src/port_manifest.zig").objects;
    for (objects) |name| {
        if (target.result.os.tag.isDarwin() and std.mem.eql(u8, name, "darwin_shim")) continue;
        const mod = b.createModule(.{
            .root_source_file = b.path(b.fmt("src/{s}.zig", .{name})),
            .target = target,
            .optimize = optimize,
            .link_libc = true,
        });
        if (std.mem.eql(u8, name, "dict")) mod.addImport("dictionary", dictionary);
        mod.addImport("native", native);
        mod.addImport("tintin_header", bindings);
        exe_mod.addObject(b.addObject(.{
            .name = b.fmt("{s}_zig", .{name}),
            .root_module = mod,
        }));
    }

    const test_runner_mod = b.createModule(.{
        .root_source_file = b.path("src/test_runner.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
    });
    test_runner_mod.addImport("native", native);
    test_runner_mod.addImport("dictionary", dictionary);
    test_runner_mod.addImport("tintin_header", bindings);

    const unit_tests = b.addTest(.{
        .name = "unit_tests",
        .root_module = test_runner_mod,
        .use_lld = use_lld,
        .use_llvm = use_lld,
    });

    unit_tests.root_module.addIncludePath(b.path("src"));
    unit_tests.root_module.linkSystemLibrary("pcre2-8", .{});
    unit_tests.root_module.linkSystemLibrary("z", .{});
    unit_tests.root_module.linkSystemLibrary("gnutls", .{});
    unit_tests.root_module.linkSystemLibrary("zstd", .{});
    unit_tests.root_module.linkSystemLibrary("util", .{});

    const run_unit_tests = b.addRunArtifact(unit_tests);
    const test_step = b.step("test", "Run unit tests");
    test_step.dependOn(&run_unit_tests.step);

    b.installArtifact(exe);
}
