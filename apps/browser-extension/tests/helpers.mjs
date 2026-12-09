// Test helpers: a static server for the fixtures plus a mock of the Aya /browser API, and Chromium.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
export const TOKEN = "test-token-123";
export const PDF = Buffer.from("%PDF-1.7\n% test CV\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n");
export const VALUES = {
  full_name: "Alex Example", full_name_vi: "Ẽxample Alêx", first_name: "Alex", middle_name: "Sam", last_name: "Example", given_name: "Sam Alex", email: "alex@example.com",
  phone: "+82 10 0000 0000", city: "Seoul", country: "South Korea", location: "Seoul, South Korea",
  address: "1 Example-ro, Seoul", linkedin: "https://www.linkedin.com/in/alex-example/",
  github: "https://github.com/alex-example", website: "https://alex.example.com",
  current_company: "Acme Lab", current_title: "Research Engineer", school: "Chung-Ang University",
  degree: "Master's Degree", nationality: "Vietnamese",
};

export const ENTRIES = {
  education: [
    { id: "edu-cau", school: "Chung Ang University", school_query: "Chung Ang University", degree_level: "Master's degree",
      field: "Computer Science", start: "2026-09", end: "present" },
    { id: "edu-hust", school: "Hanoi University of Science and Technology", school_query: "Hanoi University of Science and Technology",
      degree_level: "Bachelor's degree", field: "Computer Science", start: "2022-10", end: "2026-03" },
  ],
  work: [{ id: "job-a", company: "Acme Lab", title: "Team Leader", start: "2024-08", end: "present", description: "- Built models" }],
  internship: [], project: [], language: [{ id: "lang-english", language: "English", proficiency_candidates: ["Professional working", "B2"] }],
};

export function chromiumPath() {
  if (process.env.CHROMIUM_PATH) return process.env.CHROMIUM_PATH;
  const cache = process.platform === "darwin" ? join(homedir(), "Library/Caches/ms-playwright") : join(homedir(), ".cache/ms-playwright");
  const dirs = existsSync(cache) ? readdirSync(cache).filter((d) => /^chromium-\d+$/.test(d)).sort().reverse() : [];
  for (const dir of dirs) {
    for (const candidate of [
      "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
      "chrome-mac/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
      "chrome-linux/chrome", "chrome-linux64/chrome",
    ]) {
      const path = join(cache, dir, candidate);
      if (existsSync(path)) return path;
    }
  }
  throw new Error("Chromium not found: set CHROMIUM_PATH or run `npx playwright install chromium`");
}

/** Serves fixtures/ and a mock /browser API that checks the token and records every request. */
export async function startServer() {
  const requests = [];
  const audit = [];
  const saved = new Map();
  const bodies = [];
  const server = createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    requests.push(url.pathname);
    if (url.pathname.startsWith("/fixtures/")) {
      const file = join(ROOT, url.pathname);
      if (!existsSync(file)) return res.writeHead(404).end();
      return res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }).end(readFileSync(file));
    }
    if (/^\/resume\/[^/]+\/apply\/?$/.test(url.pathname)) {
      return res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }).end(readFileSync(join(ROOT, "fixtures/tiktok.html")));
    }
    if (url.pathname.startsWith("/api/v1/job/posts/")) {
      return json(res, 200, { data: { job_post_detail: { id: url.pathname.split("/").at(-1), title: "Engineer",
        city_info: { en_name: "Ho Chi Minh City" } } } });
    }
    if (url.pathname === "/frame") {
      return res.writeHead(200, { "Content-Type": "text/html" }).end('<form><label for="x">Email</label><input id="x" type="email"></form>');
    }
    if (!url.pathname.startsWith("/browser/")) return res.writeHead(404).end();
    if (req.headers.authorization !== `Bearer ${TOKEN}`) return json(res, 401, { detail: "pair first" });
    if (url.pathname === "/browser/ping") return json(res, 200, { ok: true, profile: true });
    if (url.pathname === "/browser/profile-values") {
      const keys = (url.searchParams.get("keys") || "").split(",");
      return json(res, 200, { values: Object.fromEntries(keys.filter((k) => k in VALUES).map((k) => [k, VALUES[k]])) });
    }
    if (url.pathname === "/browser/answers" || url.pathname === "/browser/answers/save") {
      let body = "";
      req.on("data", (chunk) => { body += chunk; });
      req.on("end", () => {
        const data = JSON.parse(body);
        bodies.push({ path: url.pathname, data });
        if (url.pathname.endsWith("/save")) {
          const scope = JSON.stringify([data.url, data.job.posting_id || data.job.title, data.question.question, data.question.options.slice().sort()]);
          saved.set(scope, data.answer);
          return json(res, 200, { saved: true, applicable: true });
        }
        const answers = data.questions.map((q) => {
          const scope = JSON.stringify([data.url, data.job.posting_id || data.job.title, q.question, q.options.slice().sort()]);
          if (saved.has(scope)) return { ref: q.ref, answer: saved.get(scope), kind: "saved", reason: "confirmed" };
          const answer = /right to work/i.test(q.question) && data.job.city === "Ho Chi Minh City" ? ["Yes"]
            : /sponsorship/i.test(q.question) && data.job.city === "Ho Chi Minh City" ? ["No"]
            : /areas interest/i.test(q.question) ? ["Research", "Engineering"] : /job post gave me/i.test(q.question) ? ["Agree"] : [];
          return { ref: q.ref, answer, kind: answer.length ? /areas interest|job post gave me/i.test(q.question) ? "guess" : "fact" : "none", reason: answer.length ? "fixture" : "evidence_missing" };
        });
        json(res, 200, { answers });
      });
      return;
    }
    if (url.pathname === "/browser/profile-entries") return json(res, 200, ENTRIES);
    if (url.pathname === "/browser/documents") {
      const sha256 = createHash("sha256").update(PDF).digest("hex");
      return json(res, 200, { documents: [
        { id: "master", title: "Master CV", company: "", url: "", sha256 },
        { id: "gamma-ai--ml-engineer/20261207-120000", title: "Machine Learning Engineer", company: "Gamma AI", url: "", sha256 },
      ] });
    }
    if (url.pathname === "/browser/document") {
      return res.writeHead(200, {
        "Content-Type": "application/pdf", "X-Aya-Filename": "Alex_Example_CV.pdf",
        "X-Aya-Sha256": createHash("sha256").update(PDF).digest("hex"),
      }).end(PDF);
    }
    if (url.pathname === "/browser/audit" && req.method === "POST") {
      let body = "";
      req.on("data", (chunk) => (body += chunk));
      req.on("end", () => {
        audit.push(...JSON.parse(body).events);
        json(res, 200, { recorded: 1 });
      });
      return;
    }
    json(res, 404, { detail: "unknown" });
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => { server.off("error", reject); resolve(); });
  });
  const port = server.address().port;
  return { server, port, base: `http://127.0.0.1:${port}`, requests, audit, bodies };
}

function json(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(body));
}

/** Tests may access fixture/backend loopback origins only; block all external page traffic. */
export async function blockExternal(target, base = "") {
  await target.route("**/*", (route) => {
    const url = new URL(route.request().url());
    const local = ["127.0.0.1", "localhost"].includes(url.hostname)
      && (!base || url.port === new URL(base).port);
    return local || ["chrome-extension:", "data:", "about:"].includes(url.protocol) ? route.continue() : route.abort();
  });
}
