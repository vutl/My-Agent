import { memo, useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";

import { AgentTracePanel } from "../components/agent/AgentTracePanel";
import { AyaStage } from "../components/avatar/AyaStage";
import { ChatWindow } from "../components/chat/ChatWindow";
import { Composer, type AgentReasoningMode } from "../components/chat/Composer";
import { OPEN_REPORT_EVENT, ReportPanel, openReport } from "../components/report/ReportPanel";
import {
  deleteConversation,
  getAgentDebugTrace,
  getHealth,
  getTask,
  listConversations,
  listMessages,
  listTasks,
} from "../lib/api";
import { streamAgent } from "../lib/sse";
import { speech } from "../lib/speech";
import { followTask } from "../lib/taskFollow";
import {
  TASK_UPDATED_EVENT,
  isTerminal,
  lastSeq,
  messageIndexForTask,
  normalizeTask,
  normalizeTaskEvent,
  openAsk,
  publishTask,
  withTask,
  withTaskEvent,
  type TaskUpdatedDetail,
} from "../lib/tasks";
import type {
  AvatarState,
  ChatMessage,
  ToolCallCard,
  AgentDebugTraceResponse,
  Conversation,
  HealthDependency,
  HealthResponse,
  Citation,
  RetrievedDocument,
  StoredMessage,
  Task,
  TraceEvent,
} from "../lib/types";

interface ChatPageProps {
  model: string;
  // Sidebar element the conversation history renders into.
  historySlot?: HTMLElement | null;
  // Aya's stage hidden or shown; owned by the app shell (top bar toggle).
  stageCollapsed: boolean;
  onStageCollapsedChange: (collapsed: boolean) => void;
  onOpenChat?: () => void;
}


const AGENT_REASONING_STORAGE_KEY = "aya.agent_reasoning";
const ACTIVE_CONVERSATION_STORAGE_KEY = "aya.active_conversation";
const NEW_CONVERSATION_STORAGE_VALUE = "__new__";
const DEBUG_TRACE_STORAGE_KEY = "aya.debug_trace";

function loadAgentReasoningMode(): AgentReasoningMode {
  const stored = localStorage.getItem(AGENT_REASONING_STORAGE_KEY);
  if (stored === "auto" || stored === "fast" || stored === "smart") {
    return stored;
  }
  return "auto";
}

function loadDebugTraceEnabled(): boolean {
  return localStorage.getItem(DEBUG_TRACE_STORAGE_KEY) === "true";
}

export function ChatPage({ model, historySlot, onOpenChat, stageCollapsed, onStageCollapsedChange }: ChatPageProps) {
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [reportPanel, setReportPanel] = useState<{ open: boolean; taskId: string | null }>({ open: false, taskId: null });

  // Report cards in the chat (and the history sidebar) open a report in the side panel.
  useEffect(() => {
    function onOpenReport(event: Event) {
      const detail = (event as CustomEvent<{ taskId: string | null }>).detail;
      setReportPanel({ open: true, taskId: detail?.taskId ?? null });
    }
    window.addEventListener(OPEN_REPORT_EVENT, onOpenReport);
    return () => window.removeEventListener(OPEN_REPORT_EVENT, onOpenReport);
  }, []);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState("checking backend");
  const [historyError, setHistoryError] = useState("");
  const [traceEvents, setTraceEvents] = useState<TraceEvent[]>([]);
  const [streamDeltaCount, setStreamDeltaCount] = useState(0);
  const [isStreaming, setIsStreaming] = useState(false);
  const [avatarState, setAvatarState] = useState<AvatarState>("idle");
  const [speechSpeaking, setSpeechSpeaking] = useState(speech.speaking);
  const pendingQuestion = useMemo(() => openAsk(messages), [messages]);
  // While a question of Aya's is open she waits for the answer.
  const stageState: AvatarState = speechSpeaking
    ? "talking"
    : pendingQuestion && !isStreaming
      ? "waiting"
      : avatarState;
  // What Aya is doing right now, shown in her speech bubble.
  const [activity, setActivity] = useState("");
  const [isLoadingConversation, setIsLoadingConversation] = useState(true);
  const [agentReasoning, setAgentReasoning] = useState<AgentReasoningMode>(() => loadAgentReasoningMode());
  const [debugTrace, setDebugTrace] = useState(() => loadDebugTraceEnabled());
  const [debugTraceAvailable, setDebugTraceAvailable] = useState(false);
  const [debugTracePayload, setDebugTracePayload] = useState<AgentDebugTraceResponse | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollToTaskRef = useRef<string | null>(null);
  const currentSourcesRef = useRef<RetrievedDocument[]>([]);
  const currentCitationsRef = useRef<Citation[]>([]);
  const deltaCountRef = useRef(0);
  const debugOutputRef = useRef("");
  const mountedRef = useRef(true);
  const conversationLoadVersionRef = useRef(0);
  const idleStatusRef = useRef("backend online · 9router unverified");

  useEffect(() => speech.subscribe((event) => {
    setSpeechSpeaking(speech.speaking);
    // With voice, the end-of-answer reaction waits until the answer has been
    // spoken to its end (run.completed holds "talking" meanwhile).
    if (event.type === "drained") setAvatarState("happy");
    // Voice cut short: do not stay stuck in "talking".
    if (event.type === "stopped") setAvatarState((current) => (current === "talking" ? "happy" : current));
  }), []);

  useEffect(() => {
    // Back to idle a moment after the end-of-answer reaction.
    if (isStreaming || speechSpeaking || (avatarState !== "happy" && avatarState !== "confused")) return;
    const timer = window.setTimeout(() => setAvatarState("idle"), 2600);
    return () => window.clearTimeout(timer);
  }, [isStreaming, speechSpeaking, avatarState]);

  useEffect(() => {
    mountedRef.current = true;
    let cancelled = false;

    async function loadInitialState() {
      const [healthResult, conversationResult] = await Promise.allSettled([
        getHealth(),
        listConversations(),
      ]);
      if (cancelled) return;

      if (healthResult.status === "fulfilled") {
        const nextStatus = describeHealth(healthResult.value);
        const traceAvailable = Boolean(healthResult.value.agent_debug_trace?.enabled);
        setDebugTraceAvailable(traceAvailable);
        if (!traceAvailable) setDebugTrace(false);
        idleStatusRef.current = nextStatus;
        setStatus(nextStatus);
      } else {
        setStatus(errorMessage(healthResult.reason, "backend offline"));
      }

      if (conversationResult.status === "rejected") {
        setHistoryError(errorMessage(conversationResult.reason, "Không tải được lịch sử chat"));
        setIsLoadingConversation(false);
        return;
      }

      const available = conversationResult.value;
      setConversations(available);
      const savedId = localStorage.getItem(ACTIVE_CONVERSATION_STORAGE_KEY);
      const selected = savedId === NEW_CONVERSATION_STORAGE_VALUE
        ? undefined
        : available.find((conversation) => conversation.id === savedId) ?? available[0];
      if (!selected) {
        setIsLoadingConversation(false);
        return;
      }

      setConversationId(selected.id);
      localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, selected.id);
      try {
        const storedMessages = await listMessages(selected.id);
        if (cancelled) return;
        const plain = storedMessages.map(toChatMessage);
        setMessages(plain);
        // Task cards attach afterwards: a slow /tasks never holds back the chat.
        void withOpenTasks(selected.id, plain).then((loaded) => {
          if (!cancelled && loaded !== plain) setMessages(loaded);
        });
      } catch (error) {
        if (cancelled) return;
        setHistoryError(errorMessage(error, "Không tải được tin nhắn"));
      } finally {
        if (!cancelled) setIsLoadingConversation(false);
      }
    }

    void loadInitialState();
    return () => {
      cancelled = true;
      mountedRef.current = false;
      conversationLoadVersionRef.current += 1;
      abortRef.current?.abort();
      speech.stop();
    };
    // Initial hydration is intentionally run once. Later model changes should not overwrite run errors.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function pushTraceEvent(event: TraceEvent) {
    if (mountedRef.current) setTraceEvents((current) => [...current, event]);
  }

  // A reminder fired: Aya reacts, and the open chat shows the reminder message
  // the backend just added to it.
  useEffect(() => {
    function onNotification(event: Event) {
      const detail = (event as CustomEvent<{ conversation_id?: string | null }>).detail;
      if (!isStreaming) {
        setAvatarState("happy");
        window.setTimeout(() => mountedRef.current && setAvatarState("idle"), 4000);
      }
      if (detail?.conversation_id && detail.conversation_id === conversationId && !isStreaming) {
        void listMessages(conversationId)
          .then((stored) => mountedRef.current && setMessages(stored.map(toChatMessage)))
          .catch(() => undefined);
      }
    }
    window.addEventListener("aya:notification", onNotification);
    return () => window.removeEventListener("aya:notification", onNotification);
  }, [conversationId, isStreaming]);

  // Keep the card of an unfinished task live, also after its turn ended or when
  // the conversation was reopened: follow its stream, or poll when there is none.
  const messagesRef = useRef(messages);
  messagesRef.current = messages;
  const followId = useMemo(() => {
    if (isStreaming) return null;
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const task = messages[index].task;
      if (task && !isTerminal(task.status)) return task.id;
    }
    return null;
  }, [messages, isStreaming]);

  useEffect(() => {
    if (!followId) return;
    const controller = new AbortController();
    void followTask(followId, controller.signal, {
      onTask: (task) => {
        if (!mountedRef.current) return;
        setMessages((current) => current.map((message) => (message.task?.id === task.id ? withTask(message, task) : message)));
        publishTask(task, "chat");
      },
      onEvent: (event) => {
        if (!mountedRef.current) return;
        setMessages((current) => current.map((message) => (message.task?.id === event.task_id ? withTaskEvent(message, event) : message)));
      },
      afterSeq: () => lastSeq(messagesRef.current.find((message) => message.task?.id === followId)?.taskEvents),
    });
    return () => controller.abort();
  }, [followId]);

  // Pause / resume / cancel from a task card (or anywhere else) update the chat.
  useEffect(() => {
    function onTaskUpdated(event: Event) {
      const detail = (event as CustomEvent<TaskUpdatedDetail>).detail;
      if (!detail?.task || detail.source === "chat") return;
      const { task } = detail;
      setMessages((current) => current.map((message) => (message.task?.id === task.id ? withTask(message, task) : message)));
    }
    window.addEventListener(TASK_UPDATED_EVENT, onTaskUpdated);
    return () => window.removeEventListener(TASK_UPDATED_EVENT, onTaskUpdated);
  }, []);

  function scrollToTaskCard(taskId: string): boolean {
    const card = document.querySelector<HTMLElement>(`[data-task-id="${CSS.escape(taskId)}"]`);
    if (!card) return false;
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.add("task-card--flash");
    window.setTimeout(() => card.classList.remove("task-card--flash"), 1600);
    return true;
  }

  // A task picked on Aya's stage: its card when it is in the open conversation,
  // otherwise the conversation it belongs to (the card is scrolled to once loaded).
  function openTask(task: Task) {
    onOpenChat?.();
    if (task.conversation_id === conversationId || !task.conversation_id) {
      scrollToTaskCard(task.id);
      return;
    }
    scrollToTaskRef.current = task.id;
    void loadConversationHistory(task.conversation_id);
  }

  useEffect(() => {
    const taskId = scrollToTaskRef.current;
    if (!taskId || isLoadingConversation) return;
    if (scrollToTaskCard(taskId)) scrollToTaskRef.current = null;
  });

  const sendRef = useRef(sendMessage);
  sendRef.current = sendMessage;
  const answerQuestion = useCallback((answer: string) => void sendRef.current(answer), []);

  async function loadConversationHistory(selectedId: string) {
    onOpenChat?.();
    if (isStreaming || isLoadingConversation || selectedId === conversationId) return;
    speech.stop();
    const loadVersion = conversationLoadVersionRef.current + 1;
    conversationLoadVersionRef.current = loadVersion;
    setConversationId(selectedId);
    setMessages([]);
    setTraceEvents([]);
    setDebugTracePayload(null);
    setStreamDeltaCount(0);
    setHistoryError("");
    setIsLoadingConversation(true);
    localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, selectedId);

    try {
      const storedMessages = await listMessages(selectedId);
      if (!mountedRef.current || conversationLoadVersionRef.current !== loadVersion) return;
      const plain = storedMessages.map(toChatMessage);
      setMessages(plain);
      void withOpenTasks(selectedId, plain).then((loaded) => {
        if (loaded !== plain && mountedRef.current && conversationLoadVersionRef.current === loadVersion) {
          setMessages(loaded);
        }
      });
    } catch (error) {
      if (!mountedRef.current || conversationLoadVersionRef.current !== loadVersion) return;
      setHistoryError(errorMessage(error, "Không tải được tin nhắn"));
    } finally {
      if (mountedRef.current && conversationLoadVersionRef.current === loadVersion) {
        setIsLoadingConversation(false);
      }
    }
  }

  function startNewConversation() {
    onOpenChat?.();
    if (isStreaming || isLoadingConversation) return;
    speech.stop();
    conversationLoadVersionRef.current += 1;
    setConversationId(null);
    setMessages([]);
    setInput("");
    setTraceEvents([]);
    setDebugTracePayload(null);
    setStreamDeltaCount(0);
    setHistoryError("");
    setIsLoadingConversation(false);
    localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, NEW_CONVERSATION_STORAGE_VALUE);
  }

  async function removeConversation(id: string, title: string) {
    if (!window.confirm(`Xóa “${title || "New chat"}”? Tin nhắn và những gì Aya ghi nhớ từ cuộc này sẽ mất, không hoàn tác được.`)) {
      return;
    }
    try {
      await deleteConversation(id);
    } catch (error) {
      setHistoryError(errorMessage(error, "Không xóa được cuộc trò chuyện"));
      return;
    }
    setConversations((current) => current.filter((item) => item.id !== id));
    if (id === conversationId) startNewConversation();
    void refreshConversationList();
  }

  async function refreshConversationList() {
    try {
      const available = await listConversations();
      if (mountedRef.current) setConversations(available);
    } catch (error) {
      if (mountedRef.current) {
        setHistoryError(errorMessage(error, "Không refresh được lịch sử chat"));
      }
    }
  }

  function cancelStream() {
    speech.stop();
    if (!abortRef.current || abortRef.current.signal.aborted) return;
    setStatus("đang dừng phản hồi");
    abortRef.current.abort();
  }

  // `answer` sends an option of an open question without going through the composer.
  async function sendMessage(answer?: string) {
    const content = (answer ?? input).trim();
    if (!content || isStreaming || isLoadingConversation) return;
    speech.stop();
    if (speech.settings.enabled) speech.resume();

    const controller = new AbortController();
    abortRef.current = controller;

    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content,
    };
    const assistantId = crypto.randomUUID();
    const assistantMessage: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      model,
      pending: true,
    };

    if (answer === undefined) setInput("");
    setIsStreaming(true);
    setAvatarState("thinking");
    setStatus("streaming");
    setTraceEvents([]);
    setDebugTracePayload(null);
    setStreamDeltaCount(0);
    deltaCountRef.current = 0;
    debugOutputRef.current = "";
    currentSourcesRef.current = [];
    currentCitationsRef.current = [];
    // Whatever the user sends next answers the question that was open.
    setMessages((current) => [
      ...current.map((message) =>
        message.ask && !message.ask.answered ? { ...message, ask: { ...message.ask, answered: content } } : message
      ),
      userMessage,
      assistantMessage,
    ]);

    let activeConversationId = conversationId;
    let activeRunId: string | null = null;
    try {
      let receivedDelta = false;
      let streamError = "";
      let runCompleted = false;
      let askOpen = false;
      const stream = streamAgent({
        conversationId,
        task: content,
        mode: "auto",
        model,
        temperature: 0.2,
        collectionId: null,
        retrievalMode: "auto",
        agentReasoning,
        debugTrace,
        signal: controller.signal,
      });

      for await (const event of stream) {
        if (controller.signal.aborted) break;
        if (event.event !== "message.delta") {
          pushTraceEvent({
            event: event.event,
            data: event.data,
            timestamp: new Date().toLocaleTimeString(),
            at: Date.now(),
          });
        }

        if (event.event === "run.started") {
          activeRunId = event.data.run_id;
          activeConversationId = event.data.conversation_id;
          setConversationId(activeConversationId);
          localStorage.setItem(ACTIVE_CONVERSATION_STORAGE_KEY, activeConversationId);
        }

        if (event.event === "message.delta") {
          speech.push(assistantId, event.data.delta);
          if (!receivedDelta) {
            setAvatarState("talking");
            setActivity("");
          }
          receivedDelta = true;
          deltaCountRef.current += 1;
          debugOutputRef.current += event.data.delta;
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId
                ? { ...message, content: message.content + event.data.delta }
                : message
            )
          );
          if (deltaCountRef.current % 12 === 0) {
            setStreamDeltaCount(deltaCountRef.current);
          }
        }

        if (
          event.event === "tool.call.pending" ||
          event.event === "tool.call.started" ||
          event.event === "tool.call.approval_required" ||
          event.event === "tool.call.completed"
        ) {
          const data = event.data;
          const status: ToolCallCard["status"] =
            event.event === "tool.call.started" || event.event === "tool.call.pending"
              ? "running"
              : event.event === "tool.call.approval_required"
                ? "waiting"
                : data.declined
                  ? "declined"
                  : data.ok
                    ? "done"
                    : "failed";
          const card: ToolCallCard = {
            callId: data.call_id,
            runId: data.run_id,
            name: data.name,
            // A pending card (the model just started the call) has a name but no
            // arguments yet; tool.call.started fills them in.
            label: data.label ?? data.name,
            arguments: data.arguments,
            status,
            summary: data.summary,
            sources: data.sources,
            ms: data.ms,
            taskId: data.task_id,
            stepId: data.step_id,
          };
          setMessages((current) =>
            current.map((message) => {
              if (message.id !== assistantId) return message;
              const calls = message.toolCalls ?? [];
              const known = calls.some((item) => item.callId === card.callId);
              return {
                ...message,
                toolCalls: known
                  ? calls.map((item) => (item.callId === card.callId
                    ? { ...item, ...card, arguments: card.arguments ?? item.arguments, summary: card.summary ?? item.summary }
                    : item))
                  : [...calls, card],
              };
            })
          );
          if (event.event === "tool.call.started" || event.event === "tool.call.pending") {
            setActivity(`${data.label || data.name}…`);
          } else if (event.event === "tool.call.approval_required") {
            setStatus("Aya đang chờ cậu cho phép một thao tác");
            setActivity(`Cậu cho phép “${data.label}” không?`);
            setAvatarState("waiting");
          } else if (event.event === "tool.call.completed") {
            setStatus("streaming");
            setActivity(data.summary || "");
            if (!data.ok && !data.declined) setAvatarState("confused");
            if (data.ok && /reminder/.test(data.name)) window.dispatchEvent(new Event("aya:reminders-changed"));
          }
        }

        if (event.event === "avatar.state") {
          setAvatarState(event.data.state);
        }

        if (event.event === "task.created" || event.event === "task.updated") {
          const task = normalizeTask(event.data?.task);
          if (task) {
            setMessages((current) =>
              current.map((message) => (message.id === assistantId ? withTask(message, task) : message))
            );
            publishTask(task, "chat");
          }
        }

        if (event.event === "task.event") {
          const taskEvent = normalizeTaskEvent(event.data);
          if (taskEvent) {
            setMessages((current) =>
              current.map((message) => (message.id === assistantId ? withTaskEvent(message, taskEvent) : message))
            );
          }
        }

        if (event.event === "ask.user" && typeof event.data?.question === "string" && event.data.question) {
          const options = Array.isArray(event.data.options)
            ? event.data.options.filter((item): item is string => typeof item === "string" && item !== "")
            : [];
          askOpen = true;
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId
                ? {
                    ...message,
                    ask: {
                      question: event.data.question,
                      options,
                      reason: event.data.reason,
                      taskId: event.data.task_id,
                    },
                  }
                : message
            )
          );
          setActivity("");
          setAvatarState("waiting");
        }

        if (event.event === "answer.citations") {
          // A later event (full-document re-answer) replaces the earlier mapping.
          currentCitationsRef.current = event.data.citations;
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId ? { ...message, citations: event.data.citations } : message
            )
          );
        }

        if (event.event === "message.reset") {
          speech.reset(assistantId);
          // The backend replaced an already-shown opening with a validated
          // answer; drop it so unverified text never sits beside the result.
          debugOutputRef.current = "";
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId ? { ...message, content: "" } : message
            )
          );
          setStatus(
            event.data.reason === "full_document"
              ? "Aya đang đọc toàn văn paper để trả lời kỹ hơn~"
              : "đã thay bằng câu trả lời đã kiểm chứng"
          );
        }

        if (event.event === "timing" && event.data.stage === "first_validated_token") {
          const streamingMode = String(event.data.streaming_mode || "");
          if (event.data.direct_canonical_table) {
            setStatus("đang hiển thị bảng đã kiểm chứng");
          } else if (streamingMode === "buffered_validation") {
            setStatus("đang hiển thị câu trả lời đã kiểm chứng");
          } else if (streamingMode === "validated_blocks") {
            setStatus("đang stream từng phần đã kiểm chứng");
          } else if (streamingMode === "validated_paper_sections") {
            setStatus("đang stream từng paper đã kiểm chứng");
          } else if (streamingMode === "number_free_prefix") {
            setStatus("đang viết; số liệu sẽ hiện sau khi đối chiếu tài liệu");
          }
        }

        if (event.event === "evidence.paper.ready") {
          setStatus("đã chuẩn bị evidence theo paper");
        }

        if (event.event === "retrieval.completed") {
          currentSourcesRef.current = event.data.documents;
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId ? { ...message, sources: event.data.documents } : message
            )
          );
        }

        if (event.event === "run.failed") {
          speech.stop();
          setAvatarState("confused");
          streamError = event.data.error || "Agent run failed";
          setStatus(`failed · ${streamError}`);
        }

        if (event.event === "run.completed") {
          // Without voice the reaction plays now; with voice, when it drains.
          if (!askOpen) setAvatarState(speech.busy ? "talking" : "happy");
          runCompleted = true;
        }
      }

      if (!mountedRef.current) return;
      if (runCompleted && !streamError && !controller.signal.aborted) speech.finish(assistantId);
      else speech.stop();
      setStreamDeltaCount(deltaCountRef.current);

      if (debugTrace && activeRunId && runCompleted) {
        try {
          setDebugTracePayload(await getAgentDebugTrace(activeRunId));
        } catch (error) {
          setDebugTracePayload({
            run_id: activeRunId,
            schema_version: 1,
            size_bytes: 0,
            redaction_count: 0,
            truncated: false,
            created_at: "",
            updated_at: "",
            expires_at: "",
            payload: { error: errorMessage(error, "Không tải được debug trace") },
          });
        }
      }

      if (controller.signal.aborted) {
        finishAssistant(assistantId, "Đã dừng phản hồi.");
        setStatus("đã dừng");
      } else if (streamError) {
        finishAssistant(assistantId, `Không hoàn tất: ${streamError}`);
        setStatus(`failed · ${streamError}`);
      } else if (!runCompleted) {
        const message = "Kết nối stream kết thúc trước khi agent báo hoàn tất.";
        finishAssistant(assistantId, message);
        setStatus("stream interrupted");
      } else if (!receivedDelta && !askOpen) {
        const message = "Agent báo hoàn tất nhưng không trả nội dung.";
        finishAssistant(assistantId, message);
        setStatus("completed without output");
      } else {
        finishAssistant(assistantId);
        setStatus(idleStatusRef.current);
      }
    } catch (error) {
      speech.stop();
      if (!mountedRef.current) return;
      if (controller.signal.aborted || isAbortError(error)) {
        finishAssistant(assistantId, "Đã dừng phản hồi.");
        setStatus("đã dừng");
      } else {
        const message = errorMessage(error, "unknown error");
        finishAssistant(assistantId, `Request failed: ${message}`);
        setStatus(`failed · ${message}`);
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      if (mountedRef.current) {
        setIsStreaming(false);
        // Happy or confused for a moment, then back to idle.
        setActivity("");
        if (activeConversationId) void refreshConversationList();
      }
    }
  }

  function finishAssistant(assistantId: string, failureNote?: string) {
    setMessages((current) =>
      current.map((message) => {
        if (message.id !== assistantId) return message;
        const failureContent = failureNote ? `_${failureNote}_` : "";
        return {
          ...message,
          content: failureNote
            ? message.content
              ? `${message.content}\n\n${failureContent}`
              : failureContent
            : message.content,
          sources: currentSourcesRef.current,
          citations: currentCitationsRef.current,
          pending: false,
        };
      })
    );
  }

  return (
    <div className={reportPanel.open ? "chat-page chat-page--report" : stageCollapsed ? "chat-page chat-page--stage-collapsed" : "chat-page"}>
      <section className="chat-surface">
        <ChatWindow
          messages={messages}
          isStreaming={isStreaming || isLoadingConversation}
          onAnswer={isStreaming || isLoadingConversation ? undefined : answerQuestion}
        />
        <Composer
          value={input}
          disabled={isLoadingConversation}
          streaming={isStreaming}
          agentReasoning={agentReasoning}
          debugTrace={debugTrace}
          debugTraceAvailable={debugTraceAvailable}
          onAgentReasoningChange={(value) => {
            setAgentReasoning(value);
            localStorage.setItem(AGENT_REASONING_STORAGE_KEY, value);
          }}
          onDebugTraceChange={(value) => {
            setDebugTrace(value);
            localStorage.setItem(DEBUG_TRACE_STORAGE_KEY, String(value));
          }}
          onChange={setInput}
          onSubmit={() => void sendMessage()}
          onCancel={cancelStream}
        />
      </section>
      {reportPanel.open ? (
        <ReportPanel
          taskId={reportPanel.taskId}
          onSelect={(taskId) => setReportPanel({ open: true, taskId })}
          onClose={() => setReportPanel({ open: false, taskId: null })}
        />
      ) : stageCollapsed ? (
        <button type="button" className="aya-stage-reopen" onClick={() => onStageCollapsedChange(false)} title="Hiện Aya">
          <span aria-hidden="true">‹</span> Aya
          <span className={`aya-stage__dot aya-stage__dot--${stageState}`} aria-hidden="true" />
        </button>
      ) : (
        <AyaStage
          state={stageState}
          activity={activity || (pendingQuestion && !isStreaming ? pendingQuestion.question : "")}
          onCollapse={() => onStageCollapsedChange(true)}
          onOpenTask={openTask}
        />
      )}
      {historySlot ? createPortal(
          <section className="conversation-history" aria-label="Lịch sử hội thoại">
          <button
            type="button"
            className="conversation-new-button"
            disabled={isStreaming || isLoadingConversation}
            onClick={startNewConversation}
          >
            <span aria-hidden="true">＋</span> Cuộc trò chuyện mới
          </button>
          <button type="button" className="conversation-reports-button" onClick={() => openReport(null)}>
            <span aria-hidden="true">▤</span> Báo cáo nghiên cứu
          </button>
          <div className="conversation-history-header">Gần đây</div>
          {historyError ? <p className="conversation-history-error">{historyError}</p> : null}
          <div className="conversation-list">
            {isLoadingConversation && conversations.length === 0 ? (
              <div className="conversation-history-empty">Đang tải…</div>
            ) : conversations.length === 0 ? (
              <div className="conversation-history-empty">Chưa có hội thoại</div>
            ) : (
              conversations.map((conversation) => (
                <div className="conversation-row" key={conversation.id}>
                  <button
                    type="button"
                    className={conversation.id === conversationId ? "conversation-item active" : "conversation-item"}
                    disabled={isStreaming || isLoadingConversation}
                    onClick={() => void loadConversationHistory(conversation.id)}
                    title={conversation.title}
                  >
                    <span>{conversation.title || "New chat"}</span>
                    <small>{formatConversationDate(conversation.updated_at)}</small>
                  </button>
                  <button
                    type="button"
                    className="conversation-delete"
                    aria-label={`Xóa “${conversation.title || "New chat"}”`}
                    title="Xóa cuộc trò chuyện"
                    disabled={isStreaming || isLoadingConversation}
                    onClick={() => void removeConversation(conversation.id, conversation.title)}
                  >
                    <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                      <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"
                        fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </button>
                </div>
              ))
            )}
          </div>
        </section>,
        historySlot,
      ) : null}
      <MemoTracePanel
        debugOutputRef={debugOutputRef}
        debugTracePayload={debugTracePayload}
        events={traceEvents}
        status={status}
        streamDeltaCount={streamDeltaCount}
      />
    </div>
  );
}

