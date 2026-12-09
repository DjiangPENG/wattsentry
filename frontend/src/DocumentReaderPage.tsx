import {
  ArrowLeftOutlined,
  CopyOutlined,
  DownloadOutlined,
  RightOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons';
import { Alert, Button, Skeleton } from 'antd';
import { useEffect, useMemo, useState } from 'react';

import { API_BASE, ApiError, getDocumentContent, listDocuments } from './api';
import { DOC_TYPE_LABELS } from './docTypeLabels';
import { MarkdownMessage, parseBlocks } from './MarkdownMessage';
import type { MarkdownBlock } from './MarkdownMessage';
import { SiteHeader } from './SiteHeader';
import type { AuthSession, KnowledgeDocument } from './types';

interface DocumentReaderPageProps {
  docId: number;
  threadId?: string;
  refId?: string;
  initialSection?: string;
  session: AuthSession | null;
  onNavigate: (path: string) => void;
  onOpenProfile: (section: 'overview' | 'settings') => void;
  onLogout: () => void;
  onLogin: () => void;
}

type ReaderState = 'loading' | 'ready' | 'missing' | 'error';

interface TocItem {
  id: string;
  level: number;
  text: string;
}

function normalizeHeading(text: string): string {
  return text
    .replace(/\s+/g, '')
    .replace(/[·:：,，.。;；、\-—_()（）]/g, '')
    .toLowerCase();
}

export function DocumentReaderPage({
  docId,
  threadId,
  refId,
  initialSection,
  session,
  onNavigate,
  onOpenProfile,
  onLogout,
  onLogin,
}: DocumentReaderPageProps) {
  const [state, setState] = useState<ReaderState>('loading');
  const [doc, setDoc] = useState<KnowledgeDocument | null>(null);
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [content, setContent] = useState('');
  const [activeSection, setActiveSection] = useState('');
  const [mobileTocOpen, setMobileTocOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [progress, setProgress] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState('loading');
    setDoc(null);
    setContent('');

    Promise.all([
      listDocuments('all', controller.signal),
      getDocumentContent(docId, controller.signal),
    ])
      .then(([list, text]) => {
        const found = list.find((item) => item.id === docId);
        if (!found) {
          setState('missing');
          return;
        }
        setDocuments(list);
        setDoc(found);
        setContent(text);
        setState('ready');
      })
      .catch((reason) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return;
        if (reason instanceof ApiError && reason.status === 404) {
          setState('missing');
          return;
        }
        setState('error');
      });

    return () => controller.abort();
  }, [docId, reloadKey]);

  const article = useMemo(() => {
    if (!doc || !content) return { blocks: [] as MarkdownBlock[], toc: [] as TocItem[] };

    const parsed = parseBlocks(content);
    const blocks: MarkdownBlock[] = [];
    const docTitle = normalizeHeading(doc.name);
    let firstHeading = true;

    for (const block of parsed) {
      if (block.type === 'heading' && firstHeading) {
        firstHeading = false;
        if (block.level === 1) {
          if (normalizeHeading(block.text) === docTitle) continue;
          blocks.push({ ...block, level: 2 });
          continue;
        }
      }
      blocks.push(block);
    }

    const toc = blocks
      .filter(
        (block): block is Extract<MarkdownBlock, { type: 'heading' }> =>
          block.type === 'heading' && block.level <= 3,
      )
      .map((block) => ({ id: block.id, level: block.level, text: block.text }));

    return { blocks, toc };
  }, [content, doc]);

  const citedHeading = useMemo(() => {
    const raw = initialSection?.trim();
    if (!raw) return null;
    const target = normalizeHeading(raw);
    if (!target) return null;
    return (
      article.toc.find((item) => normalizeHeading(item.text) === target) ??
      article.toc.find((item) => {
        const text = normalizeHeading(item.text);
        return text.includes(target) || target.includes(text);
      }) ??
      null
    );
  }, [initialSection, article.toc]);

  useEffect(() => {
    if (state !== 'ready' || !citedHeading) return;
    const timer = window.setTimeout(() => {
      globalThis.document.getElementById(citedHeading.id)?.scrollIntoView({ block: 'start' });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [state, citedHeading]);

  useEffect(() => {
    function updateProgress() {
      const scrollable = globalThis.document.documentElement.scrollHeight - window.innerHeight;
      const ratio = scrollable > 0 ? window.scrollY / scrollable : 0;
      setProgress(Math.min(100, Math.max(0, ratio * 100)));
    }
    updateProgress();
    window.addEventListener('scroll', updateProgress, { passive: true });
    return () => window.removeEventListener('scroll', updateProgress);
  }, [state]);

  useEffect(() => {
    if (state !== 'ready' || article.toc.length === 0) return;
    const elements = article.toc
      .map((item) => globalThis.document.getElementById(item.id))
      .filter((element): element is HTMLElement => element !== null);
    if (elements.length === 0) return;

    setActiveSection(article.toc[0].id);
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) setActiveSection(entry.target.id);
        });
      },
      { rootMargin: '-88px 0px -68% 0px', threshold: 0 },
    );
    elements.forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [state, article.toc]);

  const related = doc
    ? documents
        .filter((item) => item.doc_type === doc.doc_type && item.id !== doc.id)
        .slice(0, 3)
    : [];

  function scrollToSection(id: string) {
    setActiveSection(id);
    setMobileTocOpen(false);
    globalThis.document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(
        `${window.location.origin}/documents/${docId}`,
      );
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // 剪贴板不可用时保持原按钮文案
    }
  }

  function tocLinks(className = 'reader-toc__link') {
    return article.toc.map((item) => (
      <a
        aria-current={activeSection === item.id ? 'location' : undefined}
        className={`${className}${item.level === 3 ? ` ${className}--sub` : ''}${
          activeSection === item.id ? ' is-active' : ''
        }`}
        href={`#${item.id}`}
        key={item.id}
        onClick={(event) => {
          event.preventDefault();
          scrollToSection(item.id);
        }}
      >
        {item.text}
      </a>
    ));
  }

  let body;
  if (state === 'loading') {
    body = (
      <div className="reader-layout">
        <div className="reader-article reader-article--state">
          <Skeleton active paragraph={{ rows: 12 }} title={{ width: '52%' }} />
        </div>
      </div>
    );
  } else if (state === 'missing') {
    body = (
      <div className="reader-state">
        <Alert
          message="文档不存在"
          description="该文档可能已归档或被移除，请返回文档库选择其他文档。"
          showIcon
          type="warning"
        />
        <Button onClick={() => onNavigate('/documents')}>返回文档库</Button>
      </div>
    );
  } else if (state === 'error' || !doc) {
    body = (
      <div className="reader-state">
        <Alert
          message="文档加载失败"
          description="请检查网络或后端服务后重试。"
          showIcon
          type="error"
        />
        <Button onClick={() => setReloadKey((value) => value + 1)}>重新加载</Button>
      </div>
    );
  } else {
    body = (
      <>
        <div className="reader-crumbs">
          {threadId ? (
            <button
              className="reader-back"
              type="button"
              onClick={() => onNavigate(`/advisor?thread=${encodeURIComponent(threadId)}`)}
            >
              <ArrowLeftOutlined /> 返回对话
            </button>
          ) : (
            <button className="reader-back" type="button" onClick={() => onNavigate('/documents')}>
              <ArrowLeftOutlined /> 返回文档库
            </button>
          )}
          <span className="reader-crumbs__path">
            运维文档 <span>/</span> {doc.name}
          </span>
          {refId ? (
            <span className="reader-crumbs__ref">
              <b>{refId}</b>
              {initialSection ? ` ${initialSection}` : ''}
            </span>
          ) : null}
        </div>

        <div className="reader-layout">
          <nav className="reader-toc" aria-label="本页目录">
            <p className="reader-toc__title">本页目录</p>
            {tocLinks()}
          </nav>

          <article className="reader-article">
            <header className="reader-doc-head">
              <span className="reader-type">
                {DOC_TYPE_LABELS[doc.doc_type] ?? doc.doc_type}
              </span>
              <h1>{doc.name}</h1>
              <p className="reader-desc">{doc.description ?? '暂无简介'}</p>
              <div className="reader-meta">
                <span>版本 <b>{doc.version ?? '未提供'}</b></span>
                <span>适用 <b>{doc.applicable_scope ?? '未提供'}</b></span>
                <span>来源 <b>{doc.source || '未提供'}</b></span>
                <span>编号 <b>#{doc.id}</b></span>
              </div>
            </header>

            <div className="reader-doc-body">
              <MarkdownMessage
                blocks={article.blocks}
                citedHeadingId={citedHeading?.id}
                content={content}
                variant="article"
              />
            </div>

            <div className="reader-cta">
              <div>
                <strong>对这篇文档有疑问？</strong>
                <p>带着当前文档的上下文去问助手，不必重新描述背景。</p>
              </div>
              <Button onClick={() => onNavigate('/advisor')} type="primary">
                咨询助手 <RightOutlined />
              </Button>
            </div>
          </article>

          <aside className="reader-aside" aria-label="文档信息">
            <section className="reader-card">
              <p className="reader-card__title">文档信息</p>
              <dl className="reader-meta-list">
                <div><dt>类型</dt><dd>{DOC_TYPE_LABELS[doc.doc_type] ?? doc.doc_type}</dd></div>
                <div><dt>版本</dt><dd>{doc.version ?? '未提供'}</dd></div>
                <div><dt>适用范围</dt><dd>{doc.applicable_scope ?? '未提供'}</dd></div>
                <div><dt>来源</dt><dd>{doc.source || '未提供'}</dd></div>
                <div><dt>文档编号</dt><dd>#{doc.id}</dd></div>
              </dl>
              <div className="reader-card__actions">
                <button type="button" onClick={() => void copyLink()}>
                  <CopyOutlined /> {copied ? '已复制' : '复制链接'}
                </button>
                <a download href={`${API_BASE}/documents/${doc.id}/file`}>
                  <DownloadOutlined /> 下载原文
                </a>
              </div>
            </section>

            {doc.highlights.length ? (
              <section className="reader-card">
                <p className="reader-card__title">要点速览</p>
                <ol className="reader-highlights">
                  {doc.highlights.map((item, index) => (
                    <li key={item}>
                      <span>{String(index + 1).padStart(2, '0')}</span>
                      <div>{item}</div>
                    </li>
                  ))}
                </ol>
              </section>
            ) : null}

            {related.length ? (
              <section className="reader-card">
                <p className="reader-card__title">同类文档</p>
                <ul className="reader-related">
                  {related.map((item) => (
                    <li key={item.id}>
                      <a
                        href={`/documents/${item.id}`}
                        onClick={(event) => {
                          event.preventDefault();
                          onNavigate(`/documents/${item.id}`);
                        }}
                      >
                        {item.name}
                        <small>
                          {DOC_TYPE_LABELS[item.doc_type] ?? item.doc_type} ·{' '}
                          {item.version ?? '未提供'}
                        </small>
                      </a>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
          </aside>
        </div>

        <div className={`reader-mobile-toc${mobileTocOpen ? ' is-open' : ''}`}>
          <div className="reader-mobile-toc__panel">{tocLinks('reader-toc__link')}</div>
          <button
            aria-expanded={mobileTocOpen}
            className="reader-mobile-toc__btn"
            type="button"
            onClick={() => setMobileTocOpen((open) => !open)}
          >
            <UnorderedListOutlined /> 本页目录
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="public-page reader-page">
      <div aria-hidden="true" className="reader-progress">
        <span style={{ width: `${progress}%` }} />
      </div>
      <SiteHeader
        active="documents"
        onLogin={onLogin}
        onLogout={onLogout}
        onNavigate={onNavigate}
        onOpenProfile={onOpenProfile}
        session={session}
      />
      <main className="reader-main">{body}</main>
    </div>
  );
}
