import api from './api';

export const exportService = {
  downloadReport: async ({
    reportType = 'evidence_audit',
    format = 'pdf',
    chatId = null,
    documentId = null,
    documentIds = null,
    statusFilter = null,
    topic = null,
  }) => {
    const response = await api.post(
      '/api/export/report',
      {
        report_type: reportType,
        format,
        chat_id: chatId,
        document_id: documentId && documentId !== 'all' ? documentId : null,
        document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
        status_filter: statusFilter && statusFilter !== 'all' ? statusFilter : null,
        topic: topic || null,
      },
      { responseType: 'blob' }
    );

    const disposition = response.headers?.['content-disposition'] || '';
    const match = disposition.match(/filename="?([^"]+)"?/i);
    const filename = match?.[1] || `EvidenceAI_${reportType}.${format}`;

    const blob = new Blob([response.data]);
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
    return filename;
  },
};

