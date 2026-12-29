import { useState, useEffect, useRef } from 'react';
import { useNavigate, useSearchParams, useLocation } from 'react-router-dom';
import { motion, AnimatePresence } from 'motion/react';
import {
  Send,
  Bot,
  User,
  Plus,
  Copy,
  RotateCw,
  Trash2,
  Sparkles,
  ShieldCheck,
  ExternalLink,
  ChevronRight,
  Check,
  AlertCircle,
  PanelLeft,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  X,
  Square,
  Download,
  Layers,
  Activity,
  FileText,
  GitFork,
  Table as TableIcon,
} from 'lucide-react';
import { chatService } from '../services/chatService';
import { documentService } from '../services/documentService';
import { exportService } from '../services/exportService';
import EvidenceBadge from '../components/common/EvidenceBadge';
import MarkdownMessage from '../components/assistant/MarkdownMessage';
import MultiHopVisualizer from '../components/assistant/MultiHopVisualizer';
import TableEvidenceInspector from '../components/intelligence/TableEvidenceInspector';
import { ResizeHandle } from '../components/assistant/ResizeHandle';
import {
  LEFT_PANEL_BOUNDS,
  RIGHT_PANEL_BOUNDS,
  COLLAPSED_RAIL_WIDTH,
  DESKTOP_WORKSPACE_BREAKPOINT,
  computeResponsivePanelWidths,
  loadStudioLayoutPrefs,
  saveStudioLayoutPrefs,
} from '../utils/studioLayout';
import {
  getMessageUiFlags,
  isPureConversationalSession,
  cleanConversationalDisplayText,
} from '../utils/chatMessageUi';
import toast from 'react-hot-toast';


const EMPTY_PANEL_STATE = { mode: 'empty' };

const RESEARCH_MODES = [
  { id: 'qa', label: 'Standard Q&A' },
  { id: 'executive_summary', label: 'Executive Summary' },
  { id: 'technical_summary', label: 'Technical Brief' },
  { id: 'compare', label: 'Cross-Doc Compare' },
  { id: 'structured_table', label: 'Structured Table' },
  { id: 'research_outline', label: 'Research Outline' },
];

function formatProvenanceLabel(ev) {
  if (!ev) return 'Page 1';
  if (typeof ev.page === 'string' && ev.page.startsWith('Sheet:')) {
    return ev.page;
  }
  if (ev.sheetName) {
    return `Sheet: ${ev.sheetName}`;
  }
  if (ev.isSlide || (typeof ev.page === 'string' && ev.page.startsWith('Slide '))) {
    const sNum = ev.slideNumber || ev.pageNumber || 1;
    return ev.elementType ? `Slide ${sNum} • ${ev.elementType}` : `Slide ${sNum}`;
  }
  const numericPage =
    Number.isFinite(Number(ev.page)) && Number(ev.page) >= 1
      ? Number(ev.page)
      : Number.isFinite(Number(ev.pageNumber)) && Number(ev.pageNumber) >= 1
        ? Number(ev.pageNumber)
        : 1;
  return `Page ${numericPage}`;
}

function buildDocumentViewerUrl(ev) {
  const numericPage =
    Number.isFinite(Number(ev.slideNumber)) && Number(ev.slideNumber) >= 1
      ? Number(ev.slideNumber)
      : Number.isFinite(Number(ev.pageNumber)) && Number(ev.pageNumber) >= 1
        ? Number(ev.pageNumber)
        : Number.isFinite(Number(ev.page)) && Number(ev.page) >= 1
          ? Number(ev.page)
          : 1;
  const params = new URLSearchParams({
    page: String(numericPage),
    citation: ev.citationRef || '[1]',
  });
  const sheet =
    ev.sheetName ||
    (typeof ev.page === 'string' && ev.page.startsWith('Sheet:')
      ? ev.page.replace(/^Sheet:\s*/i, '').trim()
      : '');
  if (sheet) {
    params.set('sheet', sheet);
  }
  if (ev.isSlide || ev.slideNumber) {
    params.set('slide', String(ev.slideNumber || numericPage));
  }
  if (ev.elementId) {
    params.set('element', ev.elementId);
  }
  return `/documents/${ev.documentId}?${params.toString()}`;
}

function buildUnavailableReason(claim, citationRef = null) {
  if (citationRef) {
    return `Citation ${citationRef} has no matching verified source excerpt in this response.`;
  }
  if (claim?.explanation) {
    return claim.explanation;
  }
  if (claim?.status === 'Unsupported') {
    return 'This claim was classified as Unsupported because no retrieved document passage substantiates it.';
  }
  return 'This statement is conversational or its linked source passage is no longer available in the workspace.';
}

function resolveClaimEvidence(msg, claim) {
  const evidenceList = Array.isArray(msg?.evidenceList) ? msg.evidenceList : [];
  const resolved = [];
  const seenIds = new Set();

  const candidateIds = [
    ...(Array.isArray(claim?.evidenceIds) ? claim.evidenceIds : []),
    ...(claim?.evidenceId ? [claim.evidenceId] : []),
    ...(claim?.evidence_id ? [claim.evidence_id] : []),
  ];

  for (const id of candidateIds) {
    const match = evidenceList.find((item) => item.id === id);
    if (match && !seenIds.has(match.id)) {
      seenIds.add(match.id);
      resolved.push(match);
    }
  }

  if (resolved.length === 0) {
    const candidateRefs = [
      ...(Array.isArray(claim?.citationRefs) ? claim.citationRefs : []),
      ...(claim?.citation_ref ? [claim.citation_ref] : []),
    ];
    for (const ref of candidateRefs) {
      const match = evidenceList.find((item) => item.citationRef === ref);
      if (match && !seenIds.has(match.id)) {
        seenIds.add(match.id);
        resolved.push(match);
      }
    }
  }

  if (resolved.length > 0) {
    return {
      mode: 'evidence',
      messageId: msg.id,
      selectedClaimId: claim?.id || null,
      linkedEvidence: resolved,
      activeIndex: 0,
    };
  }

  return {
    mode: 'unavailable',
    messageId: msg.id,
    selectedClaimId: claim?.id || null,
    claimText: claim?.text || 'Selected statement',
    status: claim?.status || 'Unsupported',
    reason: buildUnavailableReason(claim),
  };
}

function buildInitialPanelState(msgList) {
  const lastAiMsg = [...(msgList || [])].reverse().find(
    (m) => m.sender === 'ai' && Array.isArray(m.evidenceList) && m.evidenceList.length > 0
  );
  if (!lastAiMsg) {
    return EMPTY_PANEL_STATE;
  }
  return {
    mode: 'evidence',
    messageId: lastAiMsg.id,
    selectedClaimId: null,
    linkedEvidence: [lastAiMsg.evidenceList[0]],
    activeIndex: 0,
  };
}

