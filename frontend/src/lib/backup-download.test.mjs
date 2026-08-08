import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

import { api } from "./api.ts";
import { selectedBackupFileDetails, shouldClearSelectedBackupFile } from "./backup-validation-utils.ts";

const zipBytes = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x14, 0x00, 0x00, 0x00]);

function withMockFetch(t, handler) {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = handler;
  t.after(() => {
    globalThis.fetch = originalFetch;
  });
}

test("backup download preserves ZIP bytes, filename, content type, and credentials", async (t) => {
  let requestUrl = "";
  let requestOptions;
  withMockFetch(t, async (url, options) => {
    requestUrl = String(url);
    requestOptions = options;
    return new Response(zipBytes, {
      status: 200,
      headers: {
        "Content-Type": "application/zip",
        "Content-Length": String(zipBytes.byteLength),
        "Content-Disposition": 'attachment; filename="daily-backup.zip"',
      },
    });
  });

  const result = await api.downloadBackup("backup-id");

  assert.equal(requestUrl, "/api/v1/backups/backup-id/download");
  assert.equal(requestOptions.credentials, "include");
  assert.equal(result.filename, "daily-backup.zip");
  assert.equal(result.blob.type, "application/zip");
  assert.deepEqual(new Uint8Array(await result.blob.arrayBuffer()), zipBytes);
  assert.deepEqual(new Uint8Array((await result.blob.arrayBuffer()).slice(0, 4)), zipBytes.slice(0, 4));
});

test("backup download rejects JSON errors rather than saving them as ZIP files", async (t) => {
  withMockFetch(t, async () => new Response(JSON.stringify({ detail: "Stored backup package failed its integrity check." }), {
    status: 409,
    headers: { "Content-Type": "application/json" },
  }));

  await assert.rejects(
    () => api.downloadBackup("backup-id"),
    /Stored backup package failed its integrity check/,
  );
});

test("backup download rejects a truncated response and a non-ZIP success response", async (t) => {
  let call = 0;
  withMockFetch(t, async () => {
    call += 1;
    if (call === 1) {
      return new Response(zipBytes, {
        status: 200,
        headers: { "Content-Type": "application/zip", "Content-Length": "999" },
      });
    }
    return new Response("<html>unexpected response</html>", {
      status: 200,
      headers: { "Content-Type": "text/html" },
    });
  });

  await assert.rejects(() => api.downloadBackup("backup-id"), /incomplete/);
  await assert.rejects(() => api.downloadBackup("backup-id"), /did not return a ZIP package/);
});

test("backup download accepts valid ZIP bytes even if an intermediary omits the MIME type", async (t) => {
  withMockFetch(t, async () => new Response(zipBytes, {
    status: 200,
    headers: { "Content-Disposition": 'attachment; filename="backup.zip"' },
  }));

  const result = await api.downloadBackup("backup-id");

  assert.equal(result.blob.type, "application/zip");
  assert.deepEqual(new Uint8Array(await result.blob.arrayBuffer()), zipBytes);
});

test("backup validation sends the original file through FormData using the file field", async (t) => {
  let requestOptions;
  withMockFetch(t, async (_url, options) => {
    requestOptions = options;
    return new Response(JSON.stringify({ valid: true, sha256: "abc" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  const selectedZip = new File([zipBytes], "daily-backup.zip", { type: "application/zip" });

  await api.validateBackup(selectedZip);

  assert.equal(requestOptions.method, "POST");
  assert.ok(requestOptions.body instanceof FormData);
  assert.equal(requestOptions.headers.has("Content-Type"), false);
  const uploadedFile = requestOptions.body.get("file");
  assert.ok(uploadedFile instanceof Blob);
  assert.deepEqual(new Uint8Array(await uploadedFile.arrayBuffer()), zipBytes);
});

test("backup validation selection shows the chosen filename and remains selected after a failed validation", () => {
  const selected = { name: "daily-backup.zip", size: 4096 };

  assert.equal(selectedBackupFileDetails(null), null);
  assert.deepEqual(selectedBackupFileDetails(selected), selected);
  assert.equal(shouldClearSelectedBackupFile(false), false);
  assert.equal(shouldClearSelectedBackupFile(true), true);
});

test("backup page limits the default view to five successful backups", () => {
  const pageSource = fs.readFileSync(new URL("../app/(workspace)/settings/backup-restore/page.tsx", import.meta.url), "utf8");

  assert.match(pageSource, /successfulBackups\.slice\(0, 5\)/);
  assert.match(pageSource, /View all backups/);
});
