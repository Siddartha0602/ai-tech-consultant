import fs from "node:fs";
import path from "node:path";
import { z } from "zod";

const KNOWLEDGE_BRAIN_URL = process.env.KNOWLEDGE_BRAIN_URL ?? "http://localhost:8001";
const AUTO_SEND_THRESHOLD = Number(process.env.AUTO_SEND_STREAK_THRESHOLD ?? "20");

export type EmailCategory =
  | "how_to"
  | "new_project"
  | "refund"
  | "complaint"
  | "quote"
  | "follow_up";

export type HumanActionType = "sent_as_is" | "edited" | "written_from_scratch";

const CitationSchema = z.object({
  article_url: z.string(),
  title: z.string(),
  category: z.string().nullable().optional(),
  folder: z.string().nullable().optional(),
  image_refs: z.array(z.string()).optional(),
});

type BrainCitation = z.infer<typeof CitationSchema>;

const BrainAskResponseSchema = z.object({
  answered: z.boolean(),
  confidence: z.number(),
  answer: z.string(),
  citations: z.array(CitationSchema),
  escalation_task_id: z.string().nullable().optional(),
});

export const CustomerEmailSchema = z.object({
  id: z.string(),
  sender: z.string(),
  subject: z.string(),
  body: z.string(),
  category: z.enum(["how_to", "new_project", "refund", "complaint", "quote", "follow_up"]),
});

export type CustomerEmail = z.infer<typeof CustomerEmailSchema>;

export interface PolicyVersion {
  version: number;
  createdAt: string;
  notes: string;
  learnedExamples: Array<{ category: EmailCategory; finalReply: string }>;
}

export interface DraftResult {
  emailId: string;
  category: EmailCategory;
  draft: string;
  canAutoSend: boolean;
  policyVersion: number;
  citations: Array<{ article_url: string; title: string }>;
  escalationTaskId?: string | null;
}

export class InboxAgent {
  private uneditedStreakByCategory: Record<EmailCategory, number> = {
    how_to: 0,
    new_project: 0,
    refund: 0,
    complaint: 0,
    quote: 0,
    follow_up: 0,
  };

  private autoSendEnabled: Record<EmailCategory, boolean> = {
    how_to: false,
    new_project: false,
    refund: false,
    complaint: false,
    quote: false,
    follow_up: false,
  };

  private versions: PolicyVersion[] = [
    {
      version: 1,
      createdAt: new Date().toISOString(),
      notes: "Initial baseline policy",
      learnedExamples: [],
    },
  ];

  public getCurrentVersion(): PolicyVersion {
    const latest = this.versions[this.versions.length - 1];
    if (!latest) throw new Error("No policy version available");
    return latest;
  }

  public rollbackToVersion(targetVersion: number): PolicyVersion {
    const found = this.versions.find((v) => v.version === targetVersion);
    if (!found) throw new Error(`Version ${targetVersion} not found`);
    (Object.keys(this.autoSendEnabled) as EmailCategory[]).forEach((cat) => {
      this.autoSendEnabled[cat] = false;
      this.uneditedStreakByCategory[cat] = 0;
    });
    this.versions.push({
      version: this.versions.length + 1,
      createdAt: new Date().toISOString(),
      notes: `Rolled back to v${targetVersion}`,
      learnedExamples: [...found.learnedExamples],
    });
    return this.getCurrentVersion();
  }

  public async draftReply(email: CustomerEmail): Promise<DraftResult> {
    const validated = CustomerEmailSchema.parse(email);
    const res = await fetch(`${KNOWLEDGE_BRAIN_URL}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: `${validated.subject}\n${validated.body}` }),
    });

    if (!res.ok) {
      throw new Error(`Knowledge Brain request failed with status ${res.status}`);
    }

    const parsed = BrainAskResponseSchema.parse(await res.json());
    const policy = this.getCurrentVersion();
    const categoryHints = policy.learnedExamples
      .filter((ex) => ex.category === validated.category)
      .slice(-2)
      .map((ex) => ex.finalReply)
      .join("\n---\n");

    const draft = parsed.answered
      ? [
          `Hi ${validated.sender},`,
          "",
          parsed.answer,
          categoryHints ? `\nReference tone from prior approved replies:\n${categoryHints}` : "",
          "\nPlease let me know if you would like a walkthrough.",
        ]
          .filter(Boolean)
          .join("\n")
      : [
          `Hi ${validated.sender},`,
          "",
          `Thanks for writing in about "${validated.subject}". I am verifying the exact policy and setup details with our team and will follow up shortly.`,
        ].join("\n");

    const categoryAutoSend: boolean = this.autoSendEnabled[validated.category];

    return {
      emailId: validated.id,
      category: validated.category,
      draft,
      canAutoSend: categoryAutoSend && parsed.answered,
      policyVersion: policy.version,
      citations: parsed.citations.map((c: BrainCitation) => ({
        article_url: c.article_url,
        title: c.title,
      })),
      escalationTaskId: parsed.escalation_task_id ?? null,
    };
  }

  public recordHumanOutcome(
    category: EmailCategory,
    action: HumanActionType,
    finalReply: string
  ): { streak: number; autoSend: boolean; version: number } {
    const current = this.getCurrentVersion();

    if (action === "sent_as_is") {
      this.uneditedStreakByCategory[category] += 1;
      if (this.uneditedStreakByCategory[category] >= AUTO_SEND_THRESHOLD) {
        this.autoSendEnabled[category] = true;
      }
    } else {
      this.uneditedStreakByCategory[category] = 0;
      this.autoSendEnabled[category] = false;

      this.versions.push({
        version: current.version + 1,
        createdAt: new Date().toISOString(),
        notes: `Updated from ${action} in ${category}`,
        learnedExamples: [...current.learnedExamples, { category, finalReply }],
      });
    }

    return {
      streak: this.uneditedStreakByCategory[category],
      autoSend: this.autoSendEnabled[category],
      version: this.getCurrentVersion().version,
    };
  }
}

async function runCli(): Promise<void> {
  const emailPath = path.resolve(process.cwd(), "../data/emails_50.json");
  const agent = new InboxAgent();
  const sample: CustomerEmail = fs.existsSync(emailPath)
    ? (JSON.parse(fs.readFileSync(emailPath, "utf-8")) as CustomerEmail[])[0]!
    : {
        id: "em_001",
        sender: "Alex Rivera",
        subject: "How do member refunds work?",
        body: "Can I issue a refund and cancel a member subscription?",
        category: "refund",
      };

  try {
    const draft = await agent.draftReply(sample);
    console.log(JSON.stringify(draft, null, 2));
  } catch (err) {
    console.error("InboxAgent run error:", (err as Error).message);
  }
}

runCli();