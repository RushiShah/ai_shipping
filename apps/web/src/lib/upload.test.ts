import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "./api";
import { check, send } from "./upload";

vi.mock("./api", () => ({ api: vi.fn() }));

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);
const MB = 1024 * 1024;

beforeEach(() => {
  vi.mocked(api).mockReset(); // braces: a returned function would run as cleanup
});

describe("check", () => {
  it("accepts up to five supported files", () => {
    expect(check(["a.pdf", "b.PNG", "c.jpg", "d.jpeg", "e.pdf"].map((n) => file(n)))).toBeNull();
    expect(check([file("a.pdf", 10 * MB)])).toBeNull();
  });

  it("refuses no files, six files, a wrong type and a file over 10 MB with a plain message", () => {
    expect(check([])).toBe("Choose at least one file");
    expect(check(Array.from({ length: 6 }, () => file("a.pdf")))).toBe(
      "Upload at most 5 files at a time",
    );
    expect(check([file("a.docx")])).toBe("a.docx: upload a PDF, PNG or JPG file");
    expect(check([file("big.pdf", 10 * MB + 1)])).toBe("big.pdf: files can be at most 10 MB");
  });
});

describe("send", () => {
  const reply = (set_id: string) => ({ set_id, duplicate: false, document: {} });
  const sent = (call: number) =>
    Object.fromEntries(
      (vi.mocked(api).mock.calls[call][1]!.body as FormData).entries(),
    ) as Record<string, unknown>;

  it("sends one request per file and reuses the first set id", async () => {
    vi.mocked(api).mockResolvedValue(reply("set-1"));
    await expect(send([file("a.pdf"), file("b.pdf")], { project_id: "p" })).resolves.toEqual({
      setId: "set-1",
      duplicates: [],
      failed: [],
    });
    expect(api).toHaveBeenCalledTimes(2);
    expect(sent(0).project_id).toBe("p");
    expect(sent(1).set_id).toBe("set-1");
    expect(sent(1).project_id).toBeUndefined();
  });

  it("carries on past a failed file and names each one that was refused", async () => {
    vi.mocked(api)
      .mockResolvedValueOnce(reply("set-1"))
      .mockRejectedValueOnce(new Error("This file failed the malware check"))
      .mockResolvedValueOnce(reply("set-1"));
    await expect(
      send([file("a.pdf"), file("b.pdf"), file("c.pdf")], { project_id: "p" }),
    ).resolves.toEqual({
      setId: "set-1",
      duplicates: [],
      failed: ["b.pdf: This file failed the malware check"],
    });
    expect(api).toHaveBeenCalledTimes(3);
    expect(sent(2).set_id).toBe("set-1");
  });

  it("has no set when every file is refused", async () => {
    vi.mocked(api).mockRejectedValue(new Error("No"));
    await expect(send([file("a.pdf")], { project_id: "p" })).resolves.toEqual({
      setId: null,
      duplicates: [],
      failed: ["a.pdf: No"],
    });
  });
});
