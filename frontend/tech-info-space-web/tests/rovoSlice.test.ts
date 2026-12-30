import { describe, expect, it } from "vitest";
import { makeStore } from "@/store";
import {
  abortStreamingTurn,
  addPendingAction,
  addToolTrace,
  appendTokenDelta,
  failStreamingTurn,
  finishStreamingTurn,
  setMessageSources,
  startStreamingTurn,
} from "@/store/slices/rovoSlice";

describe("rovoSlice streaming state", () => {
  it("streams tokens, attaches verified citations, and finalizes message", () => {
    const store = makeStore();
    store.dispatch(
      startStreamingTurn({
        userMessage: "Explain RAG",
        tempAssistantId: "tmp-1",
      }),
    );

    expect(store.getState().rovo.isStreaming).toBe(true);
    expect(store.getState().rovo.messages).toHaveLength(2);

    store.dispatch(appendTokenDelta({ tempAssistantId: "tmp-1", delta: "RAG uses " }));
    store.dispatch(appendTokenDelta({ tempAssistantId: "tmp-1", delta: "ChromaDB." }));
    store.dispatch(
      setMessageSources({
        tempAssistantId: "tmp-1",
        citations: [
          {
            page_id: "pg-1",
            space_id: "sp-1",
            page_title: "RAG Guide",
            section_title: "Overview",
            heading_path: "RAG Guide > Overview",
            page_version: 2,
            url: "/pages/pg-1",
            score: 0.92,
          },
        ],
      }),
    );
    store.dispatch(
      finishStreamingTurn({
        tempAssistantId: "tmp-1",
        conversationId: "conv-1",
        messageId: "msg-1",
        citations: store.getState().rovo.messages[1].citations,
      }),
    );

    const state = store.getState().rovo;
    expect(state.isStreaming).toBe(false);
    expect(state.activeConversationId).toBe("conv-1");
    expect(state.messages[1].id).toBe("msg-1");
    expect(state.messages[1].content).toBe("RAG uses ChromaDB.");
    expect(state.messages[1].citations).toHaveLength(1);
  });

  it("handles abort and staged confirmation actions", () => {
    const store = makeStore();
    store.dispatch(startStreamingTurn({ userMessage: "Delete", tempAssistantId: "tmp-2" }));
    store.dispatch(
      addPendingAction({
        confirmation_id: "conf-1",
        action: "delete_page",
        page_id: "pg-2",
      }),
    );
    store.dispatch(abortStreamingTurn({ tempAssistantId: "tmp-2" }));

    expect(store.getState().rovo.isStreaming).toBe(false);
    expect(store.getState().rovo.messages[1].status).toBe("aborted");
    expect(store.getState().rovo.pendingActions).toHaveLength(1);
  });

  it("tracks step-by-step RAG pipeline logs and preserves them on finish or error", () => {
    const store = makeStore();
    store.dispatch(startStreamingTurn({ userMessage: "How does auth work?", tempAssistantId: "tmp-3" }));

    store.dispatch(addToolTrace({ tool: "hybrid_search", status: "running", detail: "How does auth work?" }));
    store.dispatch(
      addToolTrace({
        tool: "query_classification",
        status: "completed",
        detail: "intent=semantic_conceptual",
        duration_ms: 1,
      }),
    );
    store.dispatch(addToolTrace({ tool: "llm_generation", status: "running", detail: "Streaming..." }));
    store.dispatch(
      addToolTrace({
        tool: "llm_generation",
        status: "completed",
        detail: "Generated 42 chars",
        duration_ms: 210,
      }),
    );

    // Consecutive running->completed updates in place; earlier bracketed hybrid_search remains
    expect(store.getState().rovo.toolTrace).toHaveLength(3);
    expect(store.getState().rovo.messages[1].agent_trace).toHaveLength(3);
    expect(store.getState().rovo.toolTrace[2].status).toBe("completed");

    store.dispatch(failStreamingTurn({ tempAssistantId: "tmp-3", error: "CLI failed" }));
    expect(store.getState().rovo.messages[1].status).toBe("error");
    expect(store.getState().rovo.messages[1].agent_trace).toHaveLength(3);
  });
});
