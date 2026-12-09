import { CloseOutlined, FileTextOutlined } from '@ant-design/icons';

import { MarkdownMessage } from './MarkdownMessage';
import type { SourceItem } from './types';

interface SourceDrawerProps {
  source: SourceItem | null;
  threadId?: string;
  onClose: () => void;
}

export function SourceDrawer({ source, threadId, onClose }: SourceDrawerProps) {
  if (!source) return null;

  const sectionParts = source.section_path?.filter(Boolean) ?? [];
  const section = sectionParts.join(' / ');
  const sectionTitle = sectionParts[sectionParts.length - 1];
  const openParams = new URLSearchParams({ from: 'advisor' });
  if (threadId) openParams.set('thread', threadId);
  if (source.refId) openParams.set('ref', source.refId);
  if (sectionTitle) openParams.set('section', sectionTitle);

  return (
    <aside className="source-drawer" aria-label="引用来源">
      <header className="source-drawer__head">
        <div className="source-drawer__heading">
          <span className="source-drawer__ref" title={source.refId}>
            ref-{String(source.number).padStart(3, '0')}
          </span>
          <strong>{source.doc_name}</strong>
          {section ? <small title={section}>{section}</small> : null}
        </div>
        <button
          className="source-drawer__close"
          type="button"
          onClick={onClose}
          aria-label="关闭来源面板"
        >
          <CloseOutlined />
        </button>
      </header>

      <div className="source-drawer__meta">
        <span>文档 #{source.doc_id}</span>
        <a
          className="source-drawer__open"
          href={`/documents/${source.doc_id}?${openParams.toString()}`}
          target="_blank"
          rel="noreferrer"
        >
          <FileTextOutlined />
          打开文档
        </a>
      </div>

      <div className="source-drawer__content">
        <MarkdownMessage content={source.content} />
      </div>
    </aside>
  );
}
