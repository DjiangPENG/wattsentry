import { RightOutlined, TeamOutlined } from '@ant-design/icons';
import { Button } from 'antd';
import { useState } from 'react';

import { DOC_TYPE_LABELS } from './docTypeLabels';
import type { DocType, KnowledgeDocument } from './types';

const TYPE_GLYPHS: Record<DocType, string> = {
  manual: '手册',
  fault_guide: '故障',
  inspection: '规范',
  faq: '问答',
};

interface DocumentCardProps {
  document: KnowledgeDocument;
  onView: (document: KnowledgeDocument) => void;
}

export function DocumentCard({ document, onView }: DocumentCardProps) {
  const [imageFailed, setImageFailed] = useState(false);
  const glyph = TYPE_GLYPHS[document.doc_type] ?? TYPE_GLYPHS.manual;
  const label = DOC_TYPE_LABELS[document.doc_type] ?? document.doc_type;

  return (
    <article className="document-card" data-type={document.doc_type}>
      <div className="document-card__media">
        {!imageFailed && document.image_url ? (
          <img
            src={document.image_url}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => setImageFailed(true)}
          />
        ) : (
          <div className="document-card__pattern" aria-hidden="true">
            <span className="document-card__glyph">{glyph}</span>
          </div>
        )}
      </div>

      <div className="document-card__body">
        <span className="document-card__type">{label}</span>
        <h3 title={document.name}>{document.name}</h3>
        <p className="document-card__description">{document.description ?? '暂无简介'}</p>
        <p className="document-card__scope">
          <TeamOutlined />
          <span>适用范围：{document.applicable_scope ?? '通用'}</span>
        </p>
      </div>

      <div className="document-card__footer">
        <span className="document-card__version">
          版本 <strong>{document.version ?? '—'}</strong>
        </span>
        <Button
          className="document-card__cta"
          type="text"
          onClick={() => onView(document)}
        >
          查看详情 <RightOutlined />
        </Button>
      </div>
    </article>
  );
}