export default function Assistant() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const initialDocId = searchParams.get('docId') || '';
  const initialChatId = searchParams.get('chatId') || '';
  const initialPrompt = searchParams.get('prompt') || '';
  const isNewDocChat = searchParams.get('newChat') === '1' || Boolean(initialDocId && !initialChatId);
  const routeDocMeta = location.state?.selectedDocument || null;
  const newDocChatToken = location.state?.newDocChatToken || null;

  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [inputQuestion, setInputQuestion] = useState(initialPrompt);
  const [isAnswering, setIsAnswering] = useState(false);
  const [copiedId, setCopiedId] = useState(null);

  const [documents, setDocuments] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState(initialDocId ? [initialDocId] : []);
  const [docPickerOpen, setDocPickerOpen] = useState(false);
  const [researchMode, setResearchMode] = useState('qa');
  const [includeHistory, setIncludeHistory] = useState(true);

  const workspaceRef = useRef(null);
  const [workspaceWidth, setWorkspaceWidth] = useState(0);
  const [isDesktopWorkspace, setIsDesktopWorkspace] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= DESKTOP_WORKSPACE_BREAKPOINT : true
  );
  const [layoutPrefs, setLayoutPrefs] = useState(() => loadStudioLayoutPrefs());
  const [isResizingLeft, setIsResizingLeft] = useState(false);
  const [isResizingRight, setIsResizingRight] = useState(false);

  const [panelState, setPanelState] = useState(EMPTY_PANEL_STATE);
  const [rightTab, setRightTab] = useState('evidence'); // 'evidence' | 'diagnostics'
  const [mobileEvidenceOpen, setMobileEvidenceOpen] = useState(false);
  const [mobileSessionsOpen, setMobileSessionsOpen] = useState(false);
  const [manualRightOverride, setManualRightOverride] = useState(false);
  const [activeActionMsgId, setActiveActionMsgId] = useState(null);
  const [expandedSourcesMsgId, setExpandedSourcesMsgId] = useState(null);
  const [expandedClaimsMsgId, setExpandedClaimsMsgId] = useState(null);
  const [expandedVerifyMsgId, setExpandedVerifyMsgId] = useState(null);
  const [expandedHopMsgId, setExpandedHopMsgId] = useState(null);
  const [expandedTableMsgId, setExpandedTableMsgId] = useState(null);
  const [lastReasoningDiag, setLastReasoningDiag] = useState(null);
  const [docContextError, setDocContextError] = useState('');
  const [isContextLoading, setIsContextLoading] = useState(false);

  const isResizing = isResizingLeft || isResizingRight;
  const shouldHideEmptyForCasual =
    !layoutPrefs.rightCollapsed &&
    !manualRightOverride &&
    rightTab === 'evidence' &&
    panelState.mode === 'empty' &&
    isPureConversationalSession(messages);
  const effectiveRightCollapsed = layoutPrefs.rightCollapsed || shouldHideEmptyForCasual;
  const isEvidencePanelOpen = isDesktopWorkspace
    ? !effectiveRightCollapsed
    : mobileEvidenceOpen;

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    const mq = window.matchMedia(`(min-width: ${DESKTOP_WORKSPACE_BREAKPOINT}px)`);
    const updateMatch = () => setIsDesktopWorkspace(mq.matches);
    updateMatch();
    mq.addEventListener('change', updateMatch);
    return () => mq.removeEventListener('change', updateMatch);
  }, []);

  useEffect(() => {
    const el = workspaceRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const measure = () => setWorkspaceWidth(el.clientWidth || 0);
    measure();
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setWorkspaceWidth(Math.round(entry.contentRect.width));
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!isResizing) {
      saveStudioLayoutPrefs(layoutPrefs);
    }
  }, [layoutPrefs, isResizing]);

  const resolvedWidths = computeResponsivePanelWidths({
    containerWidth: workspaceWidth,
    leftWidth: layoutPrefs.leftWidth,
    rightWidth: layoutPrefs.rightWidth,
    leftCollapsed: layoutPrefs.leftCollapsed,
    rightCollapsed: effectiveRightCollapsed,
  });

  const [lastDiagnostics, setLastDiagnostics] = useState(null);
  const [lastEngineInfo, setLastEngineInfo] = useState(null);

  const abortCtrlRef = useRef(null);
  const docPickerRef = useRef(null);
  const messagesEndRef = useRef(null);

  const activeEvidence =
    panelState.mode === 'evidence'
      ? panelState.linkedEvidence[panelState.activeIndex] || panelState.linkedEvidence[0] || null
      : null;

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (docPickerRef.current && !docPickerRef.current.contains(e.target)) {
        setDocPickerOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    let active = true;
    async function loadData() {
      setIsContextLoading(Boolean(initialDocId));
      setDocContextError('');

      // When opening a fresh document-specific chat from Documents / Viewer,
      // immediately clear any previous session so the user never sees stale messages.
      if (initialDocId && isNewDocChat && !initialChatId) {
        setActiveSessionId(null);
        setMessages([]);
        setSelectedDocIds([initialDocId]);
        setPanelState(EMPTY_PANEL_STATE);
        setLastDiagnostics(null);
        setExpandedSourcesMsgId(null);
        setExpandedClaimsMsgId(null);
        setExpandedVerifyMsgId(null);
        setManualRightOverride(false);
        setActiveActionMsgId(null);
        if (initialPrompt) {
          setInputQuestion(initialPrompt);
        }
      }

      try {
        const [chatRes, docRes] = await Promise.all([
          chatService.getChatSessions(),
          documentService.getDocuments(),
        ]);
        if (!active) return;

        const fetchedSessions = chatRes.data || [];
        const fetchedDocs = docRes.data || [];
        setSessions(fetchedSessions);
        setDocuments(fetchedDocs);

        if (initialDocId) {
          const matchedDoc = fetchedDocs.find((d) => d.id === initialDocId);
          if (!matchedDoc) {
            setSelectedDocIds([]);
            setDocContextError(
              'The selected document could not be found. It may have been deleted or you may not have access to it.'
            );
            toast.error('Selected document not found');
          } else {
            setSelectedDocIds([matchedDoc.id]);
            const docStatus = String(matchedDoc.status || '').toLowerCase();
            if (docStatus === 'failed') {
              setDocContextError(
                `"${matchedDoc.name}" failed to process. Please re-upload it before chatting.`
              );
            } else if (docStatus === 'processing' || docStatus === 'uploaded') {
              setDocContextError(
                `"${matchedDoc.name}" is still being indexed. Answers may be incomplete until indexing finishes.`
              );
            }
          }
        }

        if (initialDocId && isNewDocChat && !initialChatId) {
          // Stay in a fresh NEW chat locked to this document context (do not load fetchedSessions[0])
          return;
        }

        if (fetchedSessions.length > 0) {
          const matchedChat =
            initialChatId ? fetchedSessions.find((s) => s.id === initialChatId) : null;
          const targetSession = matchedChat || (initialPrompt ? null : fetchedSessions[0]);
          if (targetSession) {
            setActiveSessionId(targetSession.id);
            if (!initialDocId) {
              setSelectedDocIds(targetSession.documentId ? [targetSession.documentId] : []);
            }
            setMessages(targetSession.messages || []);
            setPanelState(buildInitialPanelState(targetSession.messages || []));
          }
        }
      } catch (err) {
        console.error('Failed to load sessions or documents:', err);
        if (active && initialDocId) {
          setDocContextError('Failed to load the selected document context. Please try again.');
        }
      } finally {
        if (active) setIsContextLoading(false);
      }
    }
    loadData();
    return () => {
      active = false;
    };
  }, [initialDocId, initialChatId, initialPrompt, isNewDocChat, newDocChatToken]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isAnswering]);

  const toggleDocSelection = (docId) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const handleSelectSession = (session) => {
    setActiveSessionId(session.id);
    setSelectedDocIds(session.documentId ? [session.documentId] : []);
    setMessages(session.messages || []);
    setPanelState(buildInitialPanelState(session.messages || []));
    setManualRightOverride(false);
    setActiveActionMsgId(null);
    setMobileSessionsOpen(false);
  };

  const handleNewChat = async () => {
    try {
      const res = await chatService.createChatSession(
        'New Research Session',
        selectedDocIds.length === 1 ? selectedDocIds[0] : null
      );
      const newSession = res.data;
      setSessions((prev) => [newSession, ...prev]);
      setActiveSessionId(newSession.id);
      setMessages([]);
      setPanelState(EMPTY_PANEL_STATE);
      setLastDiagnostics(null);
      setManualRightOverride(false);
      setActiveActionMsgId(null);
      setMobileSessionsOpen(false);
      toast.success('Started new research session');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not create new session');
    }
  };

  const handleStopGeneration = () => {
    if (abortCtrlRef.current) {
      abortCtrlRef.current.abort();
      abortCtrlRef.current = null;
      setIsAnswering(false);
      toast('Generation aborted');
    }
  };

  const handleSend = async (questionText) => {
    const q = (questionText || inputQuestion).trim();
    if (!q || isAnswering) return;

    setInputQuestion('');
    setIsAnswering(true);
    const controller = new AbortController();
    abortCtrlRef.current = controller;

    const tempUserMsg = {
      id: `usr-${Date.now()}`,
      sender: 'user',
      text: q,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      const res = await chatService.askQuestion(activeSessionId, q, {
        documentIds: selectedDocIds.length > 0 ? selectedDocIds : null,
        documentId: selectedDocIds.length === 1 ? selectedDocIds[0] : 'all',
        mode: researchMode,
        includeHistory,
        signal: controller.signal,
      });

      const aiResponse = res.data;
      const aiUiFlags = getMessageUiFlags(aiResponse);
      setMessages((prev) => [...prev, aiResponse]);
      if (aiResponse.retrievalDiagnostics && !aiUiFlags.isConversationalStyle) {
        setLastDiagnostics(aiResponse.retrievalDiagnostics);
      }
      if (aiResponse.reasoningDiagnostics && !aiUiFlags.isConversationalStyle) {
        setLastReasoningDiag(aiResponse.reasoningDiagnostics);
      }
      if (aiResponse.engineInfo && !aiUiFlags.isConversationalStyle) {
        setLastEngineInfo(aiResponse.engineInfo);
      }

      if (aiResponse.chatId && aiResponse.chatId !== activeSessionId) {
        setActiveSessionId(aiResponse.chatId);
      }

      setSessions((prev) => {
        const targetId = aiResponse.chatId || activeSessionId;
        const resolvedDocId =
          aiResponse.documentId ?? (selectedDocIds.length === 1 ? selectedDocIds[0] : null);
        const resolvedDocName =
          aiResponse.documentName ||
          (selectedDocIds.length > 1
            ? `${selectedDocIds.length} Documents`
            : documents.find((d) => d.id === resolvedDocId)?.name ||
              (routeDocMeta?.id === resolvedDocId ? routeDocMeta.name : null) ||
              'All Documents');
        const existingIdx = prev.findIndex((s) => s.id === targetId);
        if (existingIdx >= 0) {
          const updated = [...prev];
          updated[existingIdx] = {
            ...updated[existingIdx],
            documentId: updated[existingIdx].documentId || resolvedDocId,
            documentName:
              updated[existingIdx].documentName && updated[existingIdx].documentName !== 'All Documents'
                ? updated[existingIdx].documentName
                : resolvedDocName,
            lastMessage: (aiResponse.text || '').slice(0, 60),
            messages: [...(updated[existingIdx].messages || []), tempUserMsg, aiResponse],
          };
          return updated;
        }
        const newSessionEntry = {
          id: aiResponse.chatId || `chat-${Date.now()}`,
          title: q.slice(0, 45) + (q.length > 45 ? '...' : ''),
          createdAt: 'Just now',
          documentId: resolvedDocId,
          documentName: resolvedDocName,
          lastMessage: (aiResponse.text || '').slice(0, 60),
          messages: [tempUserMsg, aiResponse],
        };
        return [newSessionEntry, ...prev];
      });

      if (aiResponse.evidenceList && aiResponse.evidenceList.length > 0 && !aiUiFlags.isConversationalStyle) {
        setPanelState({
          mode: 'evidence',
          messageId: aiResponse.id,
          selectedClaimId: null,
          linkedEvidence: [aiResponse.evidenceList[0]],
          activeIndex: 0,
        });
        setRightTab('evidence');
        setManualRightOverride(false);
        if (isDesktopWorkspace) {
          setLayoutPrefs((prev) => (prev.rightCollapsed ? { ...prev, rightCollapsed: false } : prev));
        }
      } else if (!aiUiFlags.isConversationalStyle) {
        setPanelState(EMPTY_PANEL_STATE);
      } else if (messages.length === 0) {
        setPanelState(EMPTY_PANEL_STATE);
        setManualRightOverride(false);
      }
    } catch (err) {
      if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') {
        return;
      }
      const errorMsg =
        err.response?.data?.message ||
        err.response?.data?.detail ||
        err.message ||
        'Failed to get answer. Check connection.';
      toast.error(errorMsg);
    } finally {
      abortCtrlRef.current = null;
      setIsAnswering(false);
    }
  };

  const handleRegenerateLast = () => {
    const lastUser = [...messages].reverse().find((m) => m.sender === 'user');
    if (lastUser?.text) {
      handleSend(lastUser.text);
    }
  };

  const handleClearContext = async () => {
    try {
      if (activeSessionId) {
        await chatService.clearChatSession(activeSessionId);
      }
      setMessages([]);
      setPanelState(EMPTY_PANEL_STATE);
      setLastDiagnostics(null);
      toast.success('Session memory and turns cleared');
    } catch {
      setMessages([]);
      setPanelState(EMPTY_PANEL_STATE);
      toast.success('Workspace view cleared');
    }
  };

  const handleExportSession = async (format) => {
    if (!activeSessionId) {
      toast.error('Start or select a conversation session before exporting.');
      return;
    }
    try {
      const fn = await exportService.downloadReport({
        reportType: 'chat_session',
        format,
        chatId: activeSessionId,
      });
      toast.success(`Exported ${fn}`);
    } catch {
      toast.error('Export failed');
    }
  };

  const openEvidenceInspector = () => {
    setRightTab('evidence');
    if (isDesktopWorkspace) {
      setManualRightOverride(true);
      setLayoutPrefs((prev) => (prev.rightCollapsed ? { ...prev, rightCollapsed: false } : prev));
    } else {
      setMobileEvidenceOpen(true);
    }
  };

  const handleToggleEvidencePanel = () => {
    if (isDesktopWorkspace) {
      if (effectiveRightCollapsed) {
        setManualRightOverride(true);
        setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: false }));
      } else {
        setManualRightOverride(false);
        setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: true }));
      }
    } else {
      setMobileEvidenceOpen((prev) => !prev);
    }
  };

  const handleSelectClaim = (msg, claim) => {
    setPanelState(resolveClaimEvidence(msg, claim));
    openEvidenceInspector();
  };

  const renderMessageContent = (msg) => {
    const text = String(msg?.text || '');
    if (msg?.sender !== 'ai') return <span className="whitespace-pre-line">{text}</span>;

    const flags = getMessageUiFlags(msg);
    return (
      <MarkdownMessage
        text={text}
        messageType={flags.messageType}
        showInlineCitations={false}
        keyPrefix={String(msg.id || 'ai')}
      />
    );
  };

  const handleCopy = (id, text, isAi = false) => {
    const valueToCopy = isAi ? cleanConversationalDisplayText(text) : String(text || '');
    navigator.clipboard.writeText(valueToCopy);
    setCopiedId(id);
    toast.success('Copied response');
    setTimeout(() => setCopiedId(null), 2000);
  };

  const getUniqueReadableSources = (evidenceList = []) => {
    const seen = new Set();
    const out = [];
    for (const ev of evidenceList) {
      const title = ev.documentName || 'Uploaded Document';
      const loc = formatProvenanceLabel(ev);
      const key = `${title}::${loc}`;
      if (!seen.has(key)) {
        seen.add(key);
        out.push({ key, title, loc, ev });
      }
    }
    return out;
  };

  const activeSingleDoc =
    selectedDocIds.length === 1
      ? documents.find((d) => d.id === selectedDocIds[0]) ||
        (routeDocMeta?.id === selectedDocIds[0] ? routeDocMeta : null)
      : null;

  const corpusLabel =
    selectedDocIds.length === 0
      ? 'All Indexed Documents'
      : selectedDocIds.length === 1
        ? activeSingleDoc?.name || (isContextLoading ? 'Loading document...' : '1 Document')
        : `${selectedDocIds.length} Documents Selected`;

  const suggestedQuestions = activeSingleDoc
    ? [
        `Explain the main concepts in "${activeSingleDoc.name}" in simple terms.`,
        'Summarize the important topics in this document.',
        'List the key facts, differences, or details mentioned in this document.',
      ]
    : [
        'What are the main objectives mentioned across the selected documents?',
        'Summarize quantitative metrics, architecture, and evidence thresholds.',
        'Compare findings across uploaded documents and flag contradictions.',
      ];

  const renderSessionItems = () =>
    sessions.map((s) => {
      const isActive = s.id === activeSessionId;
      return (
        <div
          key={s.id}
          onClick={() => handleSelectSession(s)}
          className={`p-3 rounded-lg cursor-pointer text-xs transition-colors border ${
            isActive
              ? 'bg-brand/12 border-brand/30 text-ink'
              : 'border-transparent text-inkMuted hover:bg-mutedSurface hover:text-ink'
          }`}
        >
          <p className="font-semibold line-clamp-1">{s.title}</p>
          <div className="flex items-center justify-between text-[12px] text-inkMuted mt-1">
            <span className="truncate max-w-[125px] text-brand">
              {s.documentName || 'All Documents'}
            </span>
            <span className="font-mono">{s.createdAt?.split(' ')[0]}</span>
          </div>
        </div>
      );
    });

  const renderEvidenceTabBar = ({ onClose, isDesktopCollapse = false }) => (
    <div className="px-3 py-2 border-b border-borderSubtle surface-muted flex items-center gap-1">
      <button
        type="button"
        onClick={() => setRightTab('evidence')}
        className={`flex-1 py-1.5 rounded-md text-xs font-semibold flex items-center justify-center gap-1 ${
          rightTab === 'evidence' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
        }`}
      >
        <ShieldCheck size={13} />
        <span>Evidence</span>
      </button>
      <button
        type="button"
        onClick={() => setRightTab('diagnostics')}
        className={`flex-1 py-1.5 rounded-md text-xs font-semibold flex items-center justify-center gap-1 ${
          rightTab === 'diagnostics' ? 'btn-primary' : 'text-inkMuted hover:text-ink'
        }`}
      >
        <Activity size={13} />
        <span>Diagnostics</span>
      </button>
      {onClose && (
        <button
          type="button"
          data-testid={isDesktopCollapse ? 'collapse-right-panel' : 'close-mobile-evidence'}
          aria-label={isDesktopCollapse ? 'Collapse Evidence Panel' : 'Close Evidence Drawer'}
          title={isDesktopCollapse ? 'Collapse Evidence Panel' : 'Close Evidence Drawer'}
          onClick={onClose}
          className="p-1.5 rounded-lg btn-secondary text-inkMuted hover:text-ink flex-shrink-0 ml-0.5"
        >
          {isDesktopCollapse ? <PanelRightClose size={14} /> : <X size={14} />}
        </button>
      )}
    </div>
  );

  const renderEvidencePanelBody = () => (
    <div className="flex-1 overflow-y-auto p-4 space-y-4">
      {rightTab === 'diagnostics' ? (
        lastDiagnostics ? (
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded-lg surface-muted space-y-1.5">
              <span className="text-[12px] font-semibold text-inkMuted">Engine Status</span>
              <p className="font-semibold text-ink">
                {lastEngineInfo?.provider === 'gemini'
                  ? `Gemini (${lastEngineInfo?.model})`
                  : 'Grounded Fallback Synthesizer'}
              </p>
              {!lastEngineInfo?.gemini_configured && (
                <p className="text-[12px] text-amber-500">
                  GEMINI_API_KEY not configured on server; deterministic citation synthesis active.
                </p>
              )}
            </div>

            {[
              { label: 'Query Complexity', value: lastDiagnostics.complexity || 'simple' },
              { label: 'Strategy', value: lastDiagnostics.strategy },
              {
                label: 'Reranker',
                value:
                  lastDiagnostics.reranker_used === 'neural_cross_encoder'
                    ? 'Neural Cross-Encoder'
                    : lastDiagnostics.reranker_used === 'heuristic_fallback'
                      ? 'Heuristic Fallback'
                      : '—',
              },
              {
                label: 'Claim Verifier',
                value:
                  lastDiagnostics.verification_method === 'neural_nli'
                    ? 'Neural NLI'
                    : lastDiagnostics.verification_method === 'heuristic_fallback'
                      ? 'Heuristic Fallback'
                      : '—',
              },
              { label: 'Iterations', value: `${lastDiagnostics.iterations_executed}${lastDiagnostics.expanded ? ' (expanded)' : ''}` },
              { label: 'Deduplicated', value: lastDiagnostics.deduplicated_count ?? 0 },
              { label: 'Filtered Noise', value: lastDiagnostics.filtered_irrelevant_count ?? 0 },
              { label: 'Top Rerank Score', value: lastDiagnostics.top_rerank_score != null ? Number(lastDiagnostics.top_rerank_score).toFixed(2) : '—' },
              { label: 'Term Coverage', value: lastDiagnostics.avg_term_coverage != null ? `${Math.round(lastDiagnostics.avg_term_coverage * 100)}%` : '—' },
              { label: 'Docs Hit', value: lastDiagnostics.unique_documents_hit ?? 1 },
              {
                label: 'Sufficiency Confidence',
                value: `${Math.round((lastDiagnostics.confidence_score || 0) * 100)}%`,
              },
              { label: 'Retrieval Latency', value: lastDiagnostics.retrieval_latency_ms != null ? `${lastDiagnostics.retrieval_latency_ms} ms` : '—' },
              { label: 'Rerank Latency', value: lastDiagnostics.rerank_latency_ms != null ? `${lastDiagnostics.rerank_latency_ms} ms` : '—' },
              { label: 'Generation Latency', value: lastDiagnostics.generation_latency_ms != null ? `${lastDiagnostics.generation_latency_ms} ms` : '—' },
              { label: 'Verification Latency', value: lastDiagnostics.verification_latency_ms != null ? `${lastDiagnostics.verification_latency_ms} ms` : '—' },
              { label: 'Total Latency', value: `${lastDiagnostics.latency_ms ?? 0} ms` },
              ...(lastReasoningDiag
                ? [
                    { label: 'Multi-Hop Steps', value: lastReasoningDiag.totalHops ?? 1 },
                    { label: 'Self-Reflection Passes', value: `${lastReasoningDiag.reflectionPasses ?? 0} / ${lastReasoningDiag.maxReflectionPasses ?? 2}` },
                    { label: 'KG Chunks Added', value: lastReasoningDiag.graphChunksAdded ?? 0 },
                    { label: 'Table Evidence Hits', value: lastReasoningDiag.tableMatchesCount ?? 0 },
                    { label: 'Unresolved Gaps', value: lastReasoningDiag.gapCount ?? 0 },
                    { label: 'Stop Reason', value: String(lastReasoningDiag.stopReason || 'done').replace(/_/g, ' ') },
                  ]
                : []),
            ].map((row) => (
              <div
                key={row.label}
                className="flex items-center justify-between p-2.5 rounded-lg surface-muted"
              >
                <span className="text-inkMuted">{row.label}</span>
                <span className="font-mono font-semibold text-ink">{row.value}</span>
              </div>
            ))}

            {lastDiagnostics.strategy_reason && (
              <div className="p-3 rounded-lg surface-muted space-y-1">
                <span className="text-[12px] font-semibold text-inkMuted block">
                  Strategy Decision
                </span>
                <p className="text-[12px] text-inkSecondary leading-relaxed">
                  {lastDiagnostics.strategy_reason}
                </p>
              </div>
            )}

            {(lastDiagnostics.reranker_fallback_used || lastDiagnostics.verification_fallback_used) && (
              <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/25 space-y-1">
                <span className="text-[12px] font-semibold text-amber-600 dark:text-amber-400 block">
                  Fallback Notices
                </span>
                {lastDiagnostics.reranker_fallback_used && (
                  <p className="text-[11.5px] text-inkSecondary leading-relaxed">
                    Reranker: {lastDiagnostics.reranker_fallback_reason || 'Heuristic fallback active.'}
                  </p>
                )}
                {lastDiagnostics.verification_fallback_used && (
                  <p className="text-[11.5px] text-inkSecondary leading-relaxed">
                    Claim Verifier: {lastDiagnostics.verification_fallback_reason || 'Heuristic fallback active.'}
                  </p>
                )}
              </div>
            )}

            {lastDiagnostics.rewritten_query && (
              <div className="p-3 rounded-lg surface-muted space-y-1">
                <span className="text-[12px] font-semibold text-inkMuted block">
                  Rewritten Search Query
                </span>
                <p className="font-mono text-[12px] text-brand break-words">
                  {lastDiagnostics.rewritten_query}
                </p>
              </div>
            )}
          </div>
        ) : (
          <div className="h-full flex flex-col items-center justify-center text-center p-4">
            <Activity size={26} className="text-inkMuted mb-2" />
            <p className="text-xs text-inkMuted">
              Send an inquiry to inspect query rewriting, deduplication, confidence, and latency diagnostics.
            </p>
          </div>
        )
      ) : panelState.mode === 'evidence' && activeEvidence ? (
        <div className="space-y-4">
          {panelState.linkedEvidence.length > 1 && (
            <div className="space-y-1.5">
              <span className="text-[12px] font-semibold text-inkMuted block">
                Linked Sources ({panelState.linkedEvidence.length})
              </span>
              <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Linked citations">
                {panelState.linkedEvidence.map((item, idx) => {
                  const isTabActive = idx === panelState.activeIndex;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      role="tab"
                      aria-selected={isTabActive}
                      onClick={() =>
                        setPanelState((prev) =>
                          prev.mode === 'evidence' ? { ...prev, activeIndex: idx } : prev
                        )
                      }
                      className={`px-2.5 py-1 rounded-md font-mono text-xs font-bold ${
                        isTabActive ? 'btn-primary' : 'btn-secondary'
                      }`}
                    >
                      {item.citationRef}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-xs font-bold text-brand bg-brand/12 px-2.5 py-0.5 rounded-md">
              Citation {activeEvidence.citationRef}
            </span>
            <EvidenceBadge status={activeEvidence.status} />
          </div>

          <div className="p-3.5 rounded-xl surface-muted text-xs space-y-1.5">
            <span className="text-[12px] font-semibold text-inkMuted block">
              Original Supporting Passage
            </span>
            <p className="text-inkSecondary leading-relaxed italic">
              "{activeEvidence.passage}"
            </p>
          </div>

          <div className="p-3.5 rounded-xl surface-muted space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2 text-inkMuted">
              <span>Source Document:</span>
              <span className="font-semibold text-ink truncate max-w-[58%]">
                {activeEvidence.documentName}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 text-inkMuted">
              <span>Location:</span>
              <span className="font-mono font-bold text-brand">
                {formatProvenanceLabel(activeEvidence)}
              </span>
            </div>
            {activeEvidence.slideTitle && (
              <div className="flex items-center justify-between gap-2 text-inkMuted">
                <span>Slide Title:</span>
                <span className="font-medium text-ink truncate max-w-[58%]">
                  {activeEvidence.slideTitle}
                </span>
              </div>
            )}
            {activeEvidence.elementId && (
              <div className="flex items-center justify-between gap-2 text-inkMuted">
                <span>Visual Element:</span>
                <span className="font-mono text-[12px] text-inkSecondary">
                  {activeEvidence.elementId}
                </span>
              </div>
            )}
            <div className="space-y-1">
              <div className="flex items-center justify-between text-inkMuted">
                <span>Retrieval Relevance:</span>
                <span className="font-mono font-semibold text-inkSecondary">
                  {((activeEvidence.relevanceScore || 0) * 100).toFixed(1)}%
                </span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-surface overflow-hidden">
                <div
                  className="h-full rounded-full bg-brand"
                  style={{
                    width: `${Math.min(100, Math.max(0, (activeEvidence.relevanceScore || 0) * 100))}%`,
                  }}
                />
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate(buildDocumentViewerUrl(activeEvidence))}
              className="w-full mt-2 inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg btn-primary text-xs font-semibold"
            >
              <ExternalLink size={13} />
              <span>Inspect in Document Viewer</span>
            </button>
          </div>

          <div className="p-3 rounded-xl surface-muted text-xs space-y-1">
            <span className="text-[12px] font-semibold text-inkMuted block">
              Associated Claim
            </span>
            <p className="text-ink font-medium leading-snug">
              {messages
                .find((m) => m.id === panelState.messageId)
                ?.claims?.find((c) => c.id === panelState.selectedClaimId)?.text ||
                activeEvidence.claimAssociation ||
                'Primary verified claim.'}
            </p>
          </div>
        </div>
      ) : panelState.mode === 'unavailable' ? (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-amber-500">
              <AlertCircle size={14} />
              Evidence Unavailable
            </span>
            <EvidenceBadge status={panelState.status || 'Unsupported'} />
          </div>
          <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs space-y-1.5">
            <span className="text-[12px] font-semibold text-amber-500">Selected Claim</span>
            <p className="text-ink font-medium leading-relaxed">{panelState.claimText}</p>
          </div>
          <div className="p-3.5 rounded-xl surface-muted text-xs space-y-1">
            <span className="text-[12px] font-semibold text-inkMuted">Reason</span>
            <p className="text-inkSecondary leading-relaxed">{panelState.reason}</p>
          </div>
        </div>
      ) : (
        <div className="h-full flex flex-col items-center justify-center text-center p-4 space-y-2">
          <ShieldCheck size={28} className="text-inkMuted" />
          <p className="text-xs text-inkMuted">
            Click <strong>Sources</strong> beneath a document-based answer to inspect source passages and verification proof.
          </p>
        </div>
      )}
    </div>
  );

  return (
    <div className="h-[calc(100vh-6.25rem)] flex flex-col min-w-0">
      <div
        ref={workspaceRef}
        data-testid="research-studio-workspace"
        className="flex-1 flex flex-col lg:flex-row min-h-0 min-w-0 overflow-hidden"
      >
        {/* LEFT COLUMN (Desktop): Resizable & Collapsible Research Sessions */}
        {layoutPrefs.leftCollapsed ? (
          <div
            data-testid="left-sessions-collapsed-rail"
            style={{ width: `${COLLAPSED_RAIL_WIDTH}px` }}
            className="hidden lg:flex flex-shrink-0 mr-2 surface-panel rounded-xl flex-col items-center py-3 gap-3 overflow-hidden transition-[width] duration-200 ease-out"
          >
            <button
              type="button"
              data-testid="expand-left-panel"
              aria-label="Expand Research Sessions"
              title="Expand Research Sessions"
              onClick={() => setLayoutPrefs((prev) => ({ ...prev, leftCollapsed: false }))}
              className="p-2 rounded-lg btn-secondary text-ink hover:text-brand"
            >
              <PanelLeftOpen size={15} />
            </button>
            <button
              type="button"
              aria-label="New Research Session"
              title="New Research Session"
              onClick={handleNewChat}
              className="p-2 rounded-lg btn-primary"
            >
              <Plus size={14} />
            </button>
            <div className="mt-1 px-2 py-0.5 rounded-full surface-muted text-xs font-mono font-semibold text-inkMuted">
              {sessions.length}
            </div>
            <span
              className="mt-auto mb-2 text-[12px] font-semibold text-inkMuted select-none"
              style={{ writingMode: 'vertical-rl', transform: 'rotate(180deg)' }}
            >
              Sessions
            </span>
          </div>
        ) : (
          <>
            <div
              data-testid="left-sessions-panel"
              style={{ width: `${resolvedWidths.leftRendered}px` }}
              className={`hidden lg:flex flex-shrink-0 surface-panel rounded-xl flex-col overflow-hidden ${
                isResizing ? '' : 'transition-[width] duration-200 ease-out'
              }`}
            >
              <div className="p-3.5 border-b border-borderSubtle flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-ink truncate">Research Sessions</span>
                <div className="flex items-center gap-1.5 flex-shrink-0">
                  <button
                    type="button"
                    onClick={handleNewChat}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg btn-primary text-xs font-semibold"
                  >
                    <Plus size={13} />
                    <span>New</span>
                  </button>
                  <button
                    type="button"
                    data-testid="collapse-left-panel"
                    aria-label="Collapse Research Sessions"
                    title="Collapse Research Sessions"
                    onClick={() => setLayoutPrefs((prev) => ({ ...prev, leftCollapsed: true }))}
                    className="p-1.5 rounded-lg btn-secondary text-inkMuted hover:text-ink"
                  >
                    <PanelLeftClose size={14} />
                  </button>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto p-2 space-y-1">{renderSessionItems()}</div>
            </div>

            <ResizeHandle
              side="left"
              currentWidth={resolvedWidths.leftRendered}
              minWidth={LEFT_PANEL_BOUNDS.min}
              maxWidth={resolvedWidths.leftMaxAllowed}
              defaultWidth={LEFT_PANEL_BOUNDS.default}
              onResize={(nextW) =>
                setLayoutPrefs((prev) => ({ ...prev, leftWidth: nextW, leftCollapsed: false }))
              }
              onDragStateChange={setIsResizingLeft}
              ariaLabel="Resize Research Sessions sidebar"
              testId="resize-handle-left"
            />
          </>
        )}

        {/* CENTER COLUMN: AI Research Workspace */}
        <div
          data-testid="center-chat-panel"
          className="flex-1 min-w-0 min-h-0 surface-panel rounded-xl flex flex-col overflow-hidden"
        >
          {/* Research Toolbar: Multi-Doc Selector, Mode Switcher, Memory, Exports */}
          <div className="px-3.5 py-2.5 border-b border-borderSubtle surface-muted flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 flex-wrap">
              <button
                type="button"
                onClick={() => setMobileSessionsOpen(true)}
                className="lg:hidden p-1.5 rounded-lg btn-secondary"
                title="Sessions"
              >
                <PanelLeft size={14} />
              </button>

              {/* Multi-Document Context Selector Dropdown */}
              <div className="relative" ref={docPickerRef}>
                <button
                  type="button"
                  onClick={() => setDocPickerOpen((p) => !p)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg btn-secondary text-xs font-semibold max-w-[200px]"
                >
                  <Layers size={13} className="text-brand flex-shrink-0" />
                  <span className="truncate">{corpusLabel}</span>
                </button>

                {docPickerOpen && (
                  <div className="absolute left-0 mt-1.5 w-72 surface-elevated rounded-xl p-3 z-40 space-y-2">
                    <div className="flex items-center justify-between text-xs pb-1.5 border-b border-borderSubtle">
                      <span className="font-bold text-ink">Select Corpus Context</span>
                      <button
                        type="button"
                        onClick={() => setSelectedDocIds([])}
                        className="text-[12px] font-semibold text-brand hover:underline"
                      >
                        All Docs
                      </button>
                    </div>
                    <div className="max-h-48 overflow-y-auto space-y-1">
                      {documents.map((doc) => {
                        const checked = selectedDocIds.includes(doc.id);
                        return (
                          <label
                            key={doc.id}
                            className="flex items-center gap-2 p-1.5 rounded-lg hover:bg-mutedSurface cursor-pointer text-xs"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleDocSelection(doc.id)}
                              className="rounded border-borderStrong"
                            />
                            <span className="truncate text-ink">{doc.name}</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* Research Mode Selector */}
              <select
                value={researchMode}
                onChange={(e) => setResearchMode(e.target.value)}
                aria-label="Research output mode"
                className="input-field rounded-lg px-2.5 py-1.5 text-xs font-semibold"
              >
                {RESEARCH_MODES.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setIncludeHistory((p) => !p)}
                title="Toggle multi-turn session memory"
                className={`px-2 py-1 rounded-md text-[12px] font-semibold border transition-colors ${
                  includeHistory
                    ? 'bg-brand/12 text-brand border-brand/25'
                    : 'btn-secondary text-inkMuted'
                }`}
              >
                Memory: {includeHistory ? 'On' : 'Off'}
              </button>

              <button
                type="button"
                onClick={() => handleExportSession('pdf')}
                title="Export Session as PDF"
                className="p-1.5 rounded-lg btn-secondary text-inkMuted hover:text-ink"
              >
                <Download size={14} />
              </button>

              <button
                type="button"
                onClick={handleClearContext}
                title="Clear Session Memory & Messages"
                className="p-1.5 rounded-lg btn-secondary text-inkMuted hover:text-rose-500"
              >
                <Trash2 size={14} />
              </button>

              <button
                type="button"
                data-testid="toggle-evidence-toolbar"
                onClick={handleToggleEvidencePanel}
                className={`px-2.5 py-1.5 text-xs font-semibold rounded-lg border flex items-center gap-1 ${
                  isEvidencePanelOpen
                    ? 'bg-brand/12 text-brand border-brand/25'
                    : 'btn-secondary'
                }`}
              >
                <ShieldCheck size={14} />
                <span className="hidden sm:inline">
                  {isEvidencePanelOpen ? 'Hide Panel' : 'Evidence'}
                </span>
              </button>
            </div>
          </div>

          {/* Active Document Context Banner */}
          {(activeSingleDoc || docContextError) && (
            <div
              data-testid="active-doc-context-banner"
              className={`px-3.5 py-2 border-b text-xs flex items-center justify-between gap-2 ${
                docContextError
                  ? 'bg-amber-500/10 border-amber-500/25 text-amber-600 dark:text-amber-400'
                  : 'bg-brand/8 border-brand/20 text-ink'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <FileText size={14} className={docContextError ? 'text-amber-500 flex-shrink-0' : 'text-brand flex-shrink-0'} />
                {activeSingleDoc ? (
                  <p className="truncate">
                    <span className="text-inkMuted">Chatting with: </span>
                    <strong className="font-semibold text-ink">{activeSingleDoc.name}</strong>
                    {docContextError && (
                      <span className="ml-2 text-amber-600 dark:text-amber-400">— {docContextError}</span>
                    )}
                  </p>
                ) : (
                  <p className="truncate">{docContextError}</p>
                )}
              </div>
              <div className="flex items-center gap-2 flex-shrink-0">
                {activeSingleDoc && (activeSingleDoc.pages || activeSingleDoc.chunks) ? (
                  <span className="hidden sm:inline font-mono text-[11px] text-inkMuted">
                    {activeSingleDoc.pages || 1}p · {activeSingleDoc.chunks || 0}c
                  </span>
                ) : null}
                <button
                  type="button"
                  onClick={() => {
                    setSelectedDocIds([]);
                    setDocContextError('');
                    if (activeSessionId) {
                      setActiveSessionId(null);
                      setMessages([]);
                      setPanelState(EMPTY_PANEL_STATE);
                    }
                    navigate('/assistant', { replace: true });
                  }}
                  title="Clear document filter and chat with all documents"
                  aria-label="Clear selected document"
                  className="p-0.5 rounded hover:bg-mutedSurface text-inkMuted hover:text-ink transition-colors"
                >
                  <X size={13} />
                </button>
              </div>
            </div>
          )}

          {/* Messages Stream */}
          <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-6">
            {messages.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center p-4 space-y-4">
                <span className="brand-ring scale-[1.6]" aria-hidden="true" />

                <div>
                  <h3 className="page-title font-content">
                    {activeSingleDoc ? 'Ask about this document' : 'What would you like to know?'}
                  </h3>
                  <p className="text-xs text-inkMuted max-w-md mt-1 leading-relaxed">
                    {activeSingleDoc
                      ? `Answers in this conversation will be grounded strictly in ${activeSingleDoc.name}.`
                      : 'Query single or multiple documents across Q&A, Executive Summary, Technical Brief, Structured Table, or Outline modes with verifiable citations.'}
                  </p>
                </div>

                <div className="w-full max-w-md space-y-2 pt-1">
                  {suggestedQuestions.map((prompt, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => handleSend(prompt)}
                      className="w-full text-left p-3 rounded-lg surface-muted hover:border-brand/45 text-xs text-inkSecondary hover:text-ink transition-colors flex items-center justify-between gap-2"
                    >
                      <span className="line-clamp-1">{prompt}</span>
                      <ChevronRight size={14} className="text-brand flex-shrink-0" />
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, msgIdx) => {
                const isLastAi =
                  msg.sender === 'ai' && msgIdx === messages.length - 1;
                const uiFlags = getMessageUiFlags(msg);
                const isHoveredActionOpen =
                  activeActionMsgId === msg.id || copiedId === msg.id;

                return (
                  <div
                    key={msg.id}
                    data-testid={`chat-message-${msg.sender}`}
                    data-message-type={uiFlags.messageType}
                    onClick={() => {
                      if (uiFlags.isConversationalStyle && msg.sender === 'ai') {
                        setActiveActionMsgId((prev) => (prev === msg.id ? null : msg.id));
                      }
                    }}
                    className={`group flex gap-3 ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}
                  >
                    {msg.sender === 'ai' && (
                      <div className="w-8 h-8 rounded-lg bg-brandSolid text-white flex items-center justify-center flex-shrink-0 mt-1">
                        <Bot size={16} />
                      </div>
                    )}

                    <div
                      className={`min-w-0 max-w-[92%] sm:max-w-[84%] space-y-2 ${
                        msg.sender === 'user' ? 'text-right' : 'text-left'
                      }`}
                    >
                      <div
                        className={`px-4 py-3.5 rounded-2xl text-[14.5px] leading-[1.68] min-w-0 break-words overflow-x-auto ${
                          msg.sender === 'user'
                            ? 'btn-primary rounded-tr-sm text-left'
                            : msg.isAbstention ||
                                msg.engineInfo?.provider === 'abstention_guard' ||
                                /couldn't find sufficient supporting evidence/i.test(msg.text || '')
                              ? 'bg-amber-500/8 border border-amber-500/25 text-ink rounded-tl-sm'
                              : 'surface-muted text-ink rounded-tl-sm'
                        }`}
                      >
                        {msg.sender === 'ai' &&
                          (msg.isAbstention ||
                            msg.engineInfo?.provider === 'abstention_guard' ||
                            /couldn't find sufficient supporting evidence/i.test(msg.text || '')) && (
                            <div className="flex items-center gap-1.5 text-[11.5px] font-semibold text-amber-600 dark:text-amber-400 mb-1.5">
                              <AlertCircle size={13} />
                              <span>Insufficient supporting evidence</span>
                            </div>
                          )}
                        {renderMessageContent(msg)}
                      </div>

                      {/* Clean, minimal message footer (no technical model badges or auto-expanded claim cards) */}
                      {uiFlags.isConversationalStyle ? (
                        msg.sender === 'ai' && (
                          <div
                            data-testid={`casual-actions-${msg.id}`}
                            className={`flex items-center gap-3 text-[12px] text-inkMuted transition-all duration-150 overflow-hidden ${
                              isHoveredActionOpen
                                ? 'max-h-6 opacity-100 pt-0.5'
                                : 'max-h-0 opacity-0 group-hover:max-h-6 group-hover:opacity-100 group-hover:pt-0.5 group-focus-within:max-h-6 group-focus-within:opacity-100 group-focus-within:pt-0.5'
                            }`}
                          >
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleCopy(msg.id, msg.text, true);
                              }}
                              className="hover:text-ink flex items-center gap-1"
                            >
                              {copiedId === msg.id ? (
                                <Check size={11} className="text-emerald-500" />
                              ) : (
                                <Copy size={11} />
                              )}
                              <span>{copiedId === msg.id ? 'Copied' : 'Copy'}</span>
                            </button>
                            {isLastAi && !isAnswering && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleRegenerateLast();
                                }}
                                className="hover:text-brand flex items-center gap-1"
                              >
                                <RotateCw size={11} />
                                <span>Regenerate</span>
                              </button>
                            )}
                          </div>
                        )
                      ) : (
                        <div
                          data-testid={`message-footer-${msg.id}`}
                          className={`flex flex-wrap items-center gap-3 text-[12px] text-inkMuted px-0.5 ${
                            msg.sender === 'user' ? 'justify-end' : 'justify-start'
                          }`}
                        >
                          {msg.sender === 'ai' && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleCopy(msg.id, msg.text, true)}
                                className="hover:text-ink flex items-center gap-1 transition-colors"
                              >
                                {copiedId === msg.id ? (
                                  <Check size={11} className="text-emerald-500" />
                                ) : (
                                  <Copy size={11} />
                                )}
                                <span>{copiedId === msg.id ? 'Copied' : 'Copy'}</span>
                              </button>
                              {isLastAi && !isAnswering && (
                                <button
                                  type="button"
                                  onClick={handleRegenerateLast}
                                  className="hover:text-brand flex items-center gap-1 transition-colors"
                                >
                                  <RotateCw size={11} />
                                  <span>Regenerate</span>
                                </button>
                              )}
                              {uiFlags.hasEvidence && (() => {
                                const uniqueSources = getUniqueReadableSources(msg.evidenceList);
                                const isOpen = expandedSourcesMsgId === msg.id;
                                return (
                                  <button
                                    type="button"
                                    data-testid={`sources-toggle-${msg.id}`}
                                    onClick={() =>
                                      setExpandedSourcesMsgId((prev) =>
                                        prev === msg.id ? null : msg.id
                                      )
                                    }
                                    className="hover:text-ink flex items-center gap-1 transition-colors"
                                  >
                                    <span>
                                      {isOpen
                                        ? 'Hide sources'
                                        : `Sources (${uniqueSources.length})`}
                                    </span>
                                  </button>
                                );
                              })()}
                              {uiFlags.showClaims && (() => {
                                const isVerifyOpen = expandedVerifyMsgId === msg.id;
                                return (
                                  <button
                                    type="button"
                                    data-testid={`evidence-verification-toggle-${msg.id}`}
                                    onClick={() =>
                                      setExpandedVerifyMsgId((prev) =>
                                        prev === msg.id ? null : msg.id
                                      )
                                    }
                                    className="hover:text-ink flex items-center gap-1 transition-colors"
                                  >
                                    <ShieldCheck size={12} className={isVerifyOpen ? 'text-brand' : ''} />
                                    <span>
                                      {isVerifyOpen
                                        ? 'Hide Evidence Verification'
                                        : `Evidence Verification (${msg.claims.length})`}
                                    </span>
                                  </button>
                                );
                              })()}
                              {Array.isArray(msg.multiHopTrace) && msg.multiHopTrace.length > 0 && (() => {
                                const isHopOpen = expandedHopMsgId === msg.id;
                                return (
                                  <button
                                    type="button"
                                    data-testid={`multihop-toggle-${msg.id}`}
                                    onClick={() =>
                                      setExpandedHopMsgId((prev) => (prev === msg.id ? null : msg.id))
                                    }
                                    className="hover:text-ink flex items-center gap-1 transition-colors"
                                  >
                                    <GitFork size={12} className={isHopOpen ? 'text-brand' : ''} />
                                    <span>
                                      {isHopOpen
                                        ? 'Hide Multi-Hop'
                                        : `Multi-Hop (${msg.multiHopTrace.length})`}
                                    </span>
                                  </button>
                                );
                              })()}
                              {Array.isArray(msg.tableEvidence) && msg.tableEvidence.length > 0 && (() => {
                                const isTblOpen = expandedTableMsgId === msg.id;
                                return (
                                  <button
                                    type="button"
                                    data-testid={`table-evidence-toggle-${msg.id}`}
                                    onClick={() =>
                                      setExpandedTableMsgId((prev) => (prev === msg.id ? null : msg.id))
                                    }
                                    className="hover:text-ink flex items-center gap-1 transition-colors"
                                  >
                                    <TableIcon size={12} className={isTblOpen ? 'text-brand' : ''} />
                                    <span>
                                      {isTblOpen
                                        ? 'Hide Tables'
                                        : `Table Evidence (${msg.tableEvidence.length})`}
                                    </span>
                                  </button>
                                );
                              })()}
                            </>
                          )}
                          {msg.sender === 'user' && (
                            <span className="text-[11.5px] opacity-80">{msg.timestamp}</span>
                          )}
                        </div>
                      )}

                      {/* Optional On-Demand Readable Sources Drawer (collapsed by default) */}
                      {msg.sender === 'ai' &&
                        uiFlags.hasEvidence &&
                        expandedSourcesMsgId === msg.id && (
                          <div
                            data-testid={`sources-drawer-${msg.id}`}
                            className="p-3 rounded-xl surface-panel border border-borderSubtle space-y-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-ink">Documents used</span>
                              {uiFlags.showClaims && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedClaimsMsgId((prev) =>
                                      prev === msg.id ? null : msg.id
                                    )
                                  }
                                  className="text-brand hover:underline underline-offset-2 text-[11.5px]"
                                >
                                  {expandedClaimsMsgId === msg.id
                                    ? 'Hide verification details'
                                    : 'View verification details'}
                                </button>
                              )}
                            </div>
                            <ul className="space-y-1.5">
                              {getUniqueReadableSources(msg.evidenceList).map(({ key, title, loc, ev }) => (
                                <li key={key}>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setPanelState({
                                        mode: 'evidence',
                                        messageId: msg.id,
                                        selectedClaimId: null,
                                        linkedEvidence: msg.evidenceList,
                                        activeIndex: Math.max(
                                          0,
                                          msg.evidenceList.findIndex((item) => item.id === ev.id)
                                        ),
                                      });
                                      openEvidenceInspector();
                                    }}
                                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-mutedSurface transition-colors space-y-1"
                                  >
                                    <span className="flex items-center justify-between gap-2 text-ink">
                                      <span className="truncate font-medium">{title}</span>
                                      <span className="text-[11.5px] text-inkMuted whitespace-nowrap">
                                        {loc}
                                      </span>
                                    </span>
                                    {ev.passage && (
                                      <span className="block text-[11.5px] text-inkMuted line-clamp-2 leading-relaxed">
                                        {ev.passage}
                                      </span>
                                    )}
                                  </button>
                                </li>
                              ))}
                            </ul>

                            {uiFlags.showClaims && expandedClaimsMsgId === msg.id && (
                              <div className="pt-2 border-t border-borderSubtle space-y-1.5" data-testid={`claims-section-${msg.id}`}>
                                {msg.claims.map((claim) => {
                                  const isClaimSelected =
                                    panelState.messageId === msg.id &&
                                    panelState.selectedClaimId === claim.id;
                                  return (
                                    <div
                                      key={claim.id}
                                      role="button"
                                      tabIndex={0}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        handleSelectClaim(msg, claim);
                                      }}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === ' ') {
                                          e.preventDefault();
                                          handleSelectClaim(msg, claim);
                                        }
                                      }}
                                      className={`p-2 rounded-lg border text-xs cursor-pointer transition-colors flex items-start justify-between gap-2 ${
                                        isClaimSelected
                                          ? 'border-brand bg-brand/10'
                                          : 'border-borderSubtle hover:border-borderStrong'
                                      }`}
                                    >
                                      <p className="flex-1 text-left text-ink text-[12px] leading-snug">
                                        {claim.text}
                                      </p>
                                      <EvidenceBadge
                                        status={
                                          claim.verificationStatus === 'CONTRADICTED'
                                            ? 'CONTRADICTED'
                                            : claim.status
                                        }
                                        size="sm"
                                      />
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        )}

                      {/* Expandable Claim-Level Evidence Verification Panel (collapsed by default) */}
                      {msg.sender === 'ai' &&
                        uiFlags.showClaims &&
                        expandedVerifyMsgId === msg.id && (() => {
                          const claimsList = msg.claims || [];
                          const countOf = (st, enumVal) =>
                            claimsList.filter(
                              (c) => c.status === st || c.verificationStatus === enumVal
                            ).length;
                          const nSup = countOf('Supported', 'SUPPORTED');
                          const nPart = countOf('Partially Supported', 'PARTIALLY_SUPPORTED');
                          const nUnsup = countOf('Unsupported', 'UNSUPPORTED');
                          const nContra = countOf('Conflicting', 'CONTRADICTED');
                          return (
                            <div
                              data-testid={`evidence-verification-panel-${msg.id}`}
                              className="p-3.5 rounded-xl surface-panel border border-borderSubtle space-y-2.5 text-xs"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                                  <ShieldCheck size={14} className="text-brand" />
                                  <span>Evidence Verification</span>
                                </span>
                                <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
                                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
                                    {nSup} Supported
                                  </span>
                                  <span className="px-2 py-0.5 rounded-full bg-amber-500/12 text-amber-700 dark:text-amber-300 border border-amber-500/30">
                                    {nPart} Partial
                                  </span>
                                  <span className="px-2 py-0.5 rounded-full bg-rose-500/12 text-rose-700 dark:text-rose-300 border border-rose-500/30">
                                    {nUnsup} Unsupported
                                  </span>
                                  <span className="px-2 py-0.5 rounded-full bg-orange-500/12 text-orange-700 dark:text-orange-300 border border-orange-500/30">
                                    {nContra} Contradicted
                                  </span>
                                </div>
                              </div>

                              {(msg.engineInfo?.verification_fallback_used ||
                                msg.retrievalDiagnostics?.verification_fallback_used) && (
                                <p className="text-[11px] text-amber-600 dark:text-amber-400">
                                  Fallback verifier active:{' '}
                                  {msg.engineInfo?.verification_fallback_reason ||
                                    msg.retrievalDiagnostics?.verification_fallback_reason ||
                                    'Neural NLI model unavailable.'}
                                </p>
                              )}

                              <div className="space-y-2">
                                {claimsList.map((claim) => {
                                  const isClaimSelected =
                                    panelState.messageId === msg.id &&
                                    panelState.selectedClaimId === claim.id;
                                  const badgeStatus =
                                    claim.verificationStatus === 'CONTRADICTED'
                                      ? 'CONTRADICTED'
                                      : claim.status;
                                  const supp = claim.supportingEvidence;
                                  const srcDoc =
                                    supp?.documentName ||
                                    (claim.status !== 'Unsupported' ? claim.source_document : null);
                                  const srcLoc =
                                    supp?.pageOrSheet ||
                                    (claim.status !== 'Unsupported' ? claim.page_or_sheet : null);
                                  const snippet =
                                    supp?.snippet ||
                                    (claim.status !== 'Unsupported' ? claim.original_passage : '');

                                  return (
                                    <div
                                      key={claim.id}
                                      role="button"
                                      tabIndex={0}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        handleSelectClaim(msg, claim);
                                      }}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === ' ') {
                                          e.preventDefault();
                                          handleSelectClaim(msg, claim);
                                        }
                                      }}
                                      className={`p-2.5 rounded-lg border text-left space-y-1.5 cursor-pointer transition-colors ${
                                        isClaimSelected
                                          ? 'border-brand bg-brand/10'
                                          : 'border-borderSubtle hover:border-borderStrong'
                                      }`}
                                    >
                                      <div className="flex items-start justify-between gap-2">
                                        <p className="flex-1 text-ink text-[12px] leading-snug font-medium">
                                          {claim.text}
                                        </p>
                                        <EvidenceBadge status={badgeStatus} size="sm" />
                                      </div>

                                      {srcDoc && srcDoc !== 'Unknown Document' && (
                                        <div className="flex items-center justify-between gap-2 text-[11px] text-inkMuted">
                                          <span className="truncate font-medium text-brand">
                                            {srcDoc}
                                          </span>
                                          {srcLoc && srcLoc !== 'N/A' && (
                                            <span className="font-mono whitespace-nowrap">
                                              {srcLoc}
                                            </span>
                                          )}
                                        </div>
                                      )}

                                      {snippet && (
                                        <p className="text-[11px] text-inkMuted italic line-clamp-2 leading-relaxed">
                                          "{snippet}"
                                        </p>
                                      )}

                                      {claim.explanation && (
                                        <p className="text-[11px] text-inkSecondary">
                                          {claim.explanation}
                                        </p>
                                      )}

                                      {claim.nliScores && (
                                        <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[10.5px] font-mono text-inkMuted">
                                          <span className="text-emerald-600 dark:text-emerald-400">
                                            Entail {Math.round((claim.nliScores.entailment || 0) * 100)}%
                                          </span>
                                          <span>
                                            Neutral {Math.round((claim.nliScores.neutral || 0) * 100)}%
                                          </span>
                                          <span className="text-orange-600 dark:text-orange-400">
                                            Contra {Math.round((claim.nliScores.contradiction || 0) * 100)}%
                                          </span>
                                        </div>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          );
                        })()}

                      {/* Expandable Multi-Hop Reasoning Trace (collapsed by default) */}
                      {msg.sender === 'ai' &&
                        expandedHopMsgId === msg.id &&
                        Array.isArray(msg.multiHopTrace) &&
                        msg.multiHopTrace.length > 0 && (
                          <MultiHopVisualizer
                            trace={msg.multiHopTrace}
                            gaps={msg.missingEvidenceGaps || []}
                            diagnostics={msg.reasoningDiagnostics || null}
                          />
                        )}

                      {/* Expandable Structured Table Evidence Inspector (collapsed by default) */}
                      {msg.sender === 'ai' &&
                        expandedTableMsgId === msg.id &&
                        Array.isArray(msg.tableEvidence) &&
                        msg.tableEvidence.length > 0 && (
                          <TableEvidenceInspector tables={msg.tableEvidence} compact />
                        )}

                      {/* Grounded Follow-Up Suggestion Chips */}
                      {msg.sender === 'ai' &&
                        !uiFlags.isConversationalStyle &&
                        isLastAi &&
                        Array.isArray(msg.followUpQuestions) &&
                        msg.followUpQuestions.length > 0 && (
                          <div className="pt-1 flex flex-wrap gap-1.5">
                            {msg.followUpQuestions.map((fq, fIdx) => (
                              <button
                                key={fIdx}
                                type="button"
                                onClick={() => handleSend(fq)}
                                className="px-2.5 py-1 rounded-full btn-secondary text-[12px] text-left hover:border-brand/50"
                              >
                                {fq}
                              </button>
                            ))}
                          </div>
                        )}
                    </div>

                    {msg.sender === 'user' && (
                      <div className="w-8 h-8 rounded-lg surface-muted border border-borderSubtle text-ink flex items-center justify-center flex-shrink-0 mt-1">
                        <User size={15} />
                      </div>
                    )}
                  </div>
                );
              })
            )}

            {isAnswering && (
              <div className="flex gap-3 items-center">
                <div className="w-8 h-8 rounded-full border-2 border-brand border-t-transparent animate-spin flex-shrink-0" aria-hidden="true" />
                <div className="surface-muted border border-brand/30 p-3.5 rounded-xl flex items-center justify-between gap-4 flex-1">
                  <div>
                    <div className="flex items-center gap-2 text-xs font-semibold text-brand">
                      <Sparkles size={13} />
                      <span>Finding and checking evidence…</span>
                    </div>
                    <p className="text-[12px] text-inkMuted mt-0.5">
                      Refining query, searching indexed passages, ranking relevance, and verifying claims...
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleStopGeneration}
                    className="px-2.5 py-1 rounded-md bg-rose-500/15 text-rose-500 text-xs font-semibold flex items-center gap-1 hover:bg-rose-500/25"
                  >
                    <Square size={11} />
                    <span>Stop</span>
                  </button>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Prompt Composer */}
          <div className="p-3 sm:p-4 border-t border-borderSubtle surface-muted">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="flex items-center gap-2"
            >
              <input
                type="text"
                value={inputQuestion}
                onChange={(e) => setInputQuestion(e.target.value)}
                placeholder={`Ask in ${RESEARCH_MODES.find((m) => m.id === researchMode)?.label} mode...`}
                disabled={isAnswering}
                className="flex-1 min-w-0 text-xs sm:text-sm px-4 py-2.5 rounded-lg input-field disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={!inputQuestion.trim() || isAnswering}
                aria-label="Send message"
                className="p-2.5 rounded-lg btn-primary disabled:opacity-40 flex-shrink-0"
              >
                <Send size={15} />
              </button>
            </form>
          </div>
        </div>

        {/* RIGHT COLUMN (Desktop): Resizable & Collapsible Evidence & Retrieval Diagnostics Inspector */}
        {effectiveRightCollapsed ? (
          <div
            data-testid="right-evidence-collapsed-rail"
            style={{ width: `${COLLAPSED_RAIL_WIDTH}px` }}
            className="hidden lg:flex flex-shrink-0 ml-2 surface-panel rounded-xl flex-col items-center py-3 gap-3 overflow-hidden transition-[width] duration-200 ease-out"
          >
            <button
              type="button"
              data-testid="expand-right-panel"
              aria-label="Expand Evidence Panel"
              title="Expand Evidence Panel"
              onClick={() => {
                setManualRightOverride(true);
                setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: false }));
              }}
              className="p-2 rounded-lg btn-secondary text-ink hover:text-brand"
            >
              <PanelRightOpen size={15} />
            </button>
            <button
              type="button"
              aria-label="Inspect Evidence"
              title="Inspect Evidence"
              onClick={() => {
                setRightTab('evidence');
                setManualRightOverride(true);
                setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: false }));
              }}
              className={`p-2 rounded-lg border transition-colors ${
                activeEvidence
                  ? 'bg-brand/12 text-brand border-brand/30'
                  : 'btn-secondary text-inkMuted hover:text-ink'
              }`}
            >
              <ShieldCheck size={14} />
            </button>
            <button
              type="button"
              aria-label="Inspect Diagnostics"
              title="Inspect Diagnostics"
              onClick={() => {
                setRightTab('diagnostics');
                setManualRightOverride(true);
                setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: false }));
              }}
              className="p-2 rounded-lg btn-secondary text-inkMuted hover:text-ink"
            >
              <Activity size={14} />
            </button>
            <span
              className="mt-auto mb-2 text-[12px] font-semibold text-inkMuted select-none"
              style={{ writingMode: 'vertical-rl' }}
            >
              Evidence
            </span>
          </div>
        ) : (
          <>
            <ResizeHandle
              side="right"
              currentWidth={resolvedWidths.rightRendered}
              minWidth={RIGHT_PANEL_BOUNDS.min}
              maxWidth={resolvedWidths.rightMaxAllowed}
              defaultWidth={RIGHT_PANEL_BOUNDS.default}
              onResize={(nextW) => {
                setManualRightOverride(true);
                setLayoutPrefs((prev) => ({ ...prev, rightWidth: nextW, rightCollapsed: false }));
              }}
              onDragStateChange={setIsResizingRight}
              ariaLabel="Resize Evidence panel"
              testId="resize-handle-right"
            />
            <div
              data-testid="right-evidence-panel"
              style={{ width: `${resolvedWidths.rightRendered}px` }}
              className={`hidden lg:flex flex-shrink-0 surface-panel rounded-xl flex-col overflow-hidden ${
                isResizing ? '' : 'transition-[width] duration-200 ease-out'
              }`}
            >
              {renderEvidenceTabBar({
                isDesktopCollapse: true,
                onClose: () => {
                  setManualRightOverride(false);
                  setLayoutPrefs((prev) => ({ ...prev, rightCollapsed: true }));
                },
              })}
              {renderEvidencePanelBody()}
            </div>
          </>
        )}
      </div>

      {/* Mobile / Tablet Evidence & Diagnostics Drawer */}
      <AnimatePresence>
        {mobileEvidenceOpen && (
          <motion.div
            key="mobile-evidence-drawer"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="fixed inset-0 z-50 lg:hidden flex justify-end"
            data-testid="mobile-evidence-drawer"
          >
            <div
              onClick={() => setMobileEvidenceOpen(false)}
              className="fixed inset-0 bg-black/50 backdrop-blur-xs"
            />
            <motion.div
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ duration: 0.18 }}
              className="relative w-80 sm:w-96 max-w-[90vw] h-full surface-elevated z-50 flex flex-col"
            >
              {renderEvidenceTabBar({
                isDesktopCollapse: false,
                onClose: () => setMobileEvidenceOpen(false),
              })}
              {renderEvidencePanelBody()}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Mobile Sessions Drawer */}
      <AnimatePresence>
        {mobileSessionsOpen && (
          <motion.div
            key="mobile-sessions-drawer"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="fixed inset-0 z-50 lg:hidden flex"
            data-testid="mobile-sessions-drawer"
          >
            <div
              onClick={() => setMobileSessionsOpen(false)}
              className="fixed inset-0 bg-black/50 backdrop-blur-xs"
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ duration: 0.18 }}
              className="relative w-72 max-w-[85vw] h-full surface-elevated z-50 flex flex-col"
            >
              <div className="p-3.5 border-b border-borderSubtle flex items-center justify-between">
                <span className="text-xs font-bold text-ink">Research Sessions</span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={handleNewChat}
                    className="px-2 py-1 rounded-md btn-primary text-[12px] font-semibold"
                  >
                    + New
                  </button>
                  <button
                    type="button"
                    data-testid="close-mobile-sessions"
                    aria-label="Close Research Sessions"
                    onClick={() => setMobileSessionsOpen(false)}
                    className="p-1 text-inkMuted hover:text-ink"
                  >
                    <X size={16} />
                  </button>
                </div>
              </div>
              <div className="flex-1 overflow-y-auto p-2 space-y-1">{renderSessionItems()}</div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
