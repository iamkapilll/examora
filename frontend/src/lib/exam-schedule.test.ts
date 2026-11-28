import { describe, expect, it } from "vitest";

import { localDateTimeToIso, toLocalDateTimeInput } from "@/lib/exam-schedule";

describe("examination schedule timezone conversion", () => {
  it("round trips a UTC instant through a local datetime input", () => {
    const scheduled = new Date("2026-11-28T00:00:00.000Z");
    const localInput = toLocalDateTimeInput(scheduled);

    expect(localDateTimeToIso(localInput)).toBe(scheduled.toISOString());
  });

  it("formats a datetime-local default in local wall time instead of UTC wall time", () => {
    const scheduled = new Date("2026-11-28T00:00:00.000Z");
    const localInput = toLocalDateTimeInput(scheduled);

    expect(localInput).toBe(
      new Date(scheduled.getTime() - scheduled.getTimezoneOffset() * 60_000)
        .toISOString()
        .slice(0, 16),
    );
    expect(localDateTimeToIso(localInput)).toBe(scheduled.toISOString());
  });
});
