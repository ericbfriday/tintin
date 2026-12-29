"""Chat wire fixtures using the isolated port driver's scripted peer."""

from case_helpers import fixture, steps_for_ready

WELCOME = b"YES:Alice\n"
HELLO = b"CHAT:Bob\n127.0.0.143102"


def frame(code, text=""):
    return bytes([code]) + (text.encode() if isinstance(text, str) else text) + b"\xff"


def chat(name, data=b"", *, commands="", response=b"", expect=(), covers=(), hello=HELLO,
         peer="Bob", closing=None, rejected=False, wait=b"", after=b"", **checks):
    # Trigger local commands from a personal message after negotiation. The
    # closing callback must return before uninitializing the chat listener.
    script = """#chat initialize 4050
#chat name Alice
#event {CHAT MESSAGE} {
"""
    if commands:
        script += '    #if {"%1" == "<CHAT> RUN"} {' + commands + '};\n'
        data += frame(5, "RUN") + after
    script += """    #if {"%1" == "%*Closing connection%*"} {
        #delay 0.05 {#chat uninitialize;#chat info;#showme PARITY_DONE;#end}
    }
}
#showme PORT_READY"""
    steps = [["send", hello.hex()]]
    lines = ["Initialized chat on port 4050.", "Name changed to Alice.", "PORT_READY",
             "New connection: 127.0.0.1"]
    if not rejected:
        steps.append(steps_for_ready("server-to-client", WELCOME))
        response = WELCOME + response
        lines.append(f"Connected to {peer}@127.0.0.1:43102")
    if data:
        steps.append(["send", data.hex()])
    if wait:
        steps.append(steps_for_ready("server-to-client", wait))
    steps.append(["eof", None])
    lines.extend([*expect, f"Closing connection to {closing or peer}@127.0.0.1.",
                  "You must initialize a chat port first.", "PARITY_DONE"])
    return fixture("chat-" + name, script, suite="chat", driver="port", steps=steps, expect=lines,
                   stderr="", exact_files=True, covers=["event:CHAT MESSAGE", *("chat:" + c for c in covers)],
                   **{"server-to-client": {"hex": response.hex()}}, **checks)


def handshake_cases():
    yield chat("lifecycle", covers=["INITIALIZE", "UNINITIALIZE", "NAME"])
    yield chat("ansi-name", hello=HELLO.replace(b"Bob", b"\x1b[31mBob\x1b[0m"))
    name = "界" * 6 + "é"  # The name limit counts bytes, not display columns.
    yield chat("name-limit", hello=HELLO.replace(b"Bob", name.encode()), peer=name)
    yield chat("reserved-name", hello=HELLO.replace(b"Bob", b"aLl"), peer="aLl", rejected=True,
               expect=["Refusing connection from 127.0.0.1:43102, aLl is an invalid name."],
               response=frame(7, "\naLl is an invalid name.\n"))
    yield chat("rename", frame(1, "Renée") + frame(5, "hello"), closing="Renée",
               expect=["Bob changed their name to Renée.", "<CHAT> hello"])
    yield chat("rename-reserved", frame(1, "ALL"), response=frame(7, "\nALL is an invalid name.\n"),
               expect=["Refusing name change from Bob@127.0.0.1:43102, ALL is an invalid name."])
    yield chat("rename-too-long", frame(1, "界" * 7),
               response=frame(7, "\nAlice has refused your name change because your name is too long.\n"),
               expect=["name too long. (21 characters)"])
    yield chat("version", frame(19, "Example 1.0") + frame(19, "Ignored 2.0"), commands="#chat who",
               response=frame(19, "TinTin++ 2.02.62b"), expect=["001 Bob", "43102  Example 1.0"],
               counts={"Ignored 2.0": 0}, covers=["WHO"])


