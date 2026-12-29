import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'motion/react';
import {
  MessageSquare,
  Search,
  Plus,
  Trash2,
  Edit2,
  Calendar,
  FileText,
  ArrowRight,
  Check,
  X,
  Download,
} from 'lucide-react';
import { chatService } from '../services/chatService';
import { exportService } from '../services/exportService';
import LoadingSpinner from '../components/common/LoadingSpinner';
import EmptyState from '../components/common/EmptyState';
import toast from 'react-hot-toast';

export default function ChatHistory() {
  const navigate = useNavigate();
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');

  const [renamingId, setRenamingId] = useState(null);
  const [newTitle, setNewTitle] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const loadSessions = async () => {
    setLoading(true);
    try {
      const res = await chatService.getChatSessions();
      setSessions(res.data || []);
    } catch {
      toast.error('Failed to load research history');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSessions();
  }, []);

  const handleStartRename = (s, e) => {
    e.stopPropagation();
    setRenamingId(s.id);
    setNewTitle(s.title);
  };

  const handleSaveRename = async (id, e) => {
    e.stopPropagation();
    if (!newTitle.trim()) return;
    try {
      await chatService.renameChatSession(id, newTitle.trim());
      toast.success('Session renamed');
      setRenamingId(null);
      loadSessions();
    } catch {
      toast.error('Failed to rename session');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      await chatService.deleteChatSession(deleteTarget.id);
      toast.success('Session deleted');
      setDeleteTarget(null);
      loadSessions();
    } catch {
      toast.error('Failed to delete session');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleQuickExport = async (sessionId, format, e) => {
    e.stopPropagation();
    try {
      const fn = await exportService.downloadReport({
        reportType: 'chat_session',
        format,
        chatId: sessionId,
      });
      toast.success(`Exported ${fn}`);
    } catch {
      toast.error('Could not export session');
    }
  };

  const filteredSessions = sessions.filter(
    (s) =>
      (s.title || '').toLowerCase().includes(search.toLowerCase()) ||
      (s.documentName || '').toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6 pb-8 content-bricolage">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="page-title">
            Chat History
          </h1>
          <p className="page-intro">
            Search, rename, resume, or export saved research conversations and citations.
          </p>
        </div>

        <button
          type="button"
          onClick={() => navigate('/assistant')}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg btn-primary text-xs font-semibold self-start sm:self-auto"
        >
          <Plus size={15} />
          <span>New Research Session</span>
        </button>
      </div>

      <div className="surface-panel rounded-xl p-4">
        <div className="relative max-w-md">
          <Search size={15} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-inkMuted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search sessions by title or document..."
            className="w-full pl-9 pr-4 py-2 text-xs rounded-lg input-field"
          />
        </div>
      </div>

      {loading ? (
        <LoadingSpinner size="lg" text="Loading session archive..." />
      ) : filteredSessions.length === 0 ? (
        <EmptyState
          title="No sessions found"
          description="No recorded conversations match your search."
          actionButton={
            <button
              type="button"
              onClick={() => navigate('/assistant')}
              className="px-4 py-2 btn-primary text-xs font-semibold rounded-lg"
            >
              Start Research Session
            </button>
          }
        />
      ) : (
        <div className="surface-panel rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-borderSubtle surface-muted text-inkMuted font-semibold">
                  <th className="py-3.5 px-4">Session Title</th>
                  <th className="py-3.5 px-4">Target Context</th>
                  <th className="py-3.5 px-4">Turns</th>
                  <th className="py-3.5 px-4">Created</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle">
                {filteredSessions.map((session) => (
                  <tr
                    key={session.id}
                    onClick={() => navigate(`/assistant?chatId=${encodeURIComponent(session.id)}`)}
                    className="hover:bg-mutedSurface/55 cursor-pointer transition-colors group"
                  >
                    <td className="py-3.5 px-4">
                      {renamingId === session.id ? (
                        <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="text"
                            value={newTitle}
                            onChange={(e) => setNewTitle(e.target.value)}
                            className="px-2.5 py-1 rounded-md input-field text-xs font-medium"
                            autoFocus
                          />
                          <button
                            type="button"
                            onClick={(e) => handleSaveRename(session.id, e)}
                            className="p-1 text-emerald-500"
                          >
                            <Check size={14} />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setRenamingId(null);
                            }}
                            className="p-1 text-inkMuted"
                          >
                            <X size={14} />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-3">
                          <div className="w-8 h-8 rounded-lg bg-brand/12 text-brand flex items-center justify-center flex-shrink-0">
                            <MessageSquare size={14} />
                          </div>
                          <div className="min-w-0">
                            <p className="font-semibold text-ink group-hover:text-brand truncate max-w-[260px]">
                              {session.title}
                            </p>
                            {session.messages?.[session.messages.length - 1]?.text && (
                              <span className="text-[12px] text-inkMuted truncate block max-w-[260px]">
                                {session.messages[session.messages.length - 1].text.slice(0, 70)}...
                              </span>
                            )}
                          </div>
                        </div>
                      )}
                    </td>

                    <td className="py-3.5 px-4">
                      <div className="flex items-center gap-1.5 text-inkSecondary">
                        <FileText size={13} className="text-brand flex-shrink-0" />
                        <span className="truncate max-w-[160px]">
                          {session.documentName || 'All Documents'}
                        </span>
                      </div>
                    </td>

                    <td className="py-3.5 px-4">
                      <span className="px-2.5 py-0.5 rounded-md surface-muted font-mono text-xs font-semibold text-inkSecondary">
                        {session.messages?.length || 0} msgs
                      </span>
                    </td>

                    <td className="py-3.5 px-4 text-inkMuted font-mono text-xs">
                      <div className="flex items-center gap-1.5">
                        <Calendar size={12} />
                        <span>{session.createdAt || 'Recent'}</span>
                      </div>
                    </td>

                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={(e) => handleQuickExport(session.id, 'pdf', e)}
                          className="p-1.5 rounded-md text-inkMuted hover:text-brand hover:bg-mutedSurface"
                          title="Export Session PDF"
                        >
                          <Download size={14} />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => handleStartRename(session, e)}
                          className="p-1.5 rounded-md text-inkMuted hover:text-ink hover:bg-mutedSurface"
                          title="Rename"
                        >
                          <Edit2 size={14} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(session)}
                          className="p-1.5 rounded-md text-inkMuted hover:text-rose-500 hover:bg-rose-500/10"
                          title="Delete"
                        >
                          <Trash2 size={14} />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            navigate(`/assistant?chatId=${encodeURIComponent(session.id)}`)
                          }
                          className="p-1.5 rounded-md text-brand hover:bg-brand/10"
                          title="Open in AI Assistant"
                        >
                          <ArrowRight size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <AnimatePresence>
        {deleteTarget && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.96 }}
              className="surface-elevated rounded-2xl max-w-sm w-full p-6 space-y-4"
            >
              <div className="w-10 h-10 rounded-xl bg-rose-500/15 text-rose-500 flex items-center justify-center">
                <Trash2 size={18} />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-bold text-ink">Delete Research Session?</h3>
                <p className="text-xs text-inkMuted leading-relaxed">
                  Remove <span className="font-semibold text-ink">"{deleteTarget.title}"</span> and
                  its saved turn logs?
                </p>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={isDeleting}
                  className="px-4 py-2 rounded-lg btn-secondary text-xs font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleConfirmDelete}
                  disabled={isDeleting}
                  className="px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold disabled:opacity-50"
                >
                  {isDeleting ? 'Deleting...' : 'Delete Session'}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
