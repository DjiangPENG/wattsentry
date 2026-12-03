import { Alert, Button, Empty, Modal, Segmented, Skeleton } from 'antd';
import { useEffect, useState } from 'react';

import { DocumentCard } from './DocumentCard';
import { SiteHeader } from './SiteHeader';
import { DOC_TYPE_LABELS } from './docTypeLabels';
import { listDocuments } from './api';
import type { AuthSession, DocType, KnowledgeDocument } from './types';

type DocFilter = DocType | 'all';

const TYPE_OPTIONS: Array<{ label: string; value: DocFilter }> = [
  { label: '全部', value: 'all' },
  { label: '设备手册', value: 'manual' },
  { label: '故障处理', value: 'fault_guide' },
  { label: '运维规程', value: 'inspection' },
  { label: 'FAQ', value: 'faq' },
];

interface DocumentLibraryPageProps {
  session: AuthSession | null;
  onNavigate: (path: string) => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
  onLogout: () => void;
  onLogin: () => void;
  onConsult: () => void;
}

export function DocumentLibraryPage({
  session,
  onNavigate,
  onOpenProfile,
  onLogout,
  onLogin,
  onConsult,
}: DocumentLibraryPageProps) {
  const [docType, setDocType] = useState<DocFilter>('all');
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<KnowledgeDocument | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    listDocuments(docType, controller.signal)
      .then(setDocuments)
      .catch((reason) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return;
        setError(reason instanceof Error ? reason.message : '文档加载失败');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [docType, reloadKey]);

  const docCount = loading ? '··' : error ? '—' : String(documents.length);

  return (
    <div className="public-page library-page">
      <SiteHeader
        active="documents"
        session={session}
        onNavigate={onNavigate}
        onOpenProfile={onOpenProfile}
        onLogout={onLogout}
        onLogin={onLogin}
      />

      <main className="library-main">
        <div className="library-head">
          <div>
            <h1>运维文档库</h1>
            <p>设备手册、故障处理、运维规程与常见问题，按类型筛选查看。</p>
          </div>
          <div className="library-count">
            <strong>{docCount}</strong>份文档
          </div>
        </div>

        <div className="category-filter" aria-label="按文档类型筛选">
          <Segmented<DocFilter>
            className="library-filter"
            value={docType}
            options={TYPE_OPTIONS}
            onChange={setDocType}
          />
        </div>

        {error ? (
          <Alert
            className="documents-alert"
            type="error"
            showIcon
            message="文档加载失败"
            description={error}
            action={<Button onClick={() => setReloadKey((value) => value + 1)}>重新加载</Button>}
          />
        ) : null}

        {loading ? (
          <div className="document-grid" aria-label="文档加载中">
            {Array.from({ length: 3 }, (_, index) => (
              <div className="document-skeleton" key={index}>
                <div className="document-skeleton__media" />
                <div className="document-skeleton__body">
                  <Skeleton active paragraph={{ rows: 3 }} title={{ width: '70%' }} />
                </div>
              </div>
            ))}
          </div>
        ) : error ? null : documents.length ? (
          <div className="document-grid">
            {documents.map((document) => (
              <DocumentCard key={document.id} document={document} onView={setSelected} />
            ))}
          </div>
        ) : (
          <div className="documents-empty">
            <Empty description="该类型暂时没有可展示的文档" />
          </div>
        )}
      </main>

      <Modal
        open={selected !== null}
        title={null}
        footer={[
          <Button key="close" onClick={() => setSelected(null)}>关闭</Button>,
          <Button key="consult" type="primary" onClick={onConsult}>咨询助手</Button>,
        ]}
        onCancel={() => setSelected(null)}
        width={700}
        className="document-modal"
      >
        {selected ? (
          <div className="document-detail">
            <div className="document-detail__hero" data-type={selected.doc_type}>
              <span className="document-detail__type">
                {DOC_TYPE_LABELS[selected.doc_type] ?? selected.doc_type}
              </span>
              <h2>{selected.name}</h2>
              {selected.description ? (
                <p className="document-detail__description">{selected.description}</p>
              ) : null}
            </div>
            <dl className="document-detail__meta">
              <div><dt>文档类型</dt><dd>{DOC_TYPE_LABELS[selected.doc_type] ?? selected.doc_type}</dd></div>
              <div><dt>适用范围</dt><dd>{selected.applicable_scope ?? '通用'}</dd></div>
              <div><dt>版本</dt><dd>{selected.version ?? '—'}</dd></div>
              <div><dt>文件</dt><dd>{selected.doc_name}</dd></div>
              <div><dt>来源</dt><dd>{selected.source}</dd></div>
            </dl>
            <div className="document-detail__highlights">
              <h4>要点速览</h4>
              <ol>
                {selected.highlights.map((item, index) => (
                  <li key={item}>
                    <span>{String(index + 1).padStart(2, '0')}</span>
                    <strong>{item}</strong>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