def text_cases():
    yield chat("channels", frame(4, " all ") + frame(5, "\nprivate\r\n") +
               frame(6, f"{'team':15}\n猫 group") + frame(7, "notice") + frame(31, "shared"),
               expect=["<CHAT> " + text for text in ("all", "private", "猫 group", "notice", "shared")])
    yield chat("ansi", frame(7, "\x1b[31mred\x1b[0m\x1b[2J!"), expect=["<CHAT> \x1b[31mred\x1b[0m!"],
               counts={"\x1b[2J": 0})
    yield chat("prefix-once", frame(7, "<CHAT> already"), expect=["<CHAT> already"],
               counts={"<CHAT> <CHAT>": 0})
    yield chat("empty", frame(7) + frame(5, "  \r\n") + frame(4, "next"),
               counts={"<CHAT> \x1b[0m": 2}, expect=["<CHAT> next"])
    yield chat("unterminated", b"\x05partial", expect=["Unterminated command: 5 \x05partial"])
    for name, raw in (("overlong", b"\xc0\xaf"), ("surrogate", b"\xed\xa0\x80"),
                      ("out-of-range", b"\xf4\x90\x80\x80"), ("interrupted", b"\xf0\x9f"),
                      ("stray", b"\x80"), ("truncated", b"\xe2\x82")):
        text = raw if name == "truncated" else raw + "猫!".encode()
        yield chat("raw-" + name, frame(5, text) + frame(4, "next 😀"),
                   required_bytes=[(b"<CHAT> " + text + b"\x1b[0m").hex()], once=["<CHAT> next 😀"])
    yield chat("reply", commands="#chat reply {Café 猫 😀}",
               response=frame(5, "\nAlice replies to you, 'Café 猫 😀'\n"),
               expect=["You reply to Bob, 'Café 猫 😀'"], covers=["REPLY"])
    yield chat("broadcast", commands="#chat message ALL hi;#chat emote ALL nods;#chat emote Bob waves",
               response=frame(4, "\nAlice chats to everyone, 'hi'\n") + frame(4, "\nAlice nods\n") +
               frame(5, "\nAlice waves\n"), expect=["You chat to everyone, 'hi'", "You emote to everyone: Alice nods",
                                                     "You emote to Bob: Alice waves"], covers=["MESSAGE", "EMOTE"])
    yield chat("group", commands="#chat group Bob team;#chat message team hi;#chat emote team nods",
               response=frame(6, f"{'team':15}\nAlice chats to the group, 'hi'\n") +
               frame(6, f"{'team':15}\nAlice nods\n"),
               expect=["You set Bob's group to 'team'", "You chat to team, 'hi'", "You emote to team: nods"],
               covers=["GROUP", "MESSAGE", "EMOTE"])
    border = "\x1b[0;37m" + "=" * 70
    yield chat("paste", commands="#chat paste Bob {hello 猫}", wait=b"\xff",
               response=frame(4, f"\nAlice pastes to you:\n{border}\n\x1b[0;36mhello 猫\n{border}\n"),
               expect=["You paste to Bob:", "hello 猫"], covers=["PASTE"])
    # Cross the old 100000 / 3 formatting buffer in the middle of a UTF-8 character.
    payload = "x" * 33331 + "界!"
    yield chat("long-send", commands="#chat send Bob {" + payload + "}", response=payload.encode(),
               wait="界!".encode(), covers=["SEND"])


