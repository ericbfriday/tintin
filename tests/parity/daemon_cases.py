"""Linux daemon comparisons. Each peer owns a fresh PID namespace and HOME."""

from case_helpers import DONE, fixture


def daemon_fixtures():
    # The controlled viewer peer is PID 1. A real daemon is PID 3 after
    # the namespace supervisor and launcher, regardless of the host PIDs.
    path = "./.tintin/daemons/probe_1.s"
    script = """#event {DAEMON ATTACH TIMEOUT} {#line log ev {timeout[%0][%1]}}
#daemon list
#daemon attach probe
#variable x café
#daemon input {hi $x 猫}
#daemon input {end}
""" + DONE
    for mode in ("viewer", "timeout"):
        silent = mode == "timeout"
        files = {"work/wire": "" if silent else "hi café 猫\r\nend\r\n"}
        covers = ["command:daemon", "daemon:LIST", "daemon:ATTACH", "daemon:INPUT"]
        if silent:
            files["work/ev"] = f"timeout[{path}][1]\n"
            covers.append("event:DAEMON ATTACH TIMEOUT")
        yield fixture("daemon-" + mode, script, suite="daemon", driver="daemon", mode=mode, covers=covers,
                      exact_files=True, stderr="", file_bytes=files,
                      expect=["#THESE DAEMONS HAVE BEEN DEFINED:", f"{path:<40} [     1]",
                              "do_attach: select rds: timeout" if silent else "do_attach: succes"],
                      counts={"YOU MUST BE ATTACHED TO A DAEMON TO SEND INPUT.": 2 if silent else 0})

    path = "./.tintin/daemons/probe_3.s"
    reset = "\x1b[?1049l\x1b[?7787l\x1b[r\r\x1b[24;1H"
    greeting = "\x1b=" + reset + f"\x1b[0m#DAEMON UPDATE: ATTACHED {{{path}}} TO PID {{1}}.\x1b[0m\n\r\x1b[24;1H"
    yield fixture("daemon-kill", "#daemon detach probe", suite="daemon", driver="daemon", mode="kill",
                  covers=["command:daemon", "daemon:DETACH", "daemon:KILL", "daemon:LIST"],
                  files={"stop.tin": "#daemon list\n#daemon kill skip\n#daemon kill probe\n#end"},
                  exact_files=True, stderr="", file_bytes={"work/first.wire": greeting},
                  once=[f"{path:<40} [     3]"],
                  counts={"#DAEMON KILL: CHECKING FILE {probe_3.s}": 2})

    script = """#event {DAEMON DETACHED} {#line log ev {detach[%0][%1]}}
#event {DAEMON ATTACHED} {#line log ev {attach[%0][%1]}}
#alias save {#variable saved {%0};#showme STORED}
#alias finish {#line log ev {kept[$saved]};#showme PARITY_DONE;#end}
#daemon detach probe"""
    for mode in ("reconnect", "takeover"):
        log = f"detach[{path}][0]\nattach[{path}][1]\n"
        history = "save café猫😀\n"
        first = greeting + history + "\x1b[0mSTORED\x1b[0m\n"
        second = greeting + "finish\n\x1b[0mPARITY_DONE\x1b[0m\n" + reset + "\nGoodbye from TinTin++\n\n"
        if mode == "reconnect":
            first += f"#daemon detach\n\x1b[0m#DAEMON DETACH: DETACHING FROM {{{path}}}\x1b[0m\n"
            history += "#daemon detach\n"
            log += f"detach[{path}][1]\n"
        else:
            first += f"\x1b[0m#DAEMON UPDATE: ANOTHER CONNECTION IS TAKING OVER {{{path}}}.\x1b[0m\n"
        log += f"attach[{path}][1]\nkept[café猫😀]\n"
        yield fixture("daemon-" + mode, script, suite="daemon", driver="daemon", mode=mode,
                      covers=["command:daemon", "daemon:DETACH", "event:DAEMON ATTACHED", "event:DAEMON DETACHED"],
                      exact_files=True, stderr="",
                      file_bytes={"work/ev": log, "work/.tintin/history.txt": history,
                                  "work/first.wire": first, "work/second.wire": second})
