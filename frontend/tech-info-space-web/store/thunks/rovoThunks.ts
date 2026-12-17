import { createAsyncThunk } from "@reduxjs/toolkit";
import { extractApiErrorMessage } from "@/services/apiClient";
import { rovoService } from "@/services/rovoService";
import {
  abortStreamingTurn,
  addPendingAction,
  addToolTrace,
  appendTokenDelta,
  failStreamingTurn,
  finishStreamingTurn,
  setAgentStatus,
  setMessageSources,
  startStreamingTurn,
} from "@/store/slices/rovoSlice";
import type { RovoConversation, RovoConversationDetail } from "@/types/rovo";

let activeAbortController: AbortController | null = null;

export function stopRovoStreaming(): void {
  if (activeAbortController) {
    activeAbortController.abort();
    activeAbortController = null;
  }
}

export const fetchConversationsThunk = createAsyncThunk<
  RovoConversation[],
  string | undefined,
  { rejectValue: string }
>("rovo/fetchConversations", async (workspaceId, { rejectWithValue }) => {
  try {
    return await rovoService.listConversations(workspaceId);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load conversations."));
  }
});

export const loadConversationThunk = createAsyncThunk<
  RovoConversationDetail,
  string,
  { rejectValue: string }
>("rovo/loadConversation", async (conversationId, { rejectWithValue }) => {
  try {
    return await rovoService.getConversation(conversationId);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load conversation."));
  }
});

export const confirmRovoActionThunk = createAsyncThunk<
  { confirmation_id: string; status: string },
  { confirmationId: string; approved: boolean },
  { rejectValue: string }
>("rovo/confirmAction", async ({ confirmationId, approved }, { rejectWithValue }) => {
  try {
    return await rovoService.confirmAction(confirmationId, approved);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to process action."));
  }
});

export const sendRovoMessageThunk = createAsyncThunk<
  void,
  {
    workspaceId: string;
    message: string;
    conversationId?: string | null;
    contextPageId?: string | null;
  }
>("rovo/sendMessage", async (params, { dispatch }) => {
  stopRovoStreaming();
  const controller = new AbortController();
  activeAbortController = controller;
  const tempAssistantId = `assistant-tmp-${Date.now()}`;

  dispatch(
    startStreamingTurn({
      userMessage: params.message,
      tempAssistantId,
    }),
  );

  try {
    await rovoService.streamChat(
      {
        workspace_id: params.workspaceId,
        message: params.message,
        conversation_id: params.conversationId,
        context_page_id: params.contextPageId,
      },
      {
        onAgentStatus: (agent, status) => dispatch(setAgentStatus({ agent, status })),
        onToolStatus: (trace) => dispatch(addToolTrace(trace)),
        onSources: (citations) => dispatch(setMessageSources({ tempAssistantId, citations })),
        onToken: (delta) => dispatch(appendTokenDelta({ tempAssistantId, delta })),
        onActionRequired: (action) => dispatch(addPendingAction(action)),
        onDone: (payload) => {
          dispatch(
            finishStreamingTurn({
              tempAssistantId,
              conversationId: payload.conversation_id,
              messageId: payload.message_id,
              citations: payload.citations,
            }),
          );
          void dispatch(fetchConversationsThunk(params.workspaceId));
        },
        onError: (error) => dispatch(failStreamingTurn({ tempAssistantId, error })),
      },
      controller.signal,
    );
  } catch (err) {
    if (controller.signal.aborted) {
      dispatch(abortStreamingTurn({ tempAssistantId }));
    } else {
      dispatch(
        failStreamingTurn({
          tempAssistantId,
          error: extractApiErrorMessage(err, "Rovo stream interrupted."),
        }),
      );
    }
  } finally {
    if (activeAbortController === controller) {
      activeAbortController = null;
    }
  }
});