def command_cases():
    yield chat("settings", commands=("#chat ip 127.0.0.1;#chat downloaddir files;#chat prefix {test };"
                                    "#chat color green;#chat dnd;#chat info;#chat dnd"),
               expect=["IP changed to 127.0.0.1", "Download directory set to 'files/'", "test Prefix set to 'test '",
                       "\x1b[22;38;5;34mtest Color has been set to green.", "New connections are no longer accepted.",
                       "IP Address           : 127.0.0.1", "Chat Port            : 4050", "Download Dir         : files/",
                       "Reply                : Bob", "Prefix               : test ", r"Color                : \e[22;38;5;34m",
                       "DND                  : Yes", "New connections are accepted."],
               covers=["IP", "DOWNLOADDIR", "PREFIX", "COLOR", "DND", "INFO"])
    yield chat("name", commands="#chat name Alicia", response=frame(1, "Alicia"),
               expect=["Name changed to Alicia."], covers=["NAME"])
    yield chat("ignore", commands="#chat ignore Bob;#chat who",
               after=frame(5, "HIDDEN") + frame(4, "HIDDEN") + frame(7, "HIDDEN") + frame(26, "ack"),
               response=frame(27, "ack"), counts={"HIDDEN": 0},
               expect=["You are now ignoring Bob.", "001 Bob               I"], covers=["IGNORE", "WHO"])
    yield chat("visibility", commands="#chat private Bob;#chat who;#chat public Bob",
               response=frame(7, "\nAlice marked your connection private.\n") +
               frame(7, "\nAlice marked your connection public.\n"),
               expect=["Your connection with Bob is now private.", "001 Bob              P",
                       "Your connection with Bob is now public."], covers=["PRIVATE", "WHO", "PUBLIC"])
    yield chat("serve", commands="#chat serve Bob;#chat who;#chat serve Bob",
               response=frame(7, "\nAlice is now chat serving you.\n") +
               frame(7, "\nAlice is no longer chat serving you.\n"),
               expect=["You are now chat serving Bob.", "001 Bob                S",
                       "You are no longer chat serving Bob."], covers=["SERVE", "WHO"])
    for command, text in (("forward", "forwarding"), ("forwardall", "forwarding session output")):
        forwarded = f"<CHAT> You are now {text} to Bob."
        if command == "forwardall":
            forwarded = "\x1b[0m\x1b[0;1;31m" + forwarded + "\x1b[0m\x1b[0m"
        yield chat(command, commands=f"#chat {command} Bob;#chat {command} Bob",
                   response=frame(7, f"\nAlice is now {text} to you.\n") + frame(31, forwarded) +
                   frame(7, f"\nAlice is no longer {text} to you.\n"),
                   expect=[f"You are now {text} to Bob.", f"You are no longer {text} to Bob."],
                   covers=[command.upper()])
    yield chat("zap", commands="#chat zap Bob;#chat message Bob AFTER_ZAP",
               counts={"Closing connection to Bob": 1, "You are not connected to anyone named 'Bob'.": 1},
               covers=["ZAP"])
    yield chat("ping", commands="#chat ping Bob", response=frame(26, "@PING@"), chat_ping=True,
               expect=["Ping request sent to Bob."], covers=["PING"])
    yield chat("discovery", commands="#chat peek Bob;#chat request Bob;#chat send Bob RAW",
               response=frame(28) + frame(2) + b"RAW", expect=["You request Bob's public connections."],
               covers=["PEEK", "REQUEST", "SEND"])
    yield chat("discovery-replies", frame(26, "12345") + frame(28) + frame(2),
               response=frame(27, "12345") + frame(29, "127.0.0.1~43102~Bob~") + frame(3),
               expect=["Bob has requested your public connections."])
    yield chat("private-peek", commands="#chat private Bob", after=frame(28),
               response=frame(7, "\nAlice marked your connection private.\n") + frame(29),
               expect=["Your connection with Bob is now private."], covers=["PRIVATE"])
    yield chat("unsupported", frame(9, "action") + frame(10, "alias") + frame(7, "next"),
               response=frame(7, "\nTintin++ does not support this.\n") * 2, expect=["<CHAT> next"])


def file_cases():
    yield chat("no-transfer", commands="#chat filestat Bob;#chat decline Bob",
               expect=["You have no file transfer in progress with Bob.",
                       "You don't have a file transfer in progress with Bob."], covers=["FILESTAT", "DECLINE"])
    error = "File protocol error. (no file size was transmitted)"
    for name, offer, reason in (("no-size", "sample", error), ("zero-size", "sample,0", error),
                                ("directory", "files/sample,5", "Filename sent with directory info. (rejected)")):
        yield chat("file-" + name, frame(20, offer) + frame(7, "next"),
                   response=frame(21, f"\n{reason}\n"), expect=["<CHAT> next"])
    yield chat("file-cancel", frame(20, "sample,32") + frame(25), commands="#chat accept Bob",
               expect=["File transfer from Bob, file: sample, size: 32.", "File cancel request received.",
                       "ERROR: You don't have a file transfer in progress with Bob."], covers=["ACCEPT"])


def chat_peer_fixtures():
    yield from handshake_cases()
    yield from text_cases()
    yield from command_cases()
    yield from file_cases()
    yield block_transfer(499)
    yield block_transfer(501)
    yield block_transfer(499, cuts=(109,))


