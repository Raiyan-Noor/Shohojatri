import assert from "node:assert/strict";
import { test } from "node:test";

import { smsSegments } from "./sms-length.ts";

// The same table as apps/api/tests/test_applink_client.py, so the live counter in the composer
// can never disagree with what the API will actually send.
const CASES: [string, string, number, number][] = [
  ["", "gsm7", 0, 1],
  ["hello", "gsm7", 5, 1],
  ["a".repeat(160), "gsm7", 160, 1],
  ["a".repeat(161), "gsm7", 161, 2],
  ["a".repeat(306), "gsm7", 306, 2],
  ["a".repeat(307), "gsm7", 307, 3],
  ["[", "gsm7", 2, 1],
  ["\\", "gsm7", 2, 1],
  ["€", "gsm7", 2, 1],
  [`${"a".repeat(159)}[`, "gsm7", 161, 2],
  ["আ".repeat(3), "ucs2", 3, 1],
  ["আ".repeat(70), "ucs2", 70, 1],
  ["আ".repeat(71), "ucs2", 71, 2],
  ["আ".repeat(134), "ucs2", 134, 2],
  ["আ".repeat(135), "ucs2", 135, 3],
  // One Latin character in a Bangla message does not buy back GSM-7.
  [`${"আ".repeat(69)}a`, "ucs2", 70, 1],
  // A surrogate pair occupies the two UTF-16 units it costs on the wire.
  ["😀", "ucs2", 2, 1],
];

test("sms segment counting matches the API", () => {
  for (const [text, encoding, length, segments] of CASES) {
    const actual = smsSegments(text);
    assert.deepEqual(
      { encoding: actual.encoding, length: actual.length, segments: actual.segments },
      { encoding, length, segments },
      `for ${JSON.stringify(text.slice(0, 12))}`,
    );
  }
});

test("a Bangla message costs more segments than the same-length English one", () => {
  const english = "Your child's screening camp is on Friday at the clinic. Please come early.";
  const bangla = "আপনার শিশুর স্ক্রিনিং ক্যাম্প শুক্রবার ক্লিনিকে। দয়া করে আগে আসবেন।";
  assert.equal(smsSegments(english).segments, 1);
  assert.equal(smsSegments(bangla).segments, 1);
  assert.equal(smsSegments(english.repeat(2)).segments, 1);
  assert.ok(smsSegments(bangla.repeat(2)).segments > 1);
});
