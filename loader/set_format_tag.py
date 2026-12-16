# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""set_format_tag.py: put the final format tag in place of the draft one, in core/alb_format.h and tools/alb.py together.

  C:\\Python313\\python.exe -B loader\\set_format_tag.py <64 hex digits>

The tag is public: it is in every tool and every core of this format. Run tests\\test_alb.py afterwards. Bundles made with the draft
tag stop verifying, which is intended. The tag is set once: a format whose tag changes agrees with nothing made before.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv):
    if len(argv) != 1 or not re.fullmatch(r"[0-9a-f]{64}", argv[0]):
        print(__doc__)
        return 2
    tag = argv[0]
    h, py = HERE / "core/alb_format.h", HERE / "tools/alb.py"
    hs, ps = h.read_text(encoding="utf8"), py.read_text(encoding="utf8")
    if "#define ALB_FORMAT_TAG_IS_DRAFT 1\n" not in hs or "FORMAT_TAG_IS_DRAFT = True\n" not in ps:
        raise SystemExit("STOP: the tag in place is not the draft one. A final tag is not replaced by this script.")
    hs2, n1 = re.subn(r"#define ALB_FORMAT_TAG \{ [^}]* \}", "#define ALB_FORMAT_TAG { %s }" % ", ".join("0x" + tag[i:i + 2] for i in range(0, 64, 2)), hs)
    hs2 = hs2.replace("#define ALB_FORMAT_TAG_IS_DRAFT 1\n", "#define ALB_FORMAT_TAG_IS_DRAFT 0\n")
    ps2, n2 = re.subn(r'FORMAT_TAG = bytes\.fromhex\("[0-9a-f]{64}"\)', 'FORMAT_TAG = bytes.fromhex("%s")' % tag, ps)
    ps2 = ps2.replace("FORMAT_TAG_IS_DRAFT = True\n", "FORMAT_TAG_IS_DRAFT = False\n")
    if n1 != 1 or n2 != 1:
        raise SystemExit("STOP: the tag was not found exactly once in each file; nothing is written")
    h.write_text(hs2, encoding="utf8", newline="\n")
    py.write_text(ps2, encoding="utf8", newline="\n")
    print("the format tag is now %s in both files, and no longer marked draft. Run tests\\test_alb.py." % tag)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