def chat_regressions():
    # Exact multiples of 500 lose the final block in C. Its sender leaves
    # padding unspecified and the receiver assumes at most two reads.
    for size in (500, 1000):
        yield block_transfer(size)
    for size in (499, 500, 501, 1000):
        yield block_transfer(size, sending=True)
    yield block_transfer(501, cuts=(1, 3, 80, 415))
    for label, size in (("negative", -1), ("overflow", 500 * 2**31)):
        yield chat("file-" + label, frame(20, f"sample,{size}") + frame(7, "next"),
                   response=frame(21, "\nFile protocol error. (no file size was transmitted)\n"),
                   expect=["<CHAT> next"], counts={"File transfer from": 0})
    # C passes the name pointer to %c instead of the final frame delimiter.
    name = "界" * 7
    yield chat("long-handshake", hello=HELLO.replace(b"Bob", name.encode()), peer=name, rejected=True,
               response=frame(7, "\nAlice has refused your connection because your name is too long.\n"),
               expect=["name too long. (21 characters)"])
    # A pending offer must be declined exactly once and cannot be accepted afterwards.
    yield chat("decline-offer", frame(20, "sample,32"), commands="#chat decline Bob;#chat accept Bob",
               response=frame(21, "\nYour file transfer was rejected.\n"),
               expect=["File transfer from Bob, file: sample, size: 32.",
                       "ERROR: You don't have a file transfer in progress with Bob."], covers=["DECLINE", "ACCEPT"])

    yield chat("pending-offer", frame(20, "sample,32") + frame(20, "other,1"),
               commands="#chat sendfile Bob local;#chat decline Bob",
               response=frame(21, "\nThere is a transfer already in progress.\n") +
               frame(21, "\nYour file transfer was rejected.\n"),
               expect=["File transfer from Bob, file: sample, size: 32.",
                       "ERROR: You already have a file transfer in progress with that person."],
               counts={"File transfer from": 1}, covers=["SENDFILE", "DECLINE"])
    # Cancel after just the block marker. Subsequent frames are commands again.
    case = chat("cancel-fragment", frame(20, "sample,32"), commands="#chat accept Bob",
                response=frame(22) + frame(25), file_bytes={"work/sample": ""},
                expect=["Okay, file transfer canceled",
                        "ERROR: You don't have a file transfer in progress with Bob.",
                        "fragmentation detected.", "<CHAT> next"],
                covers=["ACCEPT", "CANCELFILE"])
    case["script"] = case["script"].replace("#event {CHAT MESSAGE} {", """#event {CHAT MESSAGE} {
    #if {"%1" == "%*fragmentation detected.%*"} {#chat cancelfile Bob;#chat accept Bob};""")
    case["steps"][-1:] = [steps_for_ready("server-to-client", frame(22)), ["send", "17"],
                          steps_for_ready("server-to-client", frame(25)), ["send", frame(7, "next").hex()],
                          ["eof", None]]
    yield case


def block_transfer(size, *, sending=False, cuts=()):
    # Binary file data includes protocol delimiters and UTF-8 split across
    # the block boundary. Padding is sent on the wire only.
    content = (b"\0\xff\x17NO" + b"x" * 493 + "猫".encode() + bytes(range(256)) * 2)[:size]
    offer = frame(20, f"sample,{size}")
    request = frame(22)
    end = frame(24)
    blocks = [b"\x17" + content[i:i+500].ljust(500, b"\0") for i in range(0, size, 500)]
    if sending:
        rate = "File transfer: sample, to Bob completed at "
        case = chat(f"send-{size}", commands="#chat sendfile Bob sample", files={"sample": {"hex": content.hex()}},
                    response=offer + b"".join(blocks) + end, covers=["SENDFILE"],
                    expect=[f"Sending file to: Bob, File: sample, Size: {size}", rate])
    else:
        rate = f"Transfer of sample completed, size: {size}, speed: "
        case = chat(f"receive-{size}" + ("-split" if cuts else ""), offer, commands="#chat accept Bob",
                    response=request * len(blocks), file_bytes={"work/sample": {"hex": content.hex()}},
                    expect=[f"Started file transfer from Bob, file: sample, size: {size}", rate,
                            "File transfer completion acknowledged."], covers=["ACCEPT"])
    case["chat_rate"] = rate
    case["once"] = [rate]
    steps = case["steps"][:-1]  # Keep the connection open for block requests.
    for i, block in enumerate(blocks):
        if sending:
            steps.extend([steps_for_ready("server-to-client", offer if i == 0 else blocks[i-1]),
                          ["send", request.hex()]])
        else:
            steps.append(steps_for_ready("server-to-client", request))
            if i == 0:
                for cut in cuts:
                    steps.extend([["send", block[:cut].hex()], steps_for_ready("stdout", b"fragmentation detected.")])
                    block = block[cut:]
            steps.append(["send", (block + (end if i == len(blocks) - 1 else b"")).hex()])
    case["steps"] = steps + [["eof", None]]
    return case
