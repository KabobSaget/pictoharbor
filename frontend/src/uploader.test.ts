import { describe, expect, it, vi } from "vitest";

import { type PartLink, PartUploadError, partChecksums, sha256Hex, type UploadDeps, UploadTask } from "./uploader";

const PART = 4;

function link(n: number): PartLink {
  return { part_number: n, url: `https://s3.test/part${n}`, headers: { "x-amz-checksum-sha256": `c${n}` } };
}

function fakeDeps(overrides: Partial<UploadDeps> = {}): UploadDeps & { sent: number[] } {
  const sent: number[] = [];
  return {
    sent,
    partSize: PART,
    start: vi.fn(async () => ({ duplicate: false, asset_id: "a1", upload_id: "u1", part_size: PART, parts: [link(1), link(2), link(3)] })),
    status: vi.fn(async () => ({ status: "uploading", uploaded_parts: [] as number[] })),
    refresh: vi.fn(async (_id: string, parts: number[]) => parts.map(link)),
    complete: vi.fn(async () => ({ duplicate: false })),
    cancel: vi.fn(async () => undefined),
    putPart: vi.fn(async (l: PartLink, body: Blob, onProgress: (n: number) => void) => {
      onProgress(body.size);
      sent.push(l.part_number);
    }),
    wait: async () => undefined,
    ...overrides,
  };
}

const file = () => new File(["0123456789"], "photo.jpg", { type: "image/jpeg" }); // 10 bytes = 3 parts of 4

describe("hashing", () => {
  it("computes the SHA-256 of a file", async () => {
    expect(await sha256Hex(new Blob(["abc"]))).toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
  });

  it("computes one base64 SHA-256 per part", async () => {
    const sums = await partChecksums(new Blob(["abcdefgh"]), 4);
    expect(sums).toHaveLength(2);
    expect(sums[0]).toBe("iNQmb9TmM40TuEX88olXnSCciXgjuSF9o+Fhk28DFYk="); // sha256("abcd")
  });
});

describe("UploadTask", () => {
  it("uploads every part and finishes", async () => {
    const deps = fakeDeps();
    const task = new UploadTask(file(), deps, () => undefined);
    await task.run();
    expect(task.state).toBe("done");
    expect(deps.sent.sort()).toEqual([1, 2, 3]);
    expect(deps.complete).toHaveBeenCalledWith("u1");
    expect(task.progress).toBe(1);
  });

  it("stops early for duplicates without uploading", async () => {
    const deps = fakeDeps({
      start: vi.fn(async () => ({ duplicate: true, asset_id: "a0", upload_id: null, part_size: null, parts: [] })),
    });
    const task = new UploadTask(file(), deps, () => undefined);
    await task.run();
    expect(task.state).toBe("duplicate");
    expect(deps.putPart).not.toHaveBeenCalled();
  });

  it("retries a failed part and refreshes an expired link", async () => {
    let failures = 1;
    const deps = fakeDeps();
    const put = deps.putPart;
    deps.putPart = vi.fn(async (l: PartLink, body: Blob, p: (n: number) => void, s: AbortSignal) => {
      if (l.part_number === 2 && failures-- > 0) throw new PartUploadError(403);
      return put(l, body, p, s);
    });
    const task = new UploadTask(file(), deps, () => undefined);
    await task.run();
    expect(task.state).toBe("done");
    expect(deps.refresh).toHaveBeenCalledWith("u1", [2]);
  });

  it("gives up after three attempts and reports an error", async () => {
    const deps = fakeDeps({ putPart: vi.fn(async () => Promise.reject(new PartUploadError(500))) });
    const task = new UploadTask(file(), deps, () => undefined);
    await task.run();
    expect(task.state).toBe("error");
    expect(deps.complete).not.toHaveBeenCalled();
  });

  it("resumes by sending only the parts S3 doesn't have", async () => {
    const deps = fakeDeps({ status: vi.fn(async () => ({ status: "uploading", uploaded_parts: [1, 3] })) });
    const task = new UploadTask(file(), deps, () => undefined);
    // Simulate a run that was paused after starting.
    deps.putPart = vi.fn(async (_l: PartLink, _b: Blob, _p: (n: number) => void, signal: AbortSignal) => {
      task.pause();
      if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    });
    await task.run();
    expect(task.state).toBe("paused");

    deps.putPart = vi.fn(async (l: PartLink) => {
      deps.sent.push(l.part_number);
    });
    await task.resume();
    expect(deps.refresh).toHaveBeenLastCalledWith("u1", [2]);
    expect(deps.sent).toEqual([2]);
    expect(task.state).toBe("done");
  });

  it("cancels mid-upload and tells the server", async () => {
    const deps = fakeDeps();
    const task = new UploadTask(file(), deps, () => undefined);
    deps.putPart = vi.fn(async (_l: PartLink, _b: Blob, _p: (n: number) => void, signal: AbortSignal) => {
      void task.cancel();
      if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    });
    await task.run();
    expect(task.state).toBe("cancelled");
    expect(deps.cancel).toHaveBeenCalledWith("u1");
    expect(deps.complete).not.toHaveBeenCalled();
  });
});
