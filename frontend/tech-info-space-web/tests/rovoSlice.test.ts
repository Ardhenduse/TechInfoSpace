import { describe, expect, it } from "vitest";
import { makeStore } from "@/store";
import {
  abortStreamingTurn,
  addPendingAction,
  appendTokenDelta,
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
});
