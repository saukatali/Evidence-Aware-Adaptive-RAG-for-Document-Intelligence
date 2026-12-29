import api from './api';
import { mockChatSessions } from '../mock/mockData';

const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true';
let localSessions = [...mockChatSessions];

export const chatService = {
  getChatSessions: async () => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 200));
      return { data: localSessions };
    }
    const response = await api.get('/api/chat/sessions');
    return response.data;
  },

  getChatById: async (id) => {
    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 200));
      const session = localSessions.find((s) => s.id === id) || localSessions[0];
      return { data: session };
    }
    const response = await api.get(`/api/chat/sessions/${id}`);
    return response.data;
  },

  askQuestion: async (chatId, question, docOrOptions = null, signal = undefined) => {
    const isOptionsObj =
      docOrOptions !== null && typeof docOrOptions === 'object' && !Array.isArray(docOrOptions);
    const opts = isOptionsObj ? docOrOptions : { documentId: docOrOptions };
    const effectiveSignal = opts.signal || signal;

    if (USE_MOCK) {
      await new Promise((r) => setTimeout(r, 400));
      const session = localSessions.find((s) => s.id === chatId);
      const qClean = (question || '').trim();
      const qLow = qClean.toLowerCase();
      const isCasualMock = /^(?:h+i+|hello+|hey+|how are you|thanks?|thank you|good (?:morning|afternoon|evening)|bye|goodbye|who are you)[!?.~\s]*$/i.test(
        qClean
      );
      const hasExplicitDocMock = /\b(my|this|the|uploaded|selected)\s+(doc|document|file|pdf|ppt|slide)|slide\s*\d+|summarize|compare\b/i.test(
        qLow
      );
      const isGeneralMock =
        !isCasualMock &&
        !hasExplicitDocMock &&
        !opts.documentId &&
        !(Array.isArray(opts.documentIds) && opts.documentIds.length > 0) &&
        /^(what is|what are|define|explain|how does)\b/i.test(qLow);

      const userMessage = {
        id: `msg-${Date.now()}-u`,
        sender: 'user',
        text: question,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      let aiMessage;
      if (isCasualMock) {
        let reply = 'Hello! How can I help you today?';
        if (qLow.includes('how are you')) reply = "I'm doing great, thank you for asking! How can I help you today?";
        else if (qLow.includes('thank')) reply = "You're welcome! Let me know if there's anything else I can help with.";
        else if (qLow.includes('bye')) reply = 'Goodbye! Feel free to come back anytime.';

        aiMessage = {
          id: `msg-${Date.now()}-ai`,
          sender: 'ai',
          text: reply,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          messageType: 'casual',
          showVerification: false,
          claims: [],
          evidenceList: [],
          followUpQuestions: [],
        };
      } else if (isGeneralMock) {
        aiMessage = {
          id: `msg-${Date.now()}-ai`,
          sender: 'ai',
          text: `General explanation for **${qClean}**: Hybrid retrieval blends dense vector search with sparse BM25 keyword matching cleanly. Ask about your uploaded documents to trigger cited verification.`,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          messageType: 'general_knowledge',
          showVerification: false,
          claims: [],
          evidenceList: [],
          followUpQuestions: [],
        };
      } else {
        const matchedEvidence = [
          {
            id: 'ev-dyn-1',
            citationRef: '[1]',
            documentId: opts.documentId || 'doc-1',
            documentName: 'Research_Paper.pdf',
            page: 4,
            relevanceScore: 0.95,
            status: 'Supported',
            passage: `Relevant passage addressing: "${question}". Adaptive hybrid retrieval combines dense vectors with BM25 tokens.`,
            claimAssociation: 'Retrieval verified through dense-sparse reciprocal rank fusion.',
          },
        ];

        aiMessage = {
          id: `msg-${Date.now()}-ai`,
          sender: 'ai',
          text: `Verified response for **"${question}"**:\n\n1. Grounded hybrid retrieval located matching passages across selected sources [1].`,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          messageType: 'document_qa',
          showVerification: true,
          claims: [
            {
              id: `cl-${Date.now()}-1`,
              text: 'Grounded hybrid retrieval located matching passages across selected sources.',
              status: 'Supported',
              evidenceId: 'ev-dyn-1',
              citationRefs: ['[1]'],
            },
          ],
          evidenceList: matchedEvidence,
          followUpQuestions: ['Summarize limitations or quantitative metrics for this topic?'],
        };
      }

      if (session) {
        session.messages.push(userMessage, aiMessage);
      }
      return { data: aiMessage };
    }

    const cleanDocIds = Array.isArray(opts.documentIds)
      ? opts.documentIds.filter((id) => id && id !== 'all')
      : undefined;
    const singleDocId =
      !cleanDocIds && opts.documentId && opts.documentId !== 'all' ? opts.documentId : null;

    const response = await api.post(
      '/api/chat/ask',
      {
        chat_id: chatId || null,
        conversation_id: chatId || null,
        question,
        document_id: singleDocId,
        document_ids: cleanDocIds && cleanDocIds.length > 0 ? cleanDocIds : null,
        mode: opts.mode || 'qa',
        include_history: opts.includeHistory !== undefined ? opts.includeHistory : true,
        clear_context: Boolean(opts.clearContext),
        file_types: opts.fileTypes && opts.fileTypes.length > 0 ? opts.fileTypes : null,
      },
      { signal: effectiveSignal }
    );
    return response.data;
  },

  createChatSession: async (title, documentId) => {
    if (USE_MOCK) {
      const newSession = {
        id: `chat-${Date.now()}`,
        title: title || 'New Verification Session',
        createdAt: new Date().toLocaleDateString('en-US'),
        documentId: documentId || 'doc-1',
        documentName: 'Research_Paper.pdf',
        messages: [],
      };
      localSessions.unshift(newSession);
      return { data: newSession };
    }
    const response = await api.post('/api/chat/sessions', {
      title,
      document_id: documentId && documentId !== 'all' ? documentId : null,
    });
    return response.data;
  },

  renameChatSession: async (id, newTitle) => {
    if (USE_MOCK) {
      const s = localSessions.find((item) => item.id === id);
      if (s) s.title = newTitle;
      return { success: true };
    }
    const response = await api.patch(`/api/chat/sessions/${id}`, { title: newTitle });
    return response.data;
  },

  clearChatSession: async (id) => {
    if (USE_MOCK) {
      const s = localSessions.find((item) => item.id === id);
      if (s) s.messages = [];
      return { success: true };
    }
    const response = await api.post(`/api/chat/sessions/${id}/clear`);
    return response.data;
  },

  deleteChatSession: async (id) => {
    if (USE_MOCK) {
      localSessions = localSessions.filter((s) => s.id !== id);
      return { success: true };
    }
    const response = await api.delete(`/api/chat/sessions/${id}`);
    return response.data;
  },
};
