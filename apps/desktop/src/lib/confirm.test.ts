// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { describe, expect, it } from "vitest";
import type { Status } from "@/stubs/types";
import { confirmLevel, isProven, reliability, worstStatus } from "./confirm";

const steps = (...s: Status[]) => s.map((status) => ({ status }));

describe("confirmLevel", () => {
  it("asks for one click when every step has run on this camera", () => {
    expect(confirmLevel({ steps: steps("works", "works") })).toBe("check");
  });

  it("asks for one click when a step only puts stock back", () => {
    expect(confirmLevel({ steps: steps("putback") })).toBe("check");
    expect(confirmLevel({ steps: steps("works", "putback") })).toBe("check");
  });

  it.each<Status>(["test", "emulated", "unknown", "planned", "none"])("asks for typing when one step is %s", (status) => {
    expect(confirmLevel({ steps: steps("works", status) })).toBe("typed");
  });

  it("never gives one click for nothing at all", () => {
    expect(confirmLevel({ steps: [] })).toBe("typed");
  });

  it("asks for a typed word for anything that stays on the camera, whatever its steps", () => {
    expect(confirmLevel({ steps: steps("works"), persistent: true })).toBe("word");
  });
});

describe("worstStatus, isProven, reliability", () => {
  it("picks the least proven status", () => {
    expect(worstStatus(steps("works", "test", "emulated"))).toBe("emulated");
    expect(worstStatus(steps("works", "unknown", "emulated"))).toBe("unknown");
    expect(worstStatus(steps("works", "putback"))).toBe("putback");
    expect(worstStatus([])).toBe("none");
  });

  it("calls a set proven only when all of it is", () => {
    expect(isProven(steps("works", "putback"))).toBe(true);
    expect(isProven(steps("works", "test"))).toBe(false);
    expect(isProven([])).toBe(false);
    expect(reliability(steps("works"))).toBe("proven");
    expect(reliability(steps("works", "emulated"))).toBe("testing");
  });
});
