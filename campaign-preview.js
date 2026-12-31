import { createHash, timingSafeEqual } from "node:crypto";
import { next } from "@vercel/functions";

const digest = value => createHash("sha256").update(value).digest();
const headers = { "Cache-Control": "private, no-store", Vary: "Authorization" };

export default function preview(request) {
  const password = process.env.CAMPAIGN_PREVIEW_PASSWORD;
  if (!password) return new Response("Preview access is not configured.", { status: 503, headers });

  const supplied = request.headers.get("authorization") ?? "";
  const expected = "Basic " + Buffer.from("team:" + password).toString("base64");
  if (!timingSafeEqual(digest(supplied), digest(expected))) {
    return new Response("Team preview", {
      status: 401,
      headers: { ...headers, "WWW-Authenticate": 'Basic realm="Vibbetech team preview", charset="UTF-8"' },
    });
  }
  return next({ headers });
}
