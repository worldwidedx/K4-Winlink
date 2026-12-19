"""Patch the build's private Pat-Vara v1.2.0 copy for selectable HF CW ID."""
from pathlib import Path
import shutil
import sys

src, out = map(Path, sys.argv[1:])
shutil.copytree(src, out, copy_function=shutil.copyfile)
target = out / "vara" / "vara.go"
target.parent.chmod(0o700)  # gofmt creates sibling temporary files
target.chmod(0o600)
code = target.read_text(encoding="utf-8")
original = 'if err := m.writeCmd("CWID ON"); err != nil {'
if code.count(original) != 1:
    raise SystemExit("Review Pat-Vara CWID startup before building the K4 adapter")
code = code.replace(original, '''cmd := "CWID ON"
		if !K4CWID {
			cmd = "CWID OFF"
		}
		if err := m.writeCmd(cmd); err != nil {''')
target.write_text(code + "\nvar K4CWID = true\n", encoding="utf-8")

# A fast probe can close Pat while the command reader is still publishing
# Xara's last OK. Signal shutdown separately so a late send cannot panic.
events = out / "vara" / "pubsub.go"
events.chmod(0o600)
code = events.read_text(encoding="utf-8")
for old, new in (
    ("type pubSub struct {", "type pubSub struct {\n\tdone chan struct{}"),
    ("pb := pubSub{", "pb := pubSub{\n\t\tdone: make(chan struct{}),"),
    ("close(pb.in)", "close(pb.done)"),
    ("case v, ok := <-pb.in:", "case <-pb.done:\n\t\t\t\treturn\n\t\t\tcase v, ok := <-pb.in:"),
    ("case s.c <- v:", "case <-pb.done:\n\t\t\t\t\t\treturn\n\t\t\t\t\tcase s.c <- v:"),
    ("in.in <- v", "select {\n\tcase in.in <- v:\n\tcase <-in.done:\n\t}"),
    ("in.req <- subscriber{c, q, prefix}", """select {
	case in.req <- subscriber{c, q, prefix}:
	case <-in.done:
		close(c)
	}"""),
):
    if code.count(old) != 1:
        raise SystemExit("Review Pat-Vara command channel shutdown before building")
    code = code.replace(old, new)
events.write_text(code, encoding="utf-8")
