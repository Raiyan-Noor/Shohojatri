import assert from "node:assert/strict";
import { test } from "node:test";

import { isBanglalink } from "./rules.ts";

test("only 019 and 014 numbers are Banglalink", () => {
  assert.equal(isBanglalink("+8801912345678"), true);
  assert.equal(isBanglalink("+8801412345678"), true);
  assert.equal(isBanglalink("+8801712345678"), false);
  assert.equal(isBanglalink("+880191234567"), false);
  assert.equal(isBanglalink("01912345678"), false);
});
