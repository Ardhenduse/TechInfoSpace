import {
  clearStoredTokens,
  getStoredAccessToken,
  getStoredRefreshToken,
  setStoredTokens,
} from "@/lib/storage";
import { API_BASE_URL, apiClient } from "@/services/apiClient";
import { authService } from "@/services/authService";
import type {
  RovoAuthoringResponse,
  RovoCitation,
  RovoConversation,
  RovoConversationDetail,
  RovoDraftDocType,
  RovoEditOperation,
  RovoPendingAction,
  RovoToolTrace,
} from "@/types/rovo";

export interface StreamCallbacks {
  onAgentStatus: (agent: string, status: string) => void;
  onToolStatus: (trace: RovoToolTrace) => void;
  onSources: (citations: RovoCitation[]) => void;
  onToken: (delta: string) => void;
  onActionRequired: (action: RovoPendingAction) => void;
  onDone: (payload: {
    conversation_id: string;
    conversation_title?: string;
    message_id: string;
    citations: RovoCitation[];
  }) => void;
  onError: (message: string) => void;
}

function parseSseBlock(block: string): { event: string; data: unknown } | null {
  const lines = block.split("\n");
  let eventName = "message";
  const dataLines: string[] = [];
  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (dataLines.length === 0) return null;
  try {
    return { event: eventName, data: JSON.parse(dataLines.join("\n")) };
  } catch {
    return null;
  }
}

export const rovoService = {
  async listConversations(workspaceId?: string): Promise<RovoConversation[]> {
    const { data } = await apiClient.get<RovoConversation[]>("/rovo/conversations", {
      params: workspaceId ? { workspace_id: workspaceId } : undefined,
    });
    return data;
  },

  async getConversation(conversationId: string): Promise<RovoConversationDetail> {
    const { data } = await apiClient.get<RovoConversationDetail>(
      `/rovo/conversations/${conversationId}`,
    );
    return data;
  },

  async deleteConversation(conversationId: string): Promise<void> {
    await apiClient.delete(`/rovo/conversations/${conversationId}`);
  },

  async confirmAction(
    confirmationId: string,
    approved: boolean,
  ): Promise<{ confirmation_id: string; status: string }> {
    const { data } = await apiClient.post<{ confirmation_id: string; status: string }>(
      `/rovo/actions/${confirmationId}/confirm`,
      { approved },
    );
    return data;
  },

  async summarize(params: {
    workspace_id: string;
    page_ids?: string[];
    space_id?: string;
    focus?: string;
  }): Promise<RovoAuthoringResponse> {
    const { data } = await apiClient.post<RovoAuthoringResponse>("/rovo/summarize", params);
    return data;
  },

  async generateDraft(params: {
    workspace_id: string;
    space_id?: string;
    doc_type: RovoDraftDocType;
    title: string;
    instructions: string;
    save_as_draft?: boolean;
  }): Promise<RovoAuthoringResponse> {
    const { data } = await apiClient.post<RovoAuthoringResponse>(
      "/rovo/generate-draft",
      params,
    );
    return data;
  },

  async editAssist(params: {
    page_id: string;
    operation: RovoEditOperation;
    content_md?: string;
    custom_instruction?: string;
  }): Promise<RovoAuthoringResponse> {
    const { data } = await apiClient.post<RovoAuthoringResponse>("/rovo/edit-assist", params);
    return data;
  },

  async runWorkflow(params: {
    workspace_id: string;
    goal: string;
    space_id?: string;
    save_as_draft?: boolean;
  }): Promise<RovoAuthoringResponse> {
    const { data } = await apiClient.post<RovoAuthoringResponse>("/rovo/workflows/run", params);
    return data;
  },

  async streamChat(
    params: {
      workspace_id: string;
      message: string;
      conversation_id?: string | null;
      context_page_id?: string | null;
    },
    callbacks: StreamCallbacks,
    signal: AbortSignal,
  ): Promise<void> {
    const executeFetch = (token: string | null) =>
      fetch(`${API_BASE_URL}/rovo/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(params),
        signal,
      });

    let response = await executeFetch(getStoredAccessToken());
    if (response.status === 401) {
      const refreshToken = getStoredRefreshToken();
      if (refreshToken) {
        try {
          const refreshed = await authService.refresh(refreshToken);
          setStoredTokens(refreshed.tokens.access_token, refreshed.tokens.refresh_token);
          response = await executeFetch(refreshed.tokens.access_token);
        } catch {
          clearStoredTokens();
        }
      }
    }

    if (!response.ok || !response.body) {
      callbacks.onError(`Rovo chat request failed (${response.status})`);
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const parts = buffer.split("\n\n");
      buffer = parts.pop() ?? "";

      for (const part of parts) {
        const parsed = parseSseBlock(part);
        if (!parsed) continue;
        const payload = parsed.data as Record<string, unknown>;
        switch (parsed.event) {
          case "agent_status":
            callbacks.onAgentStatus(
              String(payload.agent ?? "Rovo"),
              String(payload.status ?? ""),
            );
            break;
          case "tool_status":
            callbacks.onToolStatus(payload as unknown as RovoToolTrace);
            break;
          case "sources":
            callbacks.onSources((payload.citations as RovoCitation[]) ?? []);
            break;
          case "token":
            callbacks.onToken(String(payload.delta ?? ""));
            break;
          case "action_confirmation_required":
            callbacks.onActionRequired(payload as unknown as RovoPendingAction);
            break;
          case "done":
            callbacks.onDone(
              payload as unknown as {
                conversation_id: string;
                conversation_title?: string;
                message_id: string;
                citations: RovoCitation[];
              },
            );
            break;
          case "error":
            callbacks.onError(String(payload.message ?? "Streaming error"));
            break;
        }
      }
    }
  },
};
