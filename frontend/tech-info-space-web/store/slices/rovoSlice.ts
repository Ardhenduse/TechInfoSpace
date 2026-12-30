import { createSlice, type PayloadAction } from "@reduxjs/toolkit";
import {
  confirmRovoActionThunk,
  fetchConversationsThunk,
  loadConversationThunk,
} from "@/store/thunks/rovoThunks";
import type {
  RovoCitation,
  RovoConversation,
  RovoMessage,
  RovoPendingAction,
  RovoToolTrace,
} from "@/types/rovo";

export interface RovoState {
  conversations: RovoConversation[];
  activeConversationId: string | null;
  messages: RovoMessage[];
  isStreaming: boolean;
  agentStatus: string | null;
  toolTrace: RovoToolTrace[];
  pendingActions: RovoPendingAction[];
  error: string | null;
}

const initialState: RovoState = {
  conversations: [],
  activeConversationId: null,
  messages: [],
  isStreaming: false,
  agentStatus: null,
  toolTrace: [],
  pendingActions: [],
  error: null,
};

const rovoSlice = createSlice({
  name: "rovo",
  initialState,
  reducers: {
    startNewConversation(state) {
      state.activeConversationId = null;
      state.messages = [];
      state.toolTrace = [];
      state.pendingActions = [];
      state.agentStatus = null;
      state.error = null;
    },
    startStreamingTurn(
      state,
      action: PayloadAction<{ userMessage: string; tempAssistantId: string }>,
    ) {
      state.isStreaming = true;
      state.error = null;
      state.toolTrace = [];
      state.agentStatus = "RovoCoordinatorAgent: Starting...";
      state.messages.push({
        id: `user-${Date.now()}`,
        role: "user",
        content: action.payload.userMessage,
        citations: [],
        agent_trace: [],
        status: "completed",
      });
      state.messages.push({
        id: action.payload.tempAssistantId,
        role: "assistant",
        content: "",
        citations: [],
        agent_trace: [],
        status: "streaming",
      });
    },
    setAgentStatus(state, action: PayloadAction<{ agent: string; status: string }>) {
      state.agentStatus = `${action.payload.agent}: ${action.payload.status}`;
    },
    addToolTrace(state, action: PayloadAction<RovoToolTrace>) {
      const last = state.toolTrace[state.toolTrace.length - 1];
      if (
        last &&
        last.tool === action.payload.tool &&
        last.status === "running" &&
        action.payload.status !== "running"
      ) {
        state.toolTrace[state.toolTrace.length - 1] = action.payload;
      } else {
        state.toolTrace.push(action.payload);
      }
      const streamingMsg = [...state.messages]
        .reverse()
        .find((m) => m.role === "assistant" && m.status === "streaming");
      if (streamingMsg) {
        streamingMsg.agent_trace = [...state.toolTrace];
      }
    },
    setMessageSources(
      state,
      action: PayloadAction<{ tempAssistantId: string; citations: RovoCitation[] }>,
    ) {
      const msg = state.messages.find((m) => m.id === action.payload.tempAssistantId);
      if (msg) {
        msg.citations = action.payload.citations;
      }
    },
    appendTokenDelta(
      state,
      action: PayloadAction<{ tempAssistantId: string; delta: string }>,
    ) {
      const msg = state.messages.find((m) => m.id === action.payload.tempAssistantId);
      if (msg) {
        msg.content += action.payload.delta;
      }
    },
    addPendingAction(state, action: PayloadAction<RovoPendingAction>) {
      state.pendingActions.push(action.payload);
    },
    finishStreamingTurn(
      state,
      action: PayloadAction<{
        tempAssistantId: string;
        conversationId: string;
        messageId: string;
        citations: RovoCitation[];
      }>,
    ) {
      state.isStreaming = false;
      state.agentStatus = null;
      state.activeConversationId = action.payload.conversationId;
      const msg = state.messages.find((m) => m.id === action.payload.tempAssistantId);
      if (msg) {
        msg.id = action.payload.messageId;
        msg.citations = action.payload.citations;
        msg.agent_trace = [...state.toolTrace];
        msg.status = "completed";
      }
    },
    abortStreamingTurn(state, action: PayloadAction<{ tempAssistantId: string }>) {
      state.isStreaming = false;
      state.agentStatus = null;
      const msg = state.messages.find((m) => m.id === action.payload.tempAssistantId);
      if (msg && msg.status === "streaming") {
        msg.agent_trace = [...state.toolTrace];
        msg.status = "aborted";
      }
    },
    failStreamingTurn(
      state,
      action: PayloadAction<{ tempAssistantId: string; error: string }>,
    ) {
      state.isStreaming = false;
      state.agentStatus = null;
      state.error = action.payload.error;
      const msg = state.messages.find((m) => m.id === action.payload.tempAssistantId);
      if (msg) {
        msg.agent_trace = [...state.toolTrace];
        msg.status = "error";
        if (!msg.content) {
          msg.content = `Error: ${action.payload.error}`;
        }
      }
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchConversationsThunk.fulfilled, (state, action) => {
        state.conversations = action.payload;
      })
      .addCase(loadConversationThunk.fulfilled, (state, action) => {
        state.activeConversationId = action.payload.id;
        state.messages = action.payload.messages;
        state.error = null;
      })
      .addCase(confirmRovoActionThunk.fulfilled, (state, action) => {
        state.pendingActions = state.pendingActions.filter(
          (a) => a.confirmation_id !== action.payload.confirmation_id,
        );
      });
  },
});

export const {
  startNewConversation,
  startStreamingTurn,
  setAgentStatus,
  addToolTrace,
  setMessageSources,
  appendTokenDelta,
  addPendingAction,
  finishStreamingTurn,
  abortStreamingTurn,
  failStreamingTurn,
} = rovoSlice.actions;
export default rovoSlice.reducer;
