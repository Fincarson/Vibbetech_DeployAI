import assert from "node:assert/strict";
import test from "node:test";
import preview from "../campaign-preview.js";

test("the preview fails closed and challenges unauthorized page and asset requests", t => {
  t.after(() => delete process.env.CAMPAIGN_PREVIEW_PASSWORD);
  const request = (path, authorization) =>
    new Request("https://test.invalid" + path, { headers: authorization ? { authorization } : {} });
  const basic = password => "Basic " + Buffer.from("team:" + password).toString("base64");

  delete process.env.CAMPAIGN_PREVIEW_PASSWORD;
  assert.equal(preview(request("/", basic("demo-test-secret"))).status, 503);
  process.env.CAMPAIGN_PREVIEW_PASSWORD = "demo-test-secret";
  for (const path of ["/", "/assets/index.js"]) {
    assert.equal(preview(request(path)).status, 401);
    const denied = preview(request(path, basic("wrong")));
    assert.equal(denied.status, 401);
    assert.match(denied.headers.get("WWW-Authenticate"), /^Basic /);
    const allowed = preview(request(path, basic("demo-test-secret")));
    assert.equal(allowed.headers.get("x-middleware-next"), "1");
    assert.equal(allowed.headers.get("Cache-Control"), "private, no-store");
  }
});
