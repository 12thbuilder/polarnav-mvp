import { describe, expect, it } from "vitest";
import { ageLabel, fmtCoord, fmtUtc, hoursToDh } from "./format";

describe("format", () => {
  it("formats southern/eastern coordinates as nautical DM", () => {
    expect(fmtCoord(76.187, -69.408)).toBe("69°24.5′S 76°11.2′E");
  });
  it("always labels UTC and treats naive server times as UTC", () => {
    expect(fmtUtc("2026-12-06T12:52:00")).toBe("06 Dec 2026 12:52 UTC");
    expect(fmtUtc(null)).toBe("—");
  });
  it("formats voyage durations", () => { expect(hoursToDh(229.6)).toBe("9 d 14 h"); });
  it("ages", () => { expect(ageLabel("2026-12-10T10:00:00Z", new Date("2026-12-10T12:00:00Z"))).toBe("2 h ago"); });
});
