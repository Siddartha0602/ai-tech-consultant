import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PORT = Number(process.env.PORT ?? 8002);
const HTML_PATH = path.resolve(__dirname, "../public/index.html");
const KB_URL = process.env.KNOWLEDGE_BRAIN_URL ?? "http://localhost:8001";

function sendJson(res: http.ServerResponse, status: number, payload: unknown): void {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*"
  });
  res.end(JSON.stringify(payload, null, 2));
}

const server = http.createServer(async (req, res) => {
  const url = req.url ?? "/";

  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type"
    });
    res.end();
    return;
  }

  if (req.method === "GET" && (url === "/" || url === "/index.html")) {
    try {
      const html = fs.readFileSync(HTML_PATH, "utf-8");
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(html);
    } catch {
      res.writeHead(500, { "Content-Type": "text/plain" });
      res.end("Missing public/index.html");
    }
    return;
  }

  if (req.method === "POST" && url === "/api/draft") {
    let rawBody = "";
    req.on("data", (chunk) => {
      rawBody += chunk;
    });
    req.on("end", async () => {
      try {
        const parsed = JSON.parse(rawBody) as {
          senderName?: string;
          from?: string;
          subject?: string;
          body?: string;
        };
        const question = `${parsed.subject ?? ""} ${parsed.body ?? ""}`.trim();
        const kbResp = await fetch(`${KB_URL}/ask`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question })
        });
        const kbData = (await kbResp.json()) as {
          answered?: boolean;
          answer?: string;
          citations?: unknown[];
          escalation_task_id?: string | null;
        };
        const name = parsed.senderName ?? "Client";
        const draft = kbData.answered
          ? `Hi ${name},\n\n${kbData.answer ?? ""}`
          : `Hi ${name},\n\nThanks for reaching out about "${parsed.subject ?? "your request"}". Our team is reviewing this and will follow up shortly.`;

        sendJson(res, 200, {
          from: parsed.from ?? "client@example.com",
          draft,
          canAutoSend: false,
          citations: kbData.citations ?? [],
          escalationTaskId: kbData.escalation_task_id ?? null
        });
      } catch (err) {
        sendJson(res, 500, {
          error: err instanceof Error ? err.message : String(err)
        });
      }
    });
    return;
  }

  sendJson(res, 404, { error: "Not found" });
});

server.listen(PORT, () => {
  console.log(`AI Tech Consultant Web Dashboard running at http://localhost:${PORT}`);
});