/** Show the card of a task that is still going when its conversation opens. */
async function withOpenTasks(conversationId: string, messages: ChatMessage[]): Promise<ChatMessage[]> {
  try {
    const open = (await listTasks({ conversationId, limit: 50 })).filter(
      (task) => task.conversation_id === conversationId && !isTerminal(task.status),
    );
    if (open.length === 0) return messages;
    const next = [...messages];
    const detailed = await Promise.all(open.map((listed) => getTask(listed.id).catch(() => null)));
    for (const [position, listed] of open.entries()) {
      const task = detailed[position] ?? listed;
      if (isTerminal(task.status)) continue;
      const index = messageIndexForTask(next, task);
      if (index >= 0) next[index] = withTask(next[index], task);
    }
    return next;
  } catch {
    // an old backend without /tasks: the chat opens as before
    return messages;
  }
}

function toChatMessage(message: StoredMessage): ChatMessage {
  return {
    id: message.id,
    role: message.role,
    content: message.content,
    model: message.model,
    createdAt: message.created_at,
    sources: message.sources,
    citations: message.citations,
  };
}

function describeHealth(health: HealthResponse): string {
  const dependencies = [health.gateway, health.llm, health.router].filter(
    (dependency): dependency is HealthDependency => Boolean(dependency)
  );
  const states = dependencies.map(dependencyReachable).filter((state): state is boolean => state !== undefined);
  if (states.some((state) => state === false)) return "9router unavailable";
  if (states.some((state) => state === true)) {
    return health.ollama.reachable ? "ready" : "answer ready · RAG/Ollama offline";
  }
  if (health.status && !["ok", "ready", "healthy"].includes(health.status.toLowerCase())) {
    return `backend ${health.status}`;
  }
  return "backend online · 9router unverified";
}

function dependencyReachable(dependency: HealthDependency): boolean | undefined {
  if (dependency.completion_authorized === false) return false;
  if (typeof dependency.reachable === "boolean") return dependency.reachable;
  if (typeof dependency.ok === "boolean") return dependency.ok;
  if (!dependency.status) return undefined;
  const status = dependency.status.toLowerCase();
  if (["ok", "ready", "healthy", "online", "reachable"].includes(status)) return true;
  if (["error", "failed", "offline", "unavailable", "unreachable"].includes(status)) return false;
  return undefined;
}

function formatConversationDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString([], { day: "2-digit", month: "2-digit" });
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

const MemoTracePanel = memo(function MemoTracePanel({
  events,
  status,
  streamDeltaCount,
  debugOutputRef,
  debugTracePayload,
}: {
  events: TraceEvent[];
  status: string;
  streamDeltaCount: number;
  debugOutputRef: RefObject<string>;
  debugTracePayload: AgentDebugTraceResponse | null;
}) {
  return (
    <AgentTracePanel
      events={events}
      getDebugOutput={() => debugOutputRef.current}
      debugTrace={debugTracePayload}
      status={status}
      streamDeltaCount={streamDeltaCount}
    />
  );
});
