import { CheckCircleOutlined, RightOutlined, TeamOutlined } from '@ant-design/icons';
import { Button } from 'antd';
import { useState } from 'react';

import { DOC_TYPE_LABELS } from './docTypeLabels';
import type { DocType, KnowledgeDocument } from './types';

const TYPE_MARKS: Record<DocType, { glyph: string; code: string }> = {
  manual: { glyph: '手册', code: 'MANUAL' },
  fault_guide: { glyph: '故障', code: 'FAULT GUIDE' },
  inspection: { glyph: '规范', code: 'SPECIFICATION' },
  faq: { glyph: '问答', code: 'QUESTIONS' },
};

interface DocumentCardProps {
  document: KnowledgeDocument;
  onView: (document: KnowledgeDocument) => void;
}

export function DocumentCard({ document, onView }: DocumentCardProps) {
  const [imageFailed, setImageFailed] = useState(false);
  const mark = TYPE_MARKS[document.doc_type] ?? TYPE_MARKS.manual;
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
            <span className="document-card__glyph">{mark.glyph}</span>
            <span className="document-card__code-label">{mark.code}</span>
          </div>
        )}
        <span className="document-card__code">
          DOC-{String(document.id).padStart(3, '0')}
        </span>
      </div>

      <div className="document-card__body">
        <div className="document-card__meta-row">
          <span className="document-card__type">{label}</span>
          <span className="document-card__source">{document.source}</span>
        </div>
        <h3 title={document.name}>{document.name}</h3>
        <p className="document-card__description">{document.description}</p>
        <div className="document-card__scope">
          <TeamOutlined />
          <span>适用范围：{document.applicable_scope ?? '通用'}</span>
        </div>
        <ul className="document-card__highlights">
          {document.highlights.slice(0, 3).map((highlight) => (
            <li key={highlight}>
              <CheckCircleOutlined />
              <span>{highlight}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="document-card__footer">
        <div className="document-card__version">
          <span>VER</span>
          <strong>{document.version ?? '—'}</strong>
        </div>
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
