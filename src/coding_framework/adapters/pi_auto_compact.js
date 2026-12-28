const DEFAULT_IDLE_THRESHOLD = 1500;
const DEFAULT_TURN_THRESHOLD = 1900;

const MESSAGE_LIMIT_ERROR_RE =
  /conversation\s+has\s+\d+\s+messages|messages;\s*the\s+maximum\s+is\s+\d+|too\s+many\s+messages/i;

const COMPACT_INSTRUCTIONS =
  "Preserve active objectives, decisions, file paths, verification status, and unresolved work concisely so the session stays under provider message limits.";

const RESUME_MESSAGE =
  "Conversation was auto-compacted to stay under the provider message limit. Continue the previous task.";

function parsePositiveInt(value, fallback) {
  if (value === undefined || value === null) {
    return fallback;
  }
  const trimmed = String(value).trim();
  if (!/^\d+$/.test(trimmed)) {
    return fallback;
  }
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : fallback;
}

export function resolveThresholds(env = typeof process !== "undefined" ? process.env : undefined) {
  const idleThreshold = parsePositiveInt(env?.CFW_PI_COMPACT_MESSAGES, DEFAULT_IDLE_THRESHOLD);
  const emergencyThreshold = parsePositiveInt(
    env?.CFW_PI_COMPACT_EMERGENCY_MESSAGES,
    DEFAULT_TURN_THRESHOLD,
  );
  const turnThreshold = Math.max(idleThreshold, emergencyThreshold);
  return { idleThreshold, turnThreshold };
}

export function activeMessageCount(ctx) {
  const sessionManager = ctx?.sessionManager;
  if (!sessionManager) {
    return 0;
  }
  for (const method of ["buildSessionProjection", "buildSessionContext"]) {
    if (typeof sessionManager[method] !== "function") {
      continue;
    }
    try {
      const count = sessionManager[method]()?.messages?.length;
      if (Number.isFinite(count) && count >= 0) {
        return count;
      }
    } catch {}
  }
  return 0;
}

export function isMessageLimitError(messages) {
  if (!Array.isArray(messages)) {
    return false;
  }
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    if (msg?.role === "assistant") {
      return (
        msg.stopReason === "error" &&
        typeof msg.errorMessage === "string" &&
        MESSAGE_LIMIT_ERROR_RE.test(msg.errorMessage)
      );
    }
  }
  return false;
}

function hasPendingMessages(ctx) {
  try {
    return Boolean(ctx?.hasPendingMessages?.());
  } catch {
    return false;
  }
}

function notify(ctx, message, level) {
  if (ctx?.hasUI && typeof ctx?.ui?.notify === "function") {
    try {
      ctx.ui.notify(message, level);
    } catch {}
  }
}

export default function piAutoCompact(pi) {
  const { idleThreshold, turnThreshold } = resolveThresholds();
  let compacting = false;
  let lastAttemptedLeafId = undefined;
  let pendingMessageLimitError = false;

  const resetState = () => {
    compacting = false;
    lastAttemptedLeafId = undefined;
    pendingMessageLimitError = false;
  };

  function triggerCompact(ctx, { reason: _reason, resumeAfter }) {
    if (compacting || typeof ctx?.compact !== "function") {
      return false;
    }

    let leafId = null;
    try {
      leafId = ctx?.sessionManager?.getLeafId?.() ?? null;
    } catch {
      leafId = null;
    }

    if (leafId !== null && leafId === lastAttemptedLeafId) {
      return false;
    }

    compacting = true;
    lastAttemptedLeafId = leafId;
    notify(ctx, "Auto-compacting Pi session to stay under provider message limit...", "info");

    try {
      ctx.compact({
        customInstructions: COMPACT_INSTRUCTIONS,
        onComplete: () => {
          compacting = false;
          if (resumeAfter) {
            try {
              pi.sendUserMessage(RESUME_MESSAGE, { deliverAs: "followUp" });
            } catch {}
          }
        },
        onError: (error) => {
          compacting = false;
          const detail = error instanceof Error ? error.message : String(error);
          notify(ctx, `Auto-compaction failed: ${detail}`, "warning");
        },
      });
    } catch {
      compacting = false;
      return false;
    }

    return true;
  }

  pi.on("session_start", resetState);
  pi.on("session_tree", resetState);
  pi.on("session_shutdown", resetState);

  pi.on("turn_end", (event, ctx) => {
    if (
      event?.outcome !== "aborted" &&
      event?.outcome !== "error" &&
      event?.message?.stopReason !== "aborted" &&
      event?.message?.stopReason !== "error" &&
      Array.isArray(event?.toolResults) &&
      event.toolResults.length > 0 &&
      activeMessageCount(ctx) >= turnThreshold
    ) {
      triggerCompact(ctx, { reason: "turn_threshold", resumeAfter: true });
    }
  });

  pi.on("agent_end", (event) => {
    pendingMessageLimitError = isMessageLimitError(event?.messages);
  });

  pi.on("agent_settled", (event, ctx) => {
    const limitError = pendingMessageLimitError;
    pendingMessageLimitError = false;

    if (limitError) {
      triggerCompact(ctx, { reason: "message_limit_error", resumeAfter: false });
    } else if (
      event?.aborted !== true &&
      !hasPendingMessages(ctx) &&
      activeMessageCount(ctx) >= idleThreshold
    ) {
      triggerCompact(ctx, { reason: "idle_threshold", resumeAfter: false });
    }
  });
}